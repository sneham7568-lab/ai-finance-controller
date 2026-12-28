"""The GitHub Pages export must produce standalone pages that need no network."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ExportTests(unittest.TestCase):
    def test_pages_are_standalone(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, str(ROOT / "scripts" / "export_interactive.py"), tmp], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr[-500:])
            out = Path(tmp)
            self.assertTrue((out / ".nojekyll").exists())
            index = (out / "index.html").read_text(encoding="utf-8")
            pages = sorted((out / "interactive").glob("*.html"))
            self.assertEqual({p.stem for p in pages}, {"workflow", "code_architecture", "validation_pipeline", "transaction_explorer", "processing_replay"})
            for p in pages:
                self.assertIn(f"interactive/{p.name}", index)
                html = p.read_text(encoding="utf-8")
                self.assertIn("<script", html)
                self.assertIn("All interactive views", html)
                urls = [u for u in re.findall(r"(?:src|href)=[\"'](https?://[^\"']+)", html) + re.findall(r"url\((https?://[^)]+)\)", html)]
                self.assertEqual(urls, [], p.name)
                self.assertNotIn("@import", html)


if __name__ == "__main__":
    unittest.main()
