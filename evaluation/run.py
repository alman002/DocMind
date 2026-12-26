import os
import statistics
import tempfile
import time
from pathlib import Path

from app.engine import Query, answer, index, search

CASES = [
    ("Where does the Arctic survey depart from?", "arctic.txt", "Tromso"),
    ("How many researchers travel aboard the vessel?", "arctic.txt", "twelve"),
    ("When does the coastal survey depart?", "coast.md", "April"),
    ("How often does the crew measure salinity?", "coast.md", "six hours"),
    ("What images does the telescope record?", "space.txt", "infrared"),
    ("When is telescope calibration?", "space.txt", "nine days"),
    ("How does the expedition map dunes?", "desert.md", "drones"),
    ("How many days of emergency water does the crew carry?", "desert.md", "five days"),
    (
        "Which devices are used for polar distress calls?",
        "arctic.txt",
        "satellite phones",
    ),
    ("Which mission studies salt levels?", "coast.md", "salinity"),
]


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        os.environ["DOCMIND_DATA"] = folder
        dense = os.environ.setdefault("EMBEDDINGS", "off") == "on"
        for path in sorted(Path(__file__).with_name("corpus").iterdir()):
            index(path.name, path.read_bytes())
        for strategy in ["bm25", "tfidf"] + (["semantic", "hybrid"] if dense else []):
            hits = rr = correct = refs = 0
            times = []
            for question, name, fact in CASES:
                q = Query(question=question, strategy=strategy, k=3)
                start = time.perf_counter()
                rows = search(q)
                result = answer(rows, q)
                times.append((time.perf_counter() - start) * 1000)
                for rank, r in enumerate(rows, 1):
                    if r["name"] == name:
                        hits += 1
                        rr += 1 / rank
                        break
                for i, s in enumerate(result["sources"], 1):
                    refs += 1
                    correct += (
                        s["name"] == name
                        and s["page"] == 1
                        and any(
                            fact in line and line.endswith(f"[{i}]")
                            for line in result["answer"].splitlines()
                        )
                    )
            print(
                strategy,
                hits / len(CASES),
                rr / len(CASES),
                f"{correct}/{refs}",
                round(statistics.median(times), 3),
                "ms",
            )


if __name__ == "__main__":
    main()
