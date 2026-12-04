"""Amp thread 文件和逐行追加的消息。"""
from pathlib import Path

from . import _local as log


def _parse(path, year, warnings):
    entries = log.rows(path, warnings) if path.suffix == ".jsonl" else [log.read_json(path)]
    meta = {}
    msgs = []
    for entry in entries:
        row = log.obj(entry)
        if "role" in row or "message" in row:
            msgs.append(log.message(log.obj(row.get("message")) or row, timestamp=row.get("timestamp")))
        else:
            meta.update(row)
            msgs.extend(log.message(m) for m in log.objects(row.get("messages")))
    trees = log.objects(log.obj(meta.get("env")).get("trees"))
    cwd = meta.get("cwd") or meta.get("workingDirectory") or (trees[0].get("uri") if trees else "")
    yield log.record("amp", "Amp", meta.get("id") or path.stem, year, msgs,
                     meta.get("created"), meta.get("updatedAt"), project=cwd, model=meta.get("model"))


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs if base_dirs is not None else (log.env_dirs("AMP_DATA_DIR", "threads") +
            log.env_dirs("XDG_DATA_HOME", "amp/threads") + [Path.home() / ".local/share/amp/threads"] +
            log.env_dirs("APPDATA", "amp/threads"))
    return log.scan(log.paths(roots, "*.json", "*.jsonl"), year, _parse)
