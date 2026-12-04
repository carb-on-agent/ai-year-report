"""VS Code Copilot 快照和 transcript 事件。"""
from itertools import chain

from . import _local as log

SOURCE = "copilot_chat"
SOURCE_LABEL = "GitHub Copilot"


def parse_copilot_chat_payload(data, year, *, session_id="", project="", source=SOURCE):
    msgs = []
    for request in log.objects(data.get("requests")):
        ts = request.get("timestamp") or data.get("creationDate")
        msgs.append(log.message({"content": request.get("message")}, role="user", timestamp=ts))
        meta = log.obj(log.obj(request.get("result")).get("metadata"))
        answer = {**meta, "content": request.get("response"), "model": request.get("modelId")}
        msgs.append(log.message(answer, role="assistant", timestamp=ts))
    return log.record(source, SOURCE_LABEL, data.get("sessionId") or session_id, year, msgs,
                      data.get("creationDate"), data.get("lastMessageDate"), project=project)


def parse_events(events, year, sid, project="", source=SOURCE, label=SOURCE_LABEL):
    msgs = []
    times = []
    model = ""
    requested = set()
    for event in events:
        event = log.obj(event)
        kind = event.get("type")
        data = log.obj(event.get("data")) or event
        ts = event.get("timestamp") or data.get("timestamp")
        if kind == "session.start":
            sid = data.get("sessionId") or sid
            project = log.obj(data.get("context")).get("cwd") or project
            times.append(ts or data.get("startTime"))
            model = data.get("selectedModel") or data.get("model") or model
        elif kind in ("user.message", "assistant.message"):
            msg = log.message(data, role=kind.split(".")[0], timestamp=ts, model=model)
            if msg:
                msgs.append(msg)
                requested.update(str(x.get("toolCallId") or x.get("id")) for x in log.objects(data.get("toolRequests")))
        elif kind in ("tool.execution_start", "tool.call", "tool_call"):
            call_id = data.get("toolCallId") or data.get("id")
            if not call_id or str(call_id) not in requested:
                msgs.append(log.message({"toolCalls": 1}, role="tool", timestamp=ts))
                if call_id:
                    requested.add(str(call_id))
        elif kind in ("assistant.usage", "session.usage_info"):
            msgs.append(log.message(data, role="tool", timestamp=ts, model=model))
    return log.record(source, label, sid, year, msgs, *times, project=project, model=model)


def _journal(entries, warnings):
    """依次应用快照、字段替换、数组尾部替换和删除，仅保留最终会话状态。"""
    snapshot = {}
    invalid = 0
    for entry in entries:
        row = log.obj(entry)
        kind = row.get("kind")
        if kind == 0:
            snapshot = log.obj(row.get("v"))
            continue
        keys = row.get("k")
        if not isinstance(keys, list) or not keys:
            continue
        target = snapshot
        key = keys[-1]
        try:
            for part in keys[:-1]:
                target = target[part]
            if kind == 1:
                target[key] = row.get("v")
            elif kind == 2:
                items = target.get(key, []) if isinstance(target, dict) else target[key]
                index = row.get("i", len(items))
                items[index:] = row.get("v", [])
                target[key] = items
            elif kind == 3:
                if isinstance(target, dict):
                    target.pop(key, None)
                else:
                    target[key] = None
        except (KeyError, IndexError, TypeError):
            invalid += 1
    if invalid:
        warnings.append(f"跳过 {invalid} 条无法匹配 Copilot 快照的修改")
    return snapshot


def _parse(path, year, warnings):
    project = log.workspace_dir(path, warnings)
    if path.suffix == ".json":
        yield parse_copilot_chat_payload(log.obj(log.read_json(path)), year, session_id=path.stem, project=project)
    else:
        entries = log.rows(path, warnings)
        first = next(entries, None)
        events = chain([first], entries)
        if log.obj(first).get("kind") == 0:
            yield parse_copilot_chat_payload(_journal(events, warnings), year, session_id=path.stem, project=project)
        else:
            yield parse_events(events, year, path.stem, project)


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = log.editor_dirs(["Code", "Code - Insiders", "VSCodium"]) if base_dirs is None else base_dirs
    files = log.paths(roots, "workspaceStorage/*/chatSessions/*.json", "workspaceStorage/*/chatSessions/*.jsonl",
                      "workspaceStorage/*/GitHub.copilot-chat/transcripts/*.jsonl",
                      "globalStorage/emptyWindowChatSessions/*.json", "globalStorage/emptyWindowChatSessions/*.jsonl")
    return log.scan(files, year, _parse)
