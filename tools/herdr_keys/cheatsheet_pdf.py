"""Render CHEATSHEET.md to a printable A4 PDF (CHEATSHEET.pdf).

Needs the `markdown` package and Google Chrome (on Windows Microsoft Edge works too).
macOS:   .venv/bin/pip install markdown && .venv/bin/python cheatsheet_pdf.py
Windows: .venv/Scripts/pip install markdown; .venv/Scripts/python cheatsheet_pdf.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent


def browser() -> str:
    if sys.platform != "win32":
        return "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    candidates = [Path(r, "Google", "Chrome", "Application", "chrome.exe") for r in roots if r]
    candidates += [Path(r, "Microsoft", "Edge", "Application", "msedge.exe") for r in roots if r]
    return str(next((c for c in candidates if c.exists()), "chrome.exe"))


CSS = """
@page { size: A4; margin: 9mm; }
body { font-family: -apple-system, "Helvetica Neue", "Segoe UI", sans-serif; font-size: 7.4pt; color: #111;
       column-count: 2; column-gap: 7mm; }
h1 { column-span: all; font-size: 13pt; margin: 0 0 3mm; border-bottom: 1.5pt solid #e20074; padding-bottom: 1mm; }
h2 { font-size: 9pt; margin: 3mm 0 1mm; color: #e20074; break-after: avoid; }
table { width: 100%; border-collapse: collapse; margin: 0 0 1.5mm; }
tr { break-inside: avoid; }  /* long tables may continue in the next column, rows stay whole */
th { display: none; }
td { border-bottom: 0.4pt solid #ddd; padding: 0.6mm 1mm; vertical-align: top; }
td:first-child { white-space: nowrap; font-weight: 600; width: 42%; }
p { margin: 1mm 0; color: #444; }
code { font-family: Menlo, Consolas, monospace; font-size: 6.8pt; background: #f2f2f2; padding: 0 0.6mm; border-radius: 1pt; }
pre { background: #f2f2f2; padding: 1.2mm; white-space: pre-wrap; word-break: break-all; break-inside: avoid; margin: 1mm 0; }
pre code { background: none; padding: 0; font-size: 6.2pt; }
.sw { display: inline-block; width: 2.6mm; height: 2.6mm; border-radius: 0.6mm; vertical-align: -0.4mm;
      margin-right: 0.8mm; border: 0.3pt solid #999; }
.magenta { background: #e20074; } .red { background: #ff1a1a; } .green { background: #1fd11f; }
.white { background: #d8d8d8; } .amber { background: #ffa000; }
"""


def main() -> int:
    md = (HERE / "CHEATSHEET.md").read_text(encoding="utf-8")
    body = markdown.markdown(md, extensions=["tables", "fenced_code"])
    html = f'<!DOCTYPE html><html lang="de"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>'
    out = HERE / "CHEATSHEET.pdf"
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "cheatsheet.html"
        page.write_text(html, encoding="utf-8")
        res = subprocess.run(
            [browser(), "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={out}", page.as_uri()],
            capture_output=True,
            text=True,
            timeout=60,
        )
    if res.returncode != 0 or not out.exists():
        print(res.stderr, file=sys.stderr)
        return 1
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
