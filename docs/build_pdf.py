"""Build styled PDF versions of the Markdown documents in this directory.

Usage:  python docs/build_pdf.py            (from the repository root)

Requires the `markdown` and `pypdf` packages and Google Chrome (set CHROME to override its path).
Each document gets a title page, a contents page with page numbers, running footers and page numbers.
The Markdown file starts with: a level-1 title, a subtitle paragraph and a two-column table (Revision, Date).
"""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown
from pypdf import PdfReader

DOCS = Path(__file__).resolve().parent
SOURCES = [
    ("ASTRA_PROJECT_AUDIT.md", "ASTRA Project Audit"),
    ("ASTRA_COMPLETE_DOCUMENTATION.md", "ASTRA Complete Documentation"),
    ("ASTRA_EVENT_DAY_RUNBOOK.md", "ASTRA Event-Day Runbook"),
]

SANS = "Arial, 'Helvetica Neue', Helvetica, sans-serif"
SERIF = SANS  # one family throughout the document
MONO = "'Courier New', Courier, monospace"

CSS = """
@page { size: A4; margin: 25mm 22mm 25mm 22mm;
  @bottom-left { content: "__FOOTER__"; font: 8pt __SANS__; color: #555555; }
  @bottom-right { content: counter(page); font: 8pt __SANS__; color: #555555; } }
@page :first { margin: 0; @bottom-left { content: none; } @bottom-right { content: none; } }
html { font-size: 10pt; }
body { font-family: __SANS__; color: #1a1a1a; line-height: 1.55; margin: 0; }
h2 { font-size: 15pt; font-weight: 700; color: #000000; margin: 0 0 7mm; padding-bottom: 2.5mm; border-bottom: 0.75pt solid #000000;
     break-before: page; break-after: avoid; line-height: 1.25; }
h3 { font-size: 11.5pt; font-weight: 700; color: #000000; margin: 8mm 0 3mm; break-after: avoid; line-height: 1.3; }
h4 { font-size: 10pt; font-weight: 700; color: #000000; margin: 5.5mm 0 2mm; break-after: avoid; }
p { margin: 0 0 3.6mm; text-align: left; orphans: 3; widows: 3; }
ul, ol { margin: 0 0 4mm 6mm; padding-left: 4.5mm; } li { margin-bottom: 1.6mm; }
strong { font-weight: 700; }
a { color: #000000; text-decoration: none; }
code { font-family: __MONO__; font-size: 0.9em; background: #f0f0f0; padding: 0 1mm; }
pre { font-family: __MONO__; font-size: 8.6pt; line-height: 1.45; background: #f5f5f5; border: 0.5pt solid #cccccc;
      padding: 3mm 4mm; margin: 0 0 5mm; white-space: pre-wrap; word-break: break-word; break-inside: avoid; }
pre code { background: none; padding: 0; font-size: inherit; }
table { width: 100%; border-collapse: collapse; margin: 1mm 0 6mm; font-size: 8.6pt; line-height: 1.4; }
th { text-align: left; font-weight: 700; background: #ebebeb; color: #000000; padding: 2mm 2.6mm; border: 0.5pt solid #8c8c8c; }
td { vertical-align: top; padding: 1.9mm 2.6mm; border: 0.5pt solid #b3b3b3; }
thead { display: table-header-group; } tr { break-inside: avoid; }
td code { font-size: 0.92em; word-break: break-word; }
figure { margin: 2mm 0 7mm; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; max-height: 178mm; border: 0.5pt solid #8c8c8c; }
figure.narrow img { max-width: 62mm; }
figure.wide-short img { max-height: 70mm; }
figcaption { font-size: 8.5pt; color: #333333; margin-top: 2mm; }
.title-page { height: 297mm; box-sizing: border-box; padding: 70mm 28mm 30mm; display: flex; flex-direction: column; break-after: page; }
.title-page .brand { font-size: 11pt; font-weight: 700; letter-spacing: 0.3em; color: #333333; margin-bottom: 22mm; }
.title-page h1 { font-size: 26pt; font-weight: 700; line-height: 1.2; color: #000000; margin: 0 0 7mm; }
.title-page .subtitle { font-size: 12.5pt; line-height: 1.5; color: #333333; margin: 0 0 16mm; max-width: 125mm; }
.title-page .rule { border-top: 1pt solid #000000; width: 35mm; margin-bottom: 9mm; }
.title-page table.meta { width: auto; font-size: 10pt; border: none; margin: 0; }
.title-page table.meta td { border: none; padding: 1.2mm 9mm 1.2mm 0; } .title-page table.meta td:first-child { color: #555555; }
.title-page .spacer { flex: 1; }
.title-page .small { font-size: 9pt; color: #555555; }
.toc { break-after: page; } .toc h2 { break-before: auto; }
.toc ul { list-style: none; margin: 0; padding: 0; }
.toc li { display: flex; align-items: baseline; margin: 0; padding: 0.8mm 0; font-size: 9.6pt; }
.toc li.l1 { font-weight: 700; margin-top: 2.6mm; } .toc li.l2 { padding-left: 6mm; }
.toc .t { flex: none; } .toc .dots { flex: 1; border-bottom: 0.6pt dotted #777777; margin: 0 1.6mm; transform: translateY(-1.2mm); }
.toc .pg { flex: none; min-width: 7mm; text-align: right; }
"""


def chrome_path():
    env = os.environ.get("CHROME")
    for c in [env, r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              shutil.which("google-chrome"), shutil.which("chromium"), "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]:
        if c and Path(c).exists():
            return c
    sys.exit("Google Chrome not found; set the CHROME environment variable")


def parse(md_text):
    head, _, body = md_text.partition("\n## ")
    body = "## " + body
    title = re.search(r"^# (.+)$", head, re.M).group(1).strip()
    paras = [p.strip() for p in re.split(r"\n\s*\n", head) if p.strip() and not p.startswith("#") and not p.startswith("|")]
    subtitle = paras[0] if paras else ""
    meta = []
    for a, b in re.findall(r"^\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|$", head, re.M):
        if a and not set(a) <= set("-: "):
            meta.append((a, b))
    return title, subtitle, meta, body


def render(md_body):
    md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists", "toc"], extension_configs={"toc": {"permalink": False}})
    out = md.convert(md_body)
    count = [0]

    def figure(m):
        count[0] += 1
        alt, src = html.unescape(m.group(1)), m.group(2)
        cls = "narrow" if "mobile" in src else ("wide-short" if src.rsplit("/", 1)[-1].startswith(("door-already", "door-not", "door-wrong")) else "")
        uri = (DOCS / src).resolve().as_uri()
        return (f'<figure class="{cls}"><img src="{uri}" alt="{html.escape(alt)}">'
                f'<figcaption>Figure {count[0]}. {html.escape(alt)}</figcaption></figure>')

    return re.sub(r'<p><img alt="([^"]*)" src="([^"]+)"\s*/?></p>', figure, out)


def toc_entries(body_html):
    out = []
    for m in re.finditer(r'<h([23]) id="([^"]+)">(.*?)</h\1>', body_html):
        out.append((int(m.group(1)), m.group(2), re.sub(r"<[^>]+>", "", html.unescape(m.group(3))).strip()))
    return out


def toc_html(entries, pages):
    rows = []
    for lvl, hid, text in entries:
        rows.append(f'<li class="l{lvl - 1}"><span class="t"><a href="#{hid}">{html.escape(text)}</a></span><span class="dots"></span>'
                    f'<span class="pg">{pages.get(hid, "00")}</span></li>')
    return '<section class="toc"><h2>Contents</h2><ul>' + "".join(rows) + "</ul></section>"


def page_html(title, subtitle, meta, body_html, entries, pages, footer):
    css = CSS.replace("__FOOTER__", footer).replace("__SANS__", SANS).replace("__SERIF__", SERIF).replace("__MONO__", MONO)
    mrows = "".join(f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td></tr>" for a, b in meta)
    tp = (f'<section class="title-page"><div class="brand">ASTRA</div><h1>{html.escape(title)}</h1>'
          f'<p class="subtitle">{html.escape(subtitle)}</p><div class="rule"></div><table class="meta">{mrows}</table>'
          f'<div class="spacer"></div><div class="small">Software project documentation</div></section>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
            f'<style>{css}</style></head><body>{tp}{toc_html(entries, pages)}{body_html}</body></html>')


def to_pdf(html_text, out_pdf, chrome):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "doc.html"
        f.write_text(html_text, encoding="utf-8")
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--generate-pdf-document-outline",
                        f"--print-to-pdf={out_pdf}", f.as_uri()], check=True, capture_output=True, timeout=180)


def locate(pdf_path, entries):
    """Map heading ids to PDF page numbers by searching extracted page text."""
    import unicodedata
    reader = PdfReader(str(pdf_path))
    # NFKC folds typographic ligatures (fi, fl, ffi) that PDF text extraction returns as single characters
    texts = [re.sub(r"\s+", " ", unicodedata.normalize("NFKC", p.extract_text() or "")) for p in reader.pages]
    first = re.sub(r"\s+", " ", entries[0][2])
    # The body starts on the first page, after the title page and contents, that opens with the first heading.
    # Footer text is extracted before page content, so look near the start of the text instead of at it.
    start = next((i for i, t in enumerate(texts) if i >= 1 and first in t[:160] and "Contents" not in t[:80]), None)
    if start is None:
        sys.exit("Could not find the first body page; cannot number the contents")
    pages, cursor = {}, start
    for lvl, hid, text in entries:
        needle = re.sub(r"\s+", " ", text)
        for i in range(cursor, len(texts)):
            if needle in texts[i]:
                pages[hid] = i + 1
                cursor = i
                break
    return pages, len(texts)


def set_properties(pdf_path, title, author):
    """Write the document title and author into the PDF's own properties."""
    from pypdf import PdfWriter
    writer = PdfWriter(clone_from=str(pdf_path))
    writer.add_metadata({"/Title": title, "/Author": author, "/Subject": "ASTRA project documentation"})
    with open(pdf_path, "wb") as fh:
        writer.write(fh)


def build(md_name, footer, chrome):
    title, subtitle, meta, body = parse((DOCS / md_name).read_text(encoding="utf-8"))
    body_html = render(body)
    entries = toc_entries(body_html)
    out = DOCS / md_name.replace(".md", ".pdf")
    to_pdf(page_html(title, subtitle, meta, body_html, entries, {}, footer), out, chrome)    # pass 1: placeholder numbers
    pages, n = locate(out, entries)
    to_pdf(page_html(title, subtitle, meta, body_html, entries, pages, footer), out, chrome)  # pass 2: real numbers
    set_properties(out, title, dict(meta).get("Author", ""))
    missing = [t for _, h, t in entries if h not in pages]
    print(f"{out.name}: {n} pages, {len(entries)} contents entries" + (f", UNLOCATED: {missing}" if missing else ""))


if __name__ == "__main__":
    chrome = chrome_path()
    for md_name, footer in SOURCES:
        build(md_name, footer, chrome)
