"""Render docs/REPORT.md as the hosted, self-contained report page.

Usage: python scripts/build_report_site.py
"""

from __future__ import annotations

from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "REPORT.md"
TARGET = ROOT / "docs" / "report.html"
VERSION = "0.2.0"


def render() -> str:
    body_md = SOURCE.read_text(encoding="utf-8")
    converter = markdown.Markdown(
        extensions=["tables", "fenced_code", "sane_lists", "toc"],
        extension_configs={"toc": {"toc_depth": "2-3", "permalink": False}},
    )
    body = converter.convert(body_md)
    toc = converter.toc
    return TEMPLATE.format(version=VERSION, toc=toc, body=body)


TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#15171c">
<title>Vestige — project report</title>
<style>
  :root {{
    --paper: #f3efe4; --paper-deep: #ece6d7; --panel: #faf7ee;
    --ink: #15171c; --ink-2: #34383f; --muted: #6c6c67; --faint: #98958b;
    --rule: #d8d2c2; --rule-strong: #bdb6a4;
    --rust: #b4472d; --rust-deep: #8c3421; --rust-wash: #f6e8e1;
    --green: #47684f; --green-wash: #e9efe7;
    --sans: "IBM Plex Sans", "Segoe UI", system-ui, sans-serif;
    --mono: "IBM Plex Mono", "Cascadia Mono", Consolas, monospace;
    --shadow: 0 18px 50px rgba(21, 23, 28, .16);
  }}
  * {{ box-sizing: border-box; }}
  html {{ background: var(--paper); }}
  body {{
    margin: 0; color: var(--ink); background: var(--paper);
    font: 400 15px/1.65 var(--sans);
    -webkit-font-smoothing: antialiased;
  }}
  a {{ color: var(--rust-deep); text-decoration-thickness: 1px; text-underline-offset: 2px; }}
  a:hover {{ color: var(--rust); }}
  .top {{
    display: flex; align-items: center; justify-content: space-between; gap: 24px;
    padding: 14px 28px; border-bottom: 1px solid var(--ink);
    background: var(--paper-deep);
    font: 500 9px/1.5 var(--mono); letter-spacing: .12em; text-transform: uppercase;
  }}
  .brand {{ display: flex; align-items: center; gap: 12px; color: var(--ink); text-decoration: none; }}
  .mark {{
    display: grid; place-items: center; width: 30px; height: 30px;
    border: 1px solid var(--ink);
    font: 600 15px/1 var(--mono);
  }}
  .mark b {{ color: var(--rust); }}
  .brand span span {{ display: block; font: 400 7px/1.5 var(--mono); color: var(--muted); letter-spacing: .16em; }}
  .top nav {{ display: flex; gap: 18px; }}
  .top nav a {{ color: var(--muted); text-decoration: none; }}
  .top nav a:hover {{ color: var(--rust); }}
  .shell {{
    display: grid; grid-template-columns: 240px minmax(0, 860px);
    gap: 54px; max-width: 1240px; margin: 0 auto; padding: 56px 28px 120px;
    align-items: start;
  }}
  .rail {{ position: sticky; top: 28px; border-top: 1px solid var(--ink); padding-top: 12px; }}
  .rail-label {{
    font: 600 8px/1.5 var(--mono); letter-spacing: .14em; text-transform: uppercase;
    color: var(--muted); margin-bottom: 10px;
  }}
  .toc {{ font: 400 10.5px/1.55 var(--mono); }}
  .toc ul {{ list-style: none; margin: 0; padding: 0; }}
  .toc ul ul {{ padding-left: 12px; border-left: 1px solid var(--rule); margin: 2px 0 6px; }}
  .toc li {{ margin: 0; }}
  .toc a {{ display: block; padding: 2px 0; color: var(--muted); text-decoration: none; overflow-wrap: anywhere; }}
  .toc a:hover {{ color: var(--rust); }}
  .rail-note {{ margin-top: 18px; border-top: 1px solid var(--rule); padding-top: 12px; font-size: 10px; color: var(--faint); }}
  main {{ min-width: 0; }}
  .doc-kicker {{
    font: 600 9px/1.5 var(--mono); letter-spacing: .14em; text-transform: uppercase;
    color: var(--rust); margin-bottom: 12px;
  }}
  h1 {{ font-size: clamp(38px, 5vw, 58px); line-height: 1.02; letter-spacing: -.035em; margin: 0 0 16px; font-weight: 600; }}
  h2 {{ font-size: 26px; line-height: 1.2; letter-spacing: -.02em; margin: 54px 0 14px; padding-top: 22px; border-top: 1px solid var(--ink); }}
  h3 {{ font-size: 17px; line-height: 1.3; margin: 30px 0 10px; }}
  p {{ margin: 0 0 14px; color: var(--ink-2); }}
  strong {{ color: var(--ink); }}
  ul, ol {{ margin: 0 0 16px; padding-left: 22px; color: var(--ink-2); }}
  li {{ margin: 3px 0; }}
  code {{ font: 0.88em/1.5 var(--mono); background: var(--paper-deep); padding: 1px 4px; }}
  pre {{
    overflow-x: auto; padding: 14px 16px; border: 1px solid var(--rule);
    border-left: 2px solid var(--ink); background: var(--panel);
    font: 11px/1.6 var(--mono); color: var(--ink-2);
  }}
  pre code {{ background: transparent; padding: 0; }}
  blockquote {{
    margin: 16px 0; border-left: 2px solid var(--rust); background: var(--rust-wash);
    padding: 10px 14px; color: var(--ink-2);
  }}
  blockquote p {{ margin: 0; }}
  table {{
    width: 100%; border-collapse: collapse; margin: 18px 0 24px;
    font: 11px/1.5 var(--mono); font-variant-numeric: tabular-nums;
    border-top: 1px solid var(--ink); border-bottom: 1px solid var(--ink);
  }}
  th {{
    padding: 7px 8px; border-bottom: 1px solid var(--ink);
    text-align: left; font: 600 8px/1.4 var(--mono);
    letter-spacing: .1em; text-transform: uppercase; color: var(--muted);
    white-space: nowrap;
  }}
  td {{ padding: 7px 8px; border-bottom: 1px solid var(--rule); color: var(--ink-2); vertical-align: top; }}
  tr:last-child td {{ border-bottom: 0; }}
  img {{
    display: block; max-width: 100%; height: auto; margin: 22px 0 8px;
    border: 1px solid var(--rule-strong); background: var(--panel);
  }}
  hr {{ border: 0; border-top: 1px solid var(--rule); margin: 34px 0; }}
  .doc-meta {{
    display: flex; gap: 18px; flex-wrap: wrap; margin: 6px 0 28px;
    font: 400 9px/1.5 var(--mono); color: var(--faint); letter-spacing: .04em;
  }}
  .doc-meta b {{ color: var(--muted); font-weight: 500; }}
  footer {{
    margin-top: 70px; padding-top: 14px; border-top: 1px solid var(--ink);
    font: 400 9px/1.6 var(--mono); color: var(--faint);
    display: flex; justify-content: space-between; gap: 20px; flex-wrap: wrap;
  }}
  @media (max-width: 900px) {{
    .shell {{ grid-template-columns: minmax(0, 1fr); gap: 28px; padding-top: 34px; }}
    .rail {{ position: static; }}
    .top {{ padding: 12px 18px; }}
    .top nav {{ display: none; }}
    thead {{ display: none; }}
    table, tbody, tr, td {{ display: block; width: 100%; }}
    tr {{ border-bottom: 1px solid var(--rule-strong); padding: 6px 0; }}
    td {{ border-bottom: 0; padding: 2px 6px; }}
    td::before {{ content: attr(data-label); display: block; font-size: 8px; color: var(--faint); text-transform: uppercase; letter-spacing: .08em; }}
  }}
  @media print {{
    .rail, .top nav {{ display: none; }}
    .shell {{ display: block; max-width: none; padding: 0; }}
    body {{ background: white; }}
    a {{ color: inherit; text-decoration: none; }}
    h2 {{ break-after: avoid; }}
    table, img, pre {{ break-inside: avoid; }}
  }}
</style>
</head>
<body>
<header class="top">
  <a class="brand" href="./index.html">
    <span class="mark">V<b>/</b></span>
    <span>Vestige<span>Extension evidence</span></span>
  </a>
  <nav>
    <a href="./index.html">Home</a>
    <a href="./index.html#screens">Screens</a>
    <a href="./RESULTS.md">Results</a>
    <a href="./PROTOCOL.md">Protocol</a>
    <a href="https://github.com/ryxonix/vestige">GitHub</a>
  </nav>
</header>
<div class="shell">
  <aside class="rail">
    <div class="rail-label">Contents</div>
    {toc}
    <div class="rail-note">
      Draft v{version}. Measurements describe controlled extensions and the
      local pipeline, not the Chrome Web Store as a population.
    </div>
  </aside>
  <main>
    <div class="doc-kicker">Project report · v{version}</div>
{body}
    <footer>
      <span>Vestige · behavior, not intent</span>
      <span>Report v{version} · 12 December 2026</span>
    </footer>
  </main>
</div>
</body>
</html>
"""


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
    print(TARGET)
