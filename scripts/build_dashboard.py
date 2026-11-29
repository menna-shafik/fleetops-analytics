#!/usr/bin/env python3
"""
Assemble the published dashboard into one self-contained HTML file.

The page is written as three sources -- `docs/src/_template.html` for structure
and chart primitives, `docs/src/_dashboard.js` for what each section says, and
the JSON payload built from the warehouse -- and inlined into `docs/index.html`
so the published page has no external requests and works from a file:// path as
well as from GitHub Pages.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "src"
OUT = ROOT / "docs" / "index.html"
REPO = "menna-shafik/fleetops-analytics"


def main() -> None:
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_dashboard_data.py")],
                   check=True)
    data = (ROOT / "docs" / "dashboard-data.json").read_text()
    js = (SRC / "_dashboard.js").read_text()
    html = (SRC / "_template.html").read_text()
    html = html.replace('<script src="dashboard.js"></script>',
                        "<script>\n" + js + "\n</script>")
    html = html.replace("__DATA__", data).replace("__REPO__", REPO)

    # Guard: read the payload back out of the assembled page exactly as a
    # browser's tokeniser would (first "</script", case-insensitive) and parse
    # it strictly. A payload that only parses loosely renders a blank page.
    import json
    import re
    marker = '<script id="payload" type="application/json">'
    body = html[html.index(marker) + len(marker):]
    body = body[:re.search(r"</script", body, re.I).start()]
    json.loads(body)

    OUT.write_text(html)
    print(f"{OUT.relative_to(ROOT)}  {OUT.stat().st_size/1024:,.0f} KB  "
          f"(self-contained, no external requests)")


if __name__ == "__main__":
    main()
