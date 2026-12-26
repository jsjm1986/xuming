"""Opt-in discovery. Never register or persist a foreign project's records."""
import json
import os
from pathlib import Path
import sqlite3

from reader import digest, require
from .sources import describe, record, read_log, save, specs
from .store import encode, now, uid, home, overlap


def locations():
    return {
        "Codex": Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "sessions",
        "Claude Code": Path.home() / ".claude" / "projects",
        "OpenCode": Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "opencode" / "opencode.db",
    }


def connect(db, tool, session=None):
    require(tool in locations(), "未知会话工具")
    path = locations()[tool]
    require(path.exists() and not path.is_symlink() and not overlap(path, home()), "未找到本机资料 " + str(path))
    rel = None
    if session:
        require(tool in ("Codex", "Claude Code"), "此工具不支持指定单个日志")
        selected = Path(session).expanduser().absolute()
        require(selected.suffix == ".jsonl" and selected.is_file() and selected == selected.resolve()
                and path.resolve() in selected.parents, "请选择该工具会话目录下的普通 JSONL 文件")
        rel = str(selected.relative_to(path.resolve()))
    source = digest(encode([db.sid, tool]))
    identity = digest(encode([source, rel])) if rel else source
    existing = next((s for s in specs(db) if s.get("managed") and s["id"] == identity), None)
    spec = existing or {"tool": tool, "managed": True, "id": identity, "path": str(path.resolve()), "follow": True}
    if rel:
        spec["session"] = rel
    spec["follow"] = True
    return sync_project(db, spec)


def belongs(f, root, tool):
    # Only the header of unmatched files is examined. No title or path is persisted.
    for _ in range(10):
        line = f.readline(128 * 1024)
        if not line.endswith(b"\n"):
            return False
        try:
            row = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            return False
        if not isinstance(row, dict):
            return False
        if tool == "Codex":
            if row.get("type") != "session_meta":
                return False
            row = row.get("payload") or {}
        cwd = row.get("cwd")
        if isinstance(cwd, str):
            return os.path.normpath(cwd) == root
    return False


def logs(db, spec):
    root, source = str(db.project()), Path(spec["path"])
    require(source.is_dir(), "会话目录不可用")
    count = matched = pending = bad = 0
    tracking = db.config("cursor." + spec["id"], {})
    paths = [source / spec["session"]] if spec.get("session") else sorted(source.rglob("*.jsonl"), key=str)
    for path in paths:
        if path.is_symlink() or path.resolve() != path or not path.is_file():
            continue
        st = path.stat()
        key = digest(os.fsencode(str(path.relative_to(source))))
        cursor = tracking.get(key)
        stamp = [st.st_ino, st.st_size, st.st_mtime_ns]
        if cursor and cursor.get("stamp") == stamp:
            matched += 1
            pending += cursor.get("pending", 0)
            continue
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
            if not belongs(f, root, spec["tool"]):
                continue
            matched += 1
            if not cursor:
                cursor = {"id": digest(encode([db.sid, spec["tool"]])) + "/" + key, "generation": 0, "offset": 0,
                          "tool": spec["tool"], "project": root}
            f.seek(0)
            n, errors = read_log(db, cursor, f, st.st_size)
            count += n
            bad += errors
            pending += cursor["pending"]
            cursor["stamp"] = stamp
            tracking[key] = cursor
    require(not spec.get("session") or matched == 1, "指定会话不属于当前目录或已不可读")
    db.set("cursor." + spec["id"], tracking)
    spec.update(pending=pending, matched=matched)
    return count, bad


def opencode(db, spec):
    path = Path(spec["path"])
    require(path.is_file(), "OpenCode 数据库暂不可用")
    src = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    count = 0
    try:
        src.execute("PRAGMA query_only=ON")
        src.execute("PRAGMA trusted_schema=OFF")
        src.execute("BEGIN")
        matches = list(src.execute("SELECT id FROM session WHERE directory=?", (str(db.project()),)))
        spec["matched"] = len(matches)
        for sid, in matches:
            sql = "SELECT id,data,time_created FROM message WHERE session_id=? ORDER BY time_created,id"
            for mid, raw, created in src.execute(sql, (sid,)):
                role = json.loads(raw).get("role")
                if role not in ("user", "assistant"):
                    continue
                parts = []
                for item, in src.execute("SELECT data FROM part WHERE message_id=? AND session_id=? ORDER BY time_created,id", (mid, sid)):
                    p = json.loads(item)
                    if p.get("type") == "text" and p.get("text") and not p.get("synthetic"):
                        parts.append({"type": "text", "text": p["text"]})
                if parts:
                    obj = {"id": mid, "role": role, "session": sid, "parts": parts, "timestamp": created}
                    count += record(db, spec, obj, encode(obj), mid, "OpenCode")
    except sqlite3.Error as ex:
        raise ValueError("OpenCode 本地表结构不兼容或正在使用，请改用会话导出") from ex
    finally:
        src.close()
    return count, 0


def sync_project(db, spec):
    p = Path(spec["path"])
    require(p == p.resolve() and not overlap(p, home()), "来源位置已变化")
    n, bad = opencode(db, spec) if spec["tool"] == "OpenCode" else logs(db, spec)
    spec.update(updated=now(), lastAdded=n, error="", gaps=spec.get("gaps", 0) + bad)
    save(db, spec)
    return {"id": spec["id"], "added": n, "matched": spec["matched"]}
