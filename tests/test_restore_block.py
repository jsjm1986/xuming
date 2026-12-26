"""Regression coverage for interrupted offline restores."""
from pathlib import Path
import tempfile
import unittest

from reader import digest, restore_tree


class RestoreCleanupTest(unittest.TestCase):
    def test_corrupt_second_block_leaves_target_reusable(self):
        first, last = b"first", b"last"
        data = first + last
        body = {
            "blocks": [[digest(part), len(part)] for part in (first, last)],
            "sha256": digest(data),
            "size": len(data),
        }
        tree = {"files": [{"path": "nested/file", "type": "file", "body": body}]}
        blocks = {digest(first): first, digest(last): b"lost"}

        with tempfile.TemporaryDirectory(dir=".") as root:
            parent = Path(root)
            target = parent / "restored"
            with self.assertRaisesRegex(ValueError, "内容块损坏 " + digest(last)):
                restore_tree(tree, blocks.__getitem__, target)
            self.assertEqual(list(parent.iterdir()), [], "partial restore left on disk")

            blocks[digest(last)] = last
            restore_tree(tree, blocks.__getitem__, target)
            self.assertEqual((target / "nested/file").read_bytes(), data)
            self.assertEqual(list(parent.iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
