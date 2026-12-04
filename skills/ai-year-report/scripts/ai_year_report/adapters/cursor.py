"""Cursor 本地 SQLite（state.vscdb）会话适配器。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_year_report.adapters import (
    build_session_record,
    extract_project_name,
    parse_timestamp,
)
from ai_year_report.schema import MessageRecord, SessionRecord

SOURCE = "cursor"
SOURCE_LABEL = "Cursor"


def default_db_paths() -> List[Path]:
    """发现 macOS / Linux / Windows 下 Cursor 默认的 state.vscdb 文件路径。"""
    home = Path.home()
    user_roots: List[Path] = []

    if sys.platform == "darwin":
        user_roots.append(home / "Library" / "Application Support" / "Cursor" / "User")
    elif sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        if appdata:
            user_roots.append(Path(appdata) / "Cursor" / "User")
        user_roots.append(home / "AppData" / "Roaming" / "Cursor" / "User")
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        if xdg:
            user_roots.append(Path(xdg) / "Cursor" / "User")
        user_roots.append(home / ".config" / "Cursor" / "User")

    found: List[Path] = []
    seen = set()
    for root in user_roots:
        if not root.exists() or not root.is_dir():
            continue
        candidates = [root / "globalStorage" / "state.vscdb"]
        # 兼容 Cursor 多账号 / 多 Profile 目录
        profiles_root = root / "profiles"
        if profiles_root.exists() and profiles_root.is_dir():
            candidates.extend(sorted(profiles_root.glob("*/globalStorage/state.vscdb")))
        ws_root = root / "workspaceStorage"
        if ws_root.exists() and ws_root.is_dir():
            candidates.extend(sorted(ws_root.glob("*/state.vscdb")))
        for db in candidates:
            if db.is_file():
                key = str(db.resolve())
                if key not in seen:
                    seen.add(key)
                    found.append(db)
    return found


def _safe_json_loads(raw: Any) -> Any:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if not isinstance(raw, str):
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _parse_bubble_role(item: Dict[str, Any]) -> str:
    """将 Cursor bubble/message 中的类型字段归一化为 user / assistant。"""
    raw_role = item.get("role")
    if isinstance(raw_role, str):
        r = raw_role.lower().strip()
        if r in ("user", "human"):
            return "user"
        if r in ("assistant", "ai", "bot", "model"):
            return "assistant"
    btype = item.get("type")
    if btype == 1 or btype in ("user", "human"):
        return "user"
    if btype == 2 or btype in ("ai", "assistant", "bot"):
        return "assistant"
    return ""


def _parse_bubble_message(item: Dict[str, Any]) -> Optional[MessageRecord]:
    if not isinstance(item, dict):
        return None
    role = _parse_bubble_role(item)
    if not role:
        return None

    text = item.get("text") or item.get("rawText") or item.get("content") or ""
    if not isinstance(text, str):
        text = ""
    text = text.strip()

    ts_iso, _ = parse_timestamp(
        item.get("createdAt")
        or item.get("timestamp")
        or item.get("unixMs")
        or item.get("lastUpdatedAt")
    )

    model = ""
    if isinstance(item.get("modelType"), str):
        model = item["modelType"]
    elif isinstance(item.get("model"), str):
        model = item["model"]
    elif isinstance(item.get("modelInfo"), dict):
        m = item["modelInfo"].get("modelName") or item["modelInfo"].get("model")
        if isinstance(m, str):
            model = m

    in_tok = 0
    out_tok = 0
    tc = item.get("tokenCount")
    if isinstance(tc, dict):
        in_tok = max(0, int(tc.get("inputTokens") or tc.get("input") or 0))
        out_tok = max(0, int(tc.get("outputTokens") or tc.get("output") or 0))

    tool_calls = 0
    if isinstance(item.get("toolFormerData"), dict):
        tool_calls = 1
    elif isinstance(item.get("toolCalls"), list):
        tool_calls = len(item["toolCalls"])

    if not text and tool_calls == 0 and in_tok == 0 and out_tok == 0:
        return None

    return MessageRecord(
        role=role,
        text=text,
        timestamp=ts_iso,
        model=model,
        input_tokens=in_tok,
        output_tokens=out_tok,
        tool_calls=tool_calls,
    )


def _extract_workspace_project(db_path: Path) -> str:
    """尝试从同目录 workspace.json 提取项目名。"""
    ws_json = db_path.parent / "workspace.json"
    if not ws_json.is_file():
        return ""
    try:
        data = json.loads(ws_json.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    folder = data.get("folder") or ""
    if isinstance(folder, str) and folder:
        if folder.startswith("file://"):
            folder = folder[len("file://") :]
        return extract_project_name(folder)
    return ""


def _parse_composer_obj(
    composer: Dict[str, Any],
    *,
    year: int,
    project_raw: str,
    external_bubbles: Optional[List[Dict[str, Any]]] = None,
) -> Optional[SessionRecord]:
    cid = str(composer.get("composerId") or composer.get("id") or "").strip()
    if not cid:
        return None

    fallback_ts: List[Optional[str]] = []
    for k in ("createdAt", "lastUpdatedAt", "updatedAt"):
        iso, _ = parse_timestamp(composer.get(k))
        if iso:
            fallback_ts.append(iso)

    extra_models: List[str] = []
    mcfg = composer.get("modelConfig")
    if isinstance(mcfg, dict) and isinstance(mcfg.get("modelName"), str):
        extra_models.append(mcfg["modelName"])

    raw_items: List[Dict[str, Any]] = []
    conv = composer.get("conversation") or composer.get("messages")
    if isinstance(conv, list):
        raw_items.extend(x for x in conv if isinstance(x, dict))
    if not raw_items and external_bubbles:
        raw_items.extend(external_bubbles)

    messages: List[MessageRecord] = []
    for item in raw_items:
        msg = _parse_bubble_message(item)
        if msg is not None:
            messages.append(msg)

    # 某些轻量 composerData 只保存顶层 text 字段
    if not messages and isinstance(composer.get("text"), str) and composer["text"].strip():
        messages.append(
            MessageRecord(
                role="user",
                text=composer["text"].strip(),
                timestamp=fallback_ts[0] if fallback_ts else None,
            )
        )

    return build_session_record(
        session_id=f"cursor-{cid}",
        source=SOURCE,
        source_label=SOURCE_LABEL,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_ts,
        extra_models=extra_models,
        project_raw=project_raw,
    )


def parse_db(db_path: Path, year: int) -> Tuple[List[SessionRecord], List[str]]:
    """只读解析单个 Cursor state.vscdb 数据库，遇到缺表或损坏时平滑跳过并记录 warning。"""
    warnings: List[str] = []
    sessions_by_id: Dict[str, SessionRecord] = {}

    if not db_path.exists() or not db_path.is_file():
        warnings.append(f"Cursor 数据库不存在，已跳过: {db_path}")
        return [], warnings

    project_raw = _extract_workspace_project(db_path)

    conn: Optional[sqlite3.Connection] = None
    try:
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        except sqlite3.OperationalError:
            conn = sqlite3.connect(str(db_path), timeout=2.0)

        cur = conn.cursor()
        tables = {
            row[0]
            for row in cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        if not ({"ItemTable", "cursorDiskKV"} & tables):
            warnings.append(f"Cursor 数据库缺少预期表结构，已跳过: {db_path.name}")
            return [], warnings

        def _store(rec: Optional[SessionRecord]) -> None:
            if rec is None:
                return
            existing = sessions_by_id.get(rec.session_id)
            if existing is None or len(rec.messages) > len(existing.messages):
                sessions_by_id[rec.session_id] = rec

        prompts_fallback_rows: Dict[str, Any] = {}

        # 1) 读取 ItemTable 常见键
        if "ItemTable" in tables:
            item_keys = (
                "composer.composerData",
                "workbench.panel.aichat.view.aichat.chatdata",
                "aiService.prompts",
                "aiService.generations",
            )
            placeholders = ",".join("?" for _ in item_keys)
            rows = dict(
                cur.execute(
                    f"SELECT key, value FROM ItemTable WHERE key IN ({placeholders})",
                    item_keys,
                ).fetchall()
            )
            prompts_fallback_rows = rows

            # composer.composerData
            comp_data = _safe_json_loads(rows.get("composer.composerData"))
            if isinstance(comp_data, dict):
                all_comps = comp_data.get("allComposers")
                if isinstance(all_comps, list):
                    for comp in all_comps:
                        if isinstance(comp, dict):
                            _store(
                                _parse_composer_obj(
                                    comp, year=year, project_raw=project_raw
                                )
                            )

            # workbench.panel.aichat.view.aichat.chatdata
            chat_data = _safe_json_loads(
                rows.get("workbench.panel.aichat.view.aichat.chatdata")
            )
            if isinstance(chat_data, dict) and isinstance(chat_data.get("tabs"), list):
                for idx, tab in enumerate(chat_data["tabs"]):
                    if not isinstance(tab, dict):
                        continue
                    tab_id = str(tab.get("tabId") or tab.get("id") or f"tab-{idx}")
                    tab_ts, _ = parse_timestamp(
                        tab.get("timestamp") or tab.get("lastSendTime")
                    )
                    msgs: List[MessageRecord] = []
                    for bubble in tab.get("bubbles") or []:
                        msg = _parse_bubble_message(bubble)
                        if msg is not None:
                            msgs.append(msg)
                    _store(
                        build_session_record(
                            session_id=f"cursor-chat-{tab_id}",
                            source=SOURCE,
                            source_label=SOURCE_LABEL,
                            messages=msgs,
                            year=year,
                            fallback_timestamps=[tab_ts] if tab_ts else (),
                            project_raw=project_raw,
                        )
                    )

        # 2) 读取 cursorDiskKV（新版 Cursor Composer 存储）
        if "cursorDiskKV" in tables:
            bubbles_by_composer: Dict[str, List[Dict[str, Any]]] = {}
            for key, value in cur.execute(
                "SELECT key, value FROM cursorDiskKV WHERE key LIKE 'bubbleId:%'"
            ):
                parts = str(key).split(":")
                if len(parts) >= 2:
                    cid = parts[1]
                    bobj = _safe_json_loads(value)
                    if isinstance(bobj, dict):
                        bubbles_by_composer.setdefault(cid, []).append(bobj)

            for key, value in cur.execute(
                "SELECT key, value FROM cursorDiskKV WHERE key LIKE 'composerData:%'"
            ):
                cobj = _safe_json_loads(value)
                if not isinstance(cobj, dict):
                    continue
                cid = str(cobj.get("composerId") or str(key).split(":", 1)[-1])
                cobj.setdefault("composerId", cid)
                _store(
                    _parse_composer_obj(
                        cobj,
                        year=year,
                        project_raw=project_raw,
                        external_bubbles=bubbles_by_composer.get(cid),
                    )
                )

        # 3) aiService.prompts + aiService.generations 仅在未提取到结构化会话时作为兜底，防止双倍计数
        if not sessions_by_id and prompts_fallback_rows:
            prompts = _safe_json_loads(prompts_fallback_rows.get("aiService.prompts"))
            generations = _safe_json_loads(prompts_fallback_rows.get("aiService.generations"))
            if isinstance(prompts, list) and prompts:
                gen_timestamps: List[Optional[str]] = []
                if isinstance(generations, list):
                    for g in generations:
                        if isinstance(g, dict):
                            iso, _ = parse_timestamp(
                                g.get("unixMs") or g.get("timestamp")
                            )
                            if iso:
                                gen_timestamps.append(iso)

                prompt_msgs: List[MessageRecord] = []
                for i, p in enumerate(prompts):
                    if not isinstance(p, dict):
                        continue
                    text = p.get("text")
                    if not isinstance(text, str) or not text.strip():
                        continue
                    p_ts, _ = parse_timestamp(p.get("timestamp") or p.get("unixMs"))
                    if p_ts is None and i < len(gen_timestamps):
                        p_ts = gen_timestamps[i]
                    prompt_msgs.append(
                        MessageRecord(role="user", text=text.strip(), timestamp=p_ts)
                    )
                if prompt_msgs:
                    _store(
                        build_session_record(
                            session_id=f"cursor-prompts-{db_path.parent.name}",
                            source=SOURCE,
                            source_label=SOURCE_LABEL,
                            messages=prompt_msgs,
                            year=year,
                            fallback_timestamps=gen_timestamps,
                            project_raw=project_raw,
                        )
                    )

    except sqlite3.Error as exc:
        warnings.append(f"读取 Cursor SQLite 失败 ({db_path.name}): {exc}")
        return [], warnings
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    return list(sessions_by_id.values()), warnings


def collect_sessions(
    year: int,
    db_paths: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 Cursor state.vscdb 并收集目标年份的会话记录。"""
    paths = list(db_paths) if db_paths is not None else default_db_paths()
    if not paths:
        return [], 0, []

    merged: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0

    for db in paths:
        files_scanned += 1
        db_sessions, db_warnings = parse_db(db, year=year)
        warnings.extend(db_warnings)
        for rec in db_sessions:
            existing = merged.get(rec.session_id)
            if existing is None or len(rec.messages) > len(existing.messages):
                merged[rec.session_id] = rec

    return list(merged.values()), files_scanned, warnings
