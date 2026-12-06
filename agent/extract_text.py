#!/usr/bin/env python3
"""Extract the text of every statement into statements/text/<gs>.txt, for the passes that read them.
Usage: python3 agent/extract_text.py [--force]
A member inside a compiled file gets only their own pages. PDFs are read with PyMuPDF (pip install
pymupdf), which keeps the ligatures that pdftotext drops from some diocesan PDFs ("signi cant"), falling
back to pdftotext when PyMuPDF is missing; Word files go through pandoc. statements/text/index.csv
records the source checksum and extractor for each text, so an unchanged statement is not read again.
The folder is inside statements/, which is not in the repo: the texts belong to their authors."""
import csv, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "statements" / "text"

try:
    import pymupdf
except ImportError:
    pymupdf = None


def page_range(r):
    """1-based first and last page for a member in a compiled file, else None."""
    if r["status"] != "compiled": return None
    m = re.search(r"pages (\d+)-(\d+)", r["note"] or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def pdf_text(path, pages):
    if pymupdf:
        doc = pymupdf.open(path)
        first, last = pages or (1, doc.page_count)
        return "\n\f".join(doc[i].get_text() for i in range(first - 1, min(last, doc.page_count))), "pymupdf"
    args = ["pdftotext"] + (["-f", str(pages[0]), "-l", str(pages[1])] if pages else []) + [str(path), "-"]
    return subprocess.run(args, capture_output=True, text=True, timeout=120).stdout, "pdftotext"


def docx_text(path):
    r = subprocess.run(["pandoc", "-t", "plain", "--wrap=none", str(path)], capture_output=True, text=True, timeout=120)
    return r.stdout, "pandoc"


def main():
    force = "--force" in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    index_path = OUT / "index.csv"
    done = {r["gs_number"]: r for r in csv.DictReader(open(index_path, newline="", encoding="utf-8"))} if index_path.exists() and not force else {}
    rows, extracted, skipped, missing = [], 0, 0, 0
    for r in csv.DictReader(open(DATA / "statements.csv", newline="", encoding="utf-8")):
        if r["status"] not in ("downloaded", "compiled", "answers") or not r["file"]: continue
        src = ROOT / r["file"]
        if not src.exists(): missing += 1; continue
        key = r["sha256"] + (f":{page_range(r)}" if page_range(r) else "")
        prev = done.get(r["gs_number"])
        if prev and prev["source"] == key and (OUT / f"{r['gs_number']}.txt").exists():
            rows.append(prev); skipped += 1; continue
        try:
            text, how = docx_text(src) if src.suffix.lower() in (".docx", ".doc") else pdf_text(src, page_range(r))
        except Exception as e:
            print(f"fail {src.name}: {e}"); continue
        (OUT / f"{r['gs_number']}.txt").write_text(text, encoding="utf-8")
        rows.append(dict(gs_number=r["gs_number"], source=key, extractor=how, chars=str(len(text))))
        extracted += 1
    rows.sort(key=lambda x: int(x["gs_number"]))
    with open(index_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["gs_number", "source", "extractor", "chars"]); w.writeheader(); w.writerows(rows)
    print(f"extracted {extracted} statements, unchanged {skipped}, source files missing {missing}; {len(rows)} texts in statements/text"
          + ("" if pymupdf else " (PyMuPDF not installed: pdftotext used, ligatures may be lost)"))


if __name__ == "__main__":
    main()
