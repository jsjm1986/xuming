"""Read only explicitly selected local files. Imported text has no authority."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat

from reader import digest, require
from .files import excluded, identify
from .store import encode, home, now, overlap, uid

MAX_RECORD = 16 * 1024 * 1024


def extract(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(filter(None, (extract(x) for x in value)))
    if isinstance(value, dict):
        for k in ("text", "content", "message", "output", "input", "arguments", "summary", "result", "state"):
            if value.get(k):
                return extract(value[k])
    return ""


def describe(obj):
    if not isinstance(obj, dict):
        return "记录", ""
    payload = obj.get("payload") or obj
    if not isinstance(payload, dict):
        return "记录", ""
    msg = payload.get("message") or obj.get("info") or payload
    msg = msg if isinstance(msg, dict) else payload
    t = payload.get("type") or obj.get("type", "")
    role = msg.get("role") or payload.get("role") or {
        "user_message": "user", "agent_message": "assistant", "function_call": "tool",
        "function_call_output": "tool", "custom_tool_call": "tool", "custom_tool_call_output": "tool",
    }.get(t, t)
    text = extract(obj.get("parts") or msg)
    if role == "user" and isinstance(msg.get("content"), list):
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in msg["content"]):
            role = "tool"
    return {"user": "用户", "assistant": "助手", "developer": "开发者", "system": "系统",
            "tool": "工具"}.get(role, "记录"), text


def visible_message(obj):
    """Projection used for automatic collection. Never include tool or thinking blocks."""
    data = obj.get("payload") or obj
    msg = data.get("message") if isinstance(data.get("message"), dict) else data
    role = msg.get("role")
    if role not in ("assistant", "user"):
        return None
    content = msg.get("content", "")
    if isinstance(content, list):
        content = "\n".join(x.get("text", "") for x in content if isinstance(x, dict)
                            and x.get("type") in ("text","input_text","output_text"))
    if not isinstance(content, str) or not content.strip() or content.startswith(("<environment_context>", "# AGENTS.md instructions")):
        return None
    result = {"role": role, "content": content, "timestamp": obj.get("timestamp"),
              "id": obj.get("uuid") or msg.get("id")}
    if role == "assistant" and msg.get("phase") in ("commentary", "final_answer"):
        result["phase"] = msg["phase"]
    return result


def timestamp(row):
    t = row.get("timestamp") or row.get("created_at") or (row.get("info") or {}).get("time", {}).get("created")
    try:
        if isinstance(t, str):
            dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
            if dt.tzinfo:
                return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        elif isinstance(t, (int, float)):
            return datetime.fromtimestamp(t / 1000 if t > 1e11 else t, timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError, OSError):
        pass
    return None


def specs(db):
    return [json.loads(v) for v, in db.db.execute("SELECT spec FROM sources ORDER BY rowid")]


def save(db, spec):
    db.db.execute("INSERT INTO sources VALUES(?,?) ON CONFLICT(id) DO UPDATE SET spec=excluded.spec",
                  (spec["id"], encode(spec)))


def attach(db, path, tool="auto", follow=False):
    p = Path(path).expanduser().absolute()
    require(tool in ("auto", "Codex", "Claude Code", "OpenCode", "文档"), "不支持的来源")
    require(not p.is_symlink() and p.is_file() and not excluded(p.name) and not overlap(p, home()),
            "请选择允许读取的独立文件")
    p = p.resolve()
    require(p.suffix.lower() in (".md", ".txt", ".json", ".jsonl", ".ndjson"), "仅支持 Markdown、文本、JSON、JSONL")
    for item in specs(db):
        if item["path"] == str(p):
            item["follow"] = follow
            save(db, item)
            return item
    spec = {"id": digest(encode([db.sid, str(p)])), "tool": tool, "path": str(p), "follow": follow, "offset": 0, "generation": 0}
    save(db, spec)
    return spec


def record(db, spec, obj, raw, position, tool):
    require(isinstance(obj, dict), "消息不是对象")
    role, content = describe(obj)
    meta = obj.get("info") or {}
    payload = obj.get("payload") or {}
    native = obj.get("uuid") or obj.get("id") or meta.get("id")
    if not native and isinstance(payload, dict):
        native = payload.get("id")
    key = str(native) if native else "%s:%s" % (spec["generation"], position)
    source = spec["id"]
    last = db.last("message/1", source, key)
    if last and last["body"]["sha256"] == digest(raw):
        return 0
    intro = " ".join(content.split())[:72] or str(obj.get("type") or "未解析的记录")[:50]
    db.add("message/1", role + " · " + intro, raw, "observation", source, key,
           [last["id"]] if last else [], timestamp(obj),
           {"tool": tool, "role": role, "offset": position, "generation": spec.get("generation", 0),
            "phase": obj.get("phase") if obj.get("phase") in ("commentary", "final_answer") else None,
            "projection": "可见对话" if spec.get("project") or spec.get("managed") else "文件导入"})
    return 1


def gap(db, spec, reason, position):
    key = "%s-%s-%s" % (spec["generation"], position, reason)
    if not db.last("gap/1", spec["id"], key):
        db.add("gap/1", reason, {"position": position}, "observation", spec["id"], key,
               meta={"tool": spec.get("detected", spec["tool"])})


def read_log(db, spec, f, size):
    offset = spec.get("offset", 0)
    # Detect copy/truncate and replacement, including reuse of a path.
    if offset:
        f.seek(max(0, offset - 512))
        tail = f.read(min(offset, 512))
        if (offset > size or spec.get("file_id") != os.fstat(f.fileno()).st_ino or
                digest(tail) != spec.get("tail")):
            spec["generation"] += 1
            gap(db, spec, "日志发生替换或截断，前后可能重叠", offset)
            offset = 0
    f.seek(offset)
    n = 0
    bad = 0
    while f.tell() < size:
        pos = f.tell()
        raw = f.readline(min(MAX_RECORD + 1, size - pos))
        require(len(raw) <= MAX_RECORD, "单条记录超过 16 MiB，已暂停该来源")
        if not raw.endswith(b"\n"):
            f.seek(pos)
            break
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
            if not isinstance(row, dict):
                raise ValueError()
        except (ValueError, UnicodeDecodeError):
            gap(db, spec, "日志含无法解析的行", pos)
            bad += 1
            continue
        if spec["tool"] == "auto" and "detected" not in spec:
            if row.get("type") in ("response_item", "session_meta", "event_msg"):
                spec["detected"] = "Codex"
            elif "sessionId" in row or "uuid" in row or isinstance(row.get("message"), dict):
                spec["detected"] = "Claude Code"
        tool = spec.get("detected", spec["tool"])
        if spec.get("project"):
            context = row.get("payload") if tool == "Codex" else row
            current = context.get("cwd") if isinstance(context,dict) else None
            if isinstance(current,str):
                spec["outside"] = os.path.normpath(current) != spec["project"]
            if spec.get("outside"):
                continue
        # Keep visible exchanges and tool records, never import private reasoning traces.
        if tool == "Codex":
            if row.get("type") in ("session_meta", "turn_context"):
                continue
            if row.get("type") == "event_msg":
                # These notifications mirror response_item messages.
                continue
            if (row.get("payload") or {}).get("type") in ("reasoning", "reasoning_summary"):
                continue
        if row.get("type") in ("progress", "queue-operation", "file-history-snapshot", "thinking"):
            continue
        if spec.get("project"):
            row = visible_message(row)
            if row is None:
                continue
            raw = encode(row)
        n += record(db, spec, row, raw, pos, tool)
    offset = f.tell()
    f.seek(max(0, offset - 512))
    spec.update(offset=offset, tail=digest(f.read(min(512, offset))), file_id=os.fstat(f.fileno()).st_ino,
                pending=size - offset)
    return n, bad


def sync(db, spec):
    path = Path(spec["path"])
    require(path.resolve() == path and not overlap(path, home()), "来源路径已变化")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        start = os.fstat(fd)
        require(stat.S_ISREG(start.st_mode), "来源不是普通文件")
        n = bad = 0
        if path.suffix.casefold() in (".jsonl", ".ndjson"):
            n, bad = read_log(db, spec, f, start.st_size)
            finish = os.fstat(fd)
            require(finish.st_size >= start.st_size and finish.st_ino == os.lstat(path).st_ino,
                    "读取期间日志发生变化")
        else:
            require(start.st_size <= 64 * 1024 * 1024, "单份导入文件超过 64 MiB")
            raw = f.read()
            require(identify(start) == identify(os.fstat(fd)), "文件正在修改")
            old = db.last("document/1", spec["id"], "document")
            if not old or old["body"]["sha256"] != digest(raw):
                raw.decode("utf-8-sig")
                db.add("document/1", path.name, raw, "observation", spec["id"], "document",
                       [old["id"]] if old else [], meta={"tool": "原始文件"})
                n += 1
                if path.suffix.lower() == ".json":
                    obj = json.loads(raw)
                    rows = obj.get("messages", []) if isinstance(obj, dict) else obj
                    require(isinstance(rows, list), "无法识别消息列表")
                    tool = spec["tool"]
                    if tool == "auto" and rows and isinstance(rows[0], dict) and "parts" in rows[0]:
                        tool = "OpenCode"
                    spec["detected"] = tool
                    for i, row in enumerate(rows):
                        if isinstance(row, dict):
                            n += record(db, spec, row, encode(row), i, tool)
                        else:
                            bad += 1
                            gap(db, spec, "导出消息格式未识别", i)
            spec["offset"] = len(raw)
    spec.update(updated=now(), error="", lastAdded=n, gaps=spec.get("gaps", 0) + bad)
    save(db, spec)
    return {"added": n, "pending": spec.get("pending", 0), "id": spec["id"], "gaps": bad}
