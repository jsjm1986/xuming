import tempfile
import unittest
from pathlib import Path

from reader import digest, restore_tree


class RestoreCollision(unittest.TestCase):
    def test_target_created_while_reading_block(self):
        data = b"archived content"
        key = digest(data)
        body = {"blocks": [[key, len(data)]], "sha256": key, "size": len(data)}
        tree = {"files": [{"path": "note.txt", "type": "file", "body": body}]}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "restore"
            note = target / "note.txt"

            def read_block(address):
                self.assertEqual(address, key)
                # Another writer claims the destination after the initial check.
                target.mkdir()
                note.write_bytes(b"new local content")
                return data

            with self.assertRaisesRegex(ValueError, "恢复目标已被占用"):
                restore_tree(tree, read_block, target)

            self.assertEqual(note.read_bytes(), b"new local content")
            self.assertEqual(list(target.iterdir()), [note])
            self.assertEqual(list(root.iterdir()), [target])
