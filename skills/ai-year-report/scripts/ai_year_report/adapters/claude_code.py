"""Claude Code 本地会话日志适配器（~/.claude/projects/**/*.jsonl）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_year_report.adapters import (
    build_session_record,
    extract_project_name,
    parse_timestamp,
)
from ai_year_report.schema import MessageRecord, SessionRecord

SOURCE = "claude_code"
SOURCE_LABEL = "Claude Code"


def default_base_dirs() -> List[Path]:
    """返回 Claude Code 在 macOS / Linux / Windows 下的默认项目日志目录（含多配置与 XDG 路径）。"""
    candidates: List[Path] = []
    env_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    if env_dir:
        for part in env_dir.split(os.pathsep):
            if part.strip():
                candidates.append(Path(part.strip()).expanduser() / "projects")
    candidates.append(Path.home() / ".claude" / "projects")
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        candidates.append(Path(xdg_config).expanduser() / "claude" / "projects")
    candidates.append(Path.home() / ".config" / "claude" / "projects")

    unique: List[Path] = []
    seen = set()
    for p in candidates:
        key = str(p)
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _decode_project_from_dirname(dirname: str) -> str:
    """当日志缺少 cwd 时，尝试从编码目录名（如 -Users-alice-myproj）提取项目名。"""
    if not dirname or not dirname.startswith("-"):
        return ""
    parts = [p for p in dirname.split("-") if p]
    if len(parts) <= 2 and parts and parts[0].lower() in ("users", "home"):
        return ""
    return parts[-1] if parts else ""


def _extract_user_content(content: Any) -> Tuple[str, bool]:
    """提取用户消息文本，并返回是否为纯 tool_result 响应。"""
    if isinstance(content, str):
        return content.strip(), False
    if not isinstance(content, list):
        return "", False

    texts: List[str] = []
    has_tool_result = False
    for block in content:
        if isinstance(block, str):
            if block.strip():
                texts.append(block.strip())
        elif isinstance(block, dict):
            btype = block.get("type", "")
            if btype == "tool_result":
                has_tool_result = True
            elif btype in ("text", "input_text"):
                t = block.get("text")
                if isinstance(t, str) and t.strip():
                    texts.append(t.strip())

    joined = "\n".join(texts).strip()
    is_pure_tool = has_tool_result and not joined
    return joined, is_pure_tool


def _extract_assistant_content(content: Any) -> Tuple[str, int]:
    """提取助手消息文本与 tool_use 调用次数。"""
    if isinstance(content, str):
        return content.strip(), 0
    if not isinstance(content, list):
        return "", 0

    texts: List[str] = []
    tool_calls = 0
    for block in content:
        if isinstance(block, str):
            if block.strip():
                texts.append(block.strip())
        elif isinstance(block, dict):
            btype = block.get("type", "")
            if btype == "tool_use":
                tool_calls += 1
            elif btype in ("text", "output_text"):
                t = block.get("text")
                if isinstance(t, str) and t.strip():
                    texts.append(t.strip())
    return "\n".join(texts).strip(), tool_calls


def parse_file(path: Path, year: int) -> Tuple[Optional[SessionRecord], List[str]]:
    """流式逐行解析单个 Claude Code JSONL 会话文件。"""
    warnings: List[str] = []
    messages: List[MessageRecord] = []
    fallback_timestamps: List[Optional[str]] = []
    extra_models: List[str] = []

    session_id = path.stem
    cwd = ""
    # 记录已计费的 message.id，防止流式分片重复累加同一响应的 token 用量
    seen_usage_by_msg_id: Dict[str, Tuple[int, int, int]] = {}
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

                sid = obj.get("sessionId")
                if isinstance(sid, str) and sid.strip():
                    session_id = sid.strip()

                if not cwd and isinstance(obj.get("cwd"), str) and obj["cwd"].strip():
                    cwd = obj["cwd"].strip()

                ts_iso, _ = parse_timestamp(obj.get("timestamp"))
                if ts_iso:
                    fallback_timestamps.append(ts_iso)

                entry_type = obj.get("type")
                if entry_type == "user":
                    msg_obj = obj.get("message")
                    content = msg_obj.get("content") if isinstance(msg_obj, dict) else obj.get("content")
                    text, is_pure_tool = _extract_user_content(content)
                    if is_pure_tool:
                        messages.append(
                            MessageRecord(role="tool", text="", timestamp=ts_iso)
                        )
                    elif text:
                        messages.append(
                            MessageRecord(role="user", text=text, timestamp=ts_iso)
                        )

                elif entry_type == "assistant":
                    msg_obj = obj.get("message")
                    if not isinstance(msg_obj, dict):
                        continue
                    model = msg_obj.get("model") or obj.get("requestedModel") or ""
                    if not isinstance(model, str):
                        model = ""
                    if model:
                        extra_models.append(model)

                    text, tool_calls = _extract_assistant_content(msg_obj.get("content"))

                    in_tok = 0
                    cached_tok = 0
                    out_tok = 0
                    usage = msg_obj.get("usage")
                    if isinstance(usage, dict):
                        cur_cached = max(0, int(usage.get("cache_read_input_tokens") or 0))
                        cur_in = (
                            max(0, int(usage.get("input_tokens") or 0))
                            + max(0, int(usage.get("cache_creation_input_tokens") or 0))
                            + cur_cached
                        )
                        cur_out = max(0, int(usage.get("output_tokens") or 0))
                        msg_id = msg_obj.get("id")
                        if isinstance(msg_id, str) and msg_id:
                            prev_in, prev_cached, prev_out = seen_usage_by_msg_id.get(
                                msg_id, (0, 0, 0)
                            )
                            in_tok = max(0, cur_in - prev_in)
                            cached_tok = max(0, cur_cached - prev_cached)
                            out_tok = max(0, cur_out - prev_out)
                            seen_usage_by_msg_id[msg_id] = (
                                max(prev_in, cur_in),
                                max(prev_cached, cur_cached),
                                max(prev_out, cur_out),
                            )
                        else:
                            in_tok = cur_in
                            cached_tok = cur_cached
                            out_tok = cur_out

                    if text or tool_calls > 0 or in_tok > 0 or out_tok > 0:
                        messages.append(
                            MessageRecord(
                                role="assistant",
                                text=text,
                                timestamp=ts_iso,
                                model=model,
                                input_tokens=in_tok,
                                cached_input_tokens=cached_tok,
                                output_tokens=out_tok,
                                tool_calls=tool_calls,
                            )
                        )
    except OSError as exc:
        warnings.append(f"读取 Claude Code 日志失败 ({path.name}): {exc}")
        return None, warnings

    if bad_json_count > 0:
        warnings.append(f"Claude Code 日志含 {bad_json_count} 行损坏 JSON，已跳过 ({path.name})")

    project_raw = extract_project_name(cwd) if cwd else _decode_project_from_dirname(path.parent.name)

    # subagents 子代理日志与主会话共享 sessionId，拆分为独立子 ID 以保留其真实算力消耗
    if path.parent.name == "subagents":
        session_id = f"{session_id}::subagent::{path.stem}"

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
    """扫描 Claude Code 日志目录并收集目标年份的会话记录。"""
    dirs = list(base_dirs) if base_dirs is not None else default_base_dirs()
    by_session_id: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0
    seen_files = set()

    for root in dirs:
        if not root.exists() or not root.is_dir():
            continue
        for path in sorted(root.rglob("*.jsonl")):
            if not path.is_file():
                continue
            # 跳过工作流 journal.jsonl 等非对话日志
            if path.name == "journal.jsonl":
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
