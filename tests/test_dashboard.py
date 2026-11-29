"""
Tests for the published dashboard.

These exist because of a real failure: a SQL NULL became a pandas NaN, which
Python's json module happily wrote as a bare `NaN`. That is valid Python and
invalid JSON, so `JSON.parse` threw on the page's first line and the dashboard
rendered as a column of empty boxes — with the HTML, the CSS and every chart
heading intact, which is exactly what makes it hard to spot.

Nothing in the pipeline's own test suite could catch that, because the data
was correct; only the serialisation was wrong.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "index.html"
PAYLOAD_TAG = '<script id="payload" type="application/json">'


def browser_visible_payload(html: str) -> str:
    """
    The payload as a browser's tokeniser sees it.

    A script element ends at the first case-insensitive `</script`, not at a
    well-formed closing tag, so this is deliberately not an XML parse.
    """
    start = html.index(PAYLOAD_TAG) + len(PAYLOAD_TAG)
    rest = html[start:]
    end = re.search(r"</script", rest, re.I)
    assert end is not None, "payload script element is never closed"
    return rest[:end.start()]


@unittest.skipUnless(PAGE.exists(),
                     "run scripts/build_dashboard.py first")
class TestPublishedDashboard(unittest.TestCase):
    def setUp(self):
        self.html = PAGE.read_text()

    def test_payload_is_strict_json(self):
        """NaN and Infinity are valid Python and fatal to JSON.parse."""
        payload = browser_visible_payload(self.html)

        def reject(const):
            raise AssertionError(
                f"payload contains the non-JSON constant {const!r}; "
                "JSON.parse will throw and the page will render blank")

        data = json.loads(payload, parse_constant=reject)
        self.assertGreater(len(data), 5)
        self.assertIn("insights", data)

    def test_payload_has_no_bare_non_json_constants(self):
        payload = browser_visible_payload(self.html)
        for bad in ("NaN", "Infinity", "-Infinity", "None", "True", "False"):
            self.assertNotRegex(
                payload, rf":\s*{re.escape(bad)}\s*[,}}\]]",
                f"payload serialises a Python literal {bad!r} as a JSON value")

    def test_page_is_self_contained(self):
        """No external requests: the page must work offline and from file://."""
        self.assertNotRegex(self.html, r'<script[^>]+\bsrc=')
        self.assertNotRegex(self.html, r'<link[^>]+stylesheet')

    def test_render_code_is_present(self):
        """Guards against the template's script placeholder failing to inline."""
        self.assertIn("function drawAll", self.html)
        self.assertRegex(self.html, r"(?m)^drawAll\(\);")

    def test_every_section_container_is_rendered_into(self):
        """Each card the markup declares must be addressed by the renderer."""
        declared = set(re.findall(r'<div class="card" id="(c-[a-z]+)">', self.html))
        addressed = set(re.findall(r"card\('(c-[a-z]+)'", self.html))
        self.assertTrue(declared, "no card containers found in the markup")
        self.assertEqual(declared - addressed, set(),
                         "card containers that nothing ever draws into")


if __name__ == "__main__":
    unittest.main(verbosity=2)
