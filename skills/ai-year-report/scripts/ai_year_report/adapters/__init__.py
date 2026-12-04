"""数据源适配器统一入口与公共解析辅助函数（纯 Python 3.9+ 标准库）。"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ai_year_report.schema import MessageRecord, SessionRecord, normalize_model_family

BUILTIN_SOURCES = (
    "claude_code",
    "codex",
    "antigravity",
    "cursor",
    "opencode",
    "gemini_cli",
    "cline_family",
    "kiro",
    "deepseek_harness",
    "copilot_chat",
    "copilot_cli",
    "continue_dev",
    "goose",
    "qwen_code",
    "pi_agent",
    "amp",
    "lm_studio",
    "zed",
    "aider",
    "trae",
)

_HOME_DIR_PATTERNS = (
    re.compile(r"^/Users/[^/]+/?$"),
    re.compile(r"^/home/[^/]+/?$"),
    re.compile(r"^[A-Za-z]:[/\\]Users[/\\][^/\\]+[/\\]?$"),
)


_ISO_FRAC_RE = re.compile(r"\.(\d+)")


def _parse_iso_to_local_dt(raw: str) -> Optional[datetime]:
    """兼容 Python 3.9+ 解析 ISO-8601 字符串，并将带时区时间戳转换为本地时区。"""
    normalized = raw.strip()
    if not normalized:
        return None
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    # Python 3.9/3.10 fromisoformat 仅接受 3 位或 6 位小数秒，统一归一化为 6 位微秒
    normalized = _ISO_FRAC_RE.sub(lambda m: "." + m.group(1).ljust(6, "0")[:6], normalized)
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone()
    return dt


def parse_timestamp(value: Any) -> Tuple[Optional[str], Optional[int]]:
    """将 ISO-8601 字符串或 Unix 时间戳归一化为 (ISO-8601 字符串, 本地时区年份)。

    解析失败时返回 (None, None)，不抛异常。
    """
    if value is None or isinstance(value, bool):
        return None, None

    if isinstance(value, (int, float)):
        ts = float(value)
        if ts <= 0:
            return None, None
        # 大于 1e11 视为毫秒级时间戳
        if ts > 1e11:
            ts /= 1000.0
        try:
            dt_utc = datetime.fromtimestamp(ts, tz=timezone.utc)
            local_year = dt_utc.astimezone().year
            return dt_utc.isoformat().replace("+00:00", "Z"), local_year
        except (OverflowError, OSError, ValueError):
            return None, None

    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None, None
        # 纯数字字符串按 Unix 时间戳处理
        if re.fullmatch(r"\d+(\.\d+)?", raw):
            return parse_timestamp(float(raw))
        dt = _parse_iso_to_local_dt(raw)
        if dt is not None:
            return raw, dt.year
        # 兜底提取前缀 YYYY-MM-DD[T ]HH:MM:SS
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}:\d{2}:\d{2}))?", raw)
        if m:
            return raw, int(m.group(1))
        return None, None

    return None, None


def _timestamp_sort_key(ts: str) -> Tuple[float, str]:
    """按真实时间先后生成排序键，兼容不同时区写法。"""
    dt = _parse_iso_to_local_dt(ts)
    if dt is not None:
        try:
            return (dt.timestamp(), ts)
        except (OverflowError, OSError, ValueError):
            pass
    return (0.0, ts)


def extract_project_name(path_str: str) -> str:
    """从工作目录路径提取项目名；若为根目录或用户主目录则返回空字符串。"""
    if not path_str or not isinstance(path_str, str):
        return ""
    cleaned = path_str.strip().rstrip("/\\")
    if not cleaned:
        return ""

    for pat in _HOME_DIR_PATTERNS:
        if pat.match(cleaned):
            return ""

    try:
        if Path(cleaned).resolve() == Path.home().resolve():
            return ""
    except OSError:
        pass

    parts = [p for p in re.split(r"[/\\]+", cleaned) if p]
    if not parts:
        return ""
    return parts[-1]


def pick_primary_model(models: Iterable[str]) -> str:
    """从候选模型名列表中选出出现次数最多的非空模型标识。"""
    counts: Counter[str] = Counter()
    for m in models:
        if isinstance(m, str):
            name = m.strip()
            if name:
                counts[name] += 1
    if not counts:
        return ""
    return counts.most_common(1)[0][0]


def filter_messages_by_year(
    messages: Sequence[MessageRecord],
    year: int,
    fallback_timestamps: Sequence[Optional[str]] = (),
) -> Tuple[List[MessageRecord], Optional[str], Optional[str]]:
    """按目标年份（本地时区）过滤消息列表，返回 (过滤后的消息, started_at, ended_at)。

    规则：
    - 带有效时间戳的消息仅保留属于目标 year 的记录；
    - 不带时间戳的消息仅在会话的回退时间戳或其它消息命中目标 year 时保留。
    """
    matched_messages: List[MessageRecord] = []
    untimed_messages: List[MessageRecord] = []
    matched_timestamps: List[str] = []
    has_target_year_timestamp = False

    for msg in messages:
        iso, msg_year = parse_timestamp(msg.timestamp)
        if msg_year is not None:
            if msg_year == year:
                has_target_year_timestamp = True
                matched_messages.append(msg)
                if iso:
                    matched_timestamps.append(iso)
        else:
            untimed_messages.append(msg)

    fallback_matched_ts: List[str] = []
    for ts in fallback_timestamps:
        iso, ts_year = parse_timestamp(ts)
        if ts_year is not None and ts_year == year:
            has_target_year_timestamp = True
            if iso:
                fallback_matched_ts.append(iso)

    if not has_target_year_timestamp:
        return [], None, None

    if untimed_messages:
        # 保留原本消息顺序：把无时间戳消息和命中目标年份的消息按原顺序合并
        kept: List[MessageRecord] = []
        for msg in messages:
            _, msg_year = parse_timestamp(msg.timestamp)
            if msg_year is None or msg_year == year:
                kept.append(msg)
        final_messages = kept
    else:
        final_messages = matched_messages

    all_ts = matched_timestamps or fallback_matched_ts
    started_at = min(all_ts, key=_timestamp_sort_key) if all_ts else None
    ended_at = max(all_ts, key=_timestamp_sort_key) if all_ts else None
    return final_messages, started_at, ended_at


def build_session_record(
    *,
    session_id: str,
    source: str,
    source_label: str,
    messages: List[MessageRecord],
    year: int,
    fallback_timestamps: Sequence[Optional[str]] = (),
    extra_models: Sequence[str] = (),
    project_raw: str = "",
    input_tokens_override: Optional[int] = None,
    cached_input_tokens_override: Optional[int] = None,
    output_tokens_override: Optional[int] = None,
    tool_calls_override: Optional[int] = None,
) -> Optional[SessionRecord]:
    """统一构造并按年份过滤 SessionRecord。"""
    filtered, started_at, ended_at = filter_messages_by_year(
        messages, year, fallback_timestamps=fallback_timestamps
    )
    if not filtered:
        return None

    # 至少需要一条用户或助手消息，过滤纯系统噪音会话
    if not any(m.role in ("user", "assistant") for m in filtered):
        return None

    model_candidates = [m.model for m in filtered if m.model]
    model_candidates.extend(extra_models)
    model_raw = pick_primary_model(model_candidates)
    model_family = normalize_model_family(model_raw, source)

    msg_in = sum(max(0, int(m.input_tokens)) for m in filtered)
    msg_cached = sum(max(0, int(m.cached_input_tokens)) for m in filtered)
    msg_out = sum(max(0, int(m.output_tokens)) for m in filtered)
    msg_tools = sum(max(0, int(m.tool_calls)) for m in filtered)

    total_in = max(0, int(input_tokens_override if input_tokens_override is not None else msg_in))
    raw_cached = cached_input_tokens_override if cached_input_tokens_override is not None else msg_cached
    total_cached = min(total_in, max(0, int(raw_cached)))
    total_out = max(0, int(output_tokens_override if output_tokens_override is not None else msg_out))
    total_tools = max(0, int(tool_calls_override if tool_calls_override is not None else msg_tools))

    return SessionRecord(
        session_id=session_id,
        source=source,
        source_label=source_label,
        started_at=started_at,
        ended_at=ended_at,
        model_raw=model_raw,
        model_family=model_family,
        project_raw=project_raw,
        messages=filtered,
        input_tokens=total_in,
        cached_input_tokens=total_cached,
        output_tokens=total_out,
        tool_calls=total_tools,
    )


def _dedupe_selected_sources(raw_sources: Sequence[str]) -> List[str]:
    """对 --sources 列表去重，并在已选 cline_family 时跳过冗余的子工具别名。"""
    cleaned: List[str] = []
    seen = set()
    for item in raw_sources:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            cleaned.append(key)
    if "cline_family" in seen:
        cleaned = [s for s in cleaned if s not in ("cline", "roo_code", "kilo_code")]
    return cleaned


def _build_collector_registry() -> Dict[str, Any]:
    """延迟加载并返回全部内置数据源采集器映射表。"""
    from ai_year_report.adapters import (
        antigravity,
        copilot_chat,
        copilot_cli,
        continue_dev,
        goose,
        qwen_code,
        pi_agent,
        amp,
        lm_studio,
        zed,
        aider,
        trae,
        claude_code,
        cline_family,
        codex,
        cursor,
        deepseek_harness,
        gemini_cli,
        kiro,
        opencode,
    )

    return {
        "claude_code": claude_code.collect_sessions,
        "codex": codex.collect_sessions,
        "antigravity": antigravity.collect_sessions,
        "copilot_chat": copilot_chat.collect_sessions,
        "copilot_cli": copilot_cli.collect_sessions,
        "continue_dev": continue_dev.collect_sessions,
        "goose": goose.collect_sessions,
        "qwen_code": qwen_code.collect_sessions,
        "pi_agent": pi_agent.collect_sessions,
        "amp": amp.collect_sessions,
        "lm_studio": lm_studio.collect_sessions,
        "zed": zed.collect_sessions,
        "aider": aider.collect_sessions,
        "trae": trae.collect_sessions,
        "cursor": cursor.collect_sessions,
        "opencode": opencode.collect_sessions,
        "gemini_cli": gemini_cli.collect_sessions,
        "cline_family": cline_family.collect_sessions,
        "cline": lambda year: cline_family.collect_sessions(year=year, only_sources=["cline"]),
        "roo_code": lambda year: cline_family.collect_sessions(year=year, only_sources=["roo_code"]),
        "kilo_code": lambda year: cline_family.collect_sessions(year=year, only_sources=["kilo_code"]),
        "kiro": kiro.collect_sessions,
        "deepseek_harness": deepseek_harness.collect_sessions,
    }


def _summarize_sessions_quick(sessions: Sequence[SessionRecord]) -> Tuple[int, int]:
    """轻量汇总一批会话的 (总轮数, 总 Token)，用于 --doctor 诊断展示。"""
    turns = 0
    tokens = 0
    for rec in sessions:
        u_msgs = sum(1 for m in rec.messages if m.role == "user")
        a_msgs = sum(1 for m in rec.messages if m.role == "assistant")
        turns += u_msgs if u_msgs > 0 else (1 if a_msgs > 0 else 0)
        msg_tok = sum(max(0, m.input_tokens) + max(0, m.output_tokens) for m in rec.messages)
        rec_tok = max(0, rec.input_tokens) + max(0, rec.output_tokens)
        est_tok = max(rec_tok, msg_tok)
        if est_tok == 0:
            chars = sum(len(m.text or "") for m in rec.messages if m.role in ("user", "assistant"))
            est_tok = chars // 3
        tokens += est_tok
    return turns, tokens


def inspect_sources(
    year: int,
    sources: Optional[List[str]] = None,
    extra_files: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """逐项诊断本机各数据源与可选导出包的扫描状态，不输出任何对话原文。"""
    from ai_year_report.adapters import exports

    registry = _build_collector_registry()
    selected = list(BUILTIN_SOURCES) if sources is None else _dedupe_selected_sources(sources)

    items: List[Dict[str, Any]] = []
    all_warnings: List[str] = []
    total_files = 0
    total_sessions = 0
    total_turns = 0
    total_tokens = 0

    for src in selected:
        collector = registry.get(src)
        if collector is None:
            warn = f"未知数据源名称，已跳过: {src}"
            all_warnings.append(warn)
            items.append(
                {
                    "source": src,
                    "status": "unknown",
                    "files_scanned": 0,
                    "sessions": 0,
                    "turns": 0,
                    "estimated_tokens": 0,
                    "sub_sources": [],
                    "warnings": [warn],
                }
            )
            continue

        try:
            src_sessions, scanned, src_warnings = collector(year=year)
            turns, tokens = _summarize_sessions_quick(src_sessions)
            sub_sources = sorted({s.source_label or s.source for s in src_sessions})
            status = "ok" if src_sessions else "empty"
            items.append(
                {
                    "source": src,
                    "status": status,
                    "files_scanned": scanned,
                    "sessions": len(src_sessions),
                    "turns": turns,
                    "estimated_tokens": tokens,
                    "sub_sources": sub_sources,
                    "warnings": list(src_warnings),
                }
            )
            total_files += scanned
            total_sessions += len(src_sessions)
            total_turns += turns
            total_tokens += tokens
            all_warnings.extend(src_warnings)
        except Exception as exc:
            warn = f"采集 {src} 失败: {exc}"
            all_warnings.append(warn)
            items.append(
                {
                    "source": src,
                    "status": "error",
                    "files_scanned": 0,
                    "sessions": 0,
                    "turns": 0,
                    "estimated_tokens": 0,
                    "sub_sources": [],
                    "warnings": [warn],
                }
            )

    if extra_files:
        for file_path in extra_files:
            label = f"extra:{Path(file_path).expanduser().name}"
            try:
                exp_sessions, scanned, exp_warnings = exports.collect_sessions(
                    year=year, extra_files=[file_path]
                )
                turns, tokens = _summarize_sessions_quick(exp_sessions)
                sub_sources = sorted({s.source_label or s.source for s in exp_sessions})
                items.append(
                    {
                        "source": label,
                        "status": "ok" if exp_sessions else "empty",
                        "files_scanned": scanned,
                        "sessions": len(exp_sessions),
                        "turns": turns,
                        "estimated_tokens": tokens,
                        "sub_sources": sub_sources,
                        "warnings": list(exp_warnings),
                    }
                )
                total_files += scanned
                total_sessions += len(exp_sessions)
                total_turns += turns
                total_tokens += tokens
                all_warnings.extend(exp_warnings)
            except Exception as exc:
                warn = f"解析额外导出文件失败 ({file_path}): {exc}"
                all_warnings.append(warn)
                items.append(
                    {
                        "source": label,
                        "status": "error",
                        "files_scanned": 0,
                        "sessions": 0,
                        "turns": 0,
                        "estimated_tokens": 0,
                        "sub_sources": [],
                        "warnings": [warn],
                    }
                )

    return {
        "year": year,
        "items": items,
        "totals": {
            "files_scanned": total_files,
            "sessions": total_sessions,
            "turns": total_turns,
            "estimated_tokens": total_tokens,
        },
        "warnings": all_warnings,
    }


def collect_sessions(
    year: int,
    sources: Optional[List[str]] = None,
    extra_files: Optional[List[str]] = None,
) -> Tuple[List[SessionRecord], Dict[str, Any]]:
    """从各本地客户端及可选导出文件收集指定年份的会话记录。

    返回 (sessions, meta)，其中 meta 包含：
    - sources_found: list[str]
    - total_files_scanned: int
    - warnings: list[str]
    """
    from ai_year_report.adapters import exports

    registry = _build_collector_registry()

    selected = list(BUILTIN_SOURCES) if sources is None else _dedupe_selected_sources(sources)

    by_key: Dict[Tuple[str, str], SessionRecord] = {}
    warnings: List[str] = []
    total_files_scanned = 0

    def _merge(records: Iterable[SessionRecord]) -> None:
        for rec in records:
            # Copilot、Aider 的本机记录与显式导出共用原生 ID，按同一会话比较。
            key = (rec.source, rec.session_id)
            if rec.source in ("copilot_export", "aider_export"):
                origin = "copilot_chat" if rec.source == "copilot_export" else "aider"
                key = (origin, origin + "-" + rec.session_id.removeprefix(rec.source + "-"))
            prev = by_key.get(key)
            if prev is None or (
                rec.input_tokens + rec.output_tokens,
                len(rec.messages),
            ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
                by_key[key] = rec

    for src in selected:
        collector = registry.get(src)
        if collector is None:
            warnings.append(f"未知数据源名称，已跳过: {src}")
            continue
        try:
            src_sessions, scanned, src_warnings = collector(year=year)
            _merge(src_sessions)
            total_files_scanned += scanned
            warnings.extend(src_warnings)
        except Exception as exc:  # 防御性兜底，避免单个适配器异常阻断整体采集
            warnings.append(f"采集 {src} 失败: {exc}")

    if extra_files:
        try:
            exp_sessions, scanned, exp_warnings = exports.collect_sessions(
                year=year, extra_files=extra_files
            )
            _merge(exp_sessions)
            total_files_scanned += scanned
            warnings.extend(exp_warnings)
        except Exception as exc:
            warnings.append(f"解析额外导出文件失败: {exc}")

    all_sessions = sorted(by_key.values(), key=lambda s: (s.started_at or "", s.session_id))
    sources_found = sorted({s.source for s in all_sessions})

    meta: Dict[str, Any] = {
        "sources_found": sources_found,
        "total_files_scanned": total_files_scanned,
        "warnings": warnings,
    }
    return all_sessions, meta


__all__ = [
    "BUILTIN_SOURCES",
    "build_session_record",
    "collect_sessions",
    "extract_project_name",
    "filter_messages_by_year",
    "inspect_sources",
    "parse_timestamp",
    "pick_primary_model",
]
