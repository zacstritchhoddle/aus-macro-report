"""Text of the same kind is the same size in every section: sizes come from one shared scale, declared once per width."""
import re
import unittest

from ausmacro.report import ASSETS

CSS = re.sub(r"/\*.*?\*/", "", (ASSETS / "report.css").read_text(), flags=re.S)

# Display type and drawings, which have sizes of their own: the masthead, the headline, the large figures on cards,
# close buttons, chart text in the chart's own units, and a search box iPhones would zoom in on under 16px.
OWN_SIZE = re.compile(r"h1|h2\.q|\.issue|\.sb td\.sv|\.fnow|\.gclose|\.cmp-close|\.cmp-drop|\.cmp-search|svg text|text\.\w+|"
                      r"\.bandlab|\.cmpsvg text(\.endlab)?|\.tabsmore|nav\.tabs \.tabsmore")


class TypeScaleTests(unittest.TestCase):
    def test_every_other_size_comes_from_the_shared_scale(self):
        loose = [(sel.strip(), size) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS)
                 for size in re.findall(r"(?:^|;)\s*font-size:([^;]+)", body)
                 if not size.startswith("var(--t-") and not all(OWN_SIZE.fullmatch(s.strip()) for s in sel.split(","))]
        self.assertEqual(loose, [])


if __name__ == "__main__":
    unittest.main()
