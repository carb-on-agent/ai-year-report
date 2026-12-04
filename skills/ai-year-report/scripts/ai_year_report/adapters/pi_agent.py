"""Pi 树形会话日志，每个追加的消息节点读取一次。"""
from pathlib import Path

from . import _local as log


def _parse(path, year, warnings):
    sid, cwd, model, start = path.stem, "", "", None
    msgs = []
    for row in log.rows(path, warnings):
        row = log.obj(row)
        if row.get("type") == "session":
            sid, cwd, start = row.get("id") or sid, row.get("cwd"), row.get("timestamp")
        elif row.get("type") == "model_change":
            model = row.get("modelId")
        elif row.get("type") == "message":
            msgs.append(log.message(log.obj(row.get("message")), timestamp=row.get("timestamp"), model=model))
    yield log.record("pi_agent", "Pi Agent", sid, year, msgs, start, project=cwd)


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs if base_dirs is not None else (log.env_dirs("PI_CODING_AGENT_SESSION_DIR") +
            log.env_dirs("PI_CODING_AGENT_DIR", "sessions") + [Path.home() / ".pi/agent/sessions"])
    return log.scan(log.paths(roots, "*.jsonl", "*/*.jsonl"), year, _parse)
