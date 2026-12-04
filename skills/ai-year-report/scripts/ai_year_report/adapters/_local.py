"""本地会话文件的发现、逐文件容错和通用消息字段。"""
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import List, Tuple
from urllib.parse import unquote

from ai_year_report.adapters import build_session_record, extract_project_name, parse_timestamp
from ai_year_report.schema import MessageRecord, SessionRecord

CollectionResult = Tuple[List[SessionRecord], int, List[str]]


def env_dirs(key, suffix=""):
    value = os.environ.get(key)
    return [Path(value).expanduser() / suffix] if value else []


def editor_dirs(names):
    if sys.platform == "darwin":
        roots = [Path.home() / "Library/Application Support"]
    elif sys.platform.startswith("win"):
        roots = env_dirs("APPDATA")
    else:
        roots = env_dirs("XDG_CONFIG_HOME") + [Path.home() / ".config"]
    return [root / name / "User" for root in roots for name in names]


def workspace_dir(path, warnings):
    for parent in path.parents:
        if parent.parent.name == "workspaceStorage":
            meta = parent / "workspace.json"
            if meta.is_file():
                try:
                    data = obj(read_json(meta))
                    return data.get("folder") or data.get("workspace") or ""
                except (OSError, ValueError, RecursionError):
                    warnings.append("跳过损坏的 workspace.json 项目元数据")
            break
    return ""


def paths(roots, *patterns):
    for root in roots:
        for pattern in patterns:
            yield from sorted(Path(root).glob(pattern))


def scan(files, year, parser):
    seen = set()
    records = {}
    warnings = []
    for path in files:
        try:
            key = path.resolve()
            if key in seen or not path.is_file():
                continue
            seen.add(key)
            for record in parser(path, year, warnings):
                if record:
                    prev = records.get(record.session_id)
                    if prev is None or (len(record.messages), record.input_tokens + record.output_tokens) > (
                        len(prev.messages), prev.input_tokens + prev.output_tokens
                    ):
                        records[record.session_id] = record
        except (OSError, ValueError, TypeError, OverflowError, RecursionError, sqlite3.Error) as exc:
            warnings.append(f"跳过无法读取的会话文件 {path.name} ({type(exc).__name__})")
    return list(records.values()), len(seen), list(dict.fromkeys(warnings))


def read_json(path):
    return json.loads(path.read_bytes())


def json_lines(lines, warnings, name):
    bad = 0
    for line in lines:
        if line.strip():
            try:
                yield json.loads(line)
            except (ValueError, UnicodeError):
                bad += 1
    if bad:
        warnings.append(f"{name} 含 {bad} 行损坏 JSON，已跳过")


def rows(path, warnings):
    with path.open("rb") as stream:
        yield from json_lines(stream, warnings, path.name)


def database(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.15)
    db.row_factory = sqlite3.Row
    return closing(db)


def table_rows(db, table, fields, order_by=()):
    """仅投影当前版本实际存在的列，避免读取无关的会话缓存。"""
    available = {row["name"] for row in db.execute(f'PRAGMA table_info("{table}")')}
    selected = [field for field in fields if field in available]
    if not selected:
        raise sqlite3.DatabaseError(f"missing columns in {table}")
    columns = ", ".join(f'"{field}"' for field in selected)
    query = f'SELECT {columns} FROM "{table}"'
    for field in order_by:
        if field in available:
            query += f' ORDER BY "{field}"'
            break
    return db.execute(query)


def obj(value):
    return value if isinstance(value, dict) else {}


def objects(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def content_text(value):
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n".join(filter(None, (content_text(part) for part in value)))
    if isinstance(value, dict):
        for key in ("text", "value", "content", "parts"):
            if key in value:
                return content_text(value[key])
    return ""


def number(mapping, *keys):
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, list):
            return len(value)
        if isinstance(value, (int, float, str)):
            try:
                return max(0, int(value))
            except (ValueError, OverflowError):
                continue
    return 0


def message(row, *, role=None, timestamp=None, model=""):
    role = str(role or row.get("role") or row.get("type") or "").lower()
    role = {"human": "user", "agent": "assistant", "gemini": "assistant", "model": "assistant",
            "toolresult": "tool", "tool_result": "tool"}.get(role, role)
    if role not in ("user", "assistant", "tool"):
        return None
    content = row.get("content", row.get("text"))
    text = content_text(content)
    tools = sum(str(x.get("type", x.get("kind", ""))).lower() in (
        "toolcall", "tool_use", "toolrequest", "tool_request", "toolinvocationserialized"
    ) for x in objects(content))
    tools = max(tools, number(row, "toolCalls", "tool_calls", "toolRequests", "toolInvocationSerialized"))
    usage = obj(row.get("usage") or row.get("tokens") or row.get("stats") or row)
    cached = number(usage, "cacheRead", "cached", "cached_input_tokens", "cache_read_input_tokens")
    inputs = number(usage, "input", "input_tokens", "inputTokens", "promptTokens", "prompt_tokens", "promptTokensCount")
    if "cacheRead" in usage or "cache_read_input_tokens" in usage:
        inputs += cached + number(usage, "cacheWrite", "cache_creation_input_tokens")
    outputs = number(usage, "output", "outputTokens", "output_tokens", "completionTokens", "completion_tokens", "predictedTokensCount")
    if not (text or tools or inputs or outputs):
        return None
    ts = row.get("timestamp") or row.get("createdAt") or row.get("created_timestamp") or timestamp
    name = row.get("model") or row.get("modelId") or model
    if isinstance(name, dict):
        name = name.get("id") or name.get("identifier") or name.get("name")
    return MessageRecord(role, text, parse_timestamp(ts)[0], name if isinstance(name, str) else "",
                         max(inputs, cached), cached, outputs, tools)


def record(source, label, sid, year, msgs, *times, project="", model="", **overrides):
    project = unquote(project.removeprefix("file://")) if isinstance(project, str) else ""
    return build_session_record(source=source, source_label=label, session_id=f"{source}-{sid}",
                                messages=[m for m in msgs if m], year=year,
                                fallback_timestamps=times, project_raw=extract_project_name(project),
                                extra_models=[model], **overrides)
