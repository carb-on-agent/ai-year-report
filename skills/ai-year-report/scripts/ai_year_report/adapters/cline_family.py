"""Cline / Roo Code / Kilo Code 本地任务日志统一适配器（VS Code 系编辑器 globalStorage）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_year_report.adapters import build_session_record, parse_timestamp
from ai_year_report.schema import MessageRecord, SessionRecord

# 三家同源扩展 ID -> (source, source_label)
EXTENSION_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("saoudrizwan.claude-dev", "cline", "Cline"),
    ("rooveterinaryinc.roo-cline", "roo_code", "Roo Code"),
    ("kilocode.kilo-code", "kilo_code", "Kilo Code"),
)

_EDITOR_APP_NAMES = ("Code", "Code - Insiders", "Cursor", "Windsurf", "VSCodium", "Trae", "Trae CN")
_ENV_DETAILS_RE = re.compile(r"<environment_details>.*?</environment_details>", re.DOTALL)
_TASK_TAG_RE = re.compile(r"</?task>", re.IGNORECASE)


def default_task_roots() -> List[Tuple[Path, str, str]]:
    """发现各 VS Code 系编辑器下 Cline / Roo Code / Kilo Code 的 tasks 目录。"""
    home = Path.home()
    user_dirs: List[Path] = []

    if sys.platform == "darwin":
        base = home / "Library" / "Application Support"
        user_dirs.extend(base / app / "User" for app in _EDITOR_APP_NAMES)
    elif sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        roots = [Path(appdata)] if appdata else []
        roots.append(home / "AppData" / "Roaming")
        for r in roots:
            user_dirs.extend(r / app / "User" for app in _EDITOR_APP_NAMES)
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        roots = [Path(xdg).expanduser()] if xdg else []
        roots.append(home / ".config")
        for r in roots:
            user_dirs.extend(r / app / "User" for app in _EDITOR_APP_NAMES)

    found: List[Tuple[Path, str, str]] = []
    seen = set()
    for udir in user_dirs:
        if not udir.is_dir():
            continue
        gs_dirs = [udir / "globalStorage"]
        prof_dir = udir / "profiles"
        if prof_dir.is_dir():
            gs_dirs.extend(sorted(prof_dir.glob("*/globalStorage")))

        for gs in gs_dirs:
            if not gs.is_dir():
                continue
            for ext_id, source, label in EXTENSION_SPECS:
                tdir = gs / ext_id / "tasks"
                if tdir.is_dir():
                    key = str(tdir.resolve())
                    if key not in seen:
                        seen.add(key)
                        found.append((tdir, source, label))
    return found


def _clean_cline_text(raw: str) -> str:
    text = _ENV_DETAILS_RE.sub("", raw or "")
    text = _TASK_TAG_RE.sub("", text)
    return text.strip()


def _extract_history_text(content: Any) -> Tuple[str, int]:
    """从 api_conversation_history.json 的 content 提取文本与 tool_use 次数。"""
    if isinstance(content, str):
        return _clean_cline_text(content), 0
    if not isinstance(content, list):
        return "", 0
    texts: List[str] = []
    tools = 0
    for block in content:
        if isinstance(block, str):
            cleaned = _clean_cline_text(block)
            if cleaned:
                texts.append(cleaned)
        elif isinstance(block, dict):
            btype = str(block.get("type") or "")
            if btype == "tool_use":
                tools += 1
            elif btype in ("text", "input_text", "output_text"):
                cleaned = _clean_cline_text(str(block.get("text") or ""))
                if cleaned:
                    texts.append(cleaned)
    return "\n".join(texts).strip(), tools


def parse_task_dir(
    task_dir: Path,
    *,
    year: int,
    source: str,
    source_label: str,
) -> Tuple[Optional[SessionRecord], List[str]]:
    """解析单个 Cline/Roo/Kilo 任务目录（ui_messages.json + api_conversation_history.json）。"""
    warnings: List[str] = []
    task_id = task_dir.name
    fallback_ts: List[Optional[str]] = []

    # 任务目录名通常为毫秒时间戳，可作快速回退时间戳
    if task_id.isdigit():
        iso, _ = parse_timestamp(int(task_id))
        if iso:
            fallback_ts.append(iso)

    ui_path = task_dir / "ui_messages.json"
    hist_path = task_dir / "api_conversation_history.json"
    if not ui_path.is_file() and not hist_path.is_file():
        return None, warnings

    total_in = 0
    total_cached = 0
    total_out = 0
    has_ui_tokens = False
    ui_tool_calls = 0
    extra_models: List[str] = []
    ui_messages: List[MessageRecord] = []

    if ui_path.is_file():
        try:
            ui_data = json.loads(ui_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError) as exc:
            warnings.append(f"读取 {source_label} ui_messages.json 失败 ({task_id}): {exc}")
            ui_data = []

        if isinstance(ui_data, list):
            for idx, item in enumerate(ui_data):
                if not isinstance(item, dict):
                    continue
                ts_iso, _ = parse_timestamp(item.get("ts") or item.get("timestamp"))
                if ts_iso:
                    fallback_ts.append(ts_iso)

                say = str(item.get("say") or "")
                ask = str(item.get("ask") or "")
                text = str(item.get("text") or "")

                if say == "api_req_started" and text.strip().startswith("{"):
                    try:
                        req_info = json.loads(text)
                    except json.JSONDecodeError:
                        req_info = None
                    if isinstance(req_info, dict):
                        t_in = max(0, int(req_info.get("tokensIn") or 0))
                        t_out = max(0, int(req_info.get("tokensOut") or 0))
                        c_write = max(0, int(req_info.get("cacheWrites") or 0))
                        c_read = max(0, int(req_info.get("cacheReads") or 0))
                        if t_in or t_out or c_write or c_read:
                            has_ui_tokens = True
                            total_in += t_in + c_write + c_read
                            total_cached += c_read
                            total_out += t_out
                        model = str(req_info.get("model") or req_info.get("modelId") or "").strip()
                        if model:
                            extra_models.append(model)
                    continue

                if say in ("tool", "command") or ask in ("tool", "command", "use_mcp_server"):
                    ui_tool_calls += 1
                    continue

                if say == "user_feedback" or (idx == 0 and say == "text"):
                    cleaned = _clean_cline_text(text)
                    if cleaned:
                        ui_messages.append(MessageRecord(role="user", text=cleaned, timestamp=ts_iso))
                elif say == "text" and text.strip():
                    ui_messages.append(
                        MessageRecord(role="assistant", text=text.strip(), timestamp=ts_iso)
                    )

    # 若存在 api_conversation_history.json，用于补全对话文本或工具调用数
    hist_messages: List[MessageRecord] = []
    hist_tool_calls = 0
    if hist_path.is_file():
        try:
            hist_data = json.loads(hist_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            hist_data = []
        if isinstance(hist_data, list):
            for item in hist_data:
                if not isinstance(item, dict):
                    continue
                role = str(item.get("role") or "").lower().strip()
                if role not in ("user", "assistant"):
                    continue
                txt, tc = _extract_history_text(item.get("content"))
                hist_tool_calls += tc
                ts_iso, _ = parse_timestamp(item.get("ts") or item.get("timestamp"))
                if txt or tc > 0:
                    hist_messages.append(
                        MessageRecord(role=role, text=txt, timestamp=ts_iso, tool_calls=tc)
                    )

    # 优先用带时间戳的 ui_messages；缺失时回退 api_conversation_history
    messages = ui_messages if any(m.role == "user" for m in ui_messages) else hist_messages
    if not messages:
        messages = ui_messages or hist_messages

    # 尝试从 task_metadata.json 提取模型标识
    meta_path = task_dir / "task_metadata.json"
    if meta_path.is_file():
        try:
            mobj = json.loads(meta_path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            mobj = None
        if isinstance(mobj, dict):
            for model_entry in mobj.get("model_usage") or []:
                if isinstance(model_entry, dict):
                    m_id = str(model_entry.get("model_id") or "").strip()
                    if m_id:
                        extra_models.append(m_id)

    record = build_session_record(
        session_id=f"{source}-{task_id}",
        source=source,
        source_label=source_label,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_ts,
        extra_models=extra_models,
        input_tokens_override=total_in if has_ui_tokens else None,
        cached_input_tokens_override=total_cached if has_ui_tokens else None,
        output_tokens_override=total_out if has_ui_tokens else None,
        tool_calls_override=max(ui_tool_calls, hist_tool_calls),
    )
    return record, warnings


def collect_sessions(
    year: int,
    task_roots: Optional[Sequence[Tuple[Path, str, str]]] = None,
    only_sources: Optional[Sequence[str]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 Cline / Roo Code / Kilo Code 本地任务目录并收集目标年份会话。"""
    roots = list(task_roots) if task_roots is not None else default_task_roots()
    allowed = {s.lower() for s in only_sources} if only_sources else None
    by_session_id: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0

    for tasks_dir, source, label in roots:
        if allowed is not None and source not in allowed:
            continue
        if not tasks_dir.is_dir():
            continue
        for tdir in sorted(p for p in tasks_dir.iterdir() if p.is_dir()):
            # 若目录名是毫秒时间戳且明确早于目标年份前一年或晚于目标年份，快速跳过
            if tdir.name.isdigit():
                _, dir_year = parse_timestamp(int(tdir.name))
                if dir_year is not None and dir_year not in (year, year - 1):
                    continue
            files_scanned += 1
            rec, warns = parse_task_dir(tdir, year=year, source=source, source_label=label)
            warnings.extend(warns)
            if rec is not None:
                prev = by_session_id.get(rec.session_id)
                if prev is None or (
                    rec.input_tokens + rec.output_tokens,
                    len(rec.messages),
                ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
                    by_session_id[rec.session_id] = rec

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, files_scanned, warnings
