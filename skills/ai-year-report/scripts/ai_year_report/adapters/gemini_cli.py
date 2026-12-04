"""Gemini CLI 本地会话适配器（~/.gemini/tmp/*/chats/session-*.jsonl / .json）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_year_report.adapters import build_session_record, parse_timestamp
from ai_year_report.schema import MessageRecord, SessionRecord

SOURCE = "gemini_cli"
SOURCE_LABEL = "Gemini CLI"


def default_base_dirs() -> List[Path]:
    """返回 Gemini CLI 默认的本地临时会话根目录。"""
    candidates: List[Path] = []
    env_dir = os.environ.get("GEMINI_DATA_DIR")
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    candidates.append(Path.home() / ".gemini" / "tmp")

    unique: List[Path] = []
    seen = set()
    for p in candidates:
        key = str(p)
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _extract_content_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict):
                txt = item.get("text") or item.get("content")
                if isinstance(txt, str) and txt.strip():
                    parts.append(txt.strip())
        return "\n".join(parts).strip()
    if isinstance(content, dict):
        txt = content.get("text") or content.get("content")
        return txt.strip() if isinstance(txt, str) else ""
    return ""


def _parse_gemini_entry(entry: Dict[str, Any]) -> Tuple[Optional[MessageRecord], str]:
    """解析单条 Gemini CLI 消息对象，返回 (MessageRecord, model_name)。"""
    raw_type = str(entry.get("type") or entry.get("role") or "").lower().strip()
    if raw_type in ("user", "human"):
        role = "user"
    elif raw_type in ("gemini", "assistant", "model"):
        role = "assistant"
    else:
        return None, ""

    text = _extract_content_text(entry.get("content"))
    ts_iso, _ = parse_timestamp(entry.get("timestamp") or entry.get("createdAt"))
    model = str(entry.get("model") or "").strip()

    tool_calls = 0
    raw_tc = entry.get("toolCalls")
    if isinstance(raw_tc, list):
        tool_calls = len(raw_tc)
    elif isinstance(raw_tc, int) and not isinstance(raw_tc, bool):
        tool_calls = max(0, raw_tc)

    in_tok = 0
    cached_tok = 0
    out_tok = 0
    tokens = entry.get("tokens")
    if isinstance(tokens, dict):
        raw_in = max(0, int(tokens.get("input") or 0))
        raw_out = max(0, int(tokens.get("output") or 0))
        cached = max(0, int(tokens.get("cached") or 0))
        thought = max(0, int(tokens.get("thought") or 0))
        total = max(0, int(tokens.get("total") or 0))
        # Gemini API 的 input 通常已包含 cached；仅当 total 明确包含 thought 时计入 thought
        in_tok = max(raw_in, cached)
        cached_tok = min(in_tok, cached)
        out_tok = raw_out + thought if (thought > 0 and total >= in_tok + raw_out + thought) else raw_out

    if not text and tool_calls == 0 and in_tok == 0 and out_tok == 0:
        return None, model

    return (
        MessageRecord(
            role=role,
            text=text,
            timestamp=ts_iso,
            model=model,
            input_tokens=in_tok,
            cached_input_tokens=cached_tok,
            output_tokens=out_tok,
            tool_calls=tool_calls,
        ),
        model,
    )


def parse_file(path: Path, year: int) -> Tuple[Optional[SessionRecord], List[str]]:
    """解析单个 Gemini CLI 会话文件（支持新版 .jsonl 与旧版 .json）。"""
    warnings: List[str] = []
    messages: List[MessageRecord] = []
    fallback_timestamps: List[Optional[str]] = []
    extra_models: List[str] = []
    session_id = path.stem

    try:
        raw_text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return None, [f"读取 Gemini CLI 日志失败 ({path.name}): {exc}"]

    if path.suffix.lower() == ".jsonl":
        bad_lines = 0
        for raw_line in raw_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                bad_lines += 1
                continue
            if not isinstance(obj, dict):
                continue
            sid = obj.get("sessionId")
            if isinstance(sid, str) and sid.strip():
                session_id = sid.strip()
            ts_iso, _ = parse_timestamp(obj.get("timestamp") or obj.get("createdAt"))
            if ts_iso:
                fallback_timestamps.append(ts_iso)
            msg, model = _parse_gemini_entry(obj)
            if model:
                extra_models.append(model)
            if msg is not None:
                messages.append(msg)
        if bad_lines > 0:
            warnings.append(f"Gemini CLI 日志含 {bad_lines} 行损坏 JSON，已跳过 ({path.name})")
    else:
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            return None, [f"解析 Gemini CLI JSON 失败 ({path.name}): {exc}"]
        if not isinstance(data, dict):
            return None, warnings
        sid = data.get("sessionId")
        if isinstance(sid, str) and sid.strip():
            session_id = sid.strip()
        for k in ("startTime", "lastUpdated", "createdAt", "updatedAt"):
            iso, _ = parse_timestamp(data.get(k))
            if iso:
                fallback_timestamps.append(iso)
        raw_msgs = data.get("messages")
        if isinstance(raw_msgs, list):
            for item in raw_msgs:
                if not isinstance(item, dict):
                    continue
                msg, model = _parse_gemini_entry(item)
                if model:
                    extra_models.append(model)
                if msg is not None:
                    messages.append(msg)

    messages.sort(key=lambda m: m.timestamp or "")
    record = build_session_record(
        session_id=f"gemini-cli-{session_id}",
        source=SOURCE,
        source_label=SOURCE_LABEL,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_timestamps,
        extra_models=extra_models or ["gemini"],
    )
    return record, warnings


def collect_sessions(
    year: int,
    base_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 Gemini CLI 会话目录（跳过 checkpoint 快照以避免双计）。"""
    dirs = list(base_dirs) if base_dirs is not None else default_base_dirs()
    by_session_id: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0
    seen_files = set()

    for root in dirs:
        if not root.exists() or not root.is_dir():
            continue
        for pattern in ("*/chats/session-*.jsonl", "*/chats/session-*.json"):
            for path in sorted(root.glob(pattern)):
                if not path.is_file():
                    continue
                resolved = str(path.resolve())
                if resolved in seen_files:
                    continue
                seen_files.add(resolved)
                files_scanned += 1
                rec, warns = parse_file(path, year=year)
                warnings.extend(warns)
                if rec is not None:
                    prev = by_session_id.get(rec.session_id)
                    if prev is None or (
                        rec.input_tokens + rec.output_tokens,
                        len(rec.messages),
                    ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
                        by_session_id[rec.session_id] = rec

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, files_scanned, warnings
