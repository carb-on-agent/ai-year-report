"""外部导出文件适配器（ChatGPT conversations.json、Cherry Studio / Chatbox JSON）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ai_year_report.adapters import build_session_record, parse_timestamp
from ai_year_report.schema import MessageRecord, SessionRecord


def _extract_text_generic(content: Any) -> str:
    """通用文本提取：兼容字符串、OpenAI parts 列表及多模态 block 列表。"""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, dict):
        parts = content.get("parts")
        if isinstance(parts, list):
            return _extract_text_generic(parts)
        for key in ("text", "content", "value"):
            if isinstance(content.get(key), str):
                return content[key].strip()
        return ""
    if isinstance(content, list):
        chunks: List[str] = []
        for item in content:
            if isinstance(item, str) and item.strip():
                chunks.append(item.strip())
            elif isinstance(item, dict):
                t = item.get("text") or item.get("content") or item.get("value")
                if isinstance(t, str) and t.strip():
                    chunks.append(t.strip())
        return "\n".join(chunks).strip()
    return ""


def _parse_chatgpt_conversation(conv: Dict[str, Any], year: int) -> Optional[SessionRecord]:
    """解析单条 ChatGPT conversations.json 会话对象。"""
    mapping = conv.get("mapping")
    if not isinstance(mapping, dict):
        return None

    conv_id = str(conv.get("id") or conv.get("conversation_id") or "").strip()
    if not conv_id:
        conv_id = f"chatgpt-{abs(hash(str(conv.get('title', ''))))}"

    fallback_ts: List[Optional[str]] = []
    for k in ("create_time", "update_time"):
        iso, _ = parse_timestamp(conv.get(k))
        if iso:
            fallback_ts.append(iso)

    extra_models: List[str] = []
    default_slug = conv.get("default_model_slug")
    if isinstance(default_slug, str) and default_slug.strip():
        extra_models.append(default_slug.strip())

    messages: List[MessageRecord] = []
    for node in mapping.values():
        if not isinstance(node, dict):
            continue
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue

        author = msg.get("author")
        role = author.get("role") if isinstance(author, dict) else ""
        if role not in ("user", "assistant", "tool"):
            continue

        metadata = msg.get("metadata")
        if isinstance(metadata, dict) and metadata.get("is_visually_hidden_from_conversation"):
            continue

        text = _extract_text_generic(msg.get("content"))
        if not text:
            continue

        ts_iso, _ = parse_timestamp(msg.get("create_time") or msg.get("update_time"))
        model = ""
        if isinstance(metadata, dict):
            m = metadata.get("model_slug") or metadata.get("default_model_slug")
            if isinstance(m, str):
                model = m.strip()
        if model:
            extra_models.append(model)

        messages.append(
            MessageRecord(
                role=role,
                text=text,
                timestamp=ts_iso,
                model=model,
            )
        )

    messages.sort(key=lambda m: m.timestamp or "")

    return build_session_record(
        session_id=f"chatgpt-{conv_id}",
        source="chatgpt_export",
        source_label="ChatGPT",
        messages=messages,
        year=year,
        fallback_timestamps=fallback_ts,
        extra_models=extra_models,
    )


def _extract_model_name(raw_model: Any) -> str:
    if isinstance(raw_model, str):
        return raw_model.strip()
    if isinstance(raw_model, dict):
        for k in ("id", "name", "model", "modelId"):
            v = raw_model.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def _parse_topic_or_session(
    item: Dict[str, Any],
    *,
    year: int,
    source: str,
    source_label: str,
    idx: int,
) -> Optional[SessionRecord]:
    """解析 Cherry Studio topic 或 Chatbox session 对象。"""
    raw_msgs = item.get("messages")
    if not isinstance(raw_msgs, list):
        return None

    sid = str(item.get("id") or item.get("topicId") or f"{source}-{idx}").strip()
    fallback_ts: List[Optional[str]] = []
    for k in ("createdAt", "updatedAt", "timestamp", "createTime"):
        iso, _ = parse_timestamp(item.get(k))
        if iso:
            fallback_ts.append(iso)

    extra_models: List[str] = []
    top_model = _extract_model_name(item.get("model"))
    if top_model:
        extra_models.append(top_model)

    messages: List[MessageRecord] = []
    for raw_m in raw_msgs:
        if not isinstance(raw_m, dict):
            continue
        role = str(raw_m.get("role") or "").lower().strip()
        if role == "human":
            role = "user"
        elif role in ("ai", "bot", "model"):
            role = "assistant"
        if role not in ("user", "assistant", "system", "tool"):
            continue

        text = _extract_text_generic(
            raw_m.get("content") if raw_m.get("content") is not None else raw_m.get("blocks")
        )
        if not text:
            continue

        ts_iso, _ = parse_timestamp(
            raw_m.get("createdAt") or raw_m.get("timestamp") or raw_m.get("time")
        )
        model = _extract_model_name(raw_m.get("model") or raw_m.get("modelId"))
        if model:
            extra_models.append(model)

        in_tok = 0
        out_tok = 0
        usage = raw_m.get("usage")
        if isinstance(usage, dict):
            in_tok = max(
                0,
                int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
            )
            out_tok = max(
                0,
                int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
            )
        elif isinstance(raw_m.get("tokenCount"), int) and role == "assistant":
            out_tok = max(0, raw_m["tokenCount"])

        messages.append(
            MessageRecord(
                role=role,
                text=text,
                timestamp=ts_iso,
                model=model,
                input_tokens=in_tok,
                output_tokens=out_tok,
            )
        )

    return build_session_record(
        session_id=f"{source}-{sid}",
        source=source,
        source_label=source_label,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_ts,
        extra_models=extra_models,
    )


def _is_chatgpt_list(data: Any) -> bool:
    return (
        isinstance(data, list)
        and len(data) > 0
        and any(isinstance(x, dict) and isinstance(x.get("mapping"), dict) for x in data[:5])
    )


def parse_export_file(path: Path, year: int) -> Tuple[List[SessionRecord], List[str]]:
    """自动识别并解析 ChatGPT / Cherry Studio / Chatbox 导出的 JSON 文件。"""
    warnings: List[str] = []
    if not path.exists() or not path.is_file():
        warnings.append(f"导出文件不存在，已跳过: {path}")
        return [], warnings

    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError) as exc:
        warnings.append(f"读取或解析导出 JSON 失败 ({path.name}): {exc}")
        return [], warnings

    sessions: List[SessionRecord] = []

    # 1) ChatGPT conversations.json（列表或单对象）
    if _is_chatgpt_list(data):
        for conv in data:
            if isinstance(conv, dict):
                rec = _parse_chatgpt_conversation(conv, year=year)
                if rec is not None:
                    sessions.append(rec)
        return sessions, warnings

    if isinstance(data, dict) and isinstance(data.get("mapping"), dict):
        rec = _parse_chatgpt_conversation(data, year=year)
        if rec is not None:
            sessions.append(rec)
        return sessions, warnings

    # 2) Cherry Studio 导出结构
    cherry_topics: Optional[List[Any]] = None
    if isinstance(data, dict):
        if isinstance(data.get("indexedDB"), dict) and isinstance(
            data["indexedDB"].get("topics"), list
        ):
            cherry_topics = data["indexedDB"]["topics"]
        elif isinstance(data.get("topics"), list):
            cherry_topics = data["topics"]
        elif isinstance(data.get("data"), dict) and isinstance(
            data["data"].get("topics"), list
        ):
            cherry_topics = data["data"]["topics"]

    if cherry_topics is not None:
        for idx, topic in enumerate(cherry_topics):
            if isinstance(topic, dict):
                rec = _parse_topic_or_session(
                    topic,
                    year=year,
                    source="cherry_studio",
                    source_label="Cherry Studio",
                    idx=idx,
                )
                if rec is not None:
                    sessions.append(rec)
        return sessions, warnings

    # 3) Chatbox 导出结构（{"chat-sessions": [...]} 或 {"sessions": [...]} 或直接列表）
    chatbox_sessions: Optional[List[Any]] = None
    if isinstance(data, dict):
        if isinstance(data.get("chat-sessions"), list):
            chatbox_sessions = data["chat-sessions"]
        elif isinstance(data.get("sessions"), list):
            chatbox_sessions = data["sessions"]
    elif isinstance(data, list) and any(
        isinstance(x, dict) and isinstance(x.get("messages"), list) for x in data[:5]
    ):
        chatbox_sessions = data

    if chatbox_sessions is not None:
        for idx, sess in enumerate(chatbox_sessions):
            if isinstance(sess, dict):
                rec = _parse_topic_or_session(
                    sess,
                    year=year,
                    source="cherry_studio",
                    source_label="Chatbox",
                    idx=idx,
                )
                if rec is not None:
                    sessions.append(rec)
        return sessions, warnings

    warnings.append(f"无法识别的导出 JSON 格式，已跳过: {path.name}")
    return [], warnings


def collect_sessions(
    year: int,
    extra_files: Sequence[str],
) -> Tuple[List[SessionRecord], int, List[str]]:
    """解析用户通过 --extra-file 传入的所有外部导出文件。"""
    sessions: List[SessionRecord] = []
    warnings: List[str] = []
    files_scanned = 0

    for raw_path in extra_files:
        if not raw_path or not str(raw_path).strip():
            continue
        path = Path(str(raw_path)).expanduser()
        files_scanned += 1
        file_sessions, file_warnings = parse_export_file(path, year=year)
        sessions.extend(file_sessions)
        warnings.extend(file_warnings)

    return sessions, files_scanned, warnings
