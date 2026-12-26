import { useEffect, useState, useRef, Fragment } from "react";
import { createRoot } from "react-dom/client";
type Doc = { id: string; name: string; size: number };
type Source = Doc & { page: number; body: string };
type Turn = { question: string; answer: string; sources: Source[] };
type Thread = { id: string; turns: Turn[] };
const exampleQuestion = "Where does the Arctic survey depart from?";
// Keep the built-in sample in sync with evaluation/corpus/arctic.txt.
const exampleText =
  "The Arctic survey departs from Tromso in June. The vessel carries twelve researchers. Emergency communications use satellite phones.\n";
const paths = {
  mark: "M3 6l9-4 9 4-9 4-9-4Zm0 6 9 4 9-4M3 18l9 4 9-4",
  plus: "M12 5v14M5 12h14",
  files: "M7 3h8l4 4v14H7zM15 3v5h4M10 12h6m-6 4h6",
  upload: "M12 16V4M7 9l5-5 5 5M4 16v4h16v-4",
  send: "M12 20V4M6 10l6-6 6 6",
  arrow: "M4 12h15m-6-6 6 6-6 6",
  panel: "M3 4h18v16H3zM9 4v16",
  close: "m6 6 12 12M6 18 18 6",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2m10-10 2-2",
  moon: "M20 15a8 8 0 0 1-11-11 8.5 8.5 0 1 0 11 11Z",
  history: "M3 12a9 9 0 1 1 2 5.7M3 12V6m0 6h6m3-5v5l3 2",
  lock: "M6 10h12v11H6zM9 10V6a3 3 0 0 1 6 0v4",
};
function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d={paths[name]} />
    </svg>
  );
}
async function request(path: string, init?: RequestInit) {
  const res = await fetch("/api/" + path, init);
  if (!res.ok) throw Error(String((await res.json()).detail));
  return res;
}
function markdown(value: string, sources: Source[], open: (s: Source) => void) {
  return value.split("\n").map((line, i) => (
    <p key={i}>
      {line
        .replace(/^- /, "• ")
        .split(/(\*\*[^*]+\*\*|`[^`]+`|\[\d+\]$)/g)
        .map((v, j) =>
          v.startsWith("**") ? (
            <strong key={j}>{v.slice(2, -2)}</strong>
          ) : v.startsWith("`") ? (
            <code key={j}>{v.slice(1, -1)}</code>
          ) : /^\[\d+\]$/.test(v) && sources[+v.slice(1, -1) - 1] ? (
            <button
              key={j}
              className="cite"
              onClick={() => open(sources[+v.slice(1, -1) - 1])}
            >
              {v}
            </button>
          ) : (
            <Fragment key={j}>{v}</Fragment>
          ),
        )}
    </p>
  ));
}
function Workspace() {
  const [docs, setDocs] = useState<Doc[]>([]),
    [ids, select] = useState<string[]>([]),
    [dense, enable] = useState(false),
    [model, setModel] = useState(""),
    [strategy, mode] = useState("bm25"),
    [k, count] = useState(4);
  const [threads, save] = useState<Thread[]>(() =>
      JSON.parse(localStorage.historyDM || "[]"),
    ),
    [active, go] = useState(""),
    [dark, theme] = useState(localStorage.themeDM === "dark"),
    [side, toggle] = useState(innerWidth > 1000),
    [busy, status] = useState(""),
    [error, warn] = useState(""),
    [input, type] = useState(""),
    [source, show] = useState<Source>(),
    [drag, hover] = useState(false);
  const picker = useRef<HTMLInputElement>(null),
    end = useRef<HTMLDivElement>(null);
  const turns = threads.find((t) => t.id === active)?.turns || [];
  async function load(first = false) {
    const data = await (await request("documents")).json();
    setDocs(data.documents);
    enable(data.dense);
    setModel(data.model);
    if (first && data.dense) mode("hybrid");
  }
  useEffect(() => {
    load(true).catch((e) => warn(e.message));
  }, []);
  useEffect(() => {
    try {
      localStorage.historyDM = JSON.stringify(threads);
    } catch {
      warn("Browser storage full. Clear old conversations.");
    }
    end.current?.scrollIntoView();
  }, [threads, active]);
  async function run(label: string, fn: () => Promise<void>) {
    if (busy) return;
    warn("");
    status(label);
    try {
      await fn();
    } catch (e) {
      warn((e as Error).message);
    } finally {
      status("");
    }
  }
  async function uploadFile(file: File) {
    const body = new FormData();
    body.append("file", file);
    return (await request("documents", { method: "POST", body })).json() as Promise<{ id: string }>;
  }
  function upload(files: FileList | null) {
    if (files?.length)
      run("Indexing…", async () => {
        for (const file of Array.from(files)) {
          await uploadFile(file);
          await load();
        }
        if (innerWidth < 1001) toggle(false);
      });
  }
  function ask(doc?: Doc, example = false) {
    const question = example ? exampleQuestion : doc ? "Summarize " + doc.name : input.trim();
    if (!question || (!example && !docs.length)) return;
    run("Reading sources…", async () => {
      let selected = ids;
      if (example) {
        const sample = await uploadFile(new File([exampleText], "arctic.txt", { type: "text/plain" }));
        selected = [sample.id];
        await load();
      }
      const id = active || crypto.randomUUID();
      const turn: Turn = { question, answer: "", sources: [] };
      function update() {
        save([
          { id, turns: [...turns, { ...turn }] },
          ...threads.filter((t) => t.id !== id),
        ]);
      }
      const response = doc
        ? await request("documents/" + doc.id + "/summary", { method: "POST" })
        : await request("chat?stream=true", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              ids: selected,
              k,
              strategy,
              question,
              previous: turns.at(-1)?.question || "",
            }),
          });
      go(id);
      type("");
      if (innerWidth < 1001) toggle(false);
      if (doc) {
        Object.assign(turn, await response.json());
        update();
        return;
      }
      const reader = response
        .body!.pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const lines = buffer.split("\n");
        buffer = lines.pop()!;
        for (const line of lines) {
          const data = JSON.parse(line);
          if (data.sources) turn.sources = data.sources;
          else turn.answer += data.delta;
        }
        update();
      }
    });
  }
  return (
    <div
      className={"shell " + (dark ? "dark" : "")}
      onDragOver={(e) => {
        e.preventDefault();
        hover(true);
      }}
      onDrop={(e) => {
        e.preventDefault();
        hover(false);
        upload(e.dataTransfer.files);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) hover(false);
      }}
    >
      <input
        hidden
        multiple
        ref={picker}
        type="file"
        accept=".pdf,.docx,.txt,.md,.markdown"
        onChange={(e) => {
          upload(e.target.files);
          e.target.value = "";
        }}
      />
      {side && (
        <aside className="library">
          <header>
            <span className="logo"><Icon name="mark" /></span>
            <strong>DocMind <small>Local workspace</small></strong>
            <button className="icon-button" aria-label="Close library" onClick={() => toggle(false)}>
              <Icon name="panel" />
            </button>
          </header>
          <button
            disabled={!!busy}
            className="primary"
            onClick={() => {
              go("");
              type("");
              if (innerWidth < 1001) toggle(false);
            }}
          >
            <Icon name="plus" /> New conversation
          </button>
          <h4>Documents <span>{docs.length}</span></h4>
          <button className="drop" disabled={!!busy} onClick={() => picker.current?.click()}>
            <Icon name="upload" /> Add documents
          </button>
          {docs.map((d) => (
            <div className="row" key={d.id}>
              <input
                type="checkbox"
                checked={ids.includes(d.id)}
                aria-label={"Select " + d.name}
                onChange={() =>
                  select(
                    ids.includes(d.id)
                      ? ids.filter((x) => x !== d.id)
                      : [...ids, d.id],
                  )
                }
              />
              <button title={"Summarize " + d.name} onClick={() => ask(d)}>
                {d.name}
              </button>
              <button
                aria-label={"Delete " + d.name}
                onClick={() =>
                  confirm(
                    "Delete " + d.name + " and conversations citing it?",
                  ) &&
                  run("Deleting…", async () => {
                    await request("documents/" + d.id, { method: "DELETE" });
                    save(
                      threads.filter(
                        (t) =>
                          !t.turns.some((a) =>
                            a.sources.some((s) => s.id === d.id),
                          ),
                      ),
                    );
                    select(ids.filter((x) => x !== d.id));
                    show(undefined);
                    await load();
                  })
                }
              >
                <Icon name="close" />
              </button>
            </div>
          ))}
          <h4>Conversations <span>{threads.length}</span></h4>
          {threads.map((t) => (
            <div
              className={"row " + (active === t.id ? "active" : "")}
              key={t.id}
            >
              <button
                disabled={!!busy}
                onClick={() => {
                  go(t.id);
                  if (innerWidth < 1001) toggle(false);
                }}
              >
                <Icon name="history" />
                {t.turns[0].question}
              </button>
              <button
                disabled={!!busy}
                aria-label="Forget conversation"
                onClick={() => save(threads.filter((x) => x !== t))}
              >
                <Icon name="close" />
              </button>
            </div>
          ))}
        </aside>
      )}
      <main>
        <header className="topbar">
          {!side && (
            <button className="icon-button" aria-label="Open library" onClick={() => toggle(true)}>
              <Icon name="panel" />
            </button>
          )}
          <strong>Workspace <span>/</span> Conversations</strong>
          <small className="mode-label"><i />{model || "Extractive mode"}</small>
          <button
            className="icon-button"
            aria-label="Toggle theme"
            onClick={() => {
              localStorage.themeDM = dark ? "light" : "dark";
              theme(!dark);
            }}
          >
            <Icon name={dark ? "sun" : "moon"} />
          </button>
        </header>
        <section>
          <article>
            {!turns.length && (
              <div className="welcome">
                <div className="illustration" aria-hidden="true">
                  <span className="sheet sheet-back" />
                  <span className="sheet">
                    <Icon name="files" />
                  </span>
                  <span className="sheet-spark"><Icon name="mark" /></span>
                </div>
                <h1>Ask your documents.</h1>
                <p>
                  {docs.length
                    ? "Ask across your library, select specific files or click a filename to summarize it."
                    : "Upload your files, ask a question, and see the passages behind each answer."}
                </p>
                {!docs.length && (
                  <div className="actions">
                    <button className="primary" disabled={!!busy} onClick={() => picker.current?.click()}>
                      <Icon name="upload" /> Upload documents
                    </button>
                    <button className="secondary" disabled={!!busy} onClick={() => ask(undefined, true)}>
                      Try an example <Icon name="arrow" />
                    </button>
                  </div>
                )}
                {!docs.length && <small className="file-types">PDF, DOCX, TXT or Markdown · 10 MiB per file</small>}
              </div>
            )}
            {turns.map((t, i) => (
              <div className="turn" key={i}>
                <div className="bubble">{t.question}</div>
                <strong className="brand"><span className="logo"><Icon name="mark" /></span> DocMind</strong>
                {markdown(t.answer, t.sources, show)}
                {t.sources.map((s, j) => (
                  <button className="card" key={j} onClick={() => show(s)}>
                    <Icon name="files" /> [{j + 1}] {s.name} ·{" "}
                    {s.name.toLowerCase().endsWith(".pdf") ? "p." : "section "}
                    {s.page}
                  </button>
                ))}
              </div>
            ))}
            <div ref={end} />
          </article>
        </section>
        <footer>
          <article>
            {(busy || error) && <p role="status">{busy || error}</p>}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                ask();
              }}
            >
              <textarea
                aria-label="Question"
                placeholder="Ask a question…"
                maxLength={1500}
                value={input}
                onChange={(e) => type(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    ask();
                  }
                }}
              />
              <div className="controls">
                <button
                  type="button"
                  aria-label="Upload"
                  onClick={() => picker.current?.click()}
                >
                  <Icon name="plus" />
                </button>
                <small>
                  {ids.length ? ids.length + " selected" : "All files"}
                </small>
                <select
                  aria-label="Strategy"
                  value={strategy}
                  onChange={(e) => mode(e.target.value)}
                >
                  {(dense
                    ? ["hybrid", "semantic", "bm25", "tfidf"]
                    : ["bm25", "tfidf"]
                  ).map((v) => (
                    <option key={v} value={v}>
                      {v.toUpperCase()}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Passages"
                  value={k}
                  onChange={(e) => count(+e.target.value)}
                >
                  {[1, 2, 4, 8, 12].map((n) => (
                    <option key={n} value={n}>
                      Top {n}
                    </option>
                  ))}
                </select>
                <button
                  className="primary"
                  aria-label="Send question"
                  disabled={!input.trim() || !!busy || !docs.length}
                >
                  <Icon name="send" />
                </button>
              </div>
            </form>
            <small className="privacy"><Icon name="lock" /> Files stay in your local workspace.</small>
          </article>
        </footer>
      </main>
      {source && (
        <aside className="preview" aria-label="Source evidence">
          <header>
            <strong>Source evidence</strong>
            <button className="icon-button" aria-label="Close source" onClick={() => show(undefined)}><Icon name="close" /></button>
          </header>
          <div className="source-file">
            <span className="source-icon"><Icon name="files" /></span>
            <div><h3>{source.name}</h3><small>{/\.pdf$/i.test(source.name) ? "Page" : "Section"} {source.page}</small></div>
          </div>
          <blockquote>{source.body}</blockquote>
          {/\.pdf$/i.test(source.name) && (
            <img
              alt={"Page " + source.page}
              src={"/api/documents/" + source.id + "/pages/" + source.page}
            />
          )}
        </aside>
      )}
      {drag && <div className="overlay"><Icon name="upload" /> Drop to add documents</div>}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<Workspace />);
