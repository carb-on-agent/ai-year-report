"""Trae 编辑器的 SQLite 对话历史。"""
import json
from pathlib import Path

from . import _local as log


def _threads(node, fallback):
    if isinstance(node, dict):
        for key in ("messages", "chatMessages", "history", "turns"):
            items = log.objects(node.get(key))
            if any("role" in item or "type" in item for item in items):
                yield node, items, fallback
                return
        for key, child in node.items():
            yield from _threads(child, key)
    elif isinstance(node, list):
        items = log.objects(node)
        if any("role" in item for item in items):
            yield {}, items, fallback
        else:
            for i, child in enumerate(items):
                yield from _threads(child, f"{fallback}-{i}")


def _parse(path, year, warnings):
    project = log.workspace_dir(path, warnings)
    with log.database(path) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ("ItemTable", "cursorDiskKV"):
            if table not in tables:
                continue
            terms = ("chat", "session", "conversation", "icube", "marscode", "trae")
            where = " OR ".join("lower(key) LIKE ?" for _ in terms)
            for key, value in db.execute(f'SELECT key, value FROM "{table}" WHERE {where}', [f"%{t}%" for t in terms]):
                try:
                    data = json.loads(value)
                except (ValueError, TypeError, RecursionError):
                    continue
                for meta, entries, fallback in _threads(data, key):
                    sid = meta.get("id") or meta.get("sessionId") or meta.get("conversationId") or f"{path.parent.name}-{key}-{fallback}"
                    yield log.record("trae", "Trae", sid, year, (log.message(m) for m in entries),
                                     meta.get("timestamp"), meta.get("createdAt"), meta.get("updatedAt"),
                                     project=project, model=meta.get("model"))


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = log.editor_dirs(["Trae", "Trae CN"]) if base_dirs is None else base_dirs
    return log.scan(log.paths(roots, "globalStorage/state.vscdb", "workspaceStorage/*/state.vscdb"), year, _parse)
