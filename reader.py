#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 jsjm1986
# SPDX-License-Identifier: AGPL-3.0-only
"""Read Xuming archives offline. No database or application dependencies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import unicodedata
import uuid

BLOCK = 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_name(name):
    require(isinstance(name, str) and name and not name.startswith("/") and
            "\\" not in name and "\0" not in name and
            all(p not in ("", ".", "..") for p in name.split("/")), "不安全的相对路径")
    return name


def chunk_path(h):
    require(HEX.fullmatch(h), "内容地址错误")
    return "objects/" + h[:2] + "/" + h


def stream(manifest, get):
    sha = hashlib.sha256()
    size = 0
    for h, n in manifest["blocks"]:
        require(isinstance(n, int) and 0 < n <= BLOCK, "内容块长度错误")
        data = get(h)
        require(len(data) == n and digest(data) == h, "内容块损坏 " + h)
        sha.update(data)
        size += n
        yield data
    require(sha.hexdigest() == manifest["sha256"] and size == manifest["size"], "整体校验失败")


def read_body(event, get):
    return b"".join(stream(event["body"], get))


def validate_tree(tree):
    names = {}
    for item in tree["files"]:
        path = safe_name(item["path"])
        key = unicodedata.normalize("NFC", path).casefold()
        require(key not in names, "目录里有重名或大小写冲突 " + path)
        require(item["type"] in ("dir", "file"), "未知文件类型")
        names[key] = item["type"]
    for key in names:
        parent = key.rpartition("/")[0]
        while parent:
            require(names.get(parent) != "file", "文件不能作为父目录 " + parent)
            parent = parent.rpartition("/")[0]
    return tree


def restore_tree(tree, get, target):
    validate_tree(tree)
    target = Path(target).absolute()
    require(not os.path.lexists(target), "恢复目标必须是新目录，不能覆盖现有路径")
    stage = Path(tempfile.mkdtemp(prefix=".relay-restore-", dir=target.parent))
    try:
        for item in tree["files"]:
            p = stage / item["path"]
            if item["type"] == "dir":
                p.mkdir(parents=True, exist_ok=True)
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                with p.open("xb") as f:
                    for part in stream(item["body"], get):
                        f.write(part)
                    os.fchmod(f.fileno(), 0o700 if item.get("executable") else 0o600)
                    os.fsync(f.fileno())
        require(not os.path.lexists(target), "恢复目标已被占用")
        stage.rename(target)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"path": str(target), "count": sum(i["type"] == "file" for i in tree["files"])}


class Archive:
    def __init__(self, path, checksum=None):
        self.base = Path(path).resolve(strict=True)
        data = self.read("CHECKSUMS")
        self.checksum = digest(data)
        require(not checksum or self.checksum == checksum, "清单与提供的校验值不同")
        self.checks = json.loads(data)
        self.info = json.loads(self.checked("SPACE.json"))
        require(self.info["version"] == 1, "不支持的档案版本")
        sid = self.info["space"]
        require(str(uuid.UUID(sid)) == sid, "空间标识错误")

    def read(self, rel):
        path = self.base
        for part in safe_name(rel).split("/"):
            path = path / part
            require(not path.is_symlink(), "档案内不允许符号链接")
        require(stat.S_ISREG(path.stat().st_mode), "非普通文件")
        return path.read_bytes()

    def checked(self, rel):
        check = self.checks[rel]
        data = self.read(rel)
        require(check == [digest(data), len(data)], "文件校验失败 " + rel)
        return data

    def get(self, h):
        return self.checked(chunk_path(h))

    def events(self):
        for name in self.info["segments"]:
            for line in self.checked(name).splitlines():
                yield json.loads(line)

    def verify(self):
        for rel in self.checks:
            self.checked(rel)
        ids = set()
        last = 0
        head = None
        version = None
        for event in self.events():
            last += 1
            eid = event["id"]
            require(str(uuid.UUID(eid)) == eid and eid not in ids, "重复或无效事件身份")
            require(event["seq"] == str(last) and event["space"] == self.info["space"], "发生顺序损坏")
            require(all(x in ids for x in event["refs"]), "引用缺失")
            raw = read_body(event, self.get)
            kind = event["format"]
            if last == 1:
                require(kind == "space/1" and event["channel"] == "system", "初始事件缺失")
            if kind == "tree/1":
                require(event["channel"] == "system", "版本通道错误")
                tree = validate_tree(json.loads(raw))
                require(tree["parent"] == version, "文件版本链断开")
                version = eid
                for item in tree["files"]:
                    if item["type"] == "file":
                        for _ in stream(item["body"], self.get):
                            pass
            if kind == "release/1":
                require(event["channel"] == "system" and json.loads(raw)["previous"] == head,
                        "发布历史断开")
                head = eid
            if kind == "decision/1":
                require(event["channel"] == "user", "决定通道错误")
            ids.add(eid)
        require(last == self.info["count"] and head and head == self.info["head"], "条目或发布头缺失")
        return {"events": last, "checksum": self.checksum, "space": self.info["space"], "version": version}

    def event(self, identity):
        for e in self.events():
            if identity in (e["seq"], e["id"]):
                return e
        raise ValueError("找不到事件")


def main():
    parser = argparse.ArgumentParser(description="续命 · 独立校验与恢复")
    parser.add_argument("archive")
    parser.add_argument("--checksum")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--read", metavar="ID")
    parser.add_argument("--restore", metavar="NEW_DIRECTORY")
    parser.add_argument("--version", metavar="ID")
    args = parser.parse_args()
    a = Archive(args.archive, args.checksum)
    report = a.verify()
    if args.list:
        for e in a.events():
            print(e["seq"], e["id"], e["format"], json.dumps(e["collection"]["title"], ensure_ascii=False))
    elif args.read:
        print(read_body(a.event(args.read), a.get).decode("utf-8", "replace"))
    elif args.restore:
        event = a.event(args.version or report["version"])
        require(event["format"] == "tree/1", "需要文件版本")
        print(restore_tree(json.loads(read_body(event, a.get)), a.get, args.restore))
    else:
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
