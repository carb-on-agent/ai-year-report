"""Codex CLI 本地会话日志适配器（~/.codex/sessions/**/*.jsonl）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from ai_wrapped.adapters import (
    build_session_record,
    extract_project_name,
    parse_timestamp,
)
from ai_wrapped.schema import MessageRecord, SessionRecord

SOURCE = "codex"
SOURCE_LABEL = "Codex CLI"

_TOOL_CALL_PAYLOAD_TYPES = frozenset(
    {
        "function_call",
        "custom_tool_call",
        "local_shell_call",
        "web_search_call",
        "mcp_tool_call",
    }
)

_BOILERPLATE_PREFIXES = (
    "<environment_context>",
    "<agents.md",
    "# agents.md",
    "<instructions>",
    "<permissions instructions>",
    "<collaboration_mode>",
    "<turn_aborted>",
    "<user_instructions>",
)


def default_base_dirs() -> List[Path]:
    """返回 Codex CLI 在 macOS / Linux / Windows 下的默认会话日志目录。"""
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    candidates = [
        codex_home / "sessions",
        codex_home / "archived_sessions",
    ]
    return candidates


def _uncached_input_tokens(usage: Any) -> int:
    """计算 Codex 净增（非 prompt cache 命中）输入 token，与 Claude/Antigravity 口径保持一致。

    OpenAI/Codex 的 input_tokens 包含 cached_input_tokens（多轮工具调用时可达 95%+ 缓存重复读取），
    扣除 cached_input_tokens 后避免账单与总 token 虚高。
    """
    if not isinstance(usage, dict):
        return 0
    raw_in = max(0, int(usage.get("input_tokens") or 0))
    cached_in = max(0, int(usage.get("cached_input_tokens") or 0))
    return max(0, raw_in - cached_in)


def _is_boilerplate_user_block(text: str) -> bool:
    """过滤 Codex 注入在 user content 中的系统环境上下文块。"""
    stripped = text.strip().lower()
    if not stripped:
        return True
    return any(stripped.startswith(prefix) for prefix in _BOILERPLATE_PREFIXES)


def _extract_codex_text(content: Any, *, filter_boilerplate: bool = False) -> str:
    """从 Codex response_item.payload.content 提取可读文本。"""
    if isinstance(content, str):
        if filter_boilerplate and _is_boilerplate_user_block(content):
            return ""
        return content.strip()
    if not isinstance(content, list):
        return ""

    parts: List[str] = []
    for block in content:
        if isinstance(block, str):
            text = block.strip()
        elif isinstance(block, dict):
            btype = block.get("type", "")
            if btype in ("input_text", "output_text", "text", ""):
                raw = block.get("text")
                text = raw.strip() if isinstance(raw, str) else ""
            else:
                text = ""
        else:
            text = ""

        if not text:
            continue
        if filter_boilerplate and _is_boilerplate_user_block(text):
            continue
        parts.append(text)
    return "\n".join(parts).strip()


def parse_file(path: Path, year: int) -> Tuple[Optional[SessionRecord], List[str]]:
    """流式逐行解析单个 Codex CLI JSONL 会话文件。"""
    warnings: List[str] = []
    response_messages: List[MessageRecord] = []
    event_user_messages: List[MessageRecord] = []
    event_assistant_messages: List[MessageRecord] = []
    fallback_timestamps: List[Optional[str]] = []
    extra_models: List[str] = []

    session_id = path.stem
    cwd = ""
    current_model = ""
    tool_calls_total = 0

    # Token 统计采用三层优先级，防止重复计费：
    # 1) event_msg:token_count.info.total_token_usage（会话累计最大值）
    # 2) token_usage_record.payload.usage（逐响应累加）
    # 3) event_msg:token_count.info.last_token_usage（逐轮累加）
    max_total_in = 0
    max_total_out = 0
    has_total_usage = False

    record_in = 0
    record_out = 0
    has_record_usage = False

    last_in_sum = 0
    last_out_sum = 0
    has_last_usage = False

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

                ts_iso, _ = parse_timestamp(obj.get("timestamp"))
                if ts_iso:
                    fallback_timestamps.append(ts_iso)

                entry_type = obj.get("type")
                payload = obj.get("payload")
                if not isinstance(payload, dict):
                    payload = {}

                if entry_type == "session_meta":
                    sid = payload.get("id") or payload.get("session_id")
                    if isinstance(sid, str) and sid.strip():
                        session_id = sid.strip()
                    if isinstance(payload.get("cwd"), str) and payload["cwd"].strip():
                        cwd = payload["cwd"].strip()
                    meta_ts, _ = parse_timestamp(payload.get("timestamp"))
                    if meta_ts:
                        fallback_timestamps.append(meta_ts)
                    base_inst = payload.get("base_instructions")
                    if isinstance(base_inst, dict):
                        prov = base_inst.get("provenance")
                        if isinstance(prov, dict) and isinstance(prov.get("model"), str):
                            if not current_model:
                                current_model = prov["model"].strip()
                            extra_models.append(prov["model"].strip())

                elif entry_type == "turn_context":
                    m = payload.get("model")
                    if isinstance(m, str) and m.strip():
                        current_model = m.strip()
                        extra_models.append(current_model)
                    if not cwd and isinstance(payload.get("cwd"), str) and payload["cwd"].strip():
                        cwd = payload["cwd"].strip()

                elif entry_type == "token_usage_record":
                    usage = payload.get("usage")
                    if isinstance(usage, dict):
                        has_record_usage = True
                        record_in += _uncached_input_tokens(usage)
                        record_out += max(0, int(usage.get("output_tokens") or 0))

                elif entry_type == "event_msg":
                    ev_type = payload.get("type")
                    if ev_type == "thread_settings_applied":
                        ts_cfg = payload.get("thread_settings")
                        if isinstance(ts_cfg, dict):
                            m = ts_cfg.get("model")
                            if isinstance(m, str) and m.strip():
                                current_model = m.strip()
                                extra_models.append(current_model)
                            if not cwd and isinstance(ts_cfg.get("cwd"), str) and ts_cfg["cwd"].strip():
                                cwd = ts_cfg["cwd"].strip()

                    elif ev_type == "token_count":
                        info = payload.get("info")
                        if isinstance(info, dict):
                            tot = info.get("total_token_usage")
                            if isinstance(tot, dict):
                                has_total_usage = True
                                max_total_in = max(max_total_in, _uncached_input_tokens(tot))
                                max_total_out = max(max_total_out, int(tot.get("output_tokens") or 0))
                            last = info.get("last_token_usage")
                            if isinstance(last, dict):
                                has_last_usage = True
                                last_in_sum += _uncached_input_tokens(last)
                                last_out_sum += max(0, int(last.get("output_tokens") or 0))

                    elif ev_type == "user_message":
                        raw_msg = payload.get("message") or payload.get("text") or ""
                        if isinstance(raw_msg, str) and raw_msg.strip():
                            event_user_messages.append(
                                MessageRecord(role="user", text=raw_msg.strip(), timestamp=ts_iso)
                            )

                    elif ev_type == "agent_message":
                        raw_msg = payload.get("message") or payload.get("text") or ""
                        if isinstance(raw_msg, str) and raw_msg.strip():
                            event_assistant_messages.append(
                                MessageRecord(
                                    role="assistant",
                                    text=raw_msg.strip(),
                                    timestamp=ts_iso,
                                    model=current_model,
                                )
                            )

                elif entry_type == "response_item":
                    p_type = payload.get("type")
                    if p_type == "message":
                        role = payload.get("role", "")
                        if role == "user":
                            text = _extract_codex_text(
                                payload.get("content"), filter_boilerplate=True
                            )
                            if text:
                                response_messages.append(
                                    MessageRecord(role="user", text=text, timestamp=ts_iso)
                                )
                        elif role == "assistant":
                            text = _extract_codex_text(payload.get("content"))
                            if text:
                                response_messages.append(
                                    MessageRecord(
                                        role="assistant",
                                        text=text,
                                        timestamp=ts_iso,
                                        model=current_model,
                                    )
                                )
                    elif p_type in _TOOL_CALL_PAYLOAD_TYPES:
                        tool_calls_total += 1
    except OSError as exc:
        warnings.append(f"读取 Codex 日志失败 ({path.name}): {exc}")
        return None, warnings

    if bad_json_count > 0:
        warnings.append(f"Codex 日志含 {bad_json_count} 行损坏 JSON，已跳过 ({path.name})")

    # 若 response_item 已记录对应角色消息，则优先采用 response_item，避免与 event_msg 重复
    has_resp_user = any(m.role == "user" for m in response_messages)
    has_resp_asst = any(m.role == "assistant" for m in response_messages)
    messages = list(response_messages)
    if not has_resp_user and event_user_messages:
        messages.extend(event_user_messages)
    if not has_resp_asst and event_assistant_messages:
        messages.extend(event_assistant_messages)
    messages.sort(key=lambda m: m.timestamp or "")

    if has_total_usage:
        in_override, out_override = max_total_in, max_total_out
    elif has_record_usage:
        in_override, out_override = record_in, record_out
    elif has_last_usage:
        in_override, out_override = last_in_sum, last_out_sum
    else:
        in_override, out_override = None, None

    record = build_session_record(
        session_id=session_id,
        source=SOURCE,
        source_label=SOURCE_LABEL,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_timestamps,
        extra_models=extra_models,
        project_raw=extract_project_name(cwd),
        input_tokens_override=in_override,
        output_tokens_override=out_override,
        tool_calls_override=tool_calls_total,
    )
    return record, warnings


def collect_sessions(
    year: int,
    base_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 Codex CLI 日志目录并收集目标年份的会话记录。"""
    dirs = list(base_dirs) if base_dirs is not None else default_base_dirs()
    sessions: List[SessionRecord] = []
    warnings: List[str] = []
    files_scanned = 0
    seen_files = set()

    for root in dirs:
        if not root.exists() or not root.is_dir():
            continue
        for path in sorted(root.rglob("*.jsonl")):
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
                sessions.append(record)

    return sessions, files_scanned, warnings
