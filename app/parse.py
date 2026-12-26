import re
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

LIMIT = 10 * 1024**2


def extract(ext: str, raw: bytes) -> list[tuple[int, str]]:
    if ext == "pdf":
        import pymupdf

        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            if len(doc) > 300 or doc.needs_pass or not doc.is_pdf:
                raise ValueError
            return [(p.number + 1, p.get_text(sort=True)) for p in doc]
    if ext == "docx":
        with ZipFile(BytesIO(raw)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > LIMIT:
                raise ValueError
            xml = archive.read(info)
            if b"<!" in xml or b"\0" in xml:
                raise ValueError
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            paragraphs = [
                "".join(t.text or "" for t in p.iter(ns + "t"))
                for p in ElementTree.fromstring(xml).iter(ns + "p")
            ]
            return [(1, "\n".join(paragraphs))]
    value = raw.decode("utf-8-sig")
    if "\0" in value:
        raise ValueError
    return list(enumerate(value.split("\f"), 1))


def chunks(ext: str, raw: bytes) -> list[tuple[int, str]]:
    pages = extract(ext, raw)
    if sum(len(t) for _, t in pages) > 1_000_000:
        raise ValueError
    result = []
    for page, value in pages:
        buf = ""
        for line in re.split(r"\n+|(?<=[.!?])\s+", value.strip()):
            for pos in range(0, len(line), 700):
                part = line[pos : pos + 700].strip()
                if not part:
                    continue
                if len(buf) + len(part) > 850:
                    result.append((page, buf))
                    buf = buf[-100:].partition(" ")[2] if len(buf) > 300 else ""
                buf = (buf + " " + part).strip()
        if buf:
            result.append((page, buf))
    if not result or len(result) > 3000:
        raise ValueError
    return result
