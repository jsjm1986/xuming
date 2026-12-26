"""Regression for a late integrity failure during offline restore."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from reader import restore_tree


class RestoreCleanupTest(unittest.TestCase):
    def test_corrupt_second_file_leaves_no_output_and_allows_retry(self):
        contents = {"first.txt": b"first", "sub/second.txt": b"second"}
        blocks = {}
        files = []
        for path, data in contents.items():
            key = hashlib.sha256(data).hexdigest()
            blocks[key] = data
            body = {"blocks": [[key, len(data)]], "sha256": key, "size": len(data)}
            files.append({"path": path, "type": "file", "body": body})
        tree = {"files": files}
        second = files[1]["body"]["sha256"]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "restored"

            def read_block(key):
                if key == second:
                    staged = list(root.glob("*/first.txt"))
                    self.assertEqual(len(staged), 1)
                    self.assertEqual(staged[0].read_bytes(), contents["first.txt"])
                    return b"SECOND"  # Same length, wrong digest.
                return blocks[key]

            with self.assertRaisesRegex(ValueError, second):
                restore_tree(tree, read_block, target)
            self.assertEqual(list(root.iterdir()), [])

            restore_tree(tree, blocks.__getitem__, target)
            for path, data in contents.items():
                self.assertEqual((target / path).read_bytes(), data)


if __name__ == "__main__":
    unittest.main()
