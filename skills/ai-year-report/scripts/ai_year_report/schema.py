"""共享数据契约：适配器、统计引擎与前端渲染器的唯一数据结构定义。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


MODEL_FAMILIES = ("Claude", "Codex/GPT", "Gemini", "DeepSeek", "Qwen", "Other")


def normalize_model_family(model_name: str, source: str = "") -> str:
    """将原始模型标识归一化为展示用的模型家族名。"""
    text = (model_name or "").lower()
    src = (source or "").lower()

    if any(k in text for k in ("claude", "sonnet", "opus", "haiku")):
        return "Claude"
    if any(k in text for k in ("deepseek", "r1", "v3")):
        return "DeepSeek"
    if any(k in text for k in ("gemini", "gemma", "antigravity")):
        return "Gemini"
    if any(k in text for k in ("gpt", "codex", "o1", "o3", "o4", "openai")):
        return "Codex/GPT"
    if any(k in text for k in ("qwen", "qwq", "tongyi")):
        return "Qwen"

    # 若日志缺失模型字段，按来源客户端推断默认主力家族
    if "claude" in src:
        return "Claude"
    if "codex" in src:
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
    source: str  # "claude_code" | "codex" | "antigravity" | "cursor" | "cherry_studio" | "chatgpt_export"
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
    """由 Agent 或默认规则生成的年度点评与代表性攻关复盘（可由 Skill 二次注入）。"""

    persona_title: str = ""
    persona_subtitle: str = ""
    roast_line: str = ""  # 一句毒舌/走心金句
    share_copy: str = ""  # 3 行发圈/发推短文案
    highlights: List[Dict[str, str]] = field(default_factory=list)
    # highlights 每项格式: {"month": "2026-08", "title": "...", "summary": "...", "tag": "..."}


@dataclass
class WrappedReport:
    """统计引擎输出、前端模板直接消费的完整年度报告 JSON 契约。"""

    meta: Dict[str, Any]
    # {"year": 2026, "generated_at": "...", "version": "0.1.0", "sources_found": [...], "total_files_scanned": 0}
    overview: Dict[str, Any]
    # {
    #   "total_sessions": int, "total_turns": int, "user_messages": int, "assistant_messages": int,
    #   "total_chars": int, "estimated_tokens": int, "input_tokens": int, "output_tokens": int,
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
    # 长度 24，每小时用户发言/互动次数（0..23）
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
    # {"code": "NIGHT-ARCHITECT", "title": "...", "badge": "...", "traits": ["...", "...", "..."], "summary": "..."}
    top_keywords: List[Dict[str, Any]]
    # [{"word": "...", "count": int}]
    projects_raw: List[Dict[str, Any]]
    # [{"name": "ai-wrapped", "sessions": int, "turns": int}]
    projects_safe: List[Dict[str, Any]]
    # [{"name": "Project #1", "sessions": int, "turns": int}]
    ai_commentary: Dict[str, Any] = field(default_factory=lambda: asdict(AICommentary()))
    fun_stats: Dict[str, Any] = field(default_factory=dict)
    # {
    #   "weekend_pct": float, "weekend_label": "周末也在卷" | ...,
    #   "avg_user_chars": int, "prompt_style": "惜字如金派" | ...,
    #   "ai_reply_ratio": float, "saved_hours": float, "saved_workdays": float,
    #   "busiest_day": {"date": "...", "turns": int, "tokens": int}
    # }
    milestones: List[Dict[str, Any]] = field(default_factory=list)
    # [{"date": "2026-11-18", "tag": "初次相遇", "headline": "...", "detail": "..."}]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
