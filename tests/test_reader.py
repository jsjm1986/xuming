import tempfile
import unittest
from pathlib import Path

from reader import digest, restore_tree, validate_tree


class TreeValidationTests(unittest.TestCase):
    def test_file_cannot_be_an_ancestor(self):
        for parent, child in [("a", "a/b"), ("Café", "CAFE\u0301/b/c")]:
            entries = [{"path": parent, "type": "file"},
                       {"path": child, "type": "file"}]
            for files in (entries, entries[::-1]):
                with self.subTest(files=files), self.assertRaisesRegex(ValueError, "父目录"):
                    validate_tree({"files": files})

    def test_restore_with_implicit_and_explicit_directories(self):
        data = b"sample"
        h = digest(data)
        body = {"blocks": [[h, len(data)]], "sha256": h, "size": len(data)}
        tree = {"files": [{"path": "a/b/c", "type": "file", "body": body},
                          {"path": "a", "type": "dir"}]}
        with tempfile.TemporaryDirectory(dir=".") as tmp:
            target = Path(tmp) / "restored"
            restore_tree(tree, {h: data}.__getitem__, target)
            self.assertEqual((target / "a/b/c").read_bytes(), data)
