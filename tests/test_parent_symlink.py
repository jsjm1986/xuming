"""A listed path must not escape through a replaced parent directory."""
import errno
from pathlib import Path
import tempfile
import unittest

from relay import files


class ParentSymlinkTest(unittest.TestCase):
    def test_parent_swapped_after_enumeration(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
            root = Path(temp) / "project"
            parent = root / "docs"
            parent.mkdir(parents=True)
            outside = Path(temp) / "outside"
            outside.mkdir()
            rel = "docs/note.txt"
            (root / rel).write_bytes(b"inside")
            (outside / "note.txt").write_bytes(b"outside")

            listing, _ = files.enumerate_files(root)
            self.assertEqual(listing[rel][0], "file")
            with files.open_safe(root, rel) as stream:
                self.assertEqual(stream.read(), b"inside")

            parent.rename(root / "original")
            parent.symlink_to(outside, target_is_directory=True)
            self.assertEqual((root / rel).read_bytes(), b"outside")
            with self.assertRaises(OSError) as caught:
                with files.open_safe(root, rel):
                    self.fail("Opened a file through a substituted parent link")
            self.assertIn(caught.exception.errno, (errno.ELOOP, errno.ENOTDIR))


if __name__ == "__main__":
    unittest.main()
