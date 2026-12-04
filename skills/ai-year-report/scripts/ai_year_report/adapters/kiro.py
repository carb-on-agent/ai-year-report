"""AWS Kiro 本地会话适配器（覆盖 Kiro CLI SQLite 与 Kiro IDE kiro.kiroagent 日志）。"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_year_report.adapters import (
    build_session_record,
    extract_project_name,
    parse_timestamp,
)
from ai_year_report.schema import MessageRecord, SessionRecord

SOURCE = "kiro"
SOURCE_LABEL = "Kiro"

_SKIP_IDE_FILENAMES = frozenset(
    {"settings.json", "index.json", "sessions.json", "state.json", "manifest.json"}
)


def default_cli_db_paths() -> List[Path]:
    """发现 Kiro CLI 默认的 data.sqlite3 路径。"""
    home = Path.home()
    candidates: List[Path] = []

    if sys.platform == "darwin":
        candidates.append(home / "Library" / "Application Support" / "kiro-cli" / "data.sqlite3")
    elif sys.platform.startswith("win"):
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "kiro-cli" / "data.sqlite3")
        candidates.append(home / ".local" / "share" / "kiro-cli" / "data.sqlite3")
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        if xdg:
            candidates.append(Path(xdg).expanduser() / "kiro-cli" / "data.sqlite3")
        candidates.append(home / ".local" / "share" / "kiro-cli" / "data.sqlite3")

    unique: List[Path] = []
    seen = set()
    for p in candidates:
        if p.is_file():
            key = str(p.resolve())
            if key not in seen:
                seen.add(key)
                unique.append(p)
    return unique


def default_ide_dirs() -> List[Path]:
    """发现 Kiro IDE（kiro.kiroagent 扩展）本地对话目录。"""
    home = Path.home()
    candidates: List[Path] = []

    if sys.platform == "darwin":
        candidates.append(home / "Library" / "Application Support" / "Kiro" / "User" / "globalStorage" / "kiro.kiroagent")
    elif sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(Path(appdata) / "Kiro" / "User" / "globalStorage" / "kiro.kiroagent")
        candidates.append(home / "AppData" / "Roaming" / "Kiro" / "User" / "globalStorage" / "kiro.kiroagent")
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        if xdg:
            candidates.append(Path(xdg).expanduser() / "Kiro" / "User" / "globalStorage" / "kiro.kiroagent")
        candidates.append(home / ".config" / "Kiro" / "User" / "globalStorage" / "kiro.kiroagent")

    unique: List[Path] = []
    seen = set()
    for p in candidates:
        if p.is_dir():
            key = str(p.resolve())
            if key not in seen:
                seen.add(key)
                unique.append(p)
    return unique


def _extract_content_and_tools(content: Any) -> Tuple[str, int]:
    """从 Kiro 消息 content 提取文本和 toolUse 次数。"""
    if isinstance(content, str):
        return content.strip(), 0
    if isinstance(content, dict):
        # 兼容 Amazon Q / Kiro Prompt 嵌套结构（如 {"Prompt": {"prompt": "..."}}）
        for key in ("text", "content", "prompt", "message"):
            val = content.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip(), 0
        for sub in content.values():
            if isinstance(sub, dict):
                txt, tc = _extract_content_and_tools(sub)
                if txt or tc:
                    return txt, tc
        return "", 0
    if not isinstance(content, list):
        return "", 0

    texts: List[str] = []
    tools = 0
    for block in content:
        if isinstance(block, str) and block.strip():
            texts.append(block.strip())
        elif isinstance(block, dict):
            btype = str(block.get("type") or "").lower()
            if btype in ("tooluse", "tool_use", "tool_call"):
                tools += 1
            elif btype in ("text", "input_text", "output_text", ""):
                txt = block.get("text") or block.get("content") or ""
                if isinstance(txt, str) and txt.strip():
                    texts.append(txt.strip())
    return "\n".join(texts).strip(), tools


def _parse_kiro_message_obj(item: Dict[str, Any]) -> Tuple[Optional[MessageRecord], str]:
    """解析 Kiro 单条历史或消息记录。"""
    if isinstance(item.get("message"), dict):
        inner = dict(item["message"])
        if "timestamp" not in inner and item.get("timestamp") is not None:
            inner["timestamp"] = item.get("timestamp")
        item = inner

    raw_role = str(item.get("role") or item.get("type") or "").lower().strip()
    if raw_role in ("user", "human"):
        role = "user"
    elif raw_role in ("assistant", "agent_response", "ai", "model", "bot"):
        role = "assistant"
    elif raw_role in ("tool_call", "tool"):
        ts_iso, _ = parse_timestamp(item.get("timestamp") or item.get("createdAt"))
        return MessageRecord(role="tool", text="", timestamp=ts_iso, tool_calls=1), ""
    else:
        return None, ""

    text, content_tools = _extract_content_and_tools(item.get("content") or item.get("text"))
    ts_iso, _ = parse_timestamp(item.get("timestamp") or item.get("createdAt"))
    model = str(item.get("model") or "").strip()

    raw_tc = item.get("toolCalls") or item.get("tool_calls") or item.get("toolUses")
    extra_tools = len(raw_tc) if isinstance(raw_tc, list) else 0
    tool_calls = max(content_tools, extra_tools)

    in_tok = 0
    cached_tok = 0
    out_tok = 0
    usage = item.get("usage") or item.get("tokens")
    if isinstance(usage, dict):
        in_tok = max(0, int(usage.get("input_tokens") or usage.get("inputTokens") or usage.get("input") or 0))
        cached_tok = max(0, int(usage.get("cache_read_input_tokens") or usage.get("cacheReadTokens") or 0))
        out_tok = max(0, int(usage.get("output_tokens") or usage.get("outputTokens") or usage.get("output") or 0))

    if not text and tool_calls == 0 and in_tok == 0 and out_tok == 0:
        return None, model

    return (
        MessageRecord(
            role=role,
            text=text,
            timestamp=ts_iso,
            model=model,
            input_tokens=in_tok,
            cached_input_tokens=min(in_tok, cached_tok) if in_tok else 0,
            output_tokens=out_tok,
            tool_calls=tool_calls,
        ),
        model,
    )


def _parse_kiro_session_dict(
    payload: Dict[str, Any],
    *,
    year: int,
    fallback_sid: str,
    fallback_cwd: str = "",
    extra_ts: Sequence[Any] = (),
) -> Optional[SessionRecord]:
    sid = str(
        payload.get("sessionId")
        or payload.get("conversationId")
        or payload.get("conversation_id")
        or fallback_sid
    ).strip()
    cwd = str(payload.get("cwd") or fallback_cwd or "").strip()

    fallback_ts: List[Optional[str]] = []
    for raw_t in (*extra_ts, payload.get("createdAt"), payload.get("updatedAt"), payload.get("created_at"), payload.get("updated_at")):
        iso, _ = parse_timestamp(raw_t)
        if iso:
            fallback_ts.append(iso)

    extra_models: List[str] = []
    meta = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    for m_cand in (meta.get("model"), payload.get("model"), payload.get("modelId")):
        if isinstance(m_cand, str) and m_cand.strip():
            extra_models.append(m_cand.strip())

    messages: List[MessageRecord] = []
    # 优先读取 history / messages / chat 中最完整的一组数组
    raw_list = payload.get("history") or payload.get("messages") or payload.get("chat") or []
    if isinstance(raw_list, list):
        for entry in raw_list:
            if isinstance(entry, dict):
                msg, m = _parse_kiro_message_obj(entry)
                if m:
                    extra_models.append(m)
                if msg is not None:
                    messages.append(msg)
            elif isinstance(entry, list):
                # 兼容旧版 Amazon Q / Kiro 成对 [user_obj, assistant_obj] 历史项
                for idx, pair_item in enumerate(entry):
                    if not isinstance(pair_item, dict):
                        continue
                    enriched = dict(pair_item)
                    if "role" not in enriched and "type" not in enriched:
                        enriched["role"] = "user" if idx == 0 else "assistant"
                    msg, m = _parse_kiro_message_obj(enriched)
                    if m:
                        extra_models.append(m)
                    if msg is not None:
                        messages.append(msg)

    messages.sort(key=lambda m: m.timestamp or "")
    return build_session_record(
        session_id=f"kiro-{sid}",
        source=SOURCE,
        source_label=SOURCE_LABEL,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_ts,
        extra_models=extra_models,
        project_raw=extract_project_name(cwd),
    )


def parse_cli_db(db_path: Path, year: int) -> Tuple[List[SessionRecord], List[str]]:
    """只读解析 Kiro CLI data.sqlite3（conversations_v2 与 conversations）。"""
    warnings: List[str] = []
    sessions: List[SessionRecord] = []
    if not db_path.is_file():
        return [], warnings

    conn: Optional[sqlite3.Connection] = None
    try:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        except sqlite3.OperationalError:
            conn = sqlite3.connect(str(db_path), timeout=2.0)

        cur = conn.cursor()
        tables = {
            row[0]
            for row in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        if "conversations_v2" in tables:
            cols = {row[1] for row in cur.execute("PRAGMA table_info(conversations_v2)").fetchall()}
            if {"key", "conversation_id", "value"} <= cols:
                has_ts = {"created_at", "updated_at"} <= cols
                sql = (
                    "SELECT key, conversation_id, value, created_at, updated_at FROM conversations_v2"
                    if has_ts
                    else "SELECT key, conversation_id, value FROM conversations_v2"
                )
                for row in cur.execute(sql):
                    key, cid, raw_val = row[0], row[1], row[2]
                    extra_ts = (row[3], row[4]) if has_ts else ()
                    try:
                        payload = json.loads(raw_val) if isinstance(raw_val, str) else None
                    except json.JSONDecodeError:
                        continue
                    if isinstance(payload, dict):
                        rec = _parse_kiro_session_dict(
                            payload,
                            year=year,
                            fallback_sid=str(cid or key),
                            fallback_cwd=str(key or ""),
                            extra_ts=extra_ts,
                        )
                        if rec is not None:
                            sessions.append(rec)

        if "conversations" in tables:
            cols = {row[1] for row in cur.execute("PRAGMA table_info(conversations)").fetchall()}
            if {"key", "value"} <= cols:
                for key, raw_val in cur.execute("SELECT key, value FROM conversations"):
                    try:
                        payload = json.loads(raw_val) if isinstance(raw_val, str) else None
                    except json.JSONDecodeError:
                        continue
                    if isinstance(payload, dict):
                        key_digest = hashlib.sha1(str(key).encode("utf-8", errors="replace")).hexdigest()[:12]
                        rec = _parse_kiro_session_dict(
                            payload,
                            year=year,
                            fallback_sid=f"legacy-{key_digest}",
                            fallback_cwd=str(key or ""),
                        )
                        if rec is not None:
                            sessions.append(rec)
    except sqlite3.Error as exc:
        warnings.append(f"读取 Kiro CLI SQLite 失败 ({db_path.name}): {exc}")
        return [], warnings
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    return sessions, warnings


def parse_ide_file(path: Path, year: int) -> Tuple[Optional[SessionRecord], List[str]]:
    """解析单个 Kiro IDE 会话文件（.chat / .json / .jsonl）。"""
    warnings: List[str] = []
    try:
        raw_text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return None, [f"读取 Kiro IDE 会话失败 ({path.name}): {exc}"]

    if path.suffix.lower() == ".jsonl":
        messages: List[MessageRecord] = []
        extra_models: List[str] = []
        fallback_ts: List[Optional[str]] = []
        sid = path.parent.name if path.stem == "messages" else path.stem
        for line in raw_text.splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            if isinstance(obj.get("conversationId"), str) and obj["conversationId"].strip():
                sid = obj["conversationId"].strip()
            ts_iso, _ = parse_timestamp(obj.get("timestamp"))
            if ts_iso:
                fallback_ts.append(ts_iso)
            msg, m = _parse_kiro_message_obj(obj)
            if m:
                extra_models.append(m)
            if msg is not None:
                messages.append(msg)
        messages.sort(key=lambda m: m.timestamp or "")
        return (
            build_session_record(
                session_id=f"kiro-ide-{sid}",
                source=SOURCE,
                source_label=SOURCE_LABEL,
                messages=messages,
                year=year,
                fallback_timestamps=fallback_ts,
                extra_models=extra_models,
            ),
            warnings,
        )

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return None, warnings
    if not isinstance(data, dict):
        return None, warnings
    if not any(isinstance(data.get(k), list) for k in ("history", "messages", "chat")):
        return None, warnings

    rec = _parse_kiro_session_dict(data, year=year, fallback_sid=f"ide-{path.stem}")
    return rec, warnings


def collect_sessions(
    year: int,
    cli_db_paths: Optional[Sequence[Path]] = None,
    ide_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """统一扫描 Kiro CLI SQLite 与 Kiro IDE 会话文件并按 session_id 去重。"""
    dbs = list(cli_db_paths) if cli_db_paths is not None else default_cli_db_paths()
    idirs = list(ide_dirs) if ide_dirs is not None else default_ide_dirs()

    by_session_id: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0

    def _merge(rec: SessionRecord) -> None:
        prev = by_session_id.get(rec.session_id)
        if prev is None or (
            rec.input_tokens + rec.output_tokens,
            len(rec.messages),
        ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
            by_session_id[rec.session_id] = rec

    for db in dbs:
        if not db.is_file():
            continue
        files_scanned += 1
        db_sessions, db_warns = parse_cli_db(db, year=year)
        warnings.extend(db_warns)
        for rec in db_sessions:
            _merge(rec)

    seen_files = set()
    for root in idirs:
        if not root.is_dir():
            continue
        for pattern in ("*.chat", "*.json", "*.jsonl"):
            for path in sorted(root.rglob(pattern)):
                if not path.is_file() or path.name.lower() in _SKIP_IDE_FILENAMES:
                    continue
                resolved = str(path.resolve())
                if resolved in seen_files:
                    continue
                seen_files.add(resolved)
                files_scanned += 1
                rec, warns = parse_ide_file(path, year=year)
                warnings.extend(warns)
                if rec is not None:
                    _merge(rec)

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, files_scanned, warnings
