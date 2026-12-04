"""隐私脱敏引擎与面向 Agent 的轻量摘要生成器（纯标准库）。"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from ai_year_report.schema import SessionRecord, WrappedReport

# 常见敏感凭据、个人隐私与本机绝对路径的正则规则（按优先级从高到低执行）
_SECRET_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    # JWT Token
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
        "[REDACTED_JWT]",
    ),
    # Bearer Token
    (
        re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/-]{12,}=*"),
        r"\1[REDACTED_TOKEN]",
    ),
    # OpenAI / Anthropic / DeepSeek 等 sk- 开头密钥
    (
        re.compile(r"\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{16,}\b"),
        "[REDACTED_KEY]",
    ),
    # GitHub Personal Access / OAuth / App Token
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
        "[REDACTED_KEY]",
    ),
    (
        re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
        "[REDACTED_KEY]",
    ),
    # Google API Key
    (
        re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
        "[REDACTED_KEY]",
    ),
    # AWS Access Key ID
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED_KEY]",
    ),
    # Slack Token
    (
        re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
        "[REDACTED_KEY]",
    ),
    # URL 查询参数中的 token / key / secret 等敏感字段
    (
        re.compile(
            r"([?&](?:access_token|refresh_token|id_token|token|api_key|apikey|key|secret|auth|sig|signature|password|pwd|session|client_secret)=)([^&#\s\"'<>]+)",
            re.IGNORECASE,
        ),
        r"\1[REDACTED]",
    ),
    # 邮箱地址
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    # 本机绝对路径：macOS /Users/xxx/... 与 Linux /home/xxx/...
    (
        re.compile(r"/(?:Users|home)/[^/\s\"'`<>|）），。；;]+(?:/[^\s\"'`<>|）），。；;]*)?"),
        "[REDACTED_PATH]",
    ),
    # 本机绝对路径：Windows C:\Users\xxx\... 或 C:/Users/xxx/...
    (
        re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"'`<>|）），。；;]+(?:\\[^\s\"'`<>|）），。；;]*)?"),
        "[REDACTED_PATH]",
    ),
    (
        re.compile(r"[A-Za-z]:/Users/[^/\s\"'`<>|）），。；;]+(?:/[^\s\"'`<>|）），。；;]*)?"),
        "[REDACTED_PATH]",
    ),
    # IPv4 地址（排除明显版本号前缀如 v1.2.3.4）
    (
        re.compile(
            r"(?<![A-Za-z0-9.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![0-9.])"
        ),
        "[REDACTED_IP]",
    ),
    # 中国大陆手机号（支持可选 +86 / 86- 前缀与短横线分隔）
    (
        re.compile(r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d[-\s]?\d{4}[-\s]?\d{4}(?!\d)"),
        "[REDACTED_PHONE]",
    ),
    # 国际格式电话号码（如 +1-415-555-0199）
    (
        re.compile(r"(?<!\d)\+\d{1,3}[-\s]\d{2,4}[-\s]\d{3,4}[-\s]\d{3,4}(?!\d)"),
        "[REDACTED_PHONE]",
    ),
)


# 明显属于系统 / 多智能体框架自动注入的伪用户消息前缀与标记
_SYNTHETIC_PREFIXES: Tuple[str, ...] = (
    "<",
    "[Orca",
    "[orca",
    "────",
    "# Diff comments",
    "Look around:",
)
_SYNTHETIC_SUBSTRINGS: Tuple[str, ...] = (
    "<SYSTEM_MESSAGE>",
    "<external_codex_",
    "<ADDITIONAL_METADATA>",
    "<USER_SETTINGS_CHANGE>",
    "<environment_context>",
    "<turn_aborted>",
)


def is_synthetic_user_message(text: str) -> bool:
    """判断一条 user 角色消息是否明显属于系统/多智能体框架自动注入的伪用户消息。"""
    if not text or not isinstance(text, str):
        return True
    stripped = text.strip()
    if not stripped:
        return True
    for prefix in _SYNTHETIC_PREFIXES:
        if stripped.startswith(prefix):
            return True
    for marker in _SYNTHETIC_SUBSTRINGS:
        if marker in stripped:
            return True
    return False


def sanitize_text(text: str) -> str:
    """剥离文本中的常见 API Key、Token、邮箱、手机号、IP、绝对路径与 URL 凭据参数。"""
    if not text:
        return ""
    result = str(text)
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def build_safe_project_map(projects: Iterable[str]) -> Dict[str, str]:
    """将原始项目名按出现顺序稳定映射为 Project #1、Project #2 等脱敏代号。"""
    mapping: Dict[str, str] = {}
    counter = 1
    for proj in projects:
        name = (proj or "").strip()
        if not name or name in mapping:
            continue
        mapping[name] = f"Project #{counter}"
        counter += 1
    return mapping


def _compact_snippet(text: str, max_len: int = 96) -> str:
    """将脱敏后的文本压缩为单行短片段。"""
    cleaned = sanitize_text(text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def _extract_month_and_date(session: SessionRecord) -> Tuple[str, str]:
    """尽力从会话或其消息中提取 YYYY-MM 与 YYYY-MM-DD。"""
    candidates: List[Optional[str]] = [session.started_at, session.ended_at]
    for msg in session.messages:
        if msg.timestamp:
            candidates.append(msg.timestamp)
            break
    for raw in candidates:
        if not raw:
            continue
        s = raw.strip()
        if len(s) >= 10 and s[4] == "-" and s[7] == "-":
            return s[:7], s[:10]
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt.strftime("%Y-%m"), dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return "", ""


def _session_user_snippets(session: SessionRecord, limit: int = 2, max_len: int = 88) -> List[str]:
    """从单个会话中抽取脱敏后的代表性真实用户提问片段（跳过系统注入消息）。"""
    snippets: List[str] = []
    seen = set()
    for msg in session.messages:
        if msg.role != "user":
            continue
        if is_synthetic_user_message(msg.text):
            continue
        frag = _compact_snippet(msg.text, max_len=max_len)
        if len(frag) < 4 or frag in seen:
            continue
        seen.add(frag)
        snippets.append(frag)
        if len(snippets) >= limit:
            break
    return snippets


def build_llm_digest(
    sessions: Sequence[SessionRecord],
    report: Union[WrappedReport, Dict[str, Any]],
    max_bytes: int = 7500,
) -> Dict[str, Any]:
    """构建面向 Agent Skill 的轻量脱敏摘要（默认控制在 ~4KB~7.5KB 内，绝不含未脱敏隐私）。"""
    rep = report.to_dict() if isinstance(report, WrappedReport) else dict(report)

    projects_raw = rep.get("projects_raw") or []
    raw_names = [p.get("name", "") for p in projects_raw if p.get("name")]
    # 补充会话中可能未进 Top 列表的项目名
    for s in sessions:
        if s.project_raw and s.project_raw.strip() not in raw_names:
            raw_names.append(s.project_raw.strip())
    safe_map = build_safe_project_map(raw_names)

    # 1. 安全的 late_night 视图（剔除 snippet_raw / project_raw）
    ln_src = rep.get("late_night") or {}
    latest_src = ln_src.get("latest_moment") or {}
    longest_src = ln_src.get("longest_session") or {}
    late_night_safe = {
        "late_sessions": ln_src.get("late_sessions", 0),
        "late_pct": ln_src.get("late_pct", 0.0),
        "peak_hour": ln_src.get("peak_hour", 0),
        "chronotype": ln_src.get("chronotype", ""),
        "latest_moment": {
            "date": latest_src.get("date", ""),
            "time": latest_src.get("time", ""),
            "source": latest_src.get("source", ""),
            "snippet_safe": sanitize_text(latest_src.get("snippet_safe", "")),
        },
        "longest_session": {
            "date": longest_src.get("date", ""),
            "turns": longest_src.get("turns", 0),
            "source": longest_src.get("source", ""),
            "project_safe": longest_src.get("project_safe", ""),
        },
    }

    # 2. 按月抽样脱敏用户提问片段
    month_prompts: Dict[str, List[str]] = defaultdict(list)
    session_rankings: List[Tuple[int, int, SessionRecord, str, str]] = []
    for s in sessions:
        month, date_str = _extract_month_and_date(s)
        user_msgs = [m for m in s.messages if m.role == "user"]
        turns = len(user_msgs) if user_msgs else len(s.messages)
        session_rankings.append((turns, s.tool_calls, s, month, date_str))
        if month and len(month_prompts[month]) < 2:
            for snip in _session_user_snippets(s, limit=1, max_len=72):
                if snip not in month_prompts[month] and len(month_prompts[month]) < 2:
                    month_prompts[month].append(snip)

    monthly_samples: List[Dict[str, Any]] = []
    for m_item in rep.get("monthly") or []:
        if m_item.get("sessions", 0) <= 0:
            continue
        m_key = m_item.get("month", "")
        monthly_samples.append(
            {
                "month": m_key,
                "sessions": m_item.get("sessions", 0),
                "turns": m_item.get("turns", 0),
                "top_source": m_item.get("top_source", ""),
                "top_model": m_item.get("top_model", ""),
                "sample_prompts": month_prompts.get(m_key, []),
            }
        )

    # 3. 最具代表性的 4 次长攻关会话（供 Agent 生成 3 条 highlights）
    session_rankings.sort(key=lambda item: (item[0], item[1]), reverse=True)
    notable_sessions: List[Dict[str, Any]] = []
    for turns, tool_calls, s, month, date_str in session_rankings[:4]:
        proj_safe = safe_map.get((s.project_raw or "").strip(), "Unassigned")
        notable_sessions.append(
            {
                "month": month,
                "date": date_str,
                "source": s.source_label or s.source,
                "model_family": s.model_family,
                "project_safe": proj_safe,
                "turns": turns,
                "tool_calls": tool_calls,
                "sample_user_snippets": _session_user_snippets(s, limit=2, max_len=90),
            }
        )

    meta = rep.get("meta") or {}
    fun = rep.get("fun_stats") or {}
    digest: Dict[str, Any] = {
        "year": meta.get("year"),
        "sources_found": meta.get("sources_found", []),
        "overview": rep.get("overview", {}),
        "models": (rep.get("models") or [])[:6],
        "sources": (rep.get("sources") or [])[:6],
        "tone": rep.get("tone", {}),
        "late_night": late_night_safe,
        "persona_default": rep.get("persona", {}),
        "fun_summary": {
            "synergy_score": fun.get("synergy_score", 0),
            "synergy_breakdown": [
                {"label": item.get("label", ""), "weight": item.get("weight", 0), "score": item.get("score", 0)}
                for item in (fun.get("synergy_breakdown") or [])[:5]
            ],
            "achievements": [
                {"title": a.get("title", ""), "proof": a.get("proof", "")}
                for a in (fun.get("achievements") or [])[:4]
            ],
            "holiday_egg": fun.get("holiday_egg") or {},
            "tier": fun.get("tier", {}),
            "weekend_pct": fun.get("weekend_pct", 0.0),
            "busiest_weekday": fun.get("busiest_weekday", ""),
            "busiest_day": fun.get("busiest_day", {}),
            "coffee_cups": fun.get("coffee_cups", 0),
        },
        "top_keywords": (rep.get("top_keywords") or [])[:15],
        "projects_safe": (rep.get("projects_safe") or [])[:8],
        "monthly_samples": monthly_samples,
        "notable_sessions": notable_sessions,
    }

    # 严格控制序列化后字节体积在 max_bytes 内
    def _byte_size(obj: Dict[str, Any]) -> int:
        return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    if _byte_size(digest) > max_bytes:
        for item in digest["monthly_samples"]:
            item["sample_prompts"] = item["sample_prompts"][:1]
    if _byte_size(digest) > max_bytes:
        for item in digest["notable_sessions"]:
            item["sample_user_snippets"] = [
                _compact_snippet(x, max_len=56) for x in item["sample_user_snippets"][:1]
            ]
    if _byte_size(digest) > max_bytes:
        digest["top_keywords"] = digest["top_keywords"][:10]
        digest["projects_safe"] = digest["projects_safe"][:5]
        for item in digest["monthly_samples"]:
            item["sample_prompts"] = []
    if _byte_size(digest) > max_bytes:
        digest["notable_sessions"] = digest["notable_sessions"][:3]

    return digest
