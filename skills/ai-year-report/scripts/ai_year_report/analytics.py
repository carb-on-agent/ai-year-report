"""年度 AI 使用记录核心统计引擎（纯 Python 3.9+ 标准库）。"""

from __future__ import annotations

import copy
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_year_report import __version__
from ai_year_report.sanitizer import (
    build_safe_project_map,
    is_synthetic_user_message,
    project_name_pattern,
    public_terms,
    sanitize_text,
)
from ai_year_report.schema import (
    AICommentary,
    MODEL_FAMILIES,
    MessageRecord,
    SessionRecord,
    WrappedReport,
    normalize_model_family,
)

# 各模型家族参考单价（USD / 1M tokens: (input_price, output_price)）
_MODEL_PRICING_USD_PER_M: Dict[str, Tuple[float, float]] = {
    "Claude": (3.00, 15.00),
    "Codex/GPT": (2.50, 10.00),
    "Gemini": (1.25, 5.00),
    "DeepSeek": (0.27, 1.10),
    "Qwen": (0.40, 1.20),
    "Other": (1.50, 6.00),
}

# 《三体》三部曲全集约 88 万字
_THREE_BODY_CHARS = 880_000.0

# 礼貌词匹配规则（展示名, 正则）
_POLITE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("谢谢", re.compile(r"谢谢|多谢|感谢|谢了")),
    ("请", re.compile(r"(?<![申邀提])请(?![求教假帖])")),
    ("麻烦", re.compile(r"麻烦|劳烦|有劳")),
    ("辛苦", re.compile(r"辛苦")),
    ("拜托", re.compile(r"拜托")),
    ("不好意思", re.compile(r"不好意思|抱歉")),
    ("thanks", re.compile(r"\b(?:thanks?|thank\s+you|thx|ty)\b", re.IGNORECASE)),
    ("please", re.compile(r"\b(?:please|pls|plz)\b", re.IGNORECASE)),
    ("appreciate", re.compile(r"\bappreciate\b", re.IGNORECASE)),
)

# 暴躁 / 纠偏词匹配规则（展示名, 正则）
_IMPATIENT_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("不对", re.compile(r"不对|不是这样|不是这个")),
    ("错了", re.compile(r"错了|搞错|改错|写错|又错")),
    ("重来", re.compile(r"重来|重新来|重新写|重写")),
    ("别瞎编", re.compile(r"别瞎编|别胡说|胡说|瞎编|乱写|别乱改")),
    ("不行", re.compile(r"不行|没用|根本没|还是不行|还是报错")),
    ("wrong", re.compile(r"\b(?:wrong|incorrect)\b", re.IGNORECASE)),
    ("fix", re.compile(r"\b(?:fix\s+(?:it|this)|still\s+broken|broken)\b", re.IGNORECASE)),
    ("again", re.compile(r"\b(?:try\s+again|redo|nope|wtf)\b", re.IGNORECASE)),
)

# 中英文常见技术/主题词典（优先识别高价值中文术语）
_ZH_TECH_TERMS: Tuple[str, ...] = (
    "架构", "重构", "性能", "优化", "测试", "单测", "部署", "发布", "文档", "需求",
    "接口", "数据库", "前端", "后端", "全栈", "算法", "模型", "提示词", "论文", "实验",
    "脚本", "爬虫", "组件", "样式", "动画", "脱敏", "权限", "登录", "缓存", "并发",
    "异步", "日志", "报错", "调试", "打包", "容器", "镜像", "代理", "网络", "数据",
    "统计", "可视化", "图表", "模板", "插件", "工具", "工作流", "自动化", "定时任务",
    "代码审查", "单元测试", "集成测试", "环境变量", "配置文件", "数据结构", "正则表达式",
    "求解", "仿真", "调度", "路径规划", "机器学习", "深度学习", "神经网络", "强化学习",
    "微调", "推理", "检索", "向量", "文献", "审稿", "公式", "矩阵", "回归", "聚类",
    "预测", "渲染", "编译", "分布式", "微服务",
)
_ZH_TECH_PATTERN = re.compile("|".join(sorted(_ZH_TECH_TERMS, key=len, reverse=True)))

# 常见英文高价值技术词正则与清洗规则
_EN_WORD_PATTERN = re.compile(r"\b[A-Za-z][A-Za-z0-9_+#.-]{1,23}\b")
_URL_STRIP_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_XML_TAG_STRIP_RE = re.compile(r"</?[A-Za-z_][A-Za-z0-9_.:-]{0,60}(?:\s+[^<>]{0,120})?>")
_HEX_OR_ID_RE = re.compile(r"(?:[0-9a-f]{7,}|v?\d+(?:[._-]\d+)*|[a-z]\d{1,4})$")

# 英文停用词（过滤无信息量高频词、附件/文件路径、多智能体框架与代码通用噪点词）
_EN_STOPWORDS = frozenset(
    {
        # 常见英文虚词 / 代词 / 动词
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "you", "your", "yours", "can", "will", "just",
        "use", "uses", "using", "used", "make", "makes", "made", "making", "into", "onto",
        "out", "all", "one", "two", "three", "four", "five", "get", "gets", "got",
        "set", "sets", "add", "added", "run", "runs", "running", "try", "see", "let",
        "how", "what", "when", "where", "why", "who", "which", "there", "their", "them",
        "they", "these", "those", "then", "than", "also", "more", "most", "less", "much",
        "many", "some", "any", "each", "every", "only", "very", "here", "should", "would",
        "could", "must", "shall", "might", "may", "please", "thanks", "thank", "help",
        "need", "needs", "want", "wants", "like", "know", "look", "work", "works",
        "working", "does", "did", "doing", "been", "being", "dont", "don", "true", "false",
        "none", "null", "undefined", "about", "above", "below", "under", "over", "between",
        "through", "during", "without", "within", "across", "around", "before", "after",
        "because", "since", "while", "though", "although", "unless", "until", "whether",
        "either", "neither", "however", "therefore", "instead", "otherwise", "already",
        "still", "again", "always", "never", "actually", "really", "maybe", "sure", "well",
        "other", "others", "same", "different", "another", "both", "such", "own", "our",
        "his", "her", "its", "him", "she", "yes", "okay", "hello", "sorry",
        "following", "based", "include", "including", "included", "exclude", "ensure",
        "verify", "confirm", "support", "supports", "supported", "handle", "keep", "show",
        "give", "take", "find", "move", "copy", "paste", "edit", "modify", "replace",
        "insert", "append", "clear", "reset", "skip", "wait", "retry", "follow", "provide",
        "require", "requires", "required", "apply", "avoid", "return", "returns", "pass",
        # 脱敏占位符 / 协议域词
        "redacted", "redacted_path", "redacted_key", "redacted_email", "redacted_ip",
        "redacted_phone", "redacted_token", "redacted_jwt", "redacted_private_key",
        "http", "https", "www", "com", "org", "net", "localhost",
        # 多智能体框架 / 附件 / 目录文档 / 媒体扩展名噪点词
        "orca", "orca_session_id", "session_id", "task_id", "dispatch_id", "message_id",
        "request_id", "conversation_id", "thread_id", "worktree", "worktrees",
        "attachment", "attachments", "attached", "folder", "folders", "directory",
        "directories", "dir", "dirs", "instruction", "instructions", "document",
        "documents", "doc", "docs", "coordinator", "subagent", "subagents", "worker",
        "workers", "swarm", "verifier", "monitor", "dispatch", "brief", "roster", "board",
        "workspace", "workspaces", "project", "projects", "repo", "repos",
        "png", "jpg", "jpeg", "gif", "webp", "bmp", "ico", "mp4", "mp3", "wav", "mov",
        "webm", "zip", "tar", "txt", "docx", "xlsx", "pptx", "pdf",
        "image", "images", "img", "screenshot", "screenshots", "photo", "media",
        "file", "files", "filename", "filepath", "path", "paths", "tmp", "temp", "tmpdir",
        "temporary", "desktop", "downloads", "users", "home", "root", "readme",
        # 任务 / 文档结构 / 通用英文提示词噪点
        "task", "tasks", "number", "numbers", "num", "title", "titles", "order", "orders",
        "step", "steps", "part", "parts", "section", "sections", "page", "pages",
        "card", "cards", "note", "notes", "comment", "comments", "summary", "detail",
        "details", "report", "reports", "issue", "issues", "problem", "problems",
        "question", "questions", "answer", "answers", "example", "examples", "sample",
        "samples", "case", "cases", "change", "changes", "diff", "patch", "draft",
        "review", "feedback", "plan", "goal", "scope", "target", "rule", "rules", "spec",
        "format", "version", "style", "theme", "color", "colors", "size", "width",
        "height", "length", "left", "right", "top", "bottom", "center", "first", "second",
        "third", "last", "next", "prev", "previous", "current", "latest", "final", "full",
        "empty", "clean", "new", "old", "big", "small", "long", "short", "high", "low",
        "good", "best", "better", "main", "base", "core", "raw", "safe", "real", "actual",
        "exact", "direct", "global", "public", "private", "static", "valid", "invalid",
        "missing", "found", "match", "matched", "matches", "done", "todo", "fix", "fixed",
        "date", "year", "month", "day", "hour", "minute", "week", "today", "now", "turn",
        "turns", "word", "words", "char", "chars", "label", "labels", "tag", "tags",
        "field", "fields", "row", "rows", "col", "cols", "column", "columns", "table",
        "tables", "flag", "flags", "key", "keys", "link", "links", "ref", "refs", "url",
        "uri", "href", "view", "views", "display", "render", "auto", "manual", "custom",
        "normal", "simple", "basic", "extra", "build", "built",
        # 通用代码 / 工具调用 / 框架噪点词
        "tool", "tools", "const", "var", "text", "output", "input", "await", "async",
        "time", "exec", "local", "user", "users", "type", "types", "result", "results",
        "string", "call", "calls", "action", "actions", "line", "lines", "data", "json",
        "code", "value", "values", "name", "names", "error", "errors", "status", "message",
        "messages", "content", "item", "items", "list", "dict", "object", "index",
        "default", "defaults", "check", "checks", "start", "started", "stop", "stopped",
        "read", "write", "open", "close", "send", "load", "save", "update", "updates",
        "create", "created", "delete", "deleted", "remove", "removed", "import", "export",
        "class", "function", "method", "param", "params", "args", "kwargs", "self", "def",
        "print", "log", "logs", "info", "debug", "warn", "warning", "command", "stdout",
        "stderr", "stdin", "exit", "meta", "config", "option", "options", "mode", "state",
        "context", "session", "sessions", "system", "assistant", "role", "body", "header",
        "headers", "response", "request", "seconds", "wall", "button", "script", "scripts",
        "source", "sources", "src", "max_output_tokens", "completed", "retained", "cmd",
        "elapsed", "total", "count", "counts", "init", "setup", "enable", "enabled",
        "disable", "disabled", "fail", "failed", "success", "succeeded", "blocked",
        "commands", "cannot", "subject", "outcome", "chat", "utf8", "ascii", "base64",
        "rgba", "rgb", "px",
        # 多智能体编排 / 技能提示词模板 / 通用英文动词与副词噪点
        "orchestration", "orchestrator", "orchestrate", "distinguish", "distinguished",
        "mention", "mentioned", "mentions", "ask", "asks", "asked", "asking",
        "helper", "helpers", "finish", "finished", "finishing", "editor", "editors",
        "harness", "workflow", "workflows", "computed", "compute", "explicitly",
        "implicitly", "prefer", "preferred", "separate", "separately", "specify",
        "specified", "describe", "described", "explain", "explained", "tell", "told",
        "delegate", "delegated", "delegation", "invoke", "invoked", "parallel",
        "sequential", "background", "terminal", "terminals", "browser", "window",
        "windows", "available", "existing", "remaining", "complete", "completing",
        "completion", "ready", "waiting", "sleeping", "notify", "notified",
        "notification", "posted", "reply", "replies", "replied", "answered",
        "addressed", "choose", "chosen", "select", "selected", "decide", "decided",
        "determine", "determined", "assume", "assumed", "consider", "considered",
        "remember", "understand", "believe", "think", "thought", "expect", "expected",
        "seem", "seems", "appear", "appears", "become", "becomes", "remain", "remains",
        "stay", "keeps", "kept", "hold", "bring", "deliver", "delivered", "receive",
        "received", "accept", "accepted", "reject", "rejected", "allow", "allows",
        "allowed", "prevent", "trigger", "triggered", "manage", "managed", "control",
        "process", "processed", "execute", "executed", "perform", "performed",
        "produce", "produced", "generate", "generated", "creating", "building",
        "updating", "modifying", "changing", "replacing", "removing", "deleting",
        "inspect", "inspected", "validate", "validated", "compare", "compared",
        "analyze", "analyzed", "search", "searched", "query", "fetch", "parse",
        "parsed", "convert", "converted", "extract", "extracted", "collect", "collected",
        "combine", "combined", "measure", "calculate", "calculated", "estimate",
        "estimated", "evaluate", "evaluated", "writes", "writing", "written", "reads",
        "reading", "loading", "saving", "sending", "sent", "share", "shared", "submit",
        "submitted", "approve", "approved", "respond", "responded", "record", "recorded",
        "track", "tracked", "ignore", "ignored", "solve", "solved", "resolve", "resolved",
        "improve", "improved", "upgrade", "upgraded", "simplify", "extend", "reduce",
        "limit", "limits", "protect", "cover", "touch", "affect", "depend", "depends",
        "offer", "assign", "assigned", "claim", "claimed", "handoff", "handover",
        "slice", "slices", "artifact", "artifacts", "snippet", "snippets", "quote",
        "quoted", "reference", "references", "guide", "guides", "template", "templates",
        "schema", "contract", "interface", "module", "modules", "package", "packages",
        "library", "plugin", "plugins", "feature", "features", "setting", "settings",
        "behavior", "pattern", "patterns", "logic", "reason", "reasons", "purpose",
        "intent", "overview", "stage", "phase", "round", "attempt", "event", "events",
        "notice", "bugs", "commit", "commits", "branch", "branches", "release", "test",
        "tests", "testing", "suite", "mock", "entry", "entries", "element", "elements",
        "block", "blocks", "token", "tokens", "byte", "bytes", "rate", "ratio",
        "percent", "pct", "score", "scores", "rank", "level", "levels", "tier", "amount",
        "range", "bound", "bounds", "margin", "padding", "gap", "space", "depth",
        "angle", "radius", "scale", "offset", "point", "points", "pixel", "pixels",
        "frame", "frames", "layer", "layers", "panel", "modal", "popup", "menu", "icon",
        "icons", "badge", "badges", "pill", "pills", "chip", "chips", "tile", "tiles",
        "grid", "chart", "charts", "bar", "bars", "box", "boxes", "border", "shadow",
        "glow", "fill", "stroke", "font", "fonts", "bold", "align", "themes", "dark",
        "light", "site", "web", "app", "apps", "client", "server", "host", "port",
        "remote", "online", "offline", "sync", "native", "pure", "fast", "slow", "large",
        "wide", "narrow", "soft", "hard", "bright", "plain", "minor", "major", "head",
        "tail", "front", "side", "inner", "outer", "upper", "lower", "fresh", "early",
        "late", "quick", "half", "blank", "zero", "single", "double", "multi", "equal",
        "bad", "worst", "nice", "fine", "free", "busy", "active", "idle", "solid",
        "flat", "sharp", "human", "owner", "author", "directly", "immediately",
        "automatically", "manually", "exactly", "simply", "clearly", "briefly",
        "strictly", "safely", "cleanly", "properly", "correctly", "fully", "completely",
        "especially", "usually", "typically", "normally", "generally", "currently",
        "recently", "previously", "finally", "initially", "locally", "globally",
        "publicly", "whenever", "whatever", "beyond", "toward", "towards", "against",
        "inside", "outside", "versus", "settled", "selection", "preamble", "topics",
    }
)

# 过于泛化的纯确认类口水词（优先过滤，避免全员撞词「可以/好的/继续」）
_GENERIC_CATCHPHRASES = frozenset(
    {
        "可以", "可以的", "好的", "好吧", "行", "行的", "嗯", "嗯嗯",
        "然后", "继续", "开始", "开始吧", "确认", "同意", "没问题",
        "收到", "知道了", "明白", "是的", "对的", "好", "谢谢", "谢谢你",
        "辛苦了", "ok", "okay", "yes", "yep", "yup", "sure", "lgtm",
        "continue", "proceed", "done", "go", "go ahead", "thanks", "thank you",
    }
)

# 常见标准技术词大小写规范化
_CANONICAL_EN_CASE: Dict[str, str] = {
    "python": "Python",
    "typescript": "TypeScript",
    "javascript": "JavaScript",
    "react": "React",
    "vue": "Vue",
    "svelte": "Svelte",
    "nextjs": "Next.js",
    "next.js": "Next.js",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "vite": "Vite",
    "tailwind": "Tailwind",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "k8s": "K8s",
    "git": "Git",
    "github": "GitHub",
    "sql": "SQL",
    "sqlite": "SQLite",
    "mysql": "MySQL",
    "postgres": "Postgres",
    "postgresql": "PostgreSQL",
    "mongodb": "MongoDB",
    "redis": "Redis",
    "kafka": "Kafka",
    "duckdb": "DuckDB",
    "api": "API",
    "rest": "REST",
    "graphql": "GraphQL",
    "grpc": "gRPC",
    "html": "HTML",
    "css": "CSS",
    "svg": "SVG",
    "canvas": "Canvas",
    "webgl": "WebGL",
    "webaudio": "WebAudio",
    "wasm": "WebAssembly",
    "json": "JSON",
    "yaml": "YAML",
    "markdown": "Markdown",
    "latex": "LaTeX",
    "bibtex": "BibTeX",
    "overleaf": "Overleaf",
    "zotero": "Zotero",
    "cli": "CLI",
    "llm": "LLM",
    "rag": "RAG",
    "mcp": "MCP",
    "agent": "Agent",
    "skill": "Skill",
    "prompt": "Prompt",
    "claude": "Claude",
    "codex": "Codex",
    "gemini": "Gemini",
    "cursor": "Cursor",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "deepseek": "DeepSeek",
    "qwen": "Qwen",
    "vllm": "vLLM",
    "ollama": "Ollama",
    "langchain": "LangChain",
    "huggingface": "HuggingFace",
    "transformers": "Transformers",
    "rust": "Rust",
    "golang": "Go",
    "java": "Java",
    "kotlin": "Kotlin",
    "swift": "Swift",
    "julia": "Julia",
    "matlab": "MATLAB",
    "bash": "Bash",
    "shell": "Shell",
    "linux": "Linux",
    "macos": "macOS",
    "pytest": "Pytest",
    "unittest": "Unittest",
    "playwright": "Playwright",
    "regex": "Regex",
    "oauth": "OAuth",
    "ssh": "SSH",
    "nginx": "Nginx",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    "cuda": "CUDA",
    "pandas": "Pandas",
    "polars": "Polars",
    "numpy": "NumPy",
    "scipy": "SciPy",
    "sklearn": "sklearn",
    "xgboost": "XGBoost",
    "lightgbm": "LightGBM",
    "matplotlib": "Matplotlib",
    "plotly": "Plotly",
    "echarts": "ECharts",
    "gurobi": "Gurobi",
    "cplex": "CPLEX",
    "ortools": "OR-Tools",
    "milp": "MILP",
    "networkx": "NetworkX",
    "geopandas": "GeoPandas",
    "sumo": "SUMO",
    "qgis": "QGIS",
    "opencv": "OpenCV",
    "ffmpeg": "FFmpeg",
    "chrome": "Chrome",
    "chromium": "Chromium",
    "electron": "Electron",
    "tauri": "Tauri",
    "flutter": "Flutter",
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
_ISO_FRAC_RE = re.compile(r"\.(\d+)")
_SOURCE_LABELS: Dict[str, str] = {
    "claude_code": "Claude Code",
    "codex": "Codex CLI",
    "antigravity": "Antigravity",
    "cursor": "Cursor",
    "opencode": "OpenCode",
    "gemini_cli": "Gemini CLI",
    "cline": "Cline",
    "roo_code": "Roo Code",
    "kilo_code": "Kilo Code",
    "kiro": "Kiro",
    "deepseek_harness": "DeepSeek Harness",
    "cherry_studio": "Cherry Studio",
    "chatbox": "Chatbox",
    "chatgpt_export": "ChatGPT",
    "claude_export": "Claude Web",
    "deepseek_export": "DeepSeek",
}


def _parse_iso_datetime(raw: Optional[str]) -> Optional[datetime]:
    """兼容 Python 3.9+ 解析 ISO-8601 时间戳并转换为本地时区。"""
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # Python 3.9/3.10 fromisoformat 仅支持 3/6 位小数秒，统一归一化为 6 位微秒
    text = _ISO_FRAC_RE.sub(lambda m: "." + m.group(1).ljust(6, "0")[:6], text)
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        # 兜底支持仅日期格式 YYYY-MM-DD
        try:
            d = date.fromisoformat(text[:10])
            return datetime(d.year, d.month, d.day)
        except ValueError:
            return None
    if dt.tzinfo is not None:
        return dt.astimezone()
    return dt


def _estimate_tokens_from_text(text: str) -> int:
    """按中文约 1.5 字/token、英文及其他字符约 4 字/token 估算 token 数。"""
    if not text:
        return 0
    cjk_count = len(_CJK_RE.findall(text))
    other_count = len(text) - cjk_count
    est = (cjk_count / 1.5) + (other_count / 4.0)
    return max(1, int(round(est))) if text.strip() else 0


def _clean_project_name(raw: str) -> str:
    """规范化原始项目名（提取末级目录名，去除多余空白）。"""
    text = (raw or "").strip()
    if not text:
        return ""
    # 若适配器传入了完整路径，仅取末级目录名作为展示名
    if "/" in text or "\\" in text:
        parts = [p for p in re.split(r"[/\\]+", text) if p]
        if parts:
            text = parts[-1]
    return text


def _normalize_session_family(session: SessionRecord) -> str:
    """统一会话归属的模型家族。"""
    if session.model_family in MODEL_FAMILIES and session.model_family != "Other":
        return session.model_family
    if session.model_raw:
        return normalize_model_family(session.model_raw, session.source)
    for msg in session.messages:
        if msg.model:
            fam = normalize_model_family(msg.model, session.source)
            if fam != "Other":
                return fam
    return normalize_model_family(session.model_raw or session.model_family, session.source)


def _compute_longest_streak(active_dates: Sequence[date]) -> int:
    """计算最长连续活跃天数。"""
    if not active_dates:
        return 0
    sorted_days = sorted(set(active_dates))
    longest = 1
    current = 1
    for prev, curr in zip(sorted_days, sorted_days[1:]):
        if (curr - prev).days == 1:
            current += 1
            if current > longest:
                longest = current
        else:
            current = 1
    return longest


def _build_heatmap(year: int, daily_counts: Dict[str, int]) -> List[Dict[str, Any]]:
    """生成覆盖目标年份全年（365/366 天）的 GitHub 风格热力图数据。"""
    non_zero = sorted(c for c in daily_counts.values() if c > 0)
    if non_zero:
        n = len(non_zero)
        q1 = non_zero[min(n - 1, int(n * 0.25))]
        q2 = non_zero[min(n - 1, int(n * 0.50))]
        q3 = non_zero[min(n - 1, int(n * 0.75))]
    else:
        q1 = q2 = q3 = 0

    def _level(cnt: int) -> int:
        if cnt <= 0:
            return 0
        if cnt <= q1:
            return 1
        if cnt <= q2:
            return 2
        if cnt <= q3:
            return 3
        return 4

    start = date(year, 1, 1)
    end = date(year, 12, 31)
    result: List[Dict[str, Any]] = []
    cur = start
    while cur <= end:
        key = cur.isoformat()
        cnt = daily_counts.get(key, 0)
        result.append({"date": key, "count": cnt, "level": _level(cnt)})
        cur += timedelta(days=1)
    return result


def _extract_catchphrases(
    user_texts: Sequence[str], projects: Optional[re.Pattern[str]], limit: int = 6
) -> List[Dict[str, Any]]:
    """从用户高频短句与句首口头禅中提取最具个人风格的表达。"""
    counter: Counter[str] = Counter()
    for raw in user_texts:
        if is_synthetic_user_message(raw):
            continue
        safe = sanitize_text(raw, projects)
        # 仅取第一行或按中英文句读切分后的短句
        first_line = safe.strip().splitlines()[0].strip() if safe.strip() else ""
        if not first_line:
            continue
        # 过滤附件占位符与多智能体框架系统短语
        if (
            first_line.startswith(("[", "<", "/", "#"))
            or "Image #" in first_line
            or "Orca restarted" in first_line
            or "[REDACTED" in first_line
        ):
            continue
        # 若整句很短（2~18 字符），直接作为完整口头禅候选
        compact = re.sub(r"\s+", " ", first_line).strip(" ，,。.!！?？:：;；")
        if 2 <= len(compact) <= 18 and "[REDACTED" not in compact:
            counter[compact] += 1
            continue
        # 否则取首个分句（如“帮我看一下”、“继续优化”）
        clause = re.split(r"[，,。.!！?？:：;；]", first_line)[0].strip()
        if 2 <= len(clause) <= 14 and "[REDACTED" not in clause:
            counter[clause] += 1

    # 仅保留出现 >= 2 次的真正“口头禅”，优先过滤纯确认类泛化短句
    meaningful = [
        {"phrase": p, "count": c}
        for p, c in counter.most_common(limit * 6)
        if c >= 2 and p.lower() not in _GENERIC_CATCHPHRASES
    ]
    if meaningful:
        return meaningful[:limit]
    fallback = [{"phrase": p, "count": c} for p, c in counter.most_common(limit * 2) if c >= 2]
    return fallback[:limit]


def _extract_keywords(
    user_texts: Sequence[str], projects: Optional[re.Pattern[str]], limit: int = 20
) -> List[Dict[str, Any]]:
    """仅从过滤后的真实用户消息中提取高价值中英文技术与主题关键词（已提前脱敏并去除框架/文件噪点）。"""
    counter: Counter[str] = Counter()
    for raw in user_texts:
        if is_synthetic_user_message(raw):
            continue
        safe = sanitize_text(raw, projects)
        if not safe:
            continue
        # 1. 中文技术/主题词典匹配
        for zh_match in _ZH_TECH_PATTERN.findall(safe):
            counter[zh_match] += 1
        # 2. 英文技术词匹配（先剥离 URL 与 XML/HTML 标签，避免框架标签与路径碎片混入）
        en_source = _XML_TAG_STRIP_RE.sub(" ", _URL_STRIP_RE.sub(" ", safe))
        for en_match in _EN_WORD_PATTERN.findall(en_source):
            lower = en_match.lower().strip("._-")
            if len(lower) < 2 or lower in _EN_STOPWORDS:
                continue
            if lower.isdigit() or lower.startswith(("redacted", "orca", "tmp_")):
                continue
            if lower.endswith(
                ("_id", "_ids", "_path", "_paths", "_file", "_files", "_dir", "_dirs", "_url", "_uri", "_tmp")
            ):
                continue
            canonical = _CANONICAL_EN_CASE.get(lower)
            if canonical:
                counter[canonical] += 1
                continue
            # 过滤带扩展名的文件名（如 image.png / app.py）与纯版本号/十六进制哈希
            if "." in lower:
                continue
            if _HEX_OR_ID_RE.fullmatch(lower) and re.search(r"\d", lower):
                continue
            # 过滤框架风格蛇形/短横线标识符（如 orca_session_id、task_order、file-path）
            if "_" in lower or "-" in lower:
                parts = [p for p in re.split(r"[_-]+", lower) if p]
                if not parts or lower.count("_") >= 2 or any(p in _EN_STOPWORDS for p in parts):
                    continue
            if len(lower) >= 3 and re.search(r"[a-z]", lower):
                counter[en_match if en_match.isupper() and len(en_match) <= 6 else lower] += 1

    return [{"word": w, "count": c} for w, c in counter.most_common(limit)]


def _tone_scan_window(text: str) -> str:
    """对超长粘贴消息仅截取首尾人类指令窗口，防止粘贴文档/报错里的词污染礼貌率。"""
    stripped = text.strip()
    if len(stripped) <= 600:
        return stripped
    return stripped[:350] + "\n" + stripped[-150:]


def _analyze_tone(user_texts: Sequence[str], projects: Optional[re.Pattern[str]]) -> Dict[str, Any]:
    """统计礼貌度、暴躁/纠偏度、风格称号与口头禅。"""
    polite_counts: Counter[str] = Counter()
    impatient_counts: Counter[str] = Counter()

    for text in user_texts:
        if not text:
            continue
        window = _tone_scan_window(text)
        for label, pat in _POLITE_PATTERNS:
            hits = len(pat.findall(window))
            if hits:
                polite_counts[label] += hits
        for label, pat in _IMPATIENT_PATTERNS:
            hits = len(pat.findall(window))
            if hits:
                impatient_counts[label] += hits

    polite_total = sum(polite_counts.values())
    impatient_total = sum(impatient_counts.values())
    denom = polite_total + impatient_total
    polite_ratio = round(polite_total / denom, 3) if denom > 0 else 0.5

    if polite_ratio >= 0.65:
        style_label = "客气型"
    elif polite_ratio <= 0.35:
        style_label = "直接型"
    else:
        style_label = "克制型"

    return {
        "polite_count": polite_total,
        "impatient_count": impatient_total,
        "polite_ratio": polite_ratio,
        "style_label": style_label,
        "top_polite_words": [{"word": w, "count": c} for w, c in polite_counts.most_common(5)],
        "top_impatient_words": [{"word": w, "count": c} for w, c in impatient_counts.most_common(5)],
        "catchphrases": _extract_catchphrases(user_texts, projects),
    }


def _determine_chronotype(peak_hour: int, late_pct: float) -> str:
    """根据峰值时段与凌晨占比判定作息类型。"""
    if late_pct >= 18.0 or peak_hour in (0, 1, 2, 3, 4, 5):
        return "深夜常客"
    if peak_hour in (21, 22, 23):
        return "夜间活跃"
    if peak_hour in (6, 7, 8, 9):
        return "清晨活跃"
    if peak_hour in (10, 11, 12, 13, 14, 15, 16, 17):
        return "白天主力"
    return "傍晚活跃"


def _determine_persona(
    overview: Dict[str, Any],
    tone: Dict[str, Any],
    late_night: Dict[str, Any],
    models: List[Dict[str, Any]],
    sources: List[Dict[str, Any]],
    avg_user_prompt_chars: float,
) -> Dict[str, Any]:
    """综合使用作息、语气、对话深度与工具习惯判定年度使用风格。"""
    total_turns = max(1, overview["total_turns"])
    tool_density = overview["tool_calls"] / total_turns
    late_pct = late_night["late_pct"]
    peak_hour = late_night["peak_hour"]
    polite_ratio = tone["polite_ratio"]
    impatient_count = tone["impatient_count"]
    polite_count = tone["polite_count"]
    longest_turns = (late_night.get("longest_session") or {}).get("turns", 0)
    avg_turns = overview["avg_turns_per_session"]
    top_model = models[0]["family"] if models else "AI"

    # 1. 深夜常客
    if late_pct >= 18.0 or (overview["total_sessions"] > 0 and peak_hour in (0, 1, 2, 3, 4, 5)):
        return {
            "code": "NIGHT-ARCHITECT",
            "title": "深夜常客",
            "title_en": "Night Owl",
            "badge": "🌙 夜间高产",
            "traits": ["凌晨时段活跃", f"主力使用 {top_model}", "夜间连续推进"],
            "summary": "不少重要对话都发生在深夜到凌晨，越晚越能沉下来推进工作。",
        }

    # 2. 直接效率派
    if polite_ratio <= 0.35 and impatient_count >= 5:
        return {
            "code": "CYBER-FOREMAN",
            "title": "直接效率派",
            "title_en": "Direct Driver",
            "badge": "⚡ 直给高效",
            "traits": ["直奔问题本身", "频繁指出偏差", "结果导向明显"],
            "summary": "提问直截了当，发现偏差立刻要求重做，把时间全花在结果上。",
        }

    # 3. 长对话深挖派
    if longest_turns >= 40 or avg_turns >= 12.0:
        return {
            "code": "DEBUG-BERSERKER",
            "title": "长对话深挖派",
            "title_en": "Deep Diver",
            "badge": "🔥 长线深挖",
            "traits": ["单题连续追问", "多轮逐步收敛", "不留悬而未决"],
            "summary": "习惯在同一个对话里连续追问几十轮，直到把细节全部敲定。",
        }

    # 4. 多工具并用派
    if tool_density >= 1.2 or len(sources) >= 3 or len(models) >= 3:
        return {
            "code": "FULLSTACK-DISPATCHER",
            "title": "多工具并用派",
            "title_en": "Multi-Tool Builder",
            "badge": "🎛️ 多端切换",
            "traits": ["多款工具配合", "高频调用工具", "按场景切模型"],
            "summary": "不局限于单一入口，按任务特点在多款工具和模型之间灵活切换。",
        }

    # 5. 温和沟通派
    if polite_ratio >= 0.70 and polite_count >= 5:
        return {
            "code": "GENTLE-COCREATOR",
            "title": "温和沟通派",
            "title_en": "Polite Partner",
            "badge": "🌿 礼貌克制",
            "traits": ["常用礼貌措辞", "表达平稳耐心", "循序引导修改"],
            "summary": "习惯用礼貌、平稳的语气交代需求，即使需要返工也保持耐心。",
        }

    # 6. 清晰提问派（兜底）
    prompt_trait = "偏好详细背景" if avg_user_prompt_chars >= 120 else "偏好简短指令"
    return {
        "code": "PROMPT-POET",
        "title": "清晰提问派",
        "title_en": "Clear Prompter",
        "badge": "✨ 结构清晰",
        "traits": [prompt_trait, f"主力使用 {top_model}", "目标明确直接"],
        "summary": "表达条理清楚，习惯给出明确上下文，稳步推进每一步任务。",
    }


def _build_default_commentary(
    year: int,
    overview: Dict[str, Any],
    models: List[Dict[str, Any]],
    tone: Dict[str, Any],
    late_night: Dict[str, Any],
    monthly: List[Dict[str, Any]],
    persona: Dict[str, Any],
    synergy_score: int = 0,
) -> Dict[str, Any]:
    """生成离线直出也具可读性的中英双语默认年度点评（严格基于真实统计，零幻觉）。"""
    top_model = models[0]["family"] if models else "AI"
    top_model_pct = models[0]["pct"] if models else 0.0
    total_turns = overview["total_turns"]
    active_days = overview["active_days"]
    books = overview["books_equivalent"]
    cost = overview["estimated_cost_usd"]
    style_label = tone["style_label"]
    late_sessions = late_night["late_sessions"]
    longest = late_night.get("longest_session") or {}
    latest = late_night.get("latest_moment") or {}

    subtitle = (
        f"{year} 年累计活跃 {active_days} 天 · 主力模型 {top_model}（{top_model_pct:.1f}%）· {style_label}"
        if total_turns > 0
        else f"{year} 年还没有检测到足够的本地对话记录"
    )

    # 按最突出的行为反差生成克制平实的中英默认小结（仅引用真实统计数据，绝不编造）
    polite_pct = round(float(tone.get("polite_ratio") or 0.0) * 100.0, 1)
    latest_time = latest.get("time") or ""
    if total_turns == 0:
        roast_line = "这一年本地还没有留下足够的对话记录。"
        roast_line_en = "No substantial local conversation logs recorded yet this year."
    elif late_sessions >= 5 and polite_pct >= 70.0 and latest_time:
        roast_line = (
            f"最晚用到凌晨 {latest_time}，礼貌用语占比仍有 {polite_pct:.1f}%，熬夜时也没丢掉客气。"
        )
        roast_line_en = (
            f"Active as late as {latest_time} while still keeping {polite_pct:.1f}% polite prompts."
        )
    elif late_sessions >= 5 and tone["impatient_count"] >= 10:
        roast_line = (
            f"全年 {late_sessions} 次在凌晨使用，顺手指出过 {tone['impatient_count']} 次不对或重来。"
        )
        roast_line_en = (
            f"{late_sessions} late-night sessions and {tone['impatient_count']} direct corrections this year."
        )
    elif late_sessions >= 5:
        roast_line = (
            f"全年有 {late_sessions} 次对话落在凌晨时段，最晚一次到了 {latest_time or '凌晨'}。"
        )
        roast_line_en = (
            f"{late_sessions} sessions after midnight, reaching as late as {latest_time or 'early morning'}."
        )
    elif tone["impatient_count"] > tone["polite_count"] and tone["impatient_count"] >= 3:
        roast_line = (
            f"全年说了 {tone['impatient_count']} 次「不对/重来」，只说了 {tone['polite_count']} 次礼貌词，沟通很直接。"
        )
        roast_line_en = (
            f"{tone['impatient_count']} direct corrections vs {tone['polite_count']} polite prompts — straight to the point."
        )
    elif books >= 1.0:
        roast_line = (
            f"这一年在 {active_days} 个活跃天里，累计交互字数相当于 {books:.1f} 套《三体》全集。"
        )
        roast_line_en = (
            f"Generated ~{books:.1f}x The Three-Body Problem in text across {active_days} active days."
        )
    else:
        roast_line = (
            f"全年完成 {total_turns:,} 轮对话、调用工具 {overview['tool_calls']:,} 次，主力使用 {top_model}。"
        )
        roast_line_en = (
            f"{total_turns:,} turns and {overview['tool_calls']:,} tool calls across {active_days} days with {top_model}."
        )

    tok_total = int(overview.get("estimated_tokens") or 0)
    tok_desc = (
        f"消耗 {tok_total / 1e8:.2f} 亿 Token（API 等价约 ${cost:,.0f}）"
        if tok_total >= 1e8
        else f"累计 {total_turns:,} 轮对话（约 {books:.1f} 套《三体》）"
    )
    score_desc = f"，综合分 {synergy_score}/99" if synergy_score > 0 else ""
    late_desc = f"，最晚用到 {latest_time}" if latest_time else ""
    share_copy = (
        f"我的 {year} AI 年度总结：{persona['title']}{score_desc}。\n"
        f"{tok_desc}{late_desc}，礼貌用语占比 {polite_pct:.1f}%，主力模型 {top_model}。"
    )

    highlights: List[Dict[str, str]] = []
    # 里程碑 1：年度最长会话
    if longest.get("turns", 0) > 0:
        l_date = longest.get("date") or f"{year}-01-01"
        highlights.append(
            {
                "month": l_date[:7],
                "title": f"单次最长 {longest['turns']} 轮",
                "summary": f"在 {longest.get('source') or 'AI 工具'} 中围绕 {longest.get('project_safe') or '核心项目'} 连续对话 {longest['turns']} 轮。",
                "tag": "长对话",
            }
        )

    # 里程碑 2：全年最活跃月份
    active_months = [m for m in monthly if m["turns"] > 0]
    if active_months:
        peak_month = max(active_months, key=lambda m: (m["turns"], m["sessions"]))
        highlights.append(
            {
                "month": peak_month["month"],
                "title": f"月度峰值：{peak_month['turns']} 轮对话",
                "summary": f"{peak_month['month']} 是全年最活跃的月份，主力工具为 {peak_month['top_source'] or 'AI'}，主力模型 {peak_month['top_model'] or top_model}。",
                "tag": "高峰月",
            }
        )

    # 里程碑 3：最晚一次互动
    if latest.get("time"):
        l_date = latest.get("date") or f"{year}-01-01"
        snippet = latest.get("snippet_safe") or "还在处理最后一个问题"
        highlights.append(
            {
                "month": l_date[:7],
                "title": f"最晚使用时间 {latest['time']}",
                "summary": f"在 {l_date} {latest['time']} 使用 {latest.get('source') or 'AI'}：「{snippet[:42]}」",
                "tag": "最晚时刻",
            }
        )

    commentary = AICommentary(
        persona_title=persona["title"],
        persona_title_en=persona.get("title_en") or "AI Collaborator",
        persona_subtitle=subtitle,
        roast_line=roast_line,
        roast_line_en=roast_line_en,
        share_copy=share_copy,
        highlights=highlights[:3],
    )
    return asdict(commentary)


def merge_commentary(report_dict: Dict[str, Any], commentary: Dict[str, Any]) -> Dict[str, Any]:
    """将 Agent 生成的 AICommentary JSON 安全合并进 WrappedReport 字典。"""
    merged = copy.deepcopy(report_dict)
    existing = dict(merged.get("ai_commentary") or {})

    for key in (
        "persona_title",
        "persona_title_en",
        "persona_subtitle",
        "roast_line",
        "roast_line_en",
        "share_copy",
    ):
        val = commentary.get(key)
        if isinstance(val, str) and val.strip():
            existing[key] = val.strip()

    raw_highlights = commentary.get("highlights")
    if isinstance(raw_highlights, list) and raw_highlights:
        cleaned_hl: List[Dict[str, str]] = []
        for item in raw_highlights:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            summary = str(item.get("summary") or "").strip()
            if not title and not summary:
                continue
            cleaned_hl.append(
                {
                    "month": str(item.get("month") or "").strip(),
                    "title": title,
                    "summary": summary,
                    "tag": str(item.get("tag") or "年度复盘").strip(),
                }
            )
        if cleaned_hl:
            existing["highlights"] = cleaned_hl[:5]

    merged["ai_commentary"] = existing

    # 若 Agent 定制了 persona_title / persona_title_en，同步更新展示标题但保留底层 code/traits
    if isinstance(merged.get("persona"), dict):
        if existing.get("persona_title"):
            merged["persona"]["title"] = existing["persona_title"]
        if existing.get("persona_title_en"):
            merged["persona"]["title_en"] = existing["persona_title_en"]

    return merged


def analyze_sessions(
    sessions: Sequence[SessionRecord],
    year: int,
    meta_extra: Optional[Dict[str, Any]] = None,
) -> WrappedReport:
    """将各数据源采集到的 SessionRecord 聚合计算为完整的 WrappedReport。"""
    meta_extra = dict(meta_extra or {})

    # 1. 按目标年份过滤会话（若某会话完全无时间戳则保留）
    filtered_sessions: List[Tuple[SessionRecord, Optional[datetime]]] = []
    for s in sessions:
        start_dt = _parse_iso_datetime(s.started_at)
        if start_dt is None:
            for m in s.messages:
                dt = _parse_iso_datetime(m.timestamp)
                if dt is not None:
                    start_dt = dt
                    break
        if start_dt is None:
            start_dt = _parse_iso_datetime(s.ended_at)
        if start_dt is not None and start_dt.year != year:
            continue
        filtered_sessions.append((s, start_dt))

    # 2. 遍历汇总各类指标
    total_sessions = len(filtered_sessions)
    total_turns = 0
    user_messages = 0
    assistant_messages = 0
    total_chars = 0
    total_input_tokens = 0
    total_cached_tokens = 0
    total_output_tokens = 0
    total_cost_usd = 0.0
    total_cache_saved_usd = 0.0
    total_tool_calls = 0

    model_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"sessions": 0, "turns": 0, "tokens": 0})
    source_stats: Dict[str, Dict[str, Any]] = {}
    daily_counts: Dict[str, int] = defaultdict(int)
    active_date_objs: List[date] = []
    hourly = [0] * 24

    monthly_sessions: Dict[str, int] = defaultdict(int)
    monthly_turns: Dict[str, int] = defaultdict(int)
    monthly_source_turns: Dict[str, Counter[str]] = defaultdict(Counter)
    monthly_model_turns: Dict[str, Counter[str]] = defaultdict(Counter)

    project_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"sessions": 0, "turns": 0})
    user_texts: List[str] = []
    total_user_chars = 0

    late_sessions = 0
    # latest_moment 评分规则：优先 00:00–05:59 中最晚（分钟数越大越晚），与 00–06 点分段口径一致；若无凌晨互动则取全天最晚
    best_late_moment: Optional[Tuple[int, int, Dict[str, str]]] = None
    longest_session_tuple: Optional[Tuple[int, int, Dict[str, Any]]] = None

    for s, start_dt in filtered_sessions:
        fam = _normalize_session_family(s)
        src_key = s.source or "unknown"
        src_label = s.source_label or _SOURCE_LABELS.get(src_key, src_key)

        s_user_msgs = [m for m in s.messages if m.role == "user"]
        s_real_user_msgs = [
            m for m in s_user_msgs if not is_synthetic_user_message((m.text or "").strip())
        ]
        s_asst_msgs = [m for m in s.messages if m.role == "assistant"]
        # 严格仅统计真实用户发言，不再将已被过滤的伪系统消息或全部 assistant 回复折算为对话轮数
        counted_user_msgs = s_real_user_msgs
        if s_user_msgs:
            s_turns = len(s_real_user_msgs)
        else:
            s_turns = 1 if s_asst_msgs else 0

        user_messages += len(counted_user_msgs)
        assistant_messages += len(s_asst_msgs)
        total_turns += s_turns

        # 字符与 Token 计算：仅累计真实用户消息与 AI 回复字符，防止系统注入块拉高《三体》换算与输入均值
        s_user_chars = sum(len(m.text or "") for m in s_real_user_msgs)
        s_asst_chars = sum(len(m.text or "") for m in s_asst_msgs)
        s_chars = s_user_chars + s_asst_chars
        total_chars += s_chars
        total_user_chars += s_user_chars

        msg_in_tokens = sum(max(0, m.input_tokens) for m in s.messages)
        msg_cached_tokens = sum(max(0, m.cached_input_tokens) for m in s.messages)
        msg_out_tokens = sum(max(0, m.output_tokens) for m in s.messages)
        s_in_tokens = max(max(0, s.input_tokens), msg_in_tokens)
        s_cached_tokens = min(s_in_tokens, max(max(0, s.cached_input_tokens), msg_cached_tokens))
        s_out_tokens = max(max(0, s.output_tokens), msg_out_tokens)

        if s_in_tokens == 0 and s_user_chars > 0:
            s_in_tokens = sum(_estimate_tokens_from_text(m.text or "") for m in s_real_user_msgs)
        if s_out_tokens == 0 and s_asst_chars > 0:
            s_out_tokens = sum(_estimate_tokens_from_text(m.text or "") for m in s_asst_msgs)

        total_input_tokens += s_in_tokens
        total_cached_tokens += s_cached_tokens
        total_output_tokens += s_out_tokens

        # Prompt Cache 读取按各厂商通用 10% 阶梯单价估算，避免缓存命中被按全价虚算
        s_uncached_in = max(0, s_in_tokens - s_cached_tokens)
        in_price, out_price = _MODEL_PRICING_USD_PER_M.get(fam, _MODEL_PRICING_USD_PER_M["Other"])
        total_cost_usd += (
            (s_uncached_in / 1_000_000.0) * in_price
            + (s_cached_tokens / 1_000_000.0) * (in_price * 0.10)
            + (s_out_tokens / 1_000_000.0) * out_price
        )
        if s_cached_tokens > 0:
            total_cache_saved_usd += (s_cached_tokens / 1_000_000.0) * (in_price * 0.90)

        msg_tool_calls = sum(max(0, m.tool_calls) for m in s.messages)
        s_tool_calls = max(max(0, s.tool_calls), msg_tool_calls)
        total_tool_calls += s_tool_calls

        # 模型与来源统计
        model_stats[fam]["sessions"] += 1
        model_stats[fam]["turns"] += s_turns
        model_stats[fam]["tokens"] += s_in_tokens + s_out_tokens

        if src_key not in source_stats:
            source_stats[src_key] = {"source": src_key, "label": src_label, "sessions": 0, "turns": 0}
        source_stats[src_key]["sessions"] += 1
        source_stats[src_key]["turns"] += s_turns

        # 项目统计
        proj_clean = _clean_project_name(s.project_raw)
        if proj_clean:
            project_stats[proj_clean]["sessions"] += 1
            project_stats[proj_clean]["turns"] += s_turns

        # 时间维度统计（月度、每日热力图、24小时分布、凌晨会话与最晚时刻）
        session_is_late = False
        if start_dt is not None and start_dt.year == year:
            # 会话按开始月份计一次，轮数和主力工具、模型按每条消息的本地月份统计。
            monthly_sessions[start_dt.strftime("%Y-%m")] += 1
            if s_turns > 0 and 0 <= start_dt.hour < 6:
                session_is_late = True

        session_months: Counter[str] = Counter()
        for m in counted_user_msgs:
            text_raw = (m.text or "").strip()
            is_real_user_msg = not is_synthetic_user_message(text_raw)
            if is_real_user_msg:
                user_texts.append(text_raw)
            m_dt = _parse_iso_datetime(m.timestamp) or start_dt
            if m_dt is not None and m_dt.year == year:
                day_key = m_dt.date().isoformat()
                session_months[day_key[:7]] += 1
                daily_counts[day_key] += 1
                active_date_objs.append(m_dt.date())
                hourly[m_dt.hour] += 1

                if 0 <= m_dt.hour < 6:
                    session_is_late = True

                # 仅以真实用户消息作为“最晚一次互动时刻”，safe 版本绝不暴露对话原文
                if is_real_user_msg:
                    is_after_midnight = 1 if 0 <= m_dt.hour < 6 else 0
                    minute_of_day = m_dt.hour * 60 + m_dt.minute
                    raw_snip = re.sub(r"\s+", " ", text_raw)[:100]
                    time_str = m_dt.strftime("%H:%M")
                    if is_after_midnight:
                        safe_snip = f"凌晨 {time_str} · 仍在使用 {src_label}"
                    else:
                        safe_snip = f"{time_str} · 在 {src_label} 对话"
                    candidate = (
                        is_after_midnight,
                        minute_of_day,
                        {
                            "date": day_key,
                            "time": time_str,
                            "source": src_label,
                            "snippet_safe": safe_snip,
                            "snippet_raw": raw_snip,
                        },
                    )
                    if best_late_moment is None or (candidate[0], candidate[1]) > (
                        best_late_moment[0],
                        best_late_moment[1],
                    ):
                        best_late_moment = candidate

        # 若会话存在有效轮数但无带时间戳的用户消息，则按会话开始时间计入当日与小时分布
        if not session_months and s_turns > 0 and start_dt is not None and start_dt.year == year:
            day_key = start_dt.date().isoformat()
            session_months[day_key[:7]] = s_turns
            daily_counts[day_key] += s_turns
            active_date_objs.append(start_dt.date())
            hourly[start_dt.hour] += s_turns

        for month, turns in session_months.items():
            monthly_turns[month] += turns
            monthly_source_turns[month][src_label] += turns
            monthly_model_turns[month][fam] += turns

        if session_is_late:
            late_sessions += 1

        # 最长单次会话追踪
        s_date_str = start_dt.date().isoformat() if start_dt is not None else ""
        longest_cand = (
            s_turns,
            s_chars,
            {
                "date": s_date_str,
                "turns": s_turns,
                "source": src_label,
                "project_raw": proj_clean,
                "project_safe": "",
            },
        )
        if longest_session_tuple is None or (longest_cand[0], longest_cand[1]) > (
            longest_session_tuple[0],
            longest_session_tuple[1],
        ):
            longest_session_tuple = longest_cand

    # 3. 整理模型与来源占比（模型优先按 Token 占比，与前端海报卡片口径完全统一）
    total_turns_for_pct = max(1, total_turns) if total_turns > 0 else max(1, total_sessions)
    total_model_tokens = sum(st["tokens"] for st in model_stats.values())
    use_token_pct = total_model_tokens > 0
    models_list: List[Dict[str, Any]] = []
    for fam, st in sorted(
        model_stats.items(),
        key=lambda kv: (kv[1]["tokens"], kv[1]["turns"], kv[1]["sessions"])
        if use_token_pct
        else (kv[1]["turns"], kv[1]["sessions"]),
        reverse=True,
    ):
        if use_token_pct:
            pct_val = round(st["tokens"] / total_model_tokens * 100.0, 1)
        else:
            num = st["turns"] if total_turns > 0 else st["sessions"]
            pct_val = round(num / total_turns_for_pct * 100.0, 1) if total_sessions > 0 else 0.0
        models_list.append(
            {
                "family": fam,
                "sessions": st["sessions"],
                "turns": st["turns"],
                "tokens": st["tokens"],
                "pct": pct_val,
            }
        )

    sources_list: List[Dict[str, Any]] = []
    for st in sorted(
        source_stats.values(), key=lambda item: (item["turns"], item["sessions"]), reverse=True
    ):
        num = st["turns"] if total_turns > 0 else st["sessions"]
        sources_list.append(
            {
                "source": st["source"],
                "label": st["label"],
                "sessions": st["sessions"],
                "turns": st["turns"],
                "pct": round(num / total_turns_for_pct * 100.0, 1) if total_sessions > 0 else 0.0,
            }
        )

    # 4. 项目排名与脱敏映射
    sorted_projects = sorted(
        project_stats.items(), key=lambda kv: (kv[1]["turns"], kv[1]["sessions"]), reverse=True
    )
    safe_project_map = build_safe_project_map(name for name, _ in sorted_projects)
    projects_raw = [
        {"name": name, "sessions": st["sessions"], "turns": st["turns"]}
        for name, st in sorted_projects[:12]
    ]
    projects_safe = [
        {"name": safe_project_map[name], "sessions": st["sessions"], "turns": st["turns"]}
        for name, st in sorted_projects[:12]
    ]

    # 5. 月度趋势（固定输出 12 个月）
    monthly_list: List[Dict[str, Any]] = []
    for month_idx in range(1, 13):
        m_key = f"{year}-{month_idx:02d}"
        top_src = (
            monthly_source_turns[m_key].most_common(1)[0][0]
            if monthly_source_turns[m_key]
            else ""
        )
        top_mod = (
            monthly_model_turns[m_key].most_common(1)[0][0]
            if monthly_model_turns[m_key]
            else ""
        )
        monthly_list.append(
            {
                "month": m_key,
                "sessions": monthly_sessions.get(m_key, 0),
                "turns": monthly_turns.get(m_key, 0),
                "top_source": top_src,
                "top_model": top_mod,
            }
        )

    # 6. 概览、热力图、语气、深夜与人格
    active_days = len(set(active_date_objs))
    longest_streak = _compute_longest_streak(active_date_objs)
    estimated_tokens = total_input_tokens + total_output_tokens

    overview: Dict[str, Any] = {
        "total_sessions": total_sessions,
        "total_turns": total_turns,
        "user_messages": user_messages,
        "assistant_messages": assistant_messages,
        "total_chars": total_chars,
        "estimated_tokens": estimated_tokens,
        "input_tokens": total_input_tokens,
        "cached_input_tokens": total_cached_tokens,
        "output_tokens": total_output_tokens,
        "estimated_cost_usd": round(total_cost_usd, 2),
        "books_equivalent": round(total_chars / _THREE_BODY_CHARS, 2),
        "books_label": "《三体》全集",
        "active_days": active_days,
        "longest_streak": longest_streak,
        "tool_calls": total_tool_calls,
        "avg_turns_per_session": round(total_turns / total_sessions, 1) if total_sessions > 0 else 0.0,
    }

    heatmap = _build_heatmap(year, daily_counts)
    # 提取口头禅和关键词之前先匹配完整项目名，此处仍有全部项目。
    projects = project_name_pattern(safe_project_map)
    tone = _analyze_tone(user_texts, projects)

    peak_hour = max(range(24), key=lambda h: hourly[h]) if any(hourly) else 0
    late_pct = round(late_sessions / total_sessions * 100.0, 1) if total_sessions > 0 else 0.0
    chronotype = _determine_chronotype(peak_hour, late_pct)

    latest_moment = (
        best_late_moment[2]
        if best_late_moment is not None
        else {"date": "", "time": "", "source": "", "snippet_safe": "", "snippet_raw": ""}
    )
    if longest_session_tuple is not None:
        longest_session = dict(longest_session_tuple[2])
        raw_p = longest_session.get("project_raw", "")
        longest_session["project_safe"] = safe_project_map.get(raw_p, "Project #0") if raw_p else ""
    else:
        longest_session = {
            "date": "",
            "turns": 0,
            "source": "",
            "project_safe": "",
            "project_raw": "",
        }

    late_night: Dict[str, Any] = {
        "late_sessions": late_sessions,
        "late_pct": late_pct,
        "peak_hour": peak_hour,
        "chronotype": chronotype,
        "latest_moment": latest_moment,
        "longest_session": longest_session,
    }

    avg_user_prompt_chars = total_user_chars / max(1, user_messages)
    persona = _determine_persona(
        overview=overview,
        tone=tone,
        late_night=late_night,
        models=models_list,
        sources=sources_list,
        avg_user_prompt_chars=avg_user_prompt_chars,
    )
    tone["catchphrases"] = public_terms(tone["catchphrases"], "phrase", projects)
    top_keywords = public_terms(_extract_keywords(user_texts, projects), "word", projects)

    fun_stats, milestones = _build_fun_stats_and_milestones(
        filtered_sessions=filtered_sessions,
        year=year,
        daily_counts=daily_counts,
        hourly=hourly,
        overview=overview,
        models=models_list,
        tone=tone,
        late_night=late_night,
        user_texts=user_texts,
        total_chars=total_chars,
        total_user_chars=total_user_chars,
        cache_saved_usd=round(total_cache_saved_usd, 2),
    )

    ai_commentary = _build_default_commentary(
        year=year,
        overview=overview,
        models=models_list,
        tone=tone,
        late_night=late_night,
        monthly=monthly_list,
        persona=persona,
        synergy_score=int(fun_stats.get("synergy_score") or 0),
    )

    sources_found = list(meta_extra.get("sources_found") or [item["source"] for item in sources_list])
    meta: Dict[str, Any] = {
        "year": year,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "version": __version__,
        "sources_found": sources_found,
        "total_files_scanned": int(meta_extra.get("total_files_scanned", 0)),
        "warnings": list(meta_extra.get("warnings") or []),
    }

    return WrappedReport(
        meta=meta,
        overview=overview,
        models=models_list,
        sources=sources_list,
        heatmap=heatmap,
        hourly=hourly,
        monthly=monthly_list,
        tone=tone,
        late_night=late_night,
        persona=persona,
        top_keywords=top_keywords,
        projects_raw=projects_raw,
        projects_safe=projects_safe,
        ai_commentary=ai_commentary,
        fun_stats=fun_stats,
        milestones=milestones,
    )


# (MM-DD, 中文名, 英文名, 中文文案, 英文文案)
_SPECIAL_HOLIDAYS = (
    ("01-01", "元旦", "New Year's Day", "新年的第一天，你已经和 AI 开工了", "Kicked off Day 1 of the year shipping with AI"),
    ("02-14", "情人节", "Valentine's Day", "别人都在过节，你选择和 AI 促膝长谈", "Spent Valentine's Day deep in conversation with AI"),
    ("05-01", "劳动节", "Labor Day", "劳动节真劳动，赛博工位不停歇", "True to Labor Day — shipping non-stop with AI"),
    ("10-01", "国庆节", "National Day", "假期第一天，依然没忘打开终端", "Holiday Day 1 and the terminal was still open"),
    ("11-11", "双十一", "Singles' Day", "别人在清空购物车，你在和 AI 清空 Bug", "While others cleared carts, you cleared bugs with AI"),
    ("12-25", "圣诞节", "Christmas", "圣诞夜的礼物，是 AI 帮你跑通的那行代码", "Your Christmas gift: tests turning green with AI"),
)


_WEEKDAY_ZH = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")

# 代码块语言规范化与非代码围栏过滤
_CODE_LANG_CANONICAL: Dict[str, str] = {
    "py": "Python",
    "python": "Python",
    "python3": "Python",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "jsx": "JavaScript",
    "mjs": "JavaScript",
    "cjs": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "tsx": "TypeScript",
    "sh": "Shell",
    "bash": "Shell",
    "zsh": "Shell",
    "shell": "Shell",
    "html": "HTML",
    "htm": "HTML",
    "css": "CSS",
    "scss": "CSS",
    "sass": "CSS",
    "less": "CSS",
    "sql": "SQL",
    "go": "Go",
    "golang": "Go",
    "rs": "Rust",
    "rust": "Rust",
    "java": "Java",
    "cpp": "C++",
    "c++": "C++",
    "cc": "C++",
    "cxx": "C++",
    "c": "C",
    "h": "C/C++",
    "hpp": "C++",
    "cs": "C#",
    "csharp": "C#",
    "rb": "Ruby",
    "ruby": "Ruby",
    "php": "PHP",
    "swift": "Swift",
    "kt": "Kotlin",
    "kotlin": "Kotlin",
    "json": "JSON",
    "yaml": "YAML",
    "yml": "YAML",
    "toml": "TOML",
    "xml": "XML",
    "dockerfile": "Docker",
    "docker": "Docker",
    "tex": "LaTeX",
    "latex": "LaTeX",
    "r": "R",
    "matlab": "MATLAB",
    "vue": "Vue",
    "svelte": "Svelte",
    "dart": "Dart",
    "lua": "Lua",
    "perl": "Perl",
    "scala": "Scala",
}

_NON_CODE_FENCE_LANGS = frozenset(
    {
        "text", "txt", "plain", "plaintext", "markdown", "md",
        "mermaid", "csv", "tsv", "log", "output", "console", "ascii",
    }
)

_UNTAGGED_CODE_LINE_RE = re.compile(
    r"(?:^\s*(?:def |class |import |from |return |const |let |var |function |async |await |if\s*\(|for\s*\(|while\s*\(|SELECT |CREATE |public |private |#include|package |func )|[;{}]\s*$|\w+\s*=\s*[^=])"
)

# 用户直接粘贴报错栈 / 失败日志特征（规避日常提及 "error" 误判）
_ERROR_PASTE_RE = re.compile(
    r"Traceback\s*\(most recent call last\)"
    r"|(?:Syntax|Type|Value|Key|Attribute|Import|ModuleNotFound|Runtime|Reference|ZeroDivision|Index|Name|FileNotFound|Permission|Assertion|OS|IO|Timeout|Connection)Error:"
    r"|Uncaught\s+\w*Error|Exception:|ERR_[A-Z0-9_]+|npm\s+ERR!|FATAL:|panic:|segmentation\s+fault"
    r"|Command\s+exited\s+with\s+code\s+[1-9]|error\[E\d+\]|Build\s+failed|编译失败|报错如下|报错信息",
    re.IGNORECASE,
)


def _extract_code_blocks_from_text(text: str) -> Tuple[int, int, Counter[str]]:
    """线性扫描单条回复中的围栏代码块，返回 (有效代码行数, 代码块数, 语言行数计数)。"""
    if "```" not in text:
        return 0, 0, Counter()
    parts = text.split("```")
    if len(parts) < 3:
        return 0, 0, Counter()
    total_lines = 0
    total_blocks = 0
    lang_lines: Counter[str] = Counter()
    # 奇数索引为围栏内部；忽略末尾未闭合残片（len(parts) - 1）
    for idx in range(1, len(parts) - 1, 2):
        block = parts[idx]
        nl = block.find("\n")
        if nl < 0:
            continue
        raw_tag = block[:nl].strip().lower()
        tag_token = raw_tag.split()[0] if raw_tag else ""
        if tag_token in _NON_CODE_FENCE_LANGS:
            continue
        body_lines = [ln for ln in block[nl + 1 :].splitlines() if ln.strip()]
        if not body_lines:
            continue
        canon = _CODE_LANG_CANONICAL.get(tag_token, "")
        if not canon and not tag_token:
            code_hits = sum(1 for ln in body_lines[:24] if _UNTAGGED_CODE_LINE_RE.search(ln))
            if code_hits < 2:
                continue
        n_lines = len(body_lines)
        total_lines += n_lines
        total_blocks += 1
        if canon:
            lang_lines[canon] += n_lines
    return total_lines, total_blocks, lang_lines


def _compute_longest_break(
    active_dates_sorted: Sequence[str],
    daily_counts: Dict[str, int],
) -> Dict[str, Any]:
    """根据全年有序活跃日期计算最长连续离线空窗期（天）。"""
    parsed_dates: List[date] = []
    for d_iso in active_dates_sorted:
        try:
            parsed_dates.append(date.fromisoformat(d_iso))
        except ValueError:
            continue
    if len(parsed_dates) < 2:
        return {}
    best_gap = 0
    best_info: Dict[str, Any] = {
        "days": 0,
        "start": "",
        "end": "",
        "return_date": "",
        "return_turns": 0,
    }
    for i in range(1, len(parsed_dates)):
        gap = (parsed_dates[i] - parsed_dates[i - 1]).days - 1
        if gap > best_gap:
            best_gap = gap
            ret_iso = parsed_dates[i].isoformat()
            best_info = {
                "days": gap,
                "start": (parsed_dates[i - 1] + timedelta(days=1)).isoformat(),
                "end": (parsed_dates[i] - timedelta(days=1)).isoformat(),
                "return_date": ret_iso,
                "return_turns": int(daily_counts.get(ret_iso, 0)),
            }
    return best_info


def _compute_tier(tokens: int) -> Dict[str, str]:
    """根据全年净 Token 消耗划定用量等级（仅按客观阈值，不虚构全网排名）。"""
    if tokens >= 300_000_000:
        return {"level": "Lv.6", "title": "亿级用量", "title_en": "100M+ Tier", "icon": "🌌"}
    if tokens >= 100_000_000:
        return {"level": "Lv.5", "title": "超重度用户", "title_en": "Heavy Tier", "icon": "🔥"}
    if tokens >= 30_000_000:
        return {"level": "Lv.4", "title": "重度用户", "title_en": "Power Tier", "icon": "⚡"}
    if tokens >= 5_000_000:
        return {"level": "Lv.3", "title": "高频用户", "title_en": "Active Tier", "icon": "🚀"}
    if tokens >= 500_000:
        return {"level": "Lv.2", "title": "日常用户", "title_en": "Regular Tier", "icon": "✨"}
    return {"level": "Lv.1", "title": "轻度用户", "title_en": "Starter Tier", "icon": "🌱"}


def _build_fun_stats_and_milestones(
    filtered_sessions: Sequence[Tuple[SessionRecord, Optional[datetime]]],
    year: int,
    daily_counts: Dict[str, int],
    hourly: Sequence[int],
    overview: Dict[str, Any],
    models: Sequence[Dict[str, Any]],
    tone: Dict[str, Any],
    late_night: Dict[str, Any],
    user_texts: Sequence[str],
    total_chars: int,
    total_user_chars: int,
    cache_saved_usd: float = 0.0,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """计算零隐私泄露的趣味反差统计、五维能力雷达、成就勋章与年度高光节点。"""
    weekend_turns = 0
    total_dated_turns = 0
    weekday_turns = [0] * 7
    day_sessions: Dict[str, int] = defaultdict(int)
    day_tools: Dict[str, int] = defaultdict(int)
    first_session: Optional[Tuple[str, str]] = None  # (date_iso, source_label)
    peak_tool_session: Optional[Dict[str, Any]] = None

    # 新增真实挖掘统计累计器：AI 代码产出 / 报错粘贴 / 陪伴时长 / 一击必中与分模型脾气
    code_total_lines = 0
    code_total_blocks = 0
    code_lang_lines: Counter[str] = Counter()
    error_paste_count = 0

    total_active_sec = 0.0
    longest_burst_sec = 0.0
    longest_burst_date = ""
    has_measured_timestamps = False

    valid_vibe_sessions = 0
    one_shot_sessions = 0
    grindiest_session: Optional[Dict[str, Any]] = None
    model_tone: Dict[str, Dict[str, int]] = defaultdict(lambda: {"polite": 0, "impatient": 0, "turns": 0})

    for s, start_dt in filtered_sessions:
        fam = _normalize_session_family(s)
        src_label = s.source_label or _SOURCE_LABELS.get(s.source or "", s.source or "AI")
        s_user_msgs = [m for m in s.messages if m.role == "user"]
        s_real_user_msgs = [
            m for m in s_user_msgs if not is_synthetic_user_message((m.text or "").strip())
        ]
        s_asst_msgs = [m for m in s.messages if m.role == "assistant"]
        s_turns = len(s_real_user_msgs) if s_user_msgs else (1 if s_asst_msgs else 0)
        d_iso_any = start_dt.date().isoformat() if (start_dt is not None and start_dt.year == year) else ""

        # 1) 扫描 AI 回复代码块与用户报错粘贴
        for am in s_asst_msgs:
            lines_n, blocks_n, lang_c = _extract_code_blocks_from_text(am.text or "")
            if lines_n > 0:
                code_total_lines += lines_n
                code_total_blocks += blocks_n
                code_lang_lines.update(lang_c)

        s_polite = 0
        s_impatient = 0
        for um in s_real_user_msgs:
            raw_u = (um.text or "").strip()
            if not raw_u:
                continue
            if _ERROR_PASTE_RE.search(raw_u):
                error_paste_count += 1
            scan = _tone_scan_window(raw_u)
            for _, pat in _POLITE_PATTERNS:
                s_polite += len(pat.findall(scan))
            for _, pat in _IMPATIENT_PATTERNS:
                s_impatient += len(pat.findall(scan))

        if s_turns >= 1 and s_real_user_msgs:
            valid_vibe_sessions += 1
            if s_turns <= 2 and s_impatient == 0:
                one_shot_sessions += 1
            model_tone[fam]["polite"] += s_polite
            model_tone[fam]["impatient"] += s_impatient
            model_tone[fam]["turns"] += s_turns
            if s_impatient >= 3 and (
                grindiest_session is None
                or (s_impatient, s_turns) > (grindiest_session["corrections"], grindiest_session["turns"])
            ):
                grindiest_session = {
                    "date": d_iso_any,
                    "corrections": s_impatient,
                    "turns": s_turns,
                    "source": src_label,
                    "model": fam,
                }

        # 2) 基于真实消息间隔估算陪伴总时长（>15 分钟视作离开，防止挂机虚高）
        msg_dts: List[datetime] = []
        for m in s.messages:
            if m.role not in ("user", "assistant"):
                continue
            mdt = _parse_iso_datetime(m.timestamp)
            if mdt is not None and mdt.year == year:
                msg_dts.append(mdt)
        if len(msg_dts) >= 2:
            msg_dts.sort()
            has_measured_timestamps = True
            burst = 0.0
            for idx_dt in range(1, len(msg_dts)):
                delta = (msg_dts[idx_dt] - msg_dts[idx_dt - 1]).total_seconds()
                if 0.0 < delta <= 900.0:
                    total_active_sec += delta
                    burst += delta
                    if burst > longest_burst_sec:
                        longest_burst_sec = burst
                        longest_burst_date = msg_dts[idx_dt].date().isoformat()
                elif delta > 900.0:
                    burst = 0.0
            # 为短会话补 30s 读/写尾时，避免 2 轮秒回记作 0
            total_active_sec += 30.0
        else:
            end_dt = _parse_iso_datetime(s.ended_at)
            if start_dt is not None and end_dt is not None and start_dt.year == year:
                span = (end_dt - start_dt).total_seconds()
                if 0.0 < span <= 7200.0:
                    has_measured_timestamps = True
                    total_active_sec += span
                    if span > longest_burst_sec:
                        longest_burst_sec = span
                        longest_burst_date = start_dt.date().isoformat()
            elif s_turns > 0 and start_dt is not None and start_dt.year == year:
                total_active_sec += min(300.0, s_turns * 45.0)

        if start_dt is None or start_dt.year != year:
            continue
        d_iso = start_dt.date().isoformat()
        msg_tools = sum(max(0, int(m.tool_calls or 0)) for m in s.messages)
        s_tools = max(max(0, int(s.tool_calls or 0)), msg_tools)
        day_sessions[d_iso] += 1
        day_tools[d_iso] += s_tools
        if first_session is None or d_iso < first_session[0]:
            first_session = (d_iso, src_label)
        if s_tools > 0 and (peak_tool_session is None or s_tools > peak_tool_session["tool_calls"]):
            counted_u = s_real_user_msgs if s_real_user_msgs else s_user_msgs
            peak_tool_session = {
                "date": d_iso,
                "tool_calls": s_tools,
                "turns": len(counted_u) if counted_u else len(s.messages),
                "source": src_label,
            }

    for d_iso, cnt in daily_counts.items():
        try:
            d_obj = date.fromisoformat(d_iso)
        except ValueError:
            continue
        total_dated_turns += cnt
        wd = d_obj.weekday()
        weekday_turns[wd] += cnt
        if wd >= 5:
            weekend_turns += cnt

    weekend_pct = round(weekend_turns / total_dated_turns * 100.0, 1) if total_dated_turns > 0 else 0.0
    if weekend_pct >= 35.0:
        weekend_label = "周末常用"
    elif weekend_pct >= 20.0:
        weekend_label = "周末偶用"
    else:
        weekend_label = "主要工作日"

    if any(weekday_turns):
        max_wd = max(range(7), key=lambda i: weekday_turns[i])
        busiest_weekday = _WEEKDAY_ZH[max_wd]
        nonzero_wds = [i for i in range(7) if weekday_turns[i] > 0]
        min_wd = min(nonzero_wds, key=lambda i: weekday_turns[i]) if nonzero_wds else 6
        chillest_weekday = _WEEKDAY_ZH[min_wd]
    else:
        busiest_weekday = "星期一"
        chillest_weekday = "星期日"

    # 昼夜三段分布：白天 06–17 / 晚上 18–23 / 凌晨 00–05（6 小时窗口）
    h_total = sum(hourly)
    if h_total > 0:
        day_sum = sum(hourly[6:18])
        eve_sum = sum(hourly[18:24])
        day_pct = round(day_sum / h_total * 100.0, 1)
        eve_pct = round(eve_sum / h_total * 100.0, 1)
        late_dp_pct = round(max(0.0, 100.0 - day_pct - eve_pct), 1)
    else:
        day_pct, eve_pct, late_dp_pct = 0.0, 0.0, 0.0
    daypart_pct = {"day": day_pct, "evening": eve_pct, "late": late_dp_pct}

    # 用真实用户发言的中位数反映“手打提问字数”，避免偶尔大段粘贴日志拉偏均值
    real_lens = sorted(len(t.strip()) for t in user_texts if t.strip())
    if real_lens:
        mid = len(real_lens) // 2
        avg_chars_int = real_lens[mid]
        real_typed_chars = sum(min(l, 500) for l in real_lens)
    else:
        avg_chars_int = 0
        real_typed_chars = 0

    question_count = sum(1 for t in user_texts if "?" in t or "？" in t)
    exclamation_count = sum(1 for t in user_texts if "!" in t or "！" in t)

    if avg_chars_int < 25:
        prompt_style = "简短直接"
    elif avg_chars_int <= 80:
        prompt_style = "中等篇幅"
    else:
        prompt_style = "详细描述"

    ai_chars = max(0, total_chars - total_user_chars)
    ai_reply_ratio = round(ai_chars / max(1, real_typed_chars), 1) if real_typed_chars > 0 else 0.0
    # 按人类每小时约 2500 字/代码字符折算 AI 替你省下的纯打字时间
    saved_hours = round(ai_chars / 2500.0, 1)
    saved_workdays = round(saved_hours / 8.0, 1)

    # 现实物价换算：等价 API 账单按 1 USD ≈ ¥7.2、单杯瑞幸美式 ¥15 折算
    cost_usd = float(overview.get("estimated_cost_usd") or 0.0)
    coffee_cups = max(1, int(round(cost_usd * 7.2 / 15.0))) if cost_usd > 0 else 0
    est_tokens = int(overview.get("estimated_tokens") or 0)
    tier = _compute_tier(est_tokens)

    busiest_date = max(daily_counts, key=lambda k: daily_counts[k]) if daily_counts else ""
    busiest_day = {
        "date": busiest_date,
        "turns": int(daily_counts.get(busiest_date, 0)),
        "sessions": int(day_sessions.get(busiest_date, 0)),
        "tool_calls": int(day_tools.get(busiest_date, 0)),
    }

    # 五维赛博能力雷达（使用平滑饱和曲线拉开区分度，避免多人同时触顶 100 分）
    late_pct_val = float(late_night.get("late_pct") or 0.0)
    polite_ratio_val = float(tone.get("polite_ratio") or 0.5)
    polite_samples = int(tone.get("polite_count") or 0) + int(tone.get("impatient_count") or 0)
    total_turns_val = max(1, int(overview.get("total_turns") or 0))
    total_tools_val = int(overview.get("tool_calls") or 0)
    longest_turns_val = int((late_night.get("longest_session") or {}).get("turns") or 0)
    top_model_pct = float(models[0]["pct"]) if models else 0.0
    tools_per_turn = total_tools_val / total_turns_val

    def _sat(val: float, half_point: float, floor: int = 12, cap: int = 98) -> int:
        if val <= 0:
            return floor
        raw = cap * (val / (val + half_point))
        return min(cap, max(floor, int(round(raw))))

    radar = [
        {"label": "夜间占比", "score": _sat(late_pct_val, 14.0)},
        {"label": "礼貌度", "score": min(99, max(10, int(round(polite_ratio_val * 100))))},
        {"label": "工具占比", "score": _sat(tools_per_turn, 2.2)},
        {"label": "深挖度", "score": _sat(float(longest_turns_val), 45.0)},
        {"label": "专注度", "score": min(99, max(15, int(round(top_model_pct))))},
    ]

    # 计算实际记录跨度天数，用于区分“全年长期记录”与“近期高密度爆发”
    active_dates_sorted = sorted(d for d, cnt in daily_counts.items() if cnt > 0)
    if len(active_dates_sorted) >= 2:
        try:
            active_span_days = (
                date.fromisoformat(active_dates_sorted[-1])
                - date.fromisoformat(active_dates_sorted[0])
            ).days + 1
        except ValueError:
            active_span_days = len(active_dates_sorted)
    else:
        active_span_days = len(active_dates_sorted)

    # 新增深度挖掘汇总：最长失联期 / AI 代码产出 / 真实陪伴时长 / 对话默契与分模型脾气 / 缓存省钱
    longest_break = _compute_longest_break(active_dates_sorted, daily_counts)

    tagged_code_lines = sum(code_lang_lines.values())
    top_languages = [
        {
            "lang": lang,
            "lines": cnt,
            "pct": round(cnt / max(1, tagged_code_lines) * 100.0, 1),
        }
        for lang, cnt in code_lang_lines.most_common(3)
    ]
    code_stats: Dict[str, Any] = {
        "total_lines": code_total_lines,
        "total_blocks": code_total_blocks,
        "top_languages": top_languages,
        "error_paste_count": error_paste_count,
    }

    companion_time: Dict[str, Any] = {
        "total_hours": round(total_active_sec / 3600.0, 1) if total_active_sec > 0 else 0.0,
        "longest_session_minutes": int(round(longest_burst_sec / 60.0)) if longest_burst_sec >= 60.0 else 0,
        "longest_session_date": longest_burst_date,
        "has_timestamps": has_measured_timestamps,
    }

    one_shot_pct = (
        round(one_shot_sessions / valid_vibe_sessions * 100.0, 1)
        if valid_vibe_sessions >= 5
        else 0.0
    )
    model_politeness_contrast: Dict[str, Any] = {}
    qualified_model_tones: List[Tuple[float, str]] = []
    for fam_name, mt in model_tone.items():
        if fam_name == "Other":
            continue
        samples = mt["polite"] + mt["impatient"]
        if samples >= 5:
            qualified_model_tones.append((mt["polite"] / samples, fam_name))
    if len(qualified_model_tones) >= 2:
        qualified_model_tones.sort(key=lambda x: x[0])
        min_r, strictest_m = qualified_model_tones[0]
        max_r, nicest_m = qualified_model_tones[-1]
        gap_pct = round((max_r - min_r) * 100.0, 1)
        if gap_pct >= 15.0 and nicest_m != strictest_m:
            model_politeness_contrast = {
                "nicest_model": nicest_m,
                "nicest_pct": round(max_r * 100.0, 1),
                "strictest_model": strictest_m,
                "strictest_pct": round(min_r * 100.0, 1),
                "gap_pct": gap_pct,
            }
    interaction_vibe: Dict[str, Any] = {
        "one_shot_pct": one_shot_pct,
        "one_shot_sessions": one_shot_sessions,
        "valid_sessions": valid_vibe_sessions,
        "grindiest_session": grindiest_session or {},
        "model_politeness_contrast": model_politeness_contrast,
    }

    in_tok_val = int(overview.get("input_tokens") or 0)
    cached_tok_val = int(overview.get("cached_input_tokens") or 0)
    cache_hit_pct = (
        min(99.9, round(cached_tok_val / in_tok_val * 100.0, 1))
        if in_tok_val > 0 and cached_tok_val > 0
        else 0.0
    )
    cache_stats: Dict[str, Any] = {
        "hit_pct": cache_hit_pct,
        "saved_usd": round(max(0.0, float(cache_saved_usd or 0.0)), 2),
    }

    # 年度亮点记录（名实一致阈值，最多展示 6 项，高辨识度彩蛋优先靠前）
    achievements: List[Dict[str, str]] = []
    latest_time = (late_night.get("latest_moment") or {}).get("time") or ""
    if latest_time and latest_time < "06:00":
        achievements.append({"icon": "🌙", "title": "最晚记录", "proof": f"最晚 {latest_time} 仍在使用"})
    if model_politeness_contrast and float(model_politeness_contrast.get("gap_pct") or 0.0) >= 18.0:
        n_short = str(model_politeness_contrast["nicest_model"]).replace("/GPT", "")
        s_short = str(model_politeness_contrast["strictest_model"]).replace("/GPT", "")
        achievements.append({
            "icon": "🎭",
            "title": "看人下菜碟",
            "proof": f"对 {n_short} 客气 · 对 {s_short} 急",
        })
    elif polite_ratio_val >= 0.72 and polite_samples >= 5:
        achievements.append({"icon": "😇", "title": "习惯客气", "proof": f"礼貌用语占 {round(polite_ratio_val * 100, 1)}%"})
    elif int(tone.get("impatient_count") or 0) >= 30:
        achievements.append({"icon": "💢", "title": "频繁纠偏", "proof": f"指出问题 {int(tone.get('impatient_count') or 0)} 次"})
    if est_tokens >= 100_000_000:
        achievements.append({"icon": "🌌", "title": "亿级用量", "proof": f"消耗 {est_tokens / 1e8:.2f} 亿 Token"})
    elif est_tokens >= 10_000_000:
        achievements.append({"icon": "⚡", "title": "千万用量", "proof": f"消耗 {est_tokens / 1e6:.1f}M Token"})
    if grindiest_session and int(grindiest_session.get("corrections") or 0) >= 5:
        achievements.append({
            "icon": "🥊",
            "title": "硬核拉扯",
            "proof": f"单场纠偏 {grindiest_session['corrections']} 次磨了 {grindiest_session['turns']} 轮",
        })
    elif one_shot_pct >= 55.0 and valid_vibe_sessions >= 10:
        achievements.append({
            "icon": "🎯",
            "title": "一击必中",
            "proof": f"{round(one_shot_pct)}% 对话 1–2 轮搞定",
        })
    if total_tools_val >= 10_000:
        achievements.append({"icon": "🔧", "title": "重度工具", "proof": f"调用工具 {total_tools_val:,} 次"})
    elif total_tools_val >= 2_000:
        achievements.append({"icon": "🛠️", "title": "高频工具", "proof": f"调用工具 {total_tools_val:,} 次"})
    if longest_turns_val >= 100:
        achievements.append({"icon": "🐉", "title": "超长对话", "proof": f"单次连续 {longest_turns_val} 轮"})
    if len(models) >= 2 and float(models[1].get("pct") or 0.0) >= 15.0:
        achievements.append({
            "icon": "🧩",
            "title": "多模型并用",
            "proof": f"{models[0]['family']} + {models[1]['family']}",
        })
    if int(overview.get("longest_streak") or 0) >= 7:
        achievements.append({
            "icon": "🔥",
            "title": "连续打卡",
            "proof": f"最长连续 {int(overview['longest_streak'])} 天",
        })
    if weekend_pct >= 20.0:
        achievements.append({"icon": "🗓️", "title": "周末常用", "proof": f"周末对话占 {weekend_pct}%"})
    achievements = achievements[:6]

    # 公开透明的 5 维正向年度综合分（0–99 分，统一饱和函数 100 * x / (x + half_point)，零虚构排名）
    def _syn_sat(val: float, half_point: float) -> int:
        if val <= 0:
            return 0
        raw = 100.0 * (val / (val + half_point))
        return min(99, max(1, int(round(raw))))

    active_days_val = float(overview.get("active_days") or 0)
    longest_streak_val = float(overview.get("longest_streak") or 0)
    raw_turns_val = int(overview.get("total_turns") or 0)
    synergy_breakdown: List[Dict[str, Any]] = [
        {
            "key": "activity",
            "label": "活跃天数",
            "label_en": "Active Days",
            "weight": 0.25,
            "score": _syn_sat(active_days_val, 90.0),
            "raw_value": int(active_days_val),
            "half_point": 90,
        },
        {
            "key": "compute",
            "label": "总用量",
            "label_en": "Volume",
            "weight": 0.25,
            "score": _syn_sat(float(est_tokens), 50_000_000.0),
            "raw_value": int(est_tokens),
            "half_point": 50_000_000,
        },
        {
            "key": "depth",
            "label": "对话深度",
            "label_en": "Depth",
            "weight": 0.20,
            "score": _syn_sat(float(longest_turns_val), 40.0),
            "raw_value": int(longest_turns_val),
            "half_point": 40,
        },
        {
            "key": "tooling",
            "label": "工具调用",
            "label_en": "Tooling",
            "weight": 0.15,
            "score": _syn_sat(tools_per_turn if raw_turns_val > 0 else 0.0, 2.0),
            "raw_value": round(tools_per_turn, 2) if raw_turns_val > 0 else 0.0,
            "half_point": 2.0,
        },
        {
            "key": "streak",
            "label": "连续打卡",
            "label_en": "Streak",
            "weight": 0.15,
            "score": _syn_sat(longest_streak_val, 14.0),
            "raw_value": int(longest_streak_val),
            "half_point": 14,
        },
    ]
    synergy_score = (
        0
        if raw_turns_val <= 0
        else min(
            99,
            max(
                1,
                int(round(sum(item["score"] * item["weight"] for item in synergy_breakdown))),
            ),
        )
    )

    # 命中多个节日时，优先选取当日对话轮数最多的节日（同轮数按时间先后）
    holiday_egg: Dict[str, Any] = {}
    best_holiday_turns = 0
    for mmdd, h_name, h_name_en, h_line, h_line_en in _SPECIAL_HOLIDAYS:
        h_date = f"{year}-{mmdd}"
        h_turns = int(daily_counts.get(h_date, 0))
        if h_turns > best_holiday_turns:
            best_holiday_turns = h_turns
            holiday_egg = {
                "date": h_date,
                "name": h_name,
                "name_en": h_name_en,
                "turns": h_turns,
                "line": h_line,
                "line_en": h_line_en,
            }

    first_active_date = active_dates_sorted[0] if active_dates_sorted else ""
    last_active_date = active_dates_sorted[-1] if active_dates_sorted else ""
    is_partial_year = bool(active_span_days > 0 and active_span_days < 180)

    fun_stats: Dict[str, Any] = {
        "weekend_pct": weekend_pct,
        "weekend_label": weekend_label,
        "weekday_turns": weekday_turns,
        "busiest_weekday": busiest_weekday,
        "chillest_weekday": chillest_weekday,
        "daypart_pct": daypart_pct,
        "avg_user_chars": avg_chars_int,
        "prompt_style": prompt_style,
        "question_count": question_count,
        "exclamation_count": exclamation_count,
        "ai_reply_ratio": ai_reply_ratio,
        "ai_output_chars": ai_chars,
        "user_typed_chars": real_typed_chars,
        "active_span_days": active_span_days,
        "first_active_date": first_active_date,
        "last_active_date": last_active_date,
        "is_partial_year": is_partial_year,
        "peak_tool_session": peak_tool_session or {},
        "saved_hours": saved_hours,
        "saved_workdays": saved_workdays,
        "coffee_cups": coffee_cups,
        "tier": tier,
        "radar": radar,
        "achievements": achievements,
        "busiest_day": busiest_day,
        "synergy_score": synergy_score,
        "synergy_breakdown": synergy_breakdown,
        "holiday_egg": holiday_egg,
        "longest_break": longest_break,
        "code_stats": code_stats,
        "companion_time": companion_time,
        "interaction_vibe": interaction_vibe,
        "cache_stats": cache_stats,
    }

    # 组装年度客观数据节点（零抽象煽情词、自带中英双语、优先选取不同日期的真实极值）
    candidates: List[Dict[str, Any]] = []

    if first_session is not None:
        candidates.append(
            {
                "date": first_session[0],
                "tag": "首次记录",
                "tag_en": "First Session",
                "headline": f"启用 {first_session[1]}",
                "headline_en": f"Started {first_session[1]}",
                "detail": f"{year} 年首条本地会话",
                "detail_en": f"First local session in {year}",
            }
        )

    if peak_tool_session is not None and peak_tool_session["tool_calls"] >= 20:
        candidates.append(
            {
                "date": peak_tool_session["date"],
                "tag": "最多工具调用",
                "tag_en": "Peak Tooling",
                "headline": f"{peak_tool_session['tool_calls']:,} 次工具",
                "headline_en": f"{peak_tool_session['tool_calls']:,} tool calls",
                "detail": f"{peak_tool_session['source']} 单次会话",
                "detail_en": f"Single {peak_tool_session['source']} session",
            }
        )

    if busiest_date:
        candidates.append(
            {
                "date": busiest_date,
                "tag": "单日最高峰",
                "tag_en": "Peak Day",
                "headline": f"{busiest_day['turns']:,} 轮对话",
                "headline_en": f"{busiest_day['turns']:,} turns",
                "detail": f"共触发 {busiest_day['tool_calls']:,} 次工具调用",
                "detail_en": f"{busiest_day['tool_calls']:,} tool calls triggered",
            }
        )

    latest = late_night.get("latest_moment") or {}
    if latest.get("date") and latest.get("time"):
        l_time = str(latest["time"])
        l_src = latest.get("source") or "AI"
        if l_time < "05:00":
            l_head = f"凌晨 {l_time}"
            l_head_en = f"Late {l_time}"
        elif l_time >= "22:00":
            l_head = f"深夜 {l_time}"
            l_head_en = f"Night {l_time}"
        else:
            l_head = l_time
            l_head_en = l_time
        candidates.append(
            {
                "date": latest["date"],
                "tag": "最晚使用记录",
                "tag_en": "Latest Active",
                "headline": l_head,
                "headline_en": l_head_en,
                "detail": f"来自 {l_src}",
                "detail_en": f"Via {l_src}",
            }
        )

    longest = late_night.get("longest_session") or {}
    if longest.get("date") and int(longest.get("turns") or 0) > 0:
        l_turns = int(longest["turns"])
        l_src = longest.get("source") or "AI"
        candidates.append(
            {
                "date": longest["date"],
                "tag": "单次最长会话",
                "tag_en": "Longest Run",
                "headline": f"连续 {l_turns:,} 轮",
                "headline_en": f"{l_turns:,} turns",
                "detail": f"来自 {l_src}",
                "detail_en": f"Via {l_src}",
            }
        )

    # 特殊节日记录（与 holiday_egg 保持同一节日选择）
    if holiday_egg:
        h_name = holiday_egg["name"]
        h_name_en = holiday_egg["name_en"]
        h_turns = holiday_egg["turns"]
        candidates.append(
            {
                "date": holiday_egg["date"],
                "tag": f"{h_name}彩蛋",
                "tag_en": f"{h_name_en}",
                "headline": f"{h_name}对话 {h_turns:,} 轮",
                "headline_en": f"{h_turns:,} turns on holiday",
                "detail": f"{holiday_egg['date']} 节日当天本地 AI 使用记录",
                "detail_en": f"Local AI logs on {h_name_en}",
            }
        )

    # 优先保留不同日期的节点，避免 3 张卡片里重复出现同一天
    milestones: List[Dict[str, Any]] = []
    seen_dates = set()
    for item in candidates:
        if item["date"] not in seen_dates or item["tag"].endswith("彩蛋"):
            milestones.append(item)
            seen_dates.add(item["date"])
    # 若去重后不足 3 条，再按原顺序补齐
    if len(milestones) < 3:
        for item in candidates:
            if item not in milestones:
                milestones.append(item)
            if len(milestones) >= 3:
                break

    milestones.sort(key=lambda item: item["date"])
    return fun_stats, milestones
