#!/usr/bin/env python3
"""Export the 4 software engineering docs + defense script Markdown files to clean pure-black A4 PDFs.

Zero external markdown library required; renders headings, fenced code blocks,
lists, inline code/bold (including bold wrapping inline code), and unshaded
academic three-line tables via Chrome headless.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def find_browser_bin() -> str:
    env_bin = os.environ.get("CHROME_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(str(Path(local_app) / "Google/Chrome/Application/chrome.exe"))
    for c in candidates:
        if Path(c).is_file():
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        hit = shutil.which(name)
        if hit:
            return hit
    raise SystemExit("ERROR: Chrome/Edge binary not found; set CHROME_BIN env var.")


CHROME_BIN = find_browser_bin()
REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
TARGETS = [
    "01_需求分析说明书.md",
    "02_概要设计说明书.md",
    "03_详细设计说明书.md",
    "04_用户使用手册.md",
    "答辩讲稿与5分钟演示清单_于彤_李昊东.md",
]


def inline_md(text: str) -> str:
    # Stash inline code spans first so **...`...`...** never leaks literal **.
    code_slots: list[str] = []

    def _stash_code(m: re.Match[str]) -> str:
        idx = len(code_slots)
        code_slots.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{idx}\x00"

    masked = re.sub(r"`([^`]+)`", _stash_code, text)
    esc = html.escape(masked)
    esc = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc)
    for idx, snippet in enumerate(code_slots):
        esc = esc.replace(f"\x00CODE{idx}\x00", snippet)
    return esc


def md_to_html(md_text: str) -> str:
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    in_ul = False
    in_ol = False

    def close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            close_lists()
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(html.escape(lines[i]))
                i += 1
            out.append("<pre><code>" + "\n".join(code_lines) + "</code></pre>")
            i += 1
            continue

        if not stripped:
            close_lists()
            i += 1
            continue

        if stripped == "---":
            close_lists()
            out.append("<hr />")
            i += 1
            continue

        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|?\s*$", lines[i + 1].strip()):
            close_lists()
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            out.append("<table><thead><tr>" + "".join(f"<th>{inline_md(h)}</th>" for h in headers) + "</tr></thead><tbody>")
            for r in rows:
                out.append("<tr>" + "".join(f"<td>{inline_md(c)}</td>" for c in r) + "</tr>")
            out.append("</tbody></table>")
            continue

        m_h = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if m_h:
            close_lists()
            lvl = len(m_h.group(1))
            out.append(f"<h{lvl}>{inline_md(m_h.group(2))}</h{lvl}>")
            i += 1
            continue

        if stripped.startswith("> "):
            close_lists()
            out.append(f"<blockquote><p>{inline_md(stripped[2:])}</p></blockquote>")
            i += 1
            continue

        if re.match(r"^[-*]\s+", stripped):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            item = re.sub(r"^[-*]\s+", "", stripped)
            out.append(f"<li>{inline_md(item)}</li>")
            i += 1
            continue

        if re.match(r"^\d+\.\s+", stripped):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            item = re.sub(r"^\d+\.\s+", "", stripped)
            out.append(f"<li>{inline_md(item)}</li>")
            i += 1
            continue

        close_lists()
        out.append(f"<p>{inline_md(stripped)}</p>")
        i += 1

    close_lists()
    return "\n".join(out)


def export_one(md_path: Path) -> Path:
    title = md_path.stem
    body = md_to_html(md_path.read_text(encoding="utf-8"))
    doc_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{html.escape(title)}</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 20mm 18mm 20mm 18mm;
    @top-center {{
      content: "{html.escape(title)}";
      font-family: "Times New Roman", "Songti SC", "SimSun", serif;
      font-size: 8.5pt;
      color: #000000;
      border-bottom: 0.5pt solid #000000;
      padding-bottom: 1.5mm;
      width: 100%;
    }}
    @bottom-center {{
      content: counter(page) " / " counter(pages);
      font-family: "Times New Roman", "Songti SC", "SimSun", serif;
      font-size: 9pt;
      color: #000000;
    }}
  }}
  @page :first {{
    @top-center {{ content: none; border-bottom: none; }}
  }}
  * {{ box-sizing: border-box; color: #000000; background: transparent; }}
  body {{
    font-family: "Times New Roman", "Songti SC", "SimSun", serif;
    font-size: 9.8pt;
    line-height: 1.52;
    margin: 0;
    background: #FFFFFF;
  }}
  h1 {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 16pt;
    text-align: center;
    margin: 0 0 10pt 0;
    padding-bottom: 6pt;
    border-bottom: 1.2pt solid #000000;
  }}
  h2 {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 12pt;
    margin: 12pt 0 4pt 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  h3 {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 10.2pt;
    margin: 8pt 0 3pt 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  h4 {{
    font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif;
    font-size: 9.8pt;
    margin: 6pt 0 2.5pt 0;
    break-after: avoid;
    page-break-after: avoid;
  }}
  p {{ margin: 0 0 4pt 0; }}
  hr {{ border: none; border-top: 0.5pt solid #000000; margin: 8pt 0; }}
  ul, ol {{ margin: 2pt 0 6pt 0; padding-left: 18pt; }}
  li {{ margin-bottom: 2pt; }}
  code {{ font-family: "SF Mono", "Menlo", monospace; font-size: 8.3pt; }}
  pre {{
    border: 0.6pt solid #000000;
    padding: 6pt 8pt;
    margin: 5pt 0 8pt 0;
    font-size: 7.4pt;
    line-height: 1.32;
    white-space: pre-wrap;
    word-break: break-all;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  blockquote {{
    margin: 4pt 0 6pt 0;
    padding: 3pt 8pt;
    border-left: 1.5pt solid #000000;
    font-size: 9.2pt;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 6pt 0 8pt 0;
    font-size: 8pt;
    line-height: 1.32;
    border-top: 1.3pt solid #000000;
    border-bottom: 1.3pt solid #000000;
  }}
  thead {{ display: table-header-group; }}
  thead tr {{ border-bottom: 0.75pt solid #000000; }}
  th, td {{ padding: 3pt 4pt; text-align: left; vertical-align: top; border: none; }}
  th {{ font-family: "Times New Roman", "Heiti SC", "SimHei", "Microsoft YaHei", sans-serif; font-weight: bold; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""
    out_pdf = md_path.with_suffix(".pdf")
    with tempfile.TemporaryDirectory() as td:
        tmp_html = Path(td) / "doc.html"
        tmp_html.write_text(doc_html, encoding="utf-8")
        res = subprocess.run(
            [
                CHROME_BIN,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={out_pdf}",
                tmp_html.resolve().as_uri(),
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0 or not out_pdf.is_file():
            sys.stderr.write(res.stdout + "\n" + res.stderr + "\n")
            raise SystemExit(f"Failed exporting {md_path.name}")
    return out_pdf


def main() -> None:
    import pymupdf
    for name in TARGETS:
        pdf_path = export_one(DOCS_DIR / name)
        doc = pymupdf.open(str(pdf_path))
        pages = len(doc)
        doc.close()
        print(f"[OK] {pdf_path.name}: {pages} pages, {pdf_path.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
