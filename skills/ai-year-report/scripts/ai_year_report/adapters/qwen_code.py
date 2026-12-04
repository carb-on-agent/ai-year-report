"""Qwen Code 的聊天快照和按 sessionId 分组的日志。"""
import os
from pathlib import Path
from collections import defaultdict

from . import _local as log


def _parse(path, year, warnings):
    if path.suffix == ".jsonl":
        entries = log.rows(path, warnings)
        meta = {}
    else:
        data = log.read_json(path)
        meta = log.obj(data)
        entries = log.objects(meta.get("messages") if meta else data)
    groups = defaultdict(list)
    times = defaultdict(list)
    for entry in entries:
        row = log.obj(entry)
        sid = row.get("sessionId") or meta.get("sessionId") or path.stem
        msg = log.obj(row.get("message")) or row
        content = msg.get("content") or msg.get("parts") or row.get("message") or row.get("text")
        groups[str(sid)].append(log.message({**msg, "content": content},
                                            role=msg.get("role") or row.get("type"), timestamp=row.get("timestamp")))
        times[str(sid)].append(row.get("timestamp"))
    for sid, msgs in groups.items():
        yield log.record("qwen_code", "Qwen Code", sid, year, msgs, meta.get("startTime"),
                         meta.get("lastUpdated"), meta.get("createdAt"), *times[sid], project=meta.get("cwd"))


def _files(roots):
    for root in roots:
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d != "checkpoints"]
            for name in names:
                if (name == "logs.json" or name.endswith(".jsonl") or
                    (Path(folder).name == "chats" and name.startswith("session-") and name.endswith(".json"))):
                    yield Path(folder) / name


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs if base_dirs is not None else log.env_dirs("QWEN_DATA_DIR") + [
        Path.home() / ".qwen/tmp", Path.home() / ".qwen/projects"]
    return log.scan(_files(roots), year, _parse)
