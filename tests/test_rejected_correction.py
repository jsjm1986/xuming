"""Regression: a rejected correction/revocation must not withdraw the published handoff."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from relay.service import command


class RejectedCorrection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        env = patch.dict(os.environ, {"RELAY_HOME": str(base / "db"), "HOME": str(base),
                                      "CODEX_HOME": str(base / ".codex"),
                                      "XDG_DATA_HOME": str(base / "local")})
        env.start()
        self.addCleanup(env.stop)
        self.work = base / "project"
        self.work.mkdir()
        self.sid = command({"op": "new", "path": str(self.work)})["id"]
        self.first = self.op("write", kind="decision", text="旧决定")
        self.current = self.op("write", kind="decision", text="现行决定", previous=self.first["id"])
        self.op("publish", guides=True, fingerprint=self.op("status")["fingerprint"])
        self.files = [self.work / ".handoff/NOW.md", self.work / "AGENTS.md", self.work / "CLAUDE.md"]

    def op(self, op, **args):
        return command(dict(op=op, space=self.sid, **args))

    def snapshot(self):
        status = self.op("status")
        return {"files": {p.name: p.read_bytes() if p.exists() else None for p in self.files},
                "published": status["published"],
                "decisions": [d["id"] for d in status["decisions"]],
                "count": status["count"]}

    def assert_rejected_without_effect(self, **request):
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.op("write", **request)
        self.assertEqual(self.snapshot(), before)

    def test_stale_correction(self):
        self.assert_rejected_without_effect(kind="decision", text="过期更正", previous=self.first["id"])

    def test_stale_revocation(self):
        self.assert_rejected_without_effect(kind="revoke", text="过期撤销", previous=self.first["id"])

    def test_empty_correction(self):
        self.assert_rejected_without_effect(kind="decision", text="  ", previous=self.current["id"])

    def test_unknown_target(self):
        self.assert_rejected_without_effect(kind="revoke", text="目标不存在", previous="not-an-event")


if __name__ == "__main__":
    unittest.main()
