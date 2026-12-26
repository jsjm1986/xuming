"""Capture explicitly selected work, without treating project data as a command."""
import hashlib
import io
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys
import zipfile

from reader import require, safe_name
from . import files
from .store import now, summary


def bundle_version(raw):
    """Read only one bounded top-level app manifest. Never unpack or execute its contents."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            found = [i for i in z.infolist() if re.fullmatch(r"[^/]+\.app/Contents/Info\.plist", i.filename)]
            if len(found) != 1 or found[0].file_size > 256 * 1024:
                return None
            info = plistlib.loads(z.read(found[0]))
            version = info.get("CFBundleShortVersionString") if isinstance(info, dict) else None
            if isinstance(version, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}", version) and len(version) <= 32:
                return version
    except Exception:
        # A non-app archive or malformed manifest is still a valid opaque artifact.
        return None


def keep(db, relative, run=None):
    """Retain a named output even in a build directory. Never traverse links."""
    name = safe_name(relative)
    parts = name.split("/")
    require(not any(files.excluded(s) for s in parts if s not in ("build", "dist", ".build"))
            and not files.excluded(parts[-1]), "该路径属于受限资料")
    root = db.project()
    with files.open_safe(root, name) as f:
        start = os.fstat(f.fileno())
        require(stat.S_ISREG(start.st_mode) and start.st_size <= files.MAX_BYTES, "成果必须是 64 MiB 以内的普通文件")
        raw = f.read(files.MAX_BYTES + 1)
        require(len(raw) == start.st_size and files.identify(start) == files.identify(os.fstat(f.fileno())),
                "读取期间成果发生变化")
    with files.open_safe(root, name) as f:
        require(files.identify(start) == files.identify(os.fstat(f.fileno())), "成果已被替换")
    previous = db.last("artifact/1", "relay", name)
    checksum = hashlib.sha256(raw).hexdigest()
    if previous and previous["body"]["sha256"] == checksum and previous["collection"].get("run") == run:
        return summary(previous)
    tree = db.last("tree/1")
    refs = [tree["id"]] + ([run] if run else []) + ([previous["id"]] if previous else [])
    meta = {"path": name, "run": run, "tree": int(tree["seq"]), "size": len(raw), "sha256": checksum}
    if name.lower().endswith(".zip"):
        meta["appVersion"] = bundle_version(raw)
    title = "保存成果 · " + parts[-1]
    if meta.get("appVersion"):
        title += " · 应用版本 " + meta["appVersion"]
    entry = db.add("artifact/1", title, raw, "observation", "relay", name, refs, meta=meta)
    return summary(entry)


def describe_run(args, tail):
    """Only keep bounded, recognized measurements. No command arguments or log text."""
    name = Path(args[0]).name
    if re.fullmatch(r"python[0-9.]*", name) and any(
            args[i:i+2] == ["-m", "unittest"] for i in range(1, len(args) - 1)):
        counts = re.findall(rb"(?m)^Ran (\d{1,9}) tests? in [0-9.]+s\s*$", tail)
        return "unittest", int(counts[-1]) if counts else None
    if name == "codesign" and "--verify" in args[1:]:
        return "codesign --verify", None
    return (name if re.fullmatch(r"[a-zA-Z0-9_.+-]{1,60}", name) else "本地命令"), None


def run(sid, args, outputs):
    """Only the CLI may call this entry. No shell, persisted scripts or background execution."""
    from .service import opened, prepare
    prepare()
    require(bool(args), "请给出要运行的本地命令")
    with opened(sid) as db:
        require(not db.config("offline"), "空间已离线")
        project = db.project()
        require(project == Path.cwd().resolve(), "请在当前空间对应的项目根目录执行")
        with db.transaction():
            before = files.scan(db)
    started = now()
    digest = hashlib.sha256()
    tail = b""
    with subprocess.Popen(args, cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        for chunk in iter(lambda: proc.stdout.read1(65536), b""):
            digest.update(chunk)
            tail = (tail + chunk)[-8192:]
            sys.stderr.buffer.write(chunk)
            sys.stderr.flush()
        code = proc.wait()
    finished = now()
    program, tests = describe_run(args, tail)
    with opened(sid) as db:
        require(not db.config("offline") and db.project() == project, "命令运行期间空间已离线或重新关联")
        with db.transaction():
            after = files.scan(db)
            stable = before["id"] == after["id"]
            body = {"program": program, "exit": code, "tests": tests, "started": started,
                    "finished": finished, "before": before["seq"], "after": after["seq"],
                    "sameTree": stable, "outputSHA256": digest.hexdigest()}
            title = "%s · 退出码 %d" % (program, code)
            if tests is not None:
                title += " · %d 项测试" % tests
            if not stable:
                title += " · 运行前后版本不同"
            event = db.add("run/1", title, body, "observation", refs=[before["id"], after["id"]],
                           occurred=finished)
        # Keep the actual exit code even if a selected file can't be captured.
        saved = []
        if code == 0:
            with db.transaction():
                saved = [keep(db, path, event["id"]) for path in outputs]
        return {**summary(event), **body, "artifacts": saved}
