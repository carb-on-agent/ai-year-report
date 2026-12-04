"""Goose 只读 SQLite 会话库与旧版 JSONL 文件。"""
import json
from pathlib import Path

from . import _local as log
from . import parse_timestamp


def _message(row):
    content = row.get("content_json", row.get("content"))
    if isinstance(content, str) and content.lstrip().startswith(("[", "{")):
        content = json.loads(content)
    return log.message({**row, "content": content}, timestamp=row.get("created"))


def _parse(path, year, warnings):
    if path.suffix == ".jsonl":
        meta = {}
        msgs = []
        for entry in log.rows(path, warnings):
            row = log.obj(entry)
            if "role" in row:
                msgs.append(_message(row))
            else:
                meta.update(row)
        yield log.record("goose", "Goose", meta.get("id") or path.stem, year, msgs,
                         meta.get("created_at"), project=meta.get("working_dir") or meta.get("working_directory"))
        return
    with log.database(path) as db:
        groups = {}
        db.execute("BEGIN")
        fields = ("session_id", "role", "content_json", "content", "created_timestamp", "created", "timestamp", "model",
                  "input_tokens", "output_tokens")
        for row in log.table_rows(db, "messages", fields, order_by=("created_timestamp", "timestamp", "id")):
            row = dict(row)
            try:
                groups.setdefault(row.get("session_id"), []).append(_message(row))
            except (ValueError, RecursionError):
                warnings.append("跳过 Goose 数据库中损坏的消息")
        fields = ("id", "working_dir", "working_directory", "created_at", "updated_at", "total_tokens", "input_tokens", "output_tokens")
        for row in log.table_rows(db, "sessions", fields):
            meta = dict(row)
            sid = meta.get("id")
            msgs = groups.get(sid, [])
            # 跨年会话仅使用逐消息的统计，避免将整段总量归入单年。
            overrides = {}
            dates = [meta.get("created_at"), meta.get("updated_at")] + [m.timestamp for m in msgs if m]
            years = {y for _, y in map(parse_timestamp, dates) if y}
            if years == {year}:
                if meta.get("input_tokens") is not None:
                    overrides["input_tokens_override"] = log.number(meta, "input_tokens")
                elif meta.get("total_tokens") is not None:
                    overrides["input_tokens_override"] = max(0, log.number(meta, "total_tokens") - log.number(meta, "output_tokens"))
                if meta.get("output_tokens") is not None:
                    overrides["output_tokens_override"] = log.number(meta, "output_tokens")
            yield log.record("goose", "Goose", sid, year, msgs, *dates[:2],
                             project=meta.get("working_dir") or meta.get("working_directory"), **overrides)


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs if base_dirs is not None else (log.env_dirs("GOOSE_SESSION_DIR") +
            log.env_dirs("XDG_DATA_HOME", "goose/sessions") + [Path.home() / ".local/share/goose/sessions"] +
            log.env_dirs("APPDATA", "Block/goose/data/sessions"))
    return log.scan(log.paths(roots, "sessions.db", "*.jsonl"), year, _parse)
