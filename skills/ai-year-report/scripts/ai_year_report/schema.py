"""共享数据契约：适配器、统计引擎与前端渲染器的唯一数据结构定义。"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


MODEL_FAMILIES = ("Claude", "Codex/GPT", "Gemini", "DeepSeek", "Qwen", "Other")

# 短标记词使用词/分隔符边界，避免如 gemini-v3、glm-4-pro1 等误命中
_DEEPSEEK_SHORT_RE = re.compile(r"(?:^|[-_/.:\s])(?:r1|v3)(?:$|[-_/.:\s])")
_OPENAI_O_SERIES_RE = re.compile(r"(?:^|[-_/.:\s])o[134](?:$|[-_/.:\s])")


def normalize_model_family(model_name: str, source: str = "") -> str:
    """将原始模型标识归一化为展示用的模型家族名。"""
    text = (model_name or "").lower()
    src = (source or "").lower()

    if any(k in text for k in ("claude", "sonnet", "opus", "haiku")):
        return "Claude"
    if any(k in text for k in ("gemini", "gemma", "antigravity")):
        return "Gemini"
    if any(k in text for k in ("qwen", "qwq", "tongyi")):
        return "Qwen"
    if "deepseek" in text or _DEEPSEEK_SHORT_RE.search(text):
        return "DeepSeek"
    if any(k in text for k in ("gpt", "codex", "openai")) or _OPENAI_O_SERIES_RE.search(text):
        return "Codex/GPT"

    # 若日志缺失模型字段，按来源客户端推断默认主力家族
    if "claude" in src:
        return "Claude"
    if "codex" in src or "chatgpt" in src:
        return "Codex/GPT"
    if "antigravity" in src or "gemini" in src:
        return "Gemini"
    if "deepseek" in src:
        return "DeepSeek"
    return "Other"


@dataclass
class MessageRecord:
    """单条对话消息（由各数据源适配器产出）。"""

    role: str  # "user" | "assistant" | "system" | "tool"
    text: str
    timestamp: Optional[str] = None  # ISO-8601 字符串（带时区或本地时间）
    model: str = ""
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: int = 0


@dataclass
class SessionRecord:
    """单次完整会话（由各数据源适配器产出）。"""

    session_id: str
    # 本地工具: "claude_code" | "codex" | "antigravity" | "cursor" | "opencode" |
    #          "gemini_cli" | "cline" | "roo_code" | "kilo_code" | "kiro" | "deepseek_harness"
    # 外部导出: "chatgpt_export" | "claude_export" | "deepseek_export" | "cherry_studio" | "chatbox"
    source: str
    source_label: str  # 展示名，如 "Claude Code"
    started_at: Optional[str] = None  # ISO-8601
    ended_at: Optional[str] = None  # ISO-8601
    model_raw: str = ""
    model_family: str = "Other"
    project_raw: str = ""
    messages: List[MessageRecord] = field(default_factory=list)
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: int = 0


@dataclass
class AICommentary:
    """由宿主 Agent 或本地默认规则生成的年度点评（支持中英双语二次注入）。"""

    persona_title: str = ""
    persona_title_en: str = ""
    persona_subtitle: str = ""  # 可选扩展字段（保留向后兼容）
    roast_line: str = ""  # 1 句中文毒舌/走心金句
    roast_line_en: str = ""  # 1 句英文年度金句
    share_copy: str = ""  # 2~3 行分享短文案
    highlights: List[Dict[str, str]] = field(default_factory=list)  # 可选扩展字段（保留向后兼容）


@dataclass
class WrappedReport:
    """统计引擎输出、前端模板直接消费的完整年度报告 JSON 契约。"""

    meta: Dict[str, Any]
    # {
    #   "year": 2026, "generated_at": "...", "version": "0.1.0",
    #   "sources_found": [...], "total_files_scanned": 0, "warnings": [...],
    #   # 渲染 HTML 时可额外注入 "ui_defaults": {"theme": ..., "ratio": ..., "mode": ..., "lang": ...}
    # }
    overview: Dict[str, Any]
    # {
    #   "total_sessions": int, "total_turns": int, "user_messages": int, "assistant_messages": int,
    #   "total_chars": int, "estimated_tokens": int, "input_tokens": int,
    #   "cached_input_tokens": int, "output_tokens": int,
    #   "estimated_cost_usd": float, "books_equivalent": float, "books_label": "《三体》全集",
    #   "active_days": int, "longest_streak": int, "tool_calls": int, "avg_turns_per_session": float
    # }
    models: List[Dict[str, Any]]
    # [{"family": "Claude", "sessions": int, "turns": int, "tokens": int, "pct": float}]
    sources: List[Dict[str, Any]]
    # [{"source": "claude_code", "label": "Claude Code", "sessions": int, "turns": int, "pct": float}]
    heatmap: List[Dict[str, Any]]
    # [{"date": "2026-01-01", "count": int, "level": 0..4}] 覆盖全年
    hourly: List[int]
    # 长度 24，每小时真实用户发言/互动次数（0..23）
    monthly: List[Dict[str, Any]]
    # [{"month": "2026-01", "sessions": int, "turns": int, "top_source": "...", "top_model": "..."}]
    tone: Dict[str, Any]
    # {
    #   "polite_count": int, "impatient_count": int, "polite_ratio": float,
    #   "style_label": "赛博圣人" | "冷静指挥官" | "赛博包工头",
    #   "top_polite_words": [{"word": "谢谢", "count": int}],
    #   "top_impatient_words": [{"word": "不对", "count": int}],
    #   "catchphrases": [{"phrase": "...", "count": int}]
    # }
    late_night: Dict[str, Any]
    # {
    #   "late_sessions": int, "late_pct": float, "peak_hour": int, "chronotype": "深夜架构师" | ...,
    #   "latest_moment": {"date": "...", "time": "03:42", "source": "...", "snippet_safe": "...", "snippet_raw": "..."},
    #   "longest_session": {"date": "...", "turns": int, "source": "...", "project_safe": "...", "project_raw": "..."}
    # }
    persona: Dict[str, Any]
    # {"code": "NIGHT-ARCHITECT", "title": "...", "title_en": "...", "badge": "...", "traits": [...], "summary": "..."}
    top_keywords: List[Dict[str, Any]]
    # [{"word": "...", "count": int}]
    projects_raw: List[Dict[str, Any]]
    # [{"name": "my-repo", "sessions": int, "turns": int}]
    projects_safe: List[Dict[str, Any]]
    # [{"name": "Project #1", "sessions": int, "turns": int}]
    ai_commentary: Dict[str, Any] = field(default_factory=lambda: asdict(AICommentary()))
    fun_stats: Dict[str, Any] = field(default_factory=dict)
    # {
    #   "weekend_pct": float, "weekend_label": str, "weekday_turns": List[int],
    #   "busiest_weekday": str, "chillest_weekday": str,
    #   "daypart_pct": {"day": float, "evening": float, "late": float},
    #   "avg_user_chars": int, "prompt_style": str, "question_count": int, "exclamation_count": int,
    #   "ai_reply_ratio": float, "ai_output_chars": int, "user_typed_chars": int,
    #   "active_span_days": int, "peak_tool_session": Dict[str, Any],
    #   "saved_hours": float, "saved_workdays": float, "coffee_cups": int,
    #   "tier": {"level": str, "title": str, "title_en": str, "icon": str},
    #   "radar": [{"label": str, "score": int}],
    #   "achievements": [{"icon": str, "title": str, "proof": str}],
    #   "busiest_day": {"date": str, "turns": int, "sessions": int, "tool_calls": int},
    #   "synergy_score": int, "synergy_breakdown": List[Dict[str, Any]],
    #   "holiday_egg": {"date": str, "name": str, "name_en": str, "turns": int, "line": str, "line_en": str},
    #   "longest_break": {"days": int, "start": str, "end": str, "return_date": str, "return_turns": int},
    #   "code_stats": {"total_lines": int, "total_blocks": int, "top_languages": List[Dict[str, Any]], "error_paste_count": int},
    #   "companion_time": {"total_hours": float, "longest_session_minutes": int, "longest_session_date": str, "has_timestamps": bool},
    #   "interaction_vibe": {
    #       "one_shot_pct": float, "one_shot_sessions": int, "valid_sessions": int,
    #       "grindiest_session": Dict[str, Any], "model_politeness_contrast": Dict[str, Any]
    #   },
    #   "cache_stats": {"hit_pct": float, "saved_usd": float}
    # }
    milestones: List[Dict[str, Any]] = field(default_factory=list)
    # [{"date": "2026-11-11", "tag": "...", "tag_en": "...", "headline": "...", "headline_en": "...", "detail": "...", "detail_en": "..."}]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
