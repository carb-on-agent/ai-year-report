"""Antigravity 本地会话日志适配器（~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl）。"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import List, Optional, Sequence, Tuple

from ai_year_report.adapters import (
    build_session_record,
    extract_project_name,
    parse_timestamp,
)
from ai_year_report.schema import MessageRecord, SessionRecord

SOURCE = "antigravity"
SOURCE_LABEL = "Antigravity"

_USER_REQUEST_RE = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.DOTALL)
_STRIP_BLOCK_PATTERNS = (
    re.compile(r"<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>", re.DOTALL),
    re.compile(r"<USER_SETTINGS_CHANGE>.*?</USER_SETTINGS_CHANGE>", re.DOTALL),
    re.compile(
        r"(?:The following is a <SYSTEM_MESSAGE>[^\n]*\n+)?<SYSTEM_MESSAGE>.*?</SYSTEM_MESSAGE>",
        re.DOTALL,
    ),
)


def _clean_user_input(raw: str) -> str:
    """清洗 Antigravity USER_INPUT，仅保留真实用户提问正文。"""
    if not raw or not isinstance(raw, str):
        return ""
    # 若包含 <USER_REQUEST>...</USER_REQUEST>，仅提取其中的真实用户正文
    req_matches = _USER_REQUEST_RE.findall(raw)
    text = "\n".join(m.strip() for m in req_matches if m.strip()) if req_matches else raw
    for pat in _STRIP_BLOCK_PATTERNS:
        text = pat.sub("", text)
    return text.strip()


def default_base_dirs() -> List[Path]:
    """返回 Antigravity 在 macOS / Linux / Windows 下的默认 brain 目录（覆盖 CLI / App / IDE）。"""
    home = Path.home()
    return [
        home / ".gemini" / "antigravity-cli" / "brain",
        home / ".gemini" / "antigravity" / "brain",
        home / ".gemini" / "antigravity-ide" / "brain",
    ]


def _derive_session_id(path: Path) -> str:
    """从 transcript.jsonl 路径推断 conversation UUID。"""
    # 典型路径: <brain>/<conv-uuid>/.system_generated/logs/transcript.jsonl
    parts = path.parts
    if len(parts) >= 4 and parts[-3] == ".system_generated" and parts[-2] == "logs":
        return parts[-4]
    return path.parent.name or path.stem


def parse_file(path: Path, year: int) -> Tuple[Optional[SessionRecord], List[str]]:
    """流式逐行解析单个 Antigravity transcript.jsonl 文件。"""
    warnings: List[str] = []
    messages: List[MessageRecord] = []
    fallback_timestamps: List[Optional[str]] = []
    extra_models: List[str] = []

    session_id = _derive_session_id(path)
    project_raw = ""
    bad_json_count = 0

    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    bad_json_count += 1
                    continue
                if not isinstance(obj, dict):
                    continue

                ts_iso, _ = parse_timestamp(obj.get("created_at") or obj.get("timestamp"))
                if ts_iso:
                    fallback_timestamps.append(ts_iso)

                if not project_raw:
                    cwd = obj.get("cwd") or obj.get("workspace")
                    if isinstance(cwd, str) and cwd.strip():
                        project_raw = extract_project_name(cwd)

                step_type = str(obj.get("type") or "").upper()
                if step_type == "USER_INPUT":
                    content = obj.get("content")
                    text = _clean_user_input(content) if isinstance(content, str) else ""
                    if text:
                        messages.append(
                            MessageRecord(role="user", text=text, timestamp=ts_iso)
                        )

                elif step_type == "PLANNER_RESPONSE":
                    raw_text = obj.get("content") or obj.get("response") or ""
                    text = raw_text.strip() if isinstance(raw_text, str) else ""
                    model = obj.get("model") or ""
                    if not isinstance(model, str):
                        model = ""
                    if model:
                        extra_models.append(model)

                    uncached_in = max(0, int(obj.get("input_tokens") or 0))
                    cached_in = max(0, int(obj.get("cache_read_tokens") or 0))
                    in_tok = uncached_in + cached_in
                    out_tok = max(0, int(obj.get("output_tokens") or 0))

                    tc = obj.get("tool_calls")
                    if isinstance(tc, list):
                        tool_calls = len(tc)
                    elif isinstance(tc, int) and not isinstance(tc, bool):
                        tool_calls = max(0, tc)
                    else:
                        tool_calls = 0

                    if text or tool_calls > 0 or in_tok > 0 or out_tok > 0:
                        messages.append(
                            MessageRecord(
                                role="assistant",
                                text=text,
                                timestamp=ts_iso,
                                model=model,
                                input_tokens=in_tok,
                                cached_input_tokens=cached_in,
                                output_tokens=out_tok,
                                tool_calls=tool_calls,
                            )
                        )
    except OSError as exc:
        warnings.append(f"读取 Antigravity 日志失败 ({path.name}): {exc}")
        return None, warnings

    if bad_json_count > 0:
        warnings.append(f"Antigravity 日志含 {bad_json_count} 行损坏 JSON，已跳过 ({session_id})")

    record = build_session_record(
        session_id=session_id,
        source=SOURCE,
        source_label=SOURCE_LABEL,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_timestamps,
        extra_models=extra_models,
        project_raw=project_raw,
    )
    return record, warnings


def collect_sessions(
    year: int,
    base_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 Antigravity brain 目录并收集目标年份的会话记录。"""
    dirs = list(base_dirs) if base_dirs is not None else default_base_dirs()
    by_session_id: dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0
    seen_files = set()

    for root in dirs:
        if not root.exists() or not root.is_dir():
            continue
        for path in sorted(root.glob("*/.system_generated/logs/transcript.jsonl")):
            if not path.is_file():
                continue
            resolved = str(path.resolve())
            if resolved in seen_files:
                continue
            seen_files.add(resolved)
            files_scanned += 1

            record, file_warnings = parse_file(path, year=year)
            warnings.extend(file_warnings)
            if record is not None:
                prev = by_session_id.get(record.session_id)
                if prev is None or (
                    record.input_tokens + record.output_tokens,
                    len(record.messages),
                ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
                    by_session_id[record.session_id] = record

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, files_scanned, warnings
