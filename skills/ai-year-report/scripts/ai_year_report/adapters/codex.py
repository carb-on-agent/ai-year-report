"""Codex CLI 本地会话日志适配器（~/.codex/sessions 与 archived_sessions 下的 .jsonl / .jsonl.zst）。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from ai_year_report.adapters import (
    build_session_record,
    extract_project_name,
    parse_timestamp,
)
from ai_year_report.schema import MessageRecord, SessionRecord

SOURCE = "codex"
SOURCE_LABEL = "Codex CLI"

_ROLLOUT_YEAR_RE = re.compile(r"^rollout-(\d{4})-")

# 白名单行首过滤：仅对实际需要提取信息的日志行调用 json.loads，其余大块输出直接 O(1) 跳过
_TOOL_CALL_HEAD_MARKERS = (
    b'"type":"function_call"',
    b'"type": "function_call"',
    b'"type":"custom_tool_call"',
    b'"type": "custom_tool_call"',
    b'"type":"local_shell_call"',
    b'"type": "local_shell_call"',
    b'"type":"web_search_call"',
    b'"type": "web_search_call"',
    b'"type":"mcp_tool_call"',
    b'"type": "mcp_tool_call"',
)
_PARSE_HEAD_MARKERS = (
    b'"session_meta"',
    b'"turn_context"',
    b'"token_usage_record"',
    b'"token_count"',
    b'"thread_settings_applied"',
    b'"user_message"',
    b'"agent_message"',
    b'"type":"message"',
    b'"type": "message"',
)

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
    "agents.md instructions",
    "<instructions>",
    "<permissions instructions>",
    "<collaboration_mode>",
    "<turn_aborted>",
    "<user_instructions>",
    "<codex_internal_context",
    "<external_codex_",
    "<heartbeat>",
    "<send_user_message_question_reply>",
    "<guardian_tool_descriptions>",
    "<oai-mem-citation>",
    "<skill>",
    "the following is the codex agent history",
    ">>> transcript delta start",
)

_BOILERPLATE_SUBSTRINGS = (
    "<guardian_tool_descriptions>",
    "<oai-mem-citation>",
    "<rollout_ids>",
    "<citation_entries>",
    "# agents.md instructions",
)

# Codex 内部自动派生的非用户对话后台子会话（安全审批、记忆整理、标题摘要等）
_INTERNAL_SUBAGENT_KINDS = frozenset(
    {"guardian", "memory_consolidation", "memory", "compact", "title", "summary", "review"}
)

# 在不调用完整 json.loads 的前提下，快速提取 total_token_usage 中的三个整数字段
_TOTAL_USAGE_BLOCK_RE = re.compile(rb'"total_token_usage"\s*:\s*\{([^}]*)\}')
_INT_FIELD_IN_RE = re.compile(rb'"input_tokens"\s*:\s*(\d+)')
_INT_FIELD_CACHED_RE = re.compile(rb'"cached_input_tokens"\s*:\s*(\d+)')
_INT_FIELD_OUT_RE = re.compile(rb'"output_tokens"\s*:\s*(\d+)')
_TS_FIELD_RE = re.compile(rb'"timestamp"\s*:\s*"([^"]+)"')


class _ZstdUnavailableError(RuntimeError):
    """当前环境既无 Python compression.zstd / zstandard 也无 zstd 命令行工具。"""


def _iter_raw_lines(path: Path, zstd_bin: Optional[str] = None) -> Iterator[bytes]:
    """流式逐行读取 .jsonl 或 .jsonl.zst 原始字节行。"""
    if path.suffix != ".zst":
        with path.open("rb") as fh:
            yield from fh
        return

    try:
        from compression import zstd as stdlib_zstd  # type: ignore[import-not-found]
    except ImportError:
        stdlib_zstd = None

    if stdlib_zstd is not None:
        with stdlib_zstd.open(path, "rb") as fh:
            yield from fh
        return

    cmd_bin = zstd_bin if zstd_bin is not None else shutil.which("zstd")
    if cmd_bin:
        proc = subprocess.Popen(
            [cmd_bin, "-dc", "--", str(path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        assert proc.stdout is not None
        try:
            yield from proc.stdout
        finally:
            proc.stdout.close()
            proc.wait()
        return

    try:
        import zstandard  # type: ignore[import-not-found]
    except ImportError as exc:
        raise _ZstdUnavailableError("missing zstd") from exc

    with path.open("rb") as fh:
        with zstandard.ZstdDecompressor().stream_reader(fh) as reader:
            buf = b""
            while True:
                chunk = reader.read(65536)
                if not chunk:
                    if buf:
                        yield buf
                    break
                buf += chunk
                parts = buf.split(b"\n")
                buf = parts.pop()
                for part in parts:
                    yield part


def default_base_dirs() -> List[Path]:
    """返回 Codex CLI 在 macOS / Linux / Windows 下的默认会话日志目录。"""
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).expanduser()
    candidates = [
        codex_home / "sessions",
        codex_home / "archived_sessions",
    ]
    return candidates


def _extract_usage_tokens(usage: Any) -> Tuple[int, int, int]:
    """提取 Codex (total_input, cached_input, output) 三个 token 字段。

    OpenAI/Codex 的 input_tokens 已包含 cached_input_tokens（与 Codex state_*.sqlite
    的 tokens_used 口径一致），同时独立保留 cached_input_tokens 供阶梯成本估算使用。
    """
    if not isinstance(usage, dict):
        return 0, 0, 0
    raw_in = max(0, int(usage.get("input_tokens") or 0))
    cached_in = min(raw_in, max(0, int(usage.get("cached_input_tokens") or 0)))
    out_tok = max(0, int(usage.get("output_tokens") or 0))
    return raw_in, cached_in, out_tok


def _is_boilerplate_user_block(text: str) -> bool:
    """过滤 Codex 注入在 user content 中的系统环境上下文、内部协议与机器 JSON 块。"""
    stripped = text.strip()
    if not stripped:
        return True
    lower = stripped.lower()
    if any(lower.startswith(prefix) for prefix in _BOILERPLATE_PREFIXES):
        return True
    if any(marker in lower for marker in _BOILERPLATE_SUBSTRINGS):
        return True
    if len(stripped) >= 60 and (
        (stripped.startswith("{") and stripped.endswith("}"))
        or (stripped.startswith("[") and stripped.endswith("]"))
    ):
        if '":' in stripped or '": ' in stripped:
            return True
    return False


def _is_internal_subagent_source(source_val: Any) -> bool:
    """判断 session_meta.payload.source 是否属于 Codex 平台内部隐形后台任务。"""
    if not isinstance(source_val, dict):
        return False
    subagent = source_val.get("subagent")
    if isinstance(subagent, str):
        return subagent.strip().lower() in _INTERNAL_SUBAGENT_KINDS
    if isinstance(subagent, dict):
        other = subagent.get("other")
        if isinstance(other, str) and other.strip().lower() in _INTERNAL_SUBAGENT_KINDS:
            return True
    return False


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


def parse_file(
    path: Path, year: int, zstd_bin: Optional[str] = None
) -> Tuple[Optional[SessionRecord], List[str]]:
    """流式逐行解析单个 Codex CLI .jsonl 或 .jsonl.zst 会话文件。"""
    warnings: List[str] = []
    response_messages: List[MessageRecord] = []
    event_user_messages: List[MessageRecord] = []
    event_assistant_messages: List[MessageRecord] = []
    fallback_timestamps: List[Optional[str]] = []
    extra_models: List[str] = []

    session_id = path.name.removesuffix(".jsonl.zst").removesuffix(".jsonl")
    cwd = ""
    current_model = ""
    tool_calls_total = 0

    # Token 统计采用三层优先级，防止重复计费：
    # 1) event_msg:token_count.info.total_token_usage（当年累计增量）
    # 2) token_usage_record.payload.usage（逐响应累加）
    # 3) event_msg:token_count.info.last_token_usage（逐轮累加）
    prior_total: Optional[Tuple[int, int, int]] = None
    year_total: Optional[Tuple[int, int, int]] = None
    inferred_baseline: Optional[Tuple[int, int, int]] = None
    first_snapshot_has_last = False
    rollout_year = _ROLLOUT_YEAR_RE.match(path.name)
    saw_prior_year = rollout_year is not None and int(rollout_year.group(1)) < year
    prior_usage_gap = False
    prior_snapshot_ts = None

    record_in = 0
    record_cached = 0
    record_out = 0
    has_record_usage = False

    last_in_sum = 0
    last_cached_sum = 0
    last_out_sum = 0
    has_last_usage = False

    def collect_total(
        usage: Tuple[int, int, int],
        event_year: int,
        timestamp: Optional[str],
        last_usage: Optional[Tuple[int, int, int]] = None,
    ) -> None:
        nonlocal prior_total, prior_usage_gap, prior_snapshot_ts
        nonlocal year_total, inferred_baseline, first_snapshot_has_last
        if event_year < year:
            peak = tuple(map(max, prior_total or (0, 0, 0), usage))
            if peak != prior_total:
                prior_usage_gap = False
                prior_snapshot_ts = timestamp
            prior_total = peak
        elif event_year == year:
            if year_total is None:
                # 年初累计可能含旧用量。只从首个快照扣除已知的当年用量，
                # 两种逐轮来源可能重复，取较大值而不相加。
                last = last_usage or (0, 0, 0)
                known = (
                    max(record_in, last_in_sum + last[0]),
                    max(record_cached, last_cached_sum + last[1]),
                    max(record_out, last_out_sum + last[2]),
                )
                inferred_baseline = tuple(max(0, total - delta) for total, delta in zip(usage, known))
                first_snapshot_has_last = last_usage is not None
            year_total = tuple(map(max, year_total or (0, 0, 0), usage))

    bad_json_count = 0
    current_year = year

    try:
        for raw_line in _iter_raw_lines(path, zstd_bin=zstd_bin):
            line = raw_line.strip()
            if not line:
                continue
            head = line[:240]
            # 工具参数可能很大，常见格式只需读取行首的时间戳。
            is_tool = b'"response_item"' in head and any(m in head for m in _TOOL_CALL_HEAD_MARKERS)
            if is_tool:
                ts_m = _TS_FIELD_RE.search(head)
                if ts_m:
                    _, event_year = parse_timestamp(ts_m.group(1).decode("ascii", errors="ignore"))
                    current_year = event_year or current_year
                    saw_prior_year |= current_year < year
                    if current_year == year:
                        tool_calls_total += 1
                    continue
            if not is_tool and not any(m in head for m in _PARSE_HEAD_MARKERS):
                continue
            if b'"role":"developer"' in head or b'"role": "developer"' in head:
                continue
            # 含 total_token_usage 的 token_count 用正则极速逐条取最大值，防中途 reset 或末行损坏少算
            if b'"token_count"' in head:
                if b'"info":null' in head or b'"info": null' in head:
                    continue
                tot_match = _TOTAL_USAGE_BLOCK_RE.search(line)
                if tot_match is not None:
                    block = tot_match.group(1)
                    in_m = _INT_FIELD_IN_RE.search(block)
                    out_m = _INT_FIELD_OUT_RE.search(block)
                    if in_m is not None or out_m is not None:
                        cached_m = _INT_FIELD_CACHED_RE.search(block)
                        u_in = int(in_m.group(1)) if in_m else 0
                        u_cached = min(u_in, int(cached_m.group(1))) if cached_m else 0
                        u_out = int(out_m.group(1)) if out_m else 0
                        ts_m = _TS_FIELD_RE.search(head)
                        if ts_m:
                            ts_iso_fast, event_year = parse_timestamp(ts_m.group(1).decode("ascii", errors="ignore"))
                            current_year = event_year or current_year
                            saw_prior_year |= current_year < year
                            # 首个当年快照需要一并读取同条记录中的逐轮用量。
                            if current_year != year or year_total is not None:
                                if ts_iso_fast:
                                    fallback_timestamps.append(ts_iso_fast)
                                collect_total((u_in, u_cached, u_out), current_year, ts_iso_fast)
                                continue
            try:
                obj = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                bad_json_count += 1
                continue
            if not isinstance(obj, dict):
                continue

            ts_iso, event_year = parse_timestamp(obj.get("timestamp"))
            current_year = event_year or current_year
            saw_prior_year |= current_year < year
            if ts_iso:
                fallback_timestamps.append(ts_iso)

            entry_type = obj.get("type")
            payload = obj.get("payload")
            if not isinstance(payload, dict):
                payload = {}

            if entry_type == "session_meta":
                if _is_internal_subagent_source(payload.get("source")):
                    return None, warnings
                sid = payload.get("id") or payload.get("session_id")
                if isinstance(sid, str) and sid.strip():
                    session_id = sid.strip()
                if isinstance(payload.get("cwd"), str) and payload["cwd"].strip():
                    cwd = payload["cwd"].strip()
                meta_ts, meta_year = parse_timestamp(payload.get("timestamp"))
                current_year = event_year or meta_year or current_year
                saw_prior_year |= meta_year is not None and meta_year < year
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
                    if current_year == year:
                        has_record_usage = True
                        u_in, u_cached, u_out = _extract_usage_tokens(usage)
                        record_in += u_in
                        record_cached += u_cached
                        record_out += u_out
                    elif current_year < year and (ts_iso is None or ts_iso != prior_snapshot_ts):
                        prior_usage_gap = True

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
                        last = info.get("last_token_usage")
                        last_usage = _extract_usage_tokens(last) if current_year == year and isinstance(last, dict) else None
                        if isinstance(tot, dict):
                            collect_total(_extract_usage_tokens(tot), current_year, ts_iso, last_usage)
                        elif current_year < year and isinstance(last, dict):
                            prior_usage_gap = True
                        if last_usage is not None:
                            has_last_usage = True
                            u_in, u_cached, u_out = last_usage
                            last_in_sum += u_in
                            last_cached_sum += u_cached
                            last_out_sum += u_out

                elif ev_type == "user_message":
                    raw_msg = payload.get("message") or payload.get("text") or ""
                    if isinstance(raw_msg, str) and raw_msg.strip():
                        if not _is_boilerplate_user_block(raw_msg):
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
                elif p_type in _TOOL_CALL_PAYLOAD_TYPES and current_year == year:
                    tool_calls_total += 1
    except _ZstdUnavailableError:
        raise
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

    if year_total is not None:
        baseline = prior_total or (0, 0, 0)
        if saw_prior_year and (prior_total is None or prior_usage_gap):
            baseline = inferred_baseline or baseline
            if not first_snapshot_has_last:
                warnings.append(f"Codex 日志缺少年初 Token 基线，仅计入可确认的当年用量 ({path.name})")
        in_override, cached_override, out_override = (
            max(0, total - prior) for total, prior in zip(year_total, baseline)
        )
    elif has_record_usage:
        in_override, cached_override, out_override = record_in, record_cached, record_out
    elif has_last_usage:
        in_override, cached_override, out_override = last_in_sum, last_cached_sum, last_out_sum
    else:
        in_override, cached_override, out_override = None, None, None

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
        cached_input_tokens_override=cached_override,
        output_tokens_override=out_override,
        tool_calls_override=tool_calls_total,
    )
    return record, warnings


def _should_scan_rollout(path: Path, year: int) -> bool:
    """按 rollout 文件名年份做无损前置过滤（保留当年及前一年以兼容跨年会话）。"""
    m = _ROLLOUT_YEAR_RE.match(path.name)
    if not m:
        return True
    file_year = int(m.group(1))
    return file_year in (year, year - 1)


def collect_sessions(
    year: int,
    base_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 Codex CLI 日志目录（含 .jsonl 与 .jsonl.zst）并收集目标年份的会话记录。"""
    dirs = list(base_dirs) if base_dirs is not None else default_base_dirs()
    candidate_files: List[Path] = []
    seen_files = set()

    for root in dirs:
        if not root.exists() or not root.is_dir():
            continue
        for pattern in ("*.jsonl", "*.jsonl.zst"):
            for path in sorted(root.rglob(pattern)):
                if not path.is_file():
                    continue
                resolved = str(path.resolve())
                if resolved in seen_files:
                    continue
                seen_files.add(resolved)
                if _should_scan_rollout(path, year):
                    candidate_files.append(path)

    zstd_bin = shutil.which("zstd")
    warnings: List[str] = []
    skipped_zst = 0
    by_session_id: Dict[str, SessionRecord] = {}

    def _run_one(p: Path) -> Tuple[Optional[SessionRecord], List[str], bool]:
        try:
            rec, warns = parse_file(p, year=year, zstd_bin=zstd_bin)
            return rec, warns, False
        except _ZstdUnavailableError:
            return None, [], True

    total_candidates = len(candidate_files)
    show_progress = total_candidates >= 50
    if show_progress:
        print(
            f"[ai-year-report] 正在扫描 Codex CLI（共 {total_candidates} 个日志）...",
            file=sys.stderr,
            flush=True,
        )

    if total_candidates > 16:
        workers = min(8, os.cpu_count() or 4)
        results = []
        last_tick = time.monotonic()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for idx, item in enumerate(pool.map(_run_one, candidate_files), start=1):
                results.append(item)
                if show_progress and (idx == total_candidates or time.monotonic() - last_tick >= 2.0):
                    pct = int(idx * 100 / total_candidates)
                    print(
                        f"[ai-year-report] Codex CLI 进度：{idx}/{total_candidates} ({pct}%)",
                        file=sys.stderr,
                        flush=True,
                    )
                    last_tick = time.monotonic()
    else:
        results = [_run_one(p) for p in candidate_files]

    for record, file_warnings, zst_missing in results:
        if zst_missing:
            skipped_zst += 1
            continue
        warnings.extend(file_warnings)
        if record is None:
            continue
        prev = by_session_id.get(record.session_id)
        if prev is None or (
            record.input_tokens + record.output_tokens,
            len(record.messages),
        ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
            by_session_id[record.session_id] = record

    if skipped_zst > 0:
        warnings.append(
            f"跳过 {skipped_zst} 个 Codex .jsonl.zst 压缩历史日志（未检测到 zstd；macOS 可运行 brew install zstd，Windows 可运行 winget install facebook.zstd，或升级 Python 3.14+）"
        )

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, len(candidate_files), warnings
