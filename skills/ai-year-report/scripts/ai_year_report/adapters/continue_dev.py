"""Continue 会话及其可选索引。"""
from pathlib import Path

from . import _local as log


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs if base_dirs is not None else log.env_dirs("CONTINUE_GLOBAL_DIR", "sessions") + [Path.home() / ".continue/sessions"]
    indexes = {}
    warnings = []
    for root in roots:
        index = Path(root) / "sessions.json"
        if index.is_file():
            try:
                data = log.read_json(index)
                entries = data.get("sessions") if isinstance(data, dict) else data
                indexes[index.parent] = {str(x.get("sessionId")): x for x in log.objects(entries)}
            except (OSError, ValueError) as exc:
                warnings.append(f"跳过损坏的 Continue 索引 ({type(exc).__name__})")

    def parse(path, year, warnings):
        data = log.obj(log.read_json(path))
        sid = data.get("sessionId") or path.stem
        meta = indexes.get(path.parent, {}).get(str(sid), {})
        ts = data.get("dateCreated") or meta.get("dateCreated") or path.stat().st_mtime
        msgs = [log.message(log.obj(x.get("message")), model=x.get("modelTitle") or x.get("model"),
                            timestamp=x.get("timestamp") or ts) for x in log.objects(data.get("history"))]
        yield log.record("continue_dev", "Continue", sid, year, msgs, ts,
                         project=data.get("workspaceDirectory") or meta.get("workspaceDirectory"),
                         model=data.get("modelTitle") or data.get("model"))

    result, count, issues = log.scan((p for p in log.paths(roots, "*.json") if p.name != "sessions.json"), year, parse)
    return result, count, warnings + issues
