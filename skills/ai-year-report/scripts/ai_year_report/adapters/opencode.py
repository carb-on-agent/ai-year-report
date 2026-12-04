"""OpenCode 本地会话适配器（opencode.db SQLite 与旧版 JSON 存储目录）。"""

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

SOURCE = "opencode"
SOURCE_LABEL = "OpenCode"


def default_data_dirs() -> List[Path]:
    """返回 OpenCode 在 macOS / Linux / Windows 下的默认本地数据目录。"""
    home = Path.home()
    candidates: List[Path] = []

    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        candidates.append(Path(xdg_data).expanduser() / "opencode")

    candidates.append(home / ".local" / "share" / "opencode")
    if sys.platform == "darwin":
        candidates.append(home / "Library" / "Application Support" / "opencode")
    elif sys.platform.startswith("win"):
        for env_key in ("LOCALAPPDATA", "APPDATA"):
            val = os.environ.get(env_key)
            if val:
                candidates.append(Path(val) / "opencode")

    unique: List[Path] = []
    seen = set()
    for p in candidates:
        key = str(p)
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _safe_json(raw: Any) -> Any:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if not isinstance(raw, str):
        return raw if isinstance(raw, (dict, list)) else None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def _extract_model_str(raw: Any) -> str:
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, dict):
        for key in ("id", "modelID", "modelId", "model", "name"):
            val = raw.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def _extract_tokens_from_dict(tokens: Any) -> Tuple[int, int, int]:
    """提取 OpenCode 消息级 token：(input_inclusive, cached_input, output)。

    OpenCode 的 tokens.input 通常已包含 cache.read，取 max 避免重复叠加。
    """
    if not isinstance(tokens, dict):
        return 0, 0, 0
    raw_in = max(0, int(tokens.get("input") or 0))
    raw_out = max(0, int(tokens.get("output") or 0))
    reasoning = max(0, int(tokens.get("reasoning") or 0))
    cache = tokens.get("cache")
    cache_read = 0
    if isinstance(cache, dict):
        cache_read = max(0, int(cache.get("read") or 0))
    elif isinstance(tokens.get("cacheRead"), (int, float)):
        cache_read = max(0, int(tokens["cacheRead"]))
    total_in = max(raw_in, cache_read)
    return total_in, min(total_in, cache_read), raw_out + reasoning


def _table_columns(cur: sqlite3.Cursor, table_name: str) -> set[str]:
    return {row[1] for row in cur.execute(f"PRAGMA table_info({table_name})").fetchall()}


def parse_sqlite(db_path: Path, year: int) -> Tuple[List[SessionRecord], List[str]]:
    """只读解析 OpenCode opencode.db（兼容 v1/v2 表结构）。"""
    warnings: List[str] = []
    sessions: List[SessionRecord] = []
    if not db_path.is_file():
        return [], warnings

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

        sess_table = "session" if "session" in tables else ("session_v2" if "session_v2" in tables else None)
        msg_table = "message" if "message" in tables else ("session_message" if "session_message" in tables else None)
        part_table = "part" if "part" in tables else ("session_part" if "session_part" in tables else None)
        if not sess_table and not msg_table:
            return [], warnings

        # 1) 预加载 part 表中的正文文本与工具调用次数（按 message_id 聚合）
        parts_text_by_msg: Dict[str, List[str]] = {}
        parts_tools_by_msg: Dict[str, int] = {}
        if part_table:
            p_cols = _table_columns(cur, part_table)
            if {"message_id", "data"} <= p_cols:
                for msg_id, raw_data in cur.execute(f"SELECT message_id, data FROM {part_table}"):
                    pobj = _safe_json(raw_data)
                    if not isinstance(pobj, dict):
                        continue
                    ptype = str(pobj.get("type") or "").lower()
                    if ptype in ("tool", "tool-invocation", "tool_use", "tool_call"):
                        parts_tools_by_msg[str(msg_id)] = parts_tools_by_msg.get(str(msg_id), 0) + 1
                    elif ptype in ("text", "input_text", "output_text", ""):
                        txt = pobj.get("text") or pobj.get("content") or ""
                        if isinstance(txt, str) and txt.strip():
                            parts_text_by_msg.setdefault(str(msg_id), []).append(txt.strip())

        # 2) 按 session_id 聚合 message 表
        msgs_by_sess: Dict[str, List[MessageRecord]] = {}
        models_by_sess: Dict[str, List[str]] = {}
        if msg_table:
            m_cols = _table_columns(cur, msg_table)
            if {"id", "session_id", "data"} <= m_cols:
                ts_col = "time_created" if "time_created" in m_cols else None
                sel = f"SELECT id, session_id, data{', ' + ts_col if ts_col else ''} FROM {msg_table}"
                for row in cur.execute(sel):
                    mid = str(row[0])
                    sid = str(row[1])
                    mdata = _safe_json(row[2])
                    row_ts = row[3] if ts_col else None
                    if not isinstance(mdata, dict):
                        continue

                    role = str(mdata.get("role") or "").lower().strip()
                    if role not in ("user", "assistant"):
                        continue

                    time_obj = mdata.get("time") if isinstance(mdata.get("time"), dict) else {}
                    ts_iso, _ = parse_timestamp(
                        time_obj.get("created") or mdata.get("createdAt") or row_ts
                    )
                    model = _extract_model_str(
                        mdata.get("modelID") or mdata.get("modelId") or mdata.get("model")
                    )
                    if model:
                        models_by_sess.setdefault(sid, []).append(model)

                    in_tok, cached_tok, out_tok = _extract_tokens_from_dict(mdata.get("tokens"))
                    text_parts = parts_text_by_msg.get(mid, [])
                    fallback_text = mdata.get("text") or mdata.get("content") or ""
                    if not text_parts and isinstance(fallback_text, str) and fallback_text.strip():
                        text_parts = [fallback_text.strip()]
                    text = "\n".join(text_parts).strip()
                    tools = parts_tools_by_msg.get(mid, 0)

                    msgs_by_sess.setdefault(sid, []).append(
                        MessageRecord(
                            role=role,
                            text=text,
                            timestamp=ts_iso,
                            model=model,
                            input_tokens=in_tok,
                            cached_input_tokens=cached_tok,
                            output_tokens=out_tok,
                            tool_calls=tools,
                        )
                    )

        # 3) 遍历 session 表（若无 session 表则直接使用 msgs_by_sess 的键）
        sess_meta: Dict[str, Dict[str, Any]] = {}
        if sess_table:
            s_cols = _table_columns(cur, sess_table)
            want_cols = [
                c
                for c in (
                    "id",
                    "directory",
                    "cwd",
                    "model",
                    "time_created",
                    "time_updated",
                    "tokens_input",
                    "tokens_output",
                    "tokens_reasoning",
                    "tokens_cache_read",
                )
                if c in s_cols
            ]
            if "id" in want_cols:
                for row in cur.execute(f"SELECT {', '.join(want_cols)} FROM {sess_table}"):
                    info = dict(zip(want_cols, row))
                    sid = str(info["id"])
                    sess_meta[sid] = info

        all_sids = sorted(set(sess_meta.keys()) | set(msgs_by_sess.keys()))
        for sid in all_sids:
            info = sess_meta.get(sid, {})
            messages = msgs_by_sess.get(sid, [])
            messages.sort(key=lambda m: m.timestamp or "")

            fallback_ts: List[Optional[str]] = []
            for k in ("time_created", "time_updated"):
                iso, _ = parse_timestamp(info.get(k))
                if iso:
                    fallback_ts.append(iso)

            extra_models = list(models_by_sess.get(sid, []))
            sess_model = _extract_model_str(_safe_json(info.get("model")) or info.get("model"))
            if sess_model:
                extra_models.append(sess_model)

            project_raw = extract_project_name(str(info.get("directory") or info.get("cwd") or ""))

            # 若消息表无 token 但 session 汇总列有 token，则采用汇总列兜底
            msg_in = sum(m.input_tokens for m in messages)
            msg_out = sum(m.output_tokens for m in messages)
            s_in = max(0, int(info.get("tokens_input") or 0))
            s_cached = max(0, int(info.get("tokens_cache_read") or 0))
            s_out = max(0, int(info.get("tokens_output") or 0)) + max(0, int(info.get("tokens_reasoning") or 0))
            in_override = max(s_in, s_cached) if (msg_in == 0 and (s_in > 0 or s_cached > 0)) else None
            cached_override = min(in_override, s_cached) if in_override is not None else None
            out_override = s_out if (msg_out == 0 and s_out > 0) else None

            rec = build_session_record(
                session_id=f"opencode-{sid}",
                source=SOURCE,
                source_label=SOURCE_LABEL,
                messages=messages,
                year=year,
                fallback_timestamps=fallback_ts,
                extra_models=extra_models,
                project_raw=project_raw,
                input_tokens_override=in_override,
                cached_input_tokens_override=cached_override,
                output_tokens_override=out_override,
            )
            if rec is not None:
                sessions.append(rec)
    except sqlite3.Error as exc:
        warnings.append(f"读取 OpenCode SQLite 失败 ({db_path.name}): {exc}")
        return [], warnings
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    return sessions, warnings


def _parse_legacy_storage(storage_dir: Path, year: int) -> Tuple[List[SessionRecord], int, List[str]]:
    """解析旧版 OpenCode 文件树（storage/message/<session_id>/*.json）。"""
    sessions: List[SessionRecord] = []
    warnings: List[str] = []
    scanned = 0

    msg_root = storage_dir / "message"
    if not msg_root.is_dir():
        return [], 0, []

    part_root = storage_dir / "part"
    info_root = storage_dir / "session" / "info"
    if not info_root.is_dir():
        info_root = storage_dir / "info"

    for sess_dir in sorted(p for p in msg_root.iterdir() if p.is_dir()):
        sid = sess_dir.name
        messages: List[MessageRecord] = []
        extra_models: List[str] = []
        fallback_ts: List[Optional[str]] = []
        project_raw = ""

        # 读取可选 session 元数据
        info_file = info_root / f"{sid}.json"
        if info_file.is_file():
            scanned += 1
            info_obj = _safe_json(info_file.read_text(encoding="utf-8", errors="replace"))
            if isinstance(info_obj, dict):
                project_raw = extract_project_name(str(info_obj.get("directory") or info_obj.get("cwd") or ""))
                t_obj = info_obj.get("time") if isinstance(info_obj.get("time"), dict) else {}
                for k in ("created", "updated"):
                    iso, _ = parse_timestamp(t_obj.get(k))
                    if iso:
                        fallback_ts.append(iso)

        for msg_file in sorted(sess_dir.glob("*.json")):
            scanned += 1
            try:
                mobj = json.loads(msg_file.read_text(encoding="utf-8", errors="replace"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(mobj, dict):
                continue

            role = str(mobj.get("role") or "").lower().strip()
            if role not in ("user", "assistant"):
                continue

            t_obj = mobj.get("time") if isinstance(mobj.get("time"), dict) else {}
            ts_iso, _ = parse_timestamp(t_obj.get("created") or mobj.get("createdAt"))
            model = _extract_model_str(mobj.get("modelID") or mobj.get("model"))
            if model:
                extra_models.append(model)

            in_tok, cached_tok, out_tok = _extract_tokens_from_dict(mobj.get("tokens"))
            texts: List[str] = []
            tools = 0

            mid = str(mobj.get("id") or msg_file.stem)
            p_dir = part_root / mid
            if p_dir.is_dir():
                for pf in sorted(p_dir.glob("*.json")):
                    try:
                        pobj = json.loads(pf.read_text(encoding="utf-8", errors="replace"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    if not isinstance(pobj, dict):
                        continue
                    ptype = str(pobj.get("type") or "").lower()
                    if ptype in ("tool", "tool-invocation", "tool_use", "tool_call"):
                        tools += 1
                    elif ptype in ("text", "input_text", "output_text", ""):
                        txt = pobj.get("text") or pobj.get("content") or ""
                        if isinstance(txt, str) and txt.strip():
                            texts.append(txt.strip())

            messages.append(
                MessageRecord(
                    role=role,
                    text="\n".join(texts).strip(),
                    timestamp=ts_iso,
                    model=model,
                    input_tokens=in_tok,
                    cached_input_tokens=cached_tok,
                    output_tokens=out_tok,
                    tool_calls=tools,
                )
            )

        messages.sort(key=lambda m: m.timestamp or "")
        rec = build_session_record(
            session_id=f"opencode-{sid}",
            source=SOURCE,
            source_label=SOURCE_LABEL,
            messages=messages,
            year=year,
            fallback_timestamps=fallback_ts,
            extra_models=extra_models,
            project_raw=project_raw,
        )
        if rec is not None:
            sessions.append(rec)

    return sessions, scanned, warnings


def collect_sessions(
    year: int,
    base_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 OpenCode 本地 SQLite 与旧版 JSON 目录并按 session_id 去重。"""
    dirs = list(base_dirs) if base_dirs is not None else default_data_dirs()
    by_session_id: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0
    seen_dbs = set()

    def _merge(rec: SessionRecord) -> None:
        prev = by_session_id.get(rec.session_id)
        if prev is None or (
            rec.input_tokens + rec.output_tokens,
            len(rec.messages),
        ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
            by_session_id[rec.session_id] = rec

    for root in dirs:
        if not root.exists() or not root.is_dir():
            continue

        db_path = root / "opencode.db"
        if db_path.is_file():
            key = str(db_path.resolve())
            if key not in seen_dbs:
                seen_dbs.add(key)
                files_scanned += 1
                db_sessions, db_warns = parse_sqlite(db_path, year=year)
                warnings.extend(db_warns)
                for rec in db_sessions:
                    _merge(rec)

        legacy_candidates = [root / "storage"]
        proj_dir = root / "project"
        if proj_dir.is_dir():
            legacy_candidates.extend(sorted(proj_dir.glob("*/storage")))
        for sdir in legacy_candidates:
            if sdir.is_dir():
                leg_sessions, leg_scanned, leg_warns = _parse_legacy_storage(sdir, year=year)
                files_scanned += leg_scanned
                warnings.extend(leg_warns)
                for rec in leg_sessions:
                    _merge(rec)

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, files_scanned, warnings
