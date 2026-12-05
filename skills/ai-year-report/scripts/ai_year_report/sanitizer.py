"""隐私脱敏引擎与面向 Agent 的轻量摘要生成器（纯标准库）。"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from ai_year_report.schema import SessionRecord, WrappedReport

_HOME_PATH_PREFIX = r"(?:[A-Za-z]:[/\\]Users[/\\]|/(?:Users|home)/)"
_HOME_PATH_WORD = r"""(?:[^/\\\s"'“”‘’「」『』`<>|），。；;:=]|\\[ \t])+"""
_HOME_PATH_PART = rf"{_HOME_PATH_WORD}(?:[ \t]+{_HOME_PATH_WORD})*"
_HOME_PATH_SEPARATOR = r"(?:/|\\(?![ \t]))"
_PATH_QUOTES = (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ("`", "`"))
_QUOTED_HOME_PATH = re.compile(
    "|".join(
        rf"(?<={re.escape(opening)}){_HOME_PATH_PREFIX}[^\r\n{re.escape(closing)}]+(?={re.escape(closing)})"
        for opening, closing in _PATH_QUOTES
    )
)
_BARE_HOME_PATH = re.compile(
    rf"{_HOME_PATH_PREFIX}(?={_HOME_PATH_WORD})(?:{_HOME_PATH_PART}{_HOME_PATH_SEPARATOR})*"
    rf"(?:(?:{_HOME_PATH_WORD}[ \t]+)*?{_HOME_PATH_WORD}\.[A-Za-z0-9]{{1,12}}(?![A-Za-z0-9._-])"
    rf"|{_HOME_PATH_PART}(?=[ \t]*(?:$|[\r\n，。；;|]))|{_HOME_PATH_WORD}|(?<=[/\\]))"
)

# 常见敏感凭据、个人隐私与本机绝对路径的正则规则（按优先级从高到低执行）
_SECRET_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    # PEM 私钥区块（多行或单行头）
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
            re.IGNORECASE,
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", re.IGNORECASE),
        "[REDACTED_PRIVATE_KEY]",
    ),
    # 凭据和邮箱按 ASCII 单词边界匹配，中文紧贴标识符时也能脱敏。
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}", re.ASCII),
        "[REDACTED_JWT]",
    ),
    # Bearer / Basic 认证凭据
    (
        re.compile(r"(?i)(?a:\b)(Bearer\s+)[A-Za-z0-9._~+/-]{12,}=*"),
        r"\1[REDACTED_TOKEN]",
    ),
    (
        re.compile(r"(?i)(?a:\b)(Basic\s+)[A-Za-z0-9+/]{12,}={0,2}"),
        r"\1[REDACTED_TOKEN]",
    ),
    # URL 内嵌用户名密码（如 postgres://user:pass@host、https://user:token@github.com）
    (
        re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^/\s:@\"'<>]*):([^/\s@\"'<>]+)@"),
        r"\1\2:[REDACTED]@",
    ),
    # OpenAI / Anthropic / DeepSeek 等 sk- 开头密钥
    (
        re.compile(r"\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{16,}", re.ASCII),
        "[REDACTED_KEY]",
    ),
    # GitHub Personal Access / OAuth / App Token
    (
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b", re.ASCII),
        "[REDACTED_KEY]",
    ),
    (
        re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b", re.ASCII),
        "[REDACTED_KEY]",
    ),
    # Google API Key
    (
        re.compile(r"\bAIza[0-9A-Za-z_-]{20,}", re.ASCII),
        "[REDACTED_KEY]",
    ),
    # AWS Access Key ID
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b", re.ASCII),
        "[REDACTED_KEY]",
    ),
    # Slack Token
    (
        re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}", re.ASCII),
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
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", re.ASCII),
        "[REDACTED_EMAIL]",
    ),
    # 引号可定界含空格的路径。裸路径的末段无扩展名时，以行尾或分隔符为界。
    (_QUOTED_HOME_PATH, "[REDACTED_PATH]"),
    (_BARE_HOME_PATH, "[REDACTED_PATH]"),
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

_ISO_FRAC_RE = re.compile(r"\.(\d+)")

# 明显属于系统 / 多智能体框架自动注入的伪用户消息前缀与标记
_SYNTHETIC_PREFIXES: Tuple[str, ...] = (
    "<",
    "[Orca",
    "[orca",
    "────",
    "# Diff comments",
    "# AGENTS.md",
    "# agents.md",
    "AGENTS.md instructions",
    "Look around:",
    "You are a subagent",
    "Task ID:",
    "Dispatch ID:",
)
_SYNTHETIC_SUBSTRINGS: Tuple[str, ...] = (
    "<SYSTEM_MESSAGE>",
    "<external_codex_",
    "<ADDITIONAL_METADATA>",
    "<USER_SETTINGS_CHANGE>",
    "<environment_context>",
    "<turn_aborted>",
    "<guardian_tool_descriptions>",
    "<oai-mem-citation>",
    "<rollout_ids>",
    "<citation_entries>",
    "<skill>",
    "# AGENTS.md instructions",
)


def _looks_like_machine_json(stripped: str) -> bool:
    """判断整段文本是否为机器/工具/审批注入的纯 JSON 载荷。"""
    if len(stripped) < 60:
        return False
    starts_obj = stripped.startswith("{") and stripped.endswith("}")
    starts_arr = stripped.startswith("[") and stripped.endswith("]")
    if not (starts_obj or starts_arr):
        return False
    return '":' in stripped or '": ' in stripped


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
    if _looks_like_machine_json(stripped):
        return True
    return False


def sanitize_text(text: str, projects: Optional[re.Pattern[str]] = None) -> str:
    """剥离文本中的常见 API Key、私钥、Token、邮箱、手机号、IP、绝对路径与 URL 凭据。"""
    if not text:
        return ""
    result = str(text)
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    if projects:
        result = projects.sub("[REDACTED_PROJECT]", result)
    return result


def normalize_project_key(raw: str) -> str:
    """将原始项目名或路径归一化为末级目录名，与统计引擎口径保持一致。"""
    text = (raw or "").strip()
    if not text:
        return ""
    if "/" in text or "\\" in text:
        parts = [p for p in re.split(r"[/\\]+", text) if p]
        if parts:
            text = parts[-1]
    return text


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


def project_name_pattern(names: Iterable[str], *, include_words: bool = False) -> Optional[re.Pattern[str]]:
    """匹配完整项目名，按需包含旧报告中的拆分词条。"""
    terms = {name for name in names if name}
    if include_words:
        # 旧报告只有已拆开的关键词，渲染时需同时过滤已知项目名的各部分。
        words = {word.strip("._-") for name in terms for word in re.findall(r"[\w+#.-]+", name)}
        terms.update(word for word in words if len(word) > 1)
    ordered = sorted(terms, key=len, reverse=True)
    if not ordered:
        return None
    alternatives = "|".join(re.escape(name) for name in ordered)
    return re.compile(r"(?<![a-z0-9_])(?:" + alternatives + r")(?![a-z0-9_])", re.IGNORECASE)


def public_terms(
    items: List[Dict[str, Any]], field: str, projects: Optional[re.Pattern[str]]
) -> List[Dict[str, Any]]:
    """过滤含隐私的词条，兼容从旧报告重新生成的海报和摘要。"""
    result = []
    for item in items:
        text = item.get(field, "")
        if text and sanitize_text(text, projects) == text:
            result.append(item)
    return result


def _compact_snippet(
    text: str, max_len: int = 96, projects: Optional[re.Pattern[str]] = None
) -> str:
    """将脱敏后的文本压缩为单行短片段。"""
    cleaned = sanitize_text(text, projects)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def _parse_local_dt(raw: Optional[str]) -> Optional[datetime]:
    """兼容 Python 3.9+ 解析 ISO-8601 字符串并转为本地时区。"""
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    s = _ISO_FRAC_RE.sub(lambda m: "." + m.group(1).ljust(6, "0")[:6], s)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    return dt.astimezone() if dt.tzinfo is not None else dt


def _extract_month_and_date(session: SessionRecord) -> Tuple[str, str, Optional[int]]:
    """尽力从会话或其消息中按本地时区提取 (YYYY-MM, YYYY-MM-DD, year)。"""
    candidates: List[Optional[str]] = [session.started_at]
    for msg in session.messages:
        if msg.timestamp:
            candidates.append(msg.timestamp)
            break
    candidates.append(session.ended_at)
    for raw in candidates:
        if not raw:
            continue
        dt = _parse_local_dt(raw)
        if dt is not None:
            return dt.strftime("%Y-%m"), dt.strftime("%Y-%m-%d"), dt.year
        s = raw.strip()
        if len(s) >= 10 and s[4] == "-" and s[7] == "-" and s[:4].isdigit():
            return s[:7], s[:10], int(s[:4])
    return "", "", None


def _session_user_snippets(
    session: SessionRecord, projects: Optional[re.Pattern[str]], limit: int = 2, max_len: int = 88
) -> List[str]:
    """从单个会话中抽取脱敏后的代表性真实用户提问片段（跳过系统注入消息）。"""
    snippets: List[str] = []
    seen = set()
    for msg in session.messages:
        if msg.role != "user":
            continue
        if is_synthetic_user_message(msg.text):
            continue
        frag = _compact_snippet(msg.text, max_len=max_len, projects=projects)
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
    """构建面向 Agent Skill 的轻量脱敏摘要（默认严格控制在 ≤7.5KB 内，绝不含未脱敏隐私）。"""
    rep = report.to_dict() if isinstance(report, WrappedReport) else dict(report)
    meta = rep.get("meta") or {}
    target_year = meta.get("year")

    projects_raw = rep.get("projects_raw") or []
    raw_names = [normalize_project_key(p.get("name", "")) for p in projects_raw if p.get("name")]
    # 补充会话中可能未进 Top 列表的项目名（统一使用末级目录名，与 projects_safe 编号一致）
    for s in sessions:
        key = normalize_project_key(s.project_raw)
        if key and key not in raw_names:
            raw_names.append(key)
    safe_map = build_safe_project_map(raw_names)

    # 1. 安全的 late_night 视图（剔除 snippet_raw / project_raw）
    ln_src = rep.get("late_night") or {}
    latest_src = ln_src.get("latest_moment") or {}
    longest_src = ln_src.get("longest_session") or {}
    private_names = [*safe_map, normalize_project_key(longest_src.get("project_raw"))]
    projects = project_name_pattern(private_names)
    keyword_projects = project_name_pattern(private_names, include_words=True)
    late_night_safe = {
        "late_sessions": ln_src.get("late_sessions", 0),
        "late_pct": ln_src.get("late_pct", 0.0),
        "peak_hour": ln_src.get("peak_hour", 0),
        "chronotype": ln_src.get("chronotype", ""),
        "latest_moment": {
            "date": latest_src.get("date", ""),
            "time": latest_src.get("time", ""),
            "source": latest_src.get("source", ""),
            "snippet_safe": sanitize_text(latest_src.get("snippet_safe", ""), projects),
        },
        "longest_session": {
            "date": longest_src.get("date", ""),
            "turns": longest_src.get("turns", 0),
            "source": longest_src.get("source", ""),
            "project_safe": longest_src.get("project_safe", ""),
        },
    }

    # 2. 按月抽样脱敏用户提问片段（仅纳入目标年份，且轮数统计排除伪用户消息）
    month_prompts: Dict[str, List[str]] = defaultdict(list)
    session_rankings: List[Tuple[int, int, SessionRecord, str, str]] = []
    for s in sessions:
        month, date_str, s_year = _extract_month_and_date(s)
        if isinstance(target_year, int) and s_year is not None and s_year != target_year:
            continue
        user_msgs = [m for m in s.messages if m.role == "user"]
        real_user_msgs = [m for m in user_msgs if not is_synthetic_user_message((m.text or "").strip())]
        counted = real_user_msgs if real_user_msgs else user_msgs
        turns = len(counted) if counted else len(s.messages)
        s_tools = max(max(0, int(s.tool_calls or 0)), sum(max(0, int(m.tool_calls or 0)) for m in s.messages))
        session_rankings.append((turns, s_tools, s, month, date_str))
        sampled_months = set()
        for msg in real_user_msgs:
            dt = _parse_local_dt(msg.timestamp)
            msg_month = dt.strftime("%Y-%m") if dt else month
            if not msg_month or msg_month in sampled_months or len(month_prompts[msg_month]) >= 2:
                continue
            snip = _compact_snippet(msg.text, max_len=72, projects=projects)
            if len(snip) >= 4 and snip not in month_prompts[msg_month]:
                month_prompts[msg_month].append(snip)
                sampled_months.add(msg_month)

    monthly_samples: List[Dict[str, Any]] = []
    for m_item in rep.get("monthly") or []:
        if m_item.get("sessions", 0) <= 0 and m_item.get("turns", 0) <= 0:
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

    # 3. 最具代表性的 4 次长攻关会话（为宿主 Agent 提供脱敏深度协作语境）
    session_rankings.sort(key=lambda item: (item[0], item[1]), reverse=True)
    notable_sessions: List[Dict[str, Any]] = []
    for turns, tool_calls, s, month, date_str in session_rankings[:4]:
        proj_safe = safe_map.get(normalize_project_key(s.project_raw), "Unassigned")
        notable_sessions.append(
            {
                "month": month,
                "date": date_str,
                "source": s.source_label or s.source,
                "model_family": s.model_family,
                "project_safe": proj_safe,
                "turns": turns,
                "tool_calls": tool_calls,
                "sample_user_snippets": _session_user_snippets(s, projects, limit=2, max_len=90),
            }
        )

    fun = rep.get("fun_stats") or {}
    tone = dict(rep.get("tone") or {})
    tone["catchphrases"] = public_terms(tone.get("catchphrases") or [], "phrase", projects)
    persona = dict(rep.get("persona") or {})
    for key in ("title", "title_en", "summary"):
        if key in persona:
            persona[key] = sanitize_text(persona[key], projects)
    digest: Dict[str, Any] = {
        "year": target_year,
        "sources_found": meta.get("sources_found", []),
        "overview": rep.get("overview", {}),
        "models": (rep.get("models") or [])[:6],
        "sources": (rep.get("sources") or [])[:6],
        "tone": tone,
        "late_night": late_night_safe,
        "persona_default": persona,
        "fun_summary": {
            "synergy_score": fun.get("synergy_score", 0),
            "synergy_breakdown": [
                {"label": item.get("label", ""), "weight": item.get("weight", 0), "score": item.get("score", 0)}
                for item in (fun.get("synergy_breakdown") or [])[:5]
            ],
            "achievements": [
                {"title": a.get("title", ""), "proof": a.get("proof", "")}
                for a in (fun.get("achievements") or [])[:6]
            ],
            "holiday_egg": fun.get("holiday_egg") or {},
            "tier": fun.get("tier", {}),
            "weekend_pct": fun.get("weekend_pct", 0.0),
            "busiest_weekday": fun.get("busiest_weekday", ""),
            "busiest_day": fun.get("busiest_day", {}),
            "coffee_cups": fun.get("coffee_cups", 0),
            "longest_break": fun.get("longest_break") or {},
            "code_stats": fun.get("code_stats") or {},
            "companion_time": fun.get("companion_time") or {},
            "interaction_vibe": fun.get("interaction_vibe") or {},
            "cache_stats": fun.get("cache_stats") or {},
        },
        "top_keywords": public_terms(rep.get("top_keywords") or [], "word", keyword_projects)[:15],
        "projects_safe": (rep.get("projects_safe") or [])[:8],
        "monthly_samples": monthly_samples,
        "notable_sessions": notable_sessions,
    }

    # 严格控制序列化后字节体积在 max_bytes 内（逐级无损/轻损裁切，确保硬上限不突破）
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
        digest["notable_sessions"] = digest["notable_sessions"][:2]
        for item in digest["notable_sessions"]:
            item["sample_user_snippets"] = []
    if _byte_size(digest) > max_bytes:
        digest["notable_sessions"] = []
        digest["top_keywords"] = digest["top_keywords"][:5]
        digest["projects_safe"] = digest["projects_safe"][:3]
    while _byte_size(digest) > max_bytes and digest["monthly_samples"]:
        digest["monthly_samples"].pop()
    if _byte_size(digest) > max_bytes:
        raise ValueError(f"摘要核心字段超过 {max_bytes} 字节，无法写入指定大小的摘要")

    return digest
