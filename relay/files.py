"""Capture the observed state of an ordinary project, never follow links."""
import difflib
import shutil
import os
from pathlib import Path
import stat
import unicodedata

from reader import require, safe_name, stream, restore_tree
from .store import now, summary, home, overlap

SKIP = {".git", ".svn", ".hg", ".idea", ".vscode", ".ds_store", ".venv", "venv", ".cache",
        ".build", "node_modules", "__pycache__", "dist", "build", "target", ".handoff",
        ".terraform", ".ssh", ".aws", ".npmrc", ".netrc", ".pypirc", ".gnupg", ".envrc",
        "id_rsa", "id_ed25519", "auth.json", "credentials", "credentials.json", "secrets.json",
        ".claude", ".codex", ".opencode", ".next", ".trash"}
DENY = (".key", ".pem", ".pfx", ".p12", ".keystore", ".sqlite", ".sqlite3", ".db", ".db-wal",
        "-wal", "-shm", ".kdbx", ".app", ".photoslibrary", ".keychain-db", ".log", ".swp")
MAX_BYTES = 64 * 1024 * 1024


def excluded(name):
    name = name.casefold()
    return (name in SKIP or name.startswith((".env", ".relay-", ".handoff", ".git-credentials"))
            or name.endswith(DENY) or name.endswith("~"))


def identify(s):
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode]


def enumerate_files(root):
    listing = {}
    counts = {}
    seen = set()

    def skip(reason):
        counts[reason] = counts.get(reason, 0) + 1

    def visit(fd, prefix):
        for name in sorted(os.listdir(fd), key=os.fsencode):
            if not prefix and name == ".handoff":
                # The generated view is outside the monitored tree, even on first publication.
                continue
            if excluded(name):
                skip("过滤规则")
                continue
            try:
                name.encode("utf-8")
            except UnicodeEncodeError:
                skip("名称编码")
                continue
            rel = safe_name(prefix + name)
            key = unicodedata.normalize("NFC", rel).casefold()
            require(key not in seen, "名称大小写或编码冲突 " + rel)
            seen.add(key)
            s = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(s.st_mode):
                listing[rel] = ("dir", [])
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    visit(child, rel + "/")
                finally:
                    os.close(child)
            elif not stat.S_ISREG(s.st_mode):
                skip("链接或特殊文件")
            elif s.st_size > MAX_BYTES:
                skip("超过 64 MiB")
            else:
                listing[rel] = ("file", identify(s))

    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        visit(fd, "")
    finally:
        os.close(fd)
    return listing, counts


def open_safe(root, rel):
    parts = safe_name(rel).split("/")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name in parts[:-1]:
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        file = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        return os.fdopen(file, "rb")
    finally:
        os.close(fd)


def preview(root):
    root = Path(root).expanduser().resolve(strict=True)
    require(root.is_dir() and root not in (root.parent, Path.home()) and not overlap(root, home()),
            "请选择一个独立项目目录")
    listed, skipped = enumerate_files(root)
    sizes = [s[2] for kind, s in listed.values() if kind == "file"]
    return {"count": len(sizes), "bytes": sum(sizes), "skipped": skipped, "names": list(listed)[:50]}


def scan(db, label="", force=False):
    root = db.project()
    require(shutil.disk_usage(db.path).free > 1024**3, "可用空间不足 1 GiB，已暂停文件收录")
    prev = db.last("tree/1")
    previous = db.json(prev) if prev else {}
    old = {item["path"]: item for item in previous.get("files", [])}
    start = now()
    listing, exclusions = enumerate_files(root)
    files = []
    guides = (db.config("published") or {}).get("guides", [])
    for path, (kind, signature) in listing.items():
        if kind == "dir":
            files.append({"path": path, "type": "dir"})
        elif not force and old.get(path, {}).get("stat") == signature:
            files.append(old[path])
        else:
            if signature[2] >= 1024**2:
                require(shutil.disk_usage(db.path).free > 1024**3 + signature[2] * 2,
                        "可用空间不足以安全写入此版本")
            with open_safe(root, path) as f:
                require(identify(os.fstat(f.fileno())) == signature, "文件正在修改，请稍后重试")
                if path in guides and path in ("AGENTS.md", "CLAUDE.md"):
                    from .views import GUIDE
                    if f.read(len(GUIDE) + 1) == GUIDE:
                        continue
                    f.seek(0)
                content = db.blob(f)
                require(identify(os.fstat(f.fileno())) == signature, "读取期间发生变化，版本未提交")
            files.append({"path": path, "type": kind, "body": content, "stat": signature,
                          "executable": bool(signature[-1] & 0o111)})
    require(root == db.project() and enumerate_files(root) == (listing, exclusions),
            "项目在归档期间发生变化，已保留上一个版本")
    end = now()
    count = sum(x["type"] == "file" for x in files)
    size = sum(x["body"]["size"] for x in files if x["type"] == "file")
    db.set("checked", end)
    if previous.get("files") == files and previous.get("skipped") == exclusions and not label:
        return {**summary(prev), "changed": False, "count": count, "skipped": exclusions}
    parent = prev["id"] if prev else None
    tree = {"files": files, "parent": parent, "started": start, "finished": end, "skipped": exclusions}
    e = db.add("tree/1", label or "收录 %d 个文件" % count, tree, refs=[parent] if parent else [],
               meta={"count": count, "bytes": size, "skipped": exclusions, "method": "observed"})
    return {**summary(e), "changed": True, "count": count, "skipped": exclusions}


def tree_for(db, identity=None):
    e = db.event(identity) if identity else db.last("tree/1")
    require(e and e["format"] == "tree/1", "没有对应的文件版本")
    return db.json(e)


def file_content(db, identity, path):
    for item in tree_for(db, identity)["files"]:
        if item["type"] == "file" and item["path"] == path:
            require(item["body"]["size"] <= 2 * 1024 * 1024, "大文件请恢复后查看")
            b = b"".join(stream(item["body"], db.get))
            require(b"\x00" not in b, "二进制文件请恢复后查看")
            return b.decode("utf-8", "replace")
    raise ValueError("这个版本中没有所选文件")


def compare(db, identity, earlier=None, path=None):
    tree = tree_for(db, identity)
    before = earlier or tree["parent"]
    old = {x["path"]: x for x in tree_for(db, before)["files"]} if before else {}
    new = {x["path"]: x for x in tree["files"]}
    if path:
        a = file_content(db, before, path) if path in old else ""
        b = file_content(db, identity, path) if path in new else ""
        return {"text": "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True),
                                                      "此前/" + path, "此版/" + path))[:200000]}
    rows = []
    for p in sorted(old.keys() | new.keys()):
        if (new.get(p) or old.get(p))["type"] == "dir":
            continue
        if p not in old:
            action = "新增"
        elif p not in new:
            action = "移除"
        elif any(old[p].get(k) != new[p].get(k) for k in ("body", "type", "executable")):
            action = "变化"
        else:
            continue
        rows.append({"path": p, "action": action})
    return {"changes": rows, "previous": before, "skipped": tree["skipped"],
            "files": [p for p, f in new.items() if f["type"] == "file"]}


def restore(db, target, identity=None):
    target = Path(target).expanduser()
    require(not overlap(target, home()), "不能恢复到档案目录内")
    if db.config("root"):
        require(not overlap(target, db.config("root")), "请选择工作目录以外的新位置")
    if identity:
        e = db.event(identity)
        if e["format"] == "artifact/1":
            tree = {"files": [{"path": Path(e["collection"]["path"]).name,
                               "type": "file", "body": e["body"]}]}
            return restore_tree(tree, db.get, target)
    return restore_tree(tree_for(db, identity), db.get, target)
