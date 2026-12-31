import importlib.util
import json
import pathlib
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("ci_profile", pathlib.Path(__file__).parents[1] / "scripts/profile.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class ProfileTests(unittest.TestCase):
    def test_all_starters_validate(self):
        paths = sorted((pathlib.Path(__file__).parents[1] / "profiles").glob("*.json"))
        self.assertEqual(5, len(paths))
        for path in paths:
            mod.read_manifest(path)
    def test_real_process_and_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "source"
            root.mkdir()
            out = pathlib.Path(tmp) / "output"
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"schema": 1, "platforms": {"Linux": {
              "steps": [{"name":"test", "argv":["{python}","-c","from pathlib import Path; Path('result').write_text('hello')"]}],
              "artifacts":[{"from":"result","to":"bin/result"}]}}}))
            self.assertEqual(0, mod.run(root, manifest, out, "Linux"))
            self.assertEqual("hello", (out / "bin/result").read_text())
            self.assertIn("PASS", (out / "summary.tsv").read_text())
    def test_failed_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"schema":1,"platforms":{"Linux":{"steps":[{"name":"fail","argv":["{python}","-c","raise SystemExit(3)"]}]}}}))
            self.assertEqual(1, mod.run(root, manifest, root/"out", "Linux"))
            self.assertIn("FAIL (3)", (root/"out/summary.tsv").read_text())
    def test_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                mod.inside(pathlib.Path(tmp), "../outside")
    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)/"source"; root.mkdir()
            (root/"link").symlink_to(pathlib.Path(tmp))
            with self.assertRaises(ValueError):
                mod.inside(root,"link")
    def test_other_os_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            manifest = root/"manifest.json"
            manifest.write_text(json.dumps({"schema":1,"platforms":{"Linux":{"steps":[{"name":"test","argv":["false"]}]}}}))
            with self.assertRaises(ValueError):
                mod.run(root,manifest,root/"out","Windows")

if __name__ == "__main__":
    unittest.main()
