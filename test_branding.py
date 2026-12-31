"""Verify the common display brand and logo without a live website."""
import ast
from pathlib import Path
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent

class BrandingTest(unittest.TestCase):
    def test_shared_logo(self):
        svg = ElementTree.parse(ROOT / "assets" / "logo.svg").getroot()
        self.assertEqual(svg.attrib["viewBox"], "0 0 128 128")
        self.assertIn("QA Automation", svg.find("{http://www.w3.org/2000/svg}title").text)
        app = (ROOT / "app.py").read_text(encoding="utf8")
        tree = ast.parse(app)
        favicon = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "favicon")
        self.assertIn("/qa-logo.svg", ast.unparse(favicon))
        self.assertIn("ROOT / 'assets' / 'logo.svg'", ast.unparse(favicon))
        script = (ROOT / "studio_ui.js").read_text(encoding="utf8")
        self.assertIn('src="/qa-logo.svg"', script)
        self.assertIn('>QA Automation</span>', script)

    def test_page_titles(self):
        for name in ("index.html", "dashboard.html", "client.html", "logs.html"):
            markup = (ROOT / name).read_text(encoding="utf8")
            self.assertIn("<title>QA Automation", markup, name)
            self.assertIn('href="/qa-logo.svg"', markup, name)

if __name__ == "__main__":
    unittest.main()
