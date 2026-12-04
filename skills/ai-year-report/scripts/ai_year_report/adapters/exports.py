"""外部导出文件适配器（支持 .zip 免解压，兼容 ChatGPT、Claude.ai、DeepSeek、Cherry Studio、Chatbox）。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
import zipfile

from ai_year_report.adapters import build_session_record, parse_timestamp
from ai_year_report.schema import MessageRecord, SessionRecord


def _stable_fallback_id(prefix: str, seed: str) -> str:
    """生成跨进程稳定的兜底会话 ID，避免内置 hash() 随机化。"""
    digest = hashlib.sha1(seed.encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"{prefix}-{digest}"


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
        seed = f"{conv.get('title', '')}|{conv.get('create_time', '')}|{len(mapping)}"
        conv_id = _stable_fallback_id("chatgpt", seed)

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


def _is_deepseek_mapping(conv: Dict[str, Any]) -> bool:
    """区分 DeepSeek 导出（mapping 节点含 fragments）与 ChatGPT 导出。"""
    mapping = conv.get("mapping")
    if not isinstance(mapping, dict):
        return False
    for node in mapping.values():
        if not isinstance(node, dict):
            continue
        msg = node.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("fragments"), list):
            return True
    return False


def _parse_deepseek_conversation(conv: Dict[str, Any], year: int) -> Optional[SessionRecord]:
    """解析单条 DeepSeek 官方导出会话（含 mapping.fragments）。"""
    mapping = conv.get("mapping")
    if not isinstance(mapping, dict):
        return None

    conv_id = str(conv.get("id") or conv.get("conversation_id") or "").strip()
    if not conv_id:
        seed = f"{conv.get('title', '')}|{conv.get('inserted_at', '')}|{len(mapping)}"
        conv_id = _stable_fallback_id("deepseek", seed)

    fallback_ts: List[Optional[str]] = []
    for k in ("inserted_at", "updated_at", "create_time", "update_time"):
        iso, _ = parse_timestamp(conv.get(k))
        if iso:
            fallback_ts.append(iso)

    extra_models: List[str] = []
    messages: List[MessageRecord] = []
    for node in mapping.values():
        if not isinstance(node, dict):
            continue
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue
        fragments = msg.get("fragments")
        if not isinstance(fragments, list):
            continue

        ts_iso, _ = parse_timestamp(msg.get("inserted_at") or msg.get("timestamp"))
        model = str(msg.get("model") or "deepseek").strip()
        if model:
            extra_models.append(model)

        req_parts: List[str] = []
        resp_parts: List[str] = []
        for frag in fragments:
            if not isinstance(frag, dict):
                continue
            ftype = str(frag.get("type") or "").upper()
            content = str(frag.get("content") or "").strip()
            if not content:
                continue
            if ftype == "REQUEST":
                req_parts.append(content)
            elif ftype in ("RESPONSE", "THINK"):
                resp_parts.append(content)

        if req_parts:
            messages.append(MessageRecord(role="user", text="\n".join(req_parts), timestamp=ts_iso))
        if resp_parts:
            messages.append(
                MessageRecord(
                    role="assistant",
                    text="\n".join(resp_parts),
                    timestamp=ts_iso,
                    model=model,
                )
            )

    messages.sort(key=lambda m: m.timestamp or "")
    return build_session_record(
        session_id=f"deepseek-{conv_id}",
        source="deepseek_export",
        source_label="DeepSeek",
        messages=messages,
        year=year,
        fallback_timestamps=fallback_ts,
        extra_models=extra_models or ["deepseek"],
    )


def _is_claude_list(data: Any) -> bool:
    return (
        isinstance(data, list)
        and len(data) > 0
        and any(isinstance(x, dict) and isinstance(x.get("chat_messages"), list) for x in data[:5])
    )


def _parse_claude_conversation(conv: Dict[str, Any], year: int) -> Optional[SessionRecord]:
    """解析单条 Claude.ai 官方导出会话（含 chat_messages）。"""
    raw_msgs = conv.get("chat_messages")
    if not isinstance(raw_msgs, list):
        return None

    conv_id = str(conv.get("uuid") or conv.get("id") or "").strip()
    if not conv_id:
        seed = f"{conv.get('name', '')}|{conv.get('created_at', '')}|{len(raw_msgs)}"
        conv_id = _stable_fallback_id("claude", seed)

    fallback_ts: List[Optional[str]] = []
    for k in ("created_at", "updated_at"):
        iso, _ = parse_timestamp(conv.get(k))
        if iso:
            fallback_ts.append(iso)

    extra_models: List[str] = []
    conv_model = _extract_model_name(conv.get("model"))
    if conv_model:
        extra_models.append(conv_model)

    messages: List[MessageRecord] = []
    for raw_m in raw_msgs:
        if not isinstance(raw_m, dict):
            continue
        sender = str(raw_m.get("sender") or raw_m.get("role") or "").lower().strip()
        if sender in ("human", "user"):
            role = "user"
        elif sender in ("assistant", "claude"):
            role = "assistant"
        else:
            continue

        text = str(raw_m.get("text") or "").strip()
        if not text:
            text = _extract_text_generic(raw_m.get("content"))
        if not text:
            continue

        ts_iso, _ = parse_timestamp(raw_m.get("created_at") or raw_m.get("updated_at"))
        model = _extract_model_name(raw_m.get("model")) or conv_model or "claude"
        extra_models.append(model)
        messages.append(
            MessageRecord(
                role=role,
                text=text,
                timestamp=ts_iso,
                model=model if role == "assistant" else "",
            )
        )

    messages.sort(key=lambda m: m.timestamp or "")
    return build_session_record(
        session_id=f"claude-web-{conv_id}",
        source="claude_export",
        source_label="Claude Web",
        messages=messages,
        year=year,
        fallback_timestamps=fallback_ts,
        extra_models=extra_models or ["claude"],
    )


def _is_chatgpt_list(data: Any) -> bool:
    return (
        isinstance(data, list)
        and len(data) > 0
        and any(isinstance(x, dict) and isinstance(x.get("mapping"), dict) for x in data[:5])
    )


def _parse_export_payload(data: Any, *, year: int, display_name: str) -> Tuple[List[SessionRecord], List[str]]:
    """根据 JSON 结构自动分发给对应导出格式解析器。"""
    warnings: List[str] = []
    sessions: List[SessionRecord] = []

    # 1) Claude.ai 官方导出（chat_messages）
    if _is_claude_list(data):
        for conv in data:
            if isinstance(conv, dict):
                rec = _parse_claude_conversation(conv, year=year)
                if rec is not None:
                    sessions.append(rec)
        return sessions, warnings

    if isinstance(data, dict) and isinstance(data.get("chat_messages"), list):
        rec = _parse_claude_conversation(data, year=year)
        if rec is not None:
            sessions.append(rec)
        return sessions, warnings

    # 2) ChatGPT / DeepSeek conversations.json（列表或单对象）
    if _is_chatgpt_list(data):
        for conv in data:
            if not isinstance(conv, dict):
                continue
            if _is_deepseek_mapping(conv):
                rec = _parse_deepseek_conversation(conv, year=year)
            else:
                rec = _parse_chatgpt_conversation(conv, year=year)
            if rec is not None:
                sessions.append(rec)
        return sessions, warnings

    if isinstance(data, dict) and isinstance(data.get("mapping"), dict):
        rec = (
            _parse_deepseek_conversation(data, year=year)
            if _is_deepseek_mapping(data)
            else _parse_chatgpt_conversation(data, year=year)
        )
        if rec is not None:
            sessions.append(rec)
        return sessions, warnings

    # 3) Cherry Studio 导出结构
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

    # 4) Chatbox 导出结构（{"chat-sessions": [...]} 或 {"sessions": [...]} 或直接列表）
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
                    source="chatbox",
                    source_label="Chatbox",
                    idx=idx,
                )
                if rec is not None:
                    sessions.append(rec)
        return sessions, warnings

    warnings.append(f"无法识别的导出 JSON 格式，已跳过: {display_name}")
    return [], warnings


_SKIP_ZIP_JSON_NAMES = frozenset(
    {
        "user.json",
        "users.json",
        "projects.json",
        "memories.json",
        "shared_conversations.json",
        "message_feedback.json",
        "model_comparisons.json",
    }
)


def _parse_export_zip(path: Path, year: int) -> Tuple[List[SessionRecord], List[str]]:
    """免解压直接解析 ChatGPT / Claude.ai / DeepSeek 官方导出 .zip 压缩包。"""
    sessions: List[SessionRecord] = []
    warnings: List[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            json_members = [
                info
                for info in zf.infolist()
                if not info.is_dir()
                and info.filename.lower().endswith(".json")
                and not Path(info.filename).name.startswith(".")
                and Path(info.filename).name.lower() not in _SKIP_ZIP_JSON_NAMES
            ]
            # 优先直接解析 conversations.json（ChatGPT / Claude / DeepSeek 通用命名）
            conv_members = [
                info for info in json_members if Path(info.filename).name.lower() == "conversations.json"
            ]
            targets = conv_members or json_members
            if not targets:
                warnings.append(f"压缩包内未找到对话 JSON，已跳过: {path.name}")
                return [], warnings

            recognized_any = False
            for info in targets:
                try:
                    raw = zf.read(info).decode("utf-8", errors="replace")
                    payload = json.loads(raw)
                except (OSError, zipfile.BadZipFile, json.JSONDecodeError):
                    continue
                part_sessions, part_warns = _parse_export_payload(
                    payload, year=year, display_name=f"{path.name}:{info.filename}"
                )
                if not part_warns:
                    recognized_any = True
                sessions.extend(part_sessions)

            if not recognized_any and not sessions:
                warnings.append(f"压缩包内未识别到支持的聊天导出格式，已跳过: {path.name}")
    except (OSError, zipfile.BadZipFile) as exc:
        warnings.append(f"读取导出压缩包失败 ({path.name}): {exc}")
        return [], warnings

    return sessions, warnings


def parse_export_file(path: Path, year: int) -> Tuple[List[SessionRecord], List[str]]:
    """自动识别并解析 ChatGPT / Claude.ai / DeepSeek / Cherry Studio / Chatbox 导出的 .zip 或 .json。"""
    if not path.exists() or not path.is_file():
        return [], [f"导出文件不存在，已跳过: {path}"]

    if path.suffix.lower() == ".zip":
        return _parse_export_zip(path, year=year)

    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError) as exc:
        return [], [f"读取或解析导出 JSON 失败 ({path.name}): {exc}"]

    return _parse_export_payload(data, year=year, display_name=path.name)


def collect_sessions(
    year: int,
    extra_files: Sequence[str],
) -> Tuple[List[SessionRecord], int, List[str]]:
    """解析用户通过 --extra-file 传入的所有外部导出文件，并按 session_id 自动去重。"""
    by_session_id: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0

    for raw_path in extra_files:
        if not raw_path or not str(raw_path).strip():
            continue
        path = Path(str(raw_path)).expanduser()
        files_scanned += 1
        file_sessions, file_warnings = parse_export_file(path, year=year)
        warnings.extend(file_warnings)
        for rec in file_sessions:
            prev = by_session_id.get(rec.session_id)
            if prev is None or (
                rec.input_tokens + rec.output_tokens,
                len(rec.messages),
            ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
                by_session_id[rec.session_id] = rec

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, files_scanned, warnings
