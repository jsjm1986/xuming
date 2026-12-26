"""Portable checkpoints, inclusive of all reachable file content."""
import json
import os
from pathlib import Path
import shutil
import tempfile
from datetime import datetime

from reader import Archive, chunk_path, digest, require
from .store import encode, folder, home, now, overlap, spaces, Store
from .views import page


def references(db, event):
    yield from event["body"]["blocks"]
    if event["format"] == "tree/1":
        for f in db.json(event)["files"]:
            if f["type"] == "file":
                yield from f["body"]["blocks"]


def backup(db, parent):
    dest = Path(parent).expanduser().resolve(strict=True)
    require(dest.is_dir() and not overlap(dest, home()), "备份位置必须与档案目录分开")
    if db.config("root"):
        require(not overlap(dest, db.config("root")), "请使用项目以外的备份目录")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = dest / ("Xuming-" + db.sid[:8] + "-" + stamp)
    stage = Path(tempfile.mkdtemp(prefix=".relay-export-", dir=dest))
    checks = {}

    def put(name, data):
        p = stage / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        checks[name] = [digest(data), len(data)]

    try:
        info = {"version": 1, "space": db.sid, "name": db.config("name"), "count": db.count,
                "time": now(), "head": db.last("release/1")["id"], "segments": []}
        lines = bytearray()
        previous = None

        def flush():
            path = "events/%08d.jsonl" % len(info["segments"])
            put(path, bytes(lines))
            info["segments"].append(path)
            lines.clear()

        for raw, in db.db.execute("SELECT record FROM events ORDER BY seq"):
            event = json.loads(raw)
            if len(lines) > 1024 * 1024 and previous != event["batch"]:
                flush()
            lines.extend(raw + b"\n")
            previous = event["batch"]
            for h, n in references(db, event):
                name = chunk_path(h)
                if name not in checks:
                    block = db.get(h)
                    require(digest(block) == h and len(block) == n, "原档案有损坏，无法导出")
                    put(name, block)
        if lines:
            flush()
        put("SPACE.json", encode(info))
        put("read/NOW.md", page(db)[0].encode())
        put("reader.py", (Path(__file__).parent.parent / "reader.py").read_bytes())
        put("READ-ME.md", """# 续命 · 私有完整档案
本目录包含私有原文，请勿上传或加入项目仓库。直接打开 read/NOW.md 可查交接。
SPACE.json 列出按序号排列的事件分段。事件正文按 body.blocks 顺序从 objects 中连接，
名称是 SHA-256，目录取前两位。tree/1 保存文件清单，decision/1 保存决定及替代关系。
release/1 的 previous 指向前一版。恢复前使用受信的独立 reader.py 校验。
使用 Python 3 运行 reader.py 并传入此目录作为第一个参数。--list 列表，--read 编号，
--restore 新目录，--version 编号。--checksum 可与另行保存的清单摘要核对。
采集范围、隐藏的系统状态和未收录的中间版本无法从备份恢复。
""".encode())
        put("CHECKSUMS", encode(checks))
        verified = Archive(stage).verify()
        stage.rename(target)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    receipt = {"path": str(target), "time": info["time"], **verified}
    db.set("backup", receipt)
    return receipt


def restore_space(path, checksum=None):
    archive = Archive(path, checksum)
    identity = archive.info["space"]
    final = folder(identity)
    require(not final.exists(), "本机已有相同空间，禁止覆盖或合并。可单独恢复文件")
    archive.verify()
    tmp = Path(tempfile.mkdtemp(prefix=".relay-recover-", dir=spaces()))
    try:
        db = Store(tmp, identity, create=True)
        try:
            with db.transaction():
                db.set("name", str(archive.info["name"]))
                db.set("created", now())
                db.set("paused", True)
                db.set("offline", True)
                for event in archive.events():
                    for h, _ in event["body"]["blocks"]:
                        db.db.execute("INSERT OR IGNORE INTO objects VALUES(?,?)", (h, archive.get(h)))
                    for h, _ in references(db, event):
                        db.db.execute("INSERT OR IGNORE INTO objects VALUES(?,?)", (h, archive.get(h)))
                    db.insert(event)
        finally:
            db.close()
        tmp.rename(final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return {"id": identity, "events": archive.info["count"]}
