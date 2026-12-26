"""One local database per space. Changes are serialized across the app and CLI."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid

from reader import BLOCK, digest, read_body, require


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def uid():
    return str(uuid.uuid4())


def home():
    return Path(os.environ.get("RELAY_HOME", "~/Library/Application Support/RelaySpaces")).expanduser().resolve()


def spaces():
    return home() / "spaces"


def overlap(a, b):
    a, b = Path(a).resolve(), Path(b).resolve()
    return a == b or a in b.parents or b in a.parents


def folder(sid):
    require(str(uuid.UUID(sid)) == sid, "空间标识无效")
    p = spaces() / sid
    require(not p.is_symlink(), "档案路径不安全")
    return p


@contextmanager
def lock(path, wait=15):
    with open(path, "a+b") as f:
        until = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                require(time.monotonic() < until, "此空间正在写入，请稍后重试")
                time.sleep(.04)
        yield


SCHEMA = """
CREATE TABLE config(k TEXT PRIMARY KEY, v BLOB NOT NULL);
CREATE TABLE objects(hash TEXT PRIMARY KEY, data BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE events(seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
    src TEXT NOT NULL, native TEXT, record BLOB NOT NULL);
CREATE INDEX kinds ON events(kind,seq);
CREATE INDEX identity ON events(src,native,seq);
CREATE TABLE sources(id TEXT PRIMARY KEY, spec BLOB NOT NULL);
CREATE TABLE journal(id TEXT PRIMARY KEY, updated TEXT, detail TEXT);
CREATE VIRTUAL TABLE search USING fts5(title, content, tokenize='trigram');
PRAGMA user_version=1;
"""


class Store:
    def __init__(self, path, sid, create=False):
        self.sid = sid
        self.path = path
        file = path / "archive.sqlite"
        if not create:
            require(file.is_file() and not file.is_symlink(), "找不到档案")
        self.db = sqlite3.connect(file, timeout=15, isolation_level=None)
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            # Avoid older SQLite versions' WAL reset bug.
            if create:
                mode = "WAL" if sqlite3.sqlite_version_info >= (3, 51, 3) else "DELETE"
                self.db.execute("PRAGMA journal_mode=" + mode)
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA fullfsync=ON")
            self.db.execute("PRAGMA secure_delete=ON")
            if create:
                self.db.executescript(SCHEMA)
            require(self.db.execute("PRAGMA user_version").fetchone()[0] == 1, "不支持的主库版本")
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        self.batch = uid()
        self.pos = 0
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def config(self, key, fallback=None):
        row = self.db.execute("SELECT v FROM config WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else fallback

    def set(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO config VALUES(?,?)", (key, encode(value)))

    @property
    def count(self):
        return self.db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]

    def project(self):
        root = self.config("root")
        require(root, "档案处于离线状态，请先关联项目")
        path = Path(root)
        require(not path.is_symlink() and path.is_dir() and str(path.resolve()) == root,
                "项目已离线或位置发生变化")
        stat = path.stat()
        require(self.config("binding") == [stat.st_dev, stat.st_ino], "项目目录已被替换，请核对后重新关联")
        return path

    def bind(self, path):
        target = Path(path).expanduser().resolve(strict=True)
        require(target.is_dir() and target != target.parent and target != Path.home()
                and not overlap(target, home()), "请选择与档案目录分开的项目文件夹")
        stat = target.stat()
        self.set("root", str(target))
        self.set("binding", [stat.st_dev, stat.st_ino])

    def get(self, h):
        row = self.db.execute("SELECT data FROM objects WHERE hash=?", (h,)).fetchone()
        require(row, "找不到内容块 " + h)
        return row[0]

    def blob(self, file):
        sha = hashlib.sha256()
        size = 0
        blocks = []
        while True:
            b = file.read(BLOCK)
            if not b:
                break
            h = digest(b)
            sha.update(b)
            self.db.execute("INSERT OR IGNORE INTO objects VALUES(?,?)", (h, b))
            blocks.append([h, len(b)])
            size += len(b)
        return {"sha256": sha.hexdigest(), "size": size, "blocks": blocks}

    def last(self, kind, src=None, key=None):
        where = "kind=?"
        args = [kind]
        if src is not None:
            where += " AND src=? AND native=?"
            args.extend([src, key])
        row = self.db.execute("SELECT record FROM events WHERE " + where + " ORDER BY seq DESC LIMIT 1", args).fetchone()
        return json.loads(row[0]) if row else None

    def event(self, identity):
        identity = str(identity).split("/")[-1]
        field = "seq" if identity.isdecimal() else "id"
        row = self.db.execute("SELECT record FROM events WHERE " + field + "=?", (identity,)).fetchone()
        require(row, "找不到事件")
        return json.loads(row[0])

    def raw(self, event):
        return read_body(event, self.get)

    def json(self, event):
        return json.loads(self.raw(event))

    def index(self, e):
        kind = e["format"]
        body = ""
        if kind == "message/1":
            from .sources import describe
            body = describe(self.json(e))[1]
        elif kind in ("decision/1", "note/1", "insight/1"):
            body = self.json(e)["text"]
        elif kind == "tree/1":
            body = "\n".join(f["path"] for f in self.json(e)["files"])
        elif kind == "document/1":
            body = self.raw(e).decode("utf-8", "replace")
        self.db.execute("INSERT INTO search(rowid,title,content) VALUES (?,?,?)",
                        (int(e["seq"]), e["collection"]["title"], body))

    def insert(self, e):
        self.db.execute("INSERT INTO events VALUES(?,?,?,?,?,?)",
                        (int(e["seq"]), e["id"], e["format"], e["origin"]["name"],
                         e["origin"]["key"], encode(e)))
        self.index(e)

    def add(self, kind, title, payload, channel="system", source="relay", key=None,
            refs=(), occurred=None, meta=None):
        import io
        require(self.db.in_transaction, "写入必须位于事务内")
        blob = self.blob(io.BytesIO(payload if isinstance(payload, bytes) else encode(payload)))
        self.pos += 1
        e = {"id": uid(), "seq": str(self.count + 1), "space": self.sid, "format": kind,
             "channel": channel, "recorded_at": now(), "occurred_at": occurred,
             "origin": {"name": source, "key": key, "revision": blob["sha256"]},
             "collection": {"title": title, **(meta or {})}, "body": blob,
             "refs": list(dict.fromkeys(refs)), "batch": self.batch, "position": self.pos,
             "policy": {"scope": "private", "generation": self.config("generation", 0)}}
        self.insert(e)
        return e

    def setup(self, name, project):
        self.bind(project)
        self.set("name", name)
        self.set("created", now())
        self.set("paused", True)
        self.add("space/1", "创建空间", {"name": name, "version": 1})
        self.add("release/1", "初始化入口", {"previous": None, "page": None})

    def reindex(self):
        self.db.execute("DELETE FROM search")
        for record, in self.db.execute("SELECT record FROM events ORDER BY seq"):
            self.index(json.loads(record))

    def search(self, query="", limit=60, before=None, kinds=(), chronological=False):
        q = query.strip()[:256]
        args, tests = [], []
        if q:
            if len(q) >= 3:
                tests.append("search MATCH ?")
                args.append('"' + q.replace('"', '""') + '"')
            else:
                tests.append("instr(lower(s.title || ' ' || s.content), lower(?)) > 0")
                args.append(q)
        if before:
            tests.append("seq < ?")
            args.append(int(before))
        if kinds:
            tests.append("kind IN (" + ",".join("?" for _ in kinds) + ")")
            args.extend(kinds)
        sql = "SELECT e.record,substr(s.content,1,420) FROM events e JOIN search s ON s.rowid=e.seq"
        sql += (" WHERE " + " AND ".join(tests)) if tests else ""
        if chronological:
            sql += " ORDER BY COALESCE(json_extract(CAST(e.record AS TEXT),'$.occurred_at'),json_extract(CAST(e.record AS TEXT),'$.recorded_at')) DESC,seq DESC"
        else:
            sql += " ORDER BY seq DESC"
        rows = self.db.execute(sql + " LIMIT ?", args + [min(int(limit), 500)])
        return [summary(json.loads(rec), snippet) for rec, snippet in rows]

    def status(self, name, info):
        self.db.execute("INSERT OR REPLACE INTO journal VALUES(?,?,?)", (name, now(), str(info)[:250]))


def summary(e, text=""):
    m = e["collection"]
    return dict(id=e["id"], seq=int(e["seq"]), kind=e["format"], title=m["title"],
                time=e["occurred_at"] or e["recorded_at"], recorded=e["recorded_at"], text=text,
                source=m.get("tool", e["origin"]["name"]), refs=e["refs"],
                address="space/" + e["space"] + "/event/" + e["id"])
