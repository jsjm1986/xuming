"""Repeatable local smoke workload. Never opens real project or chat directories."""
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from relay.service import command


def measure(label, function, repetitions=1):
    samples = []
    for _ in range(repetitions):
        start = time.perf_counter()
        result = function()
        samples.append(time.perf_counter() - start)
    print(label, "median=%.3fs" % statistics.median(samples), "max=%.3fs" % max(samples), flush=True)
    return result


def workload(base):
    os.environ["RELAY_HOME"] = str(base/"private")
    proj = base/"source"
    proj.mkdir()
    for i in range(1000):
        (proj/("文档-%04d.txt" % i)).write_text("每份文档独立留存 %d\n" % i)
    log = base/"import.jsonl"
    with log.open("w") as f:
        for i in range(10000):
            msg = {"uuid": str(i),"role":"assistant" if i%2 else "user",
                   "content": "讨论历史归档后如何迁移文件 " + str(i) + (" 金桔" if i%200==0 else "")}
            f.write(json.dumps(msg, ensure_ascii=False)+"\n")
    sid = measure("1000 files", lambda: command({"op":"new","path":str(proj)}))["id"]

    def op(name, **args):
        return command(dict(op=name,space=sid,**args))

    n = measure("10000 messages",lambda:op("import",path=str(log),follow=True))
    assert n["added"] == 10000
    hits = measure("short CJK query",lambda:op("timeline",query="金桔"),20)
    assert len(hits)==50
    measure("full-text query",lambda:op("timeline",query="历史归档"),20)
    measure("open project",lambda:op("status"),10)
    r = measure("no-change sync",lambda:op("sync"),5)
    assert r["added"] == 0
    with log.open("a") as f:
        f.write('{"uuid":"more","role":"user","content":"新增记录"}\n')
    assert op("sync")["added"] == 1
    out = base/"backup"
    out.mkdir()
    b = measure("portable backup and verification",lambda:op("backup",path=str(out)))
    os.environ["RELAY_HOME"] = str(base/"other")
    measure("offline migration",lambda:op("recover",path=b["path"],trusted=True,checksum=b["checksum"]))
    dst = base/"restored"
    measure("restore files",lambda:op("restore",path=str(dst)))
    assert op("status")["count"]==10004
    assert len(list(dst.iterdir()))==1000
    assert all(f.read_bytes()==(dst/f.name).read_bytes() for f in proj.iterdir())
    print("All checks passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        workload(Path(d).resolve())
