"""LM Studio 对话中用户选中的消息版本。"""
from pathlib import Path

from . import _local as log


def _parse(path, year, warnings):
    data = log.obj(log.read_json(path))
    msgs = []
    for row in log.objects(data.get("messages")):
        versions = row.get("versions")
        if isinstance(versions, list):
            index = row.get("currentlySelected", 0)
            if not isinstance(index, int) or not 0 <= index < len(versions):
                continue
            row = {**row, **log.obj(versions[index])}
        steps = log.objects(row.get("steps"))
        content = row.get("content") or [step.get("content") for step in steps]
        metadata = [row] + [s for s in reversed(steps)] + [log.obj(s.get("genInfo")) for s in reversed(steps)]
        stats = next((s["stats"] for s in metadata if s.get("stats")), {})
        model = next((log.obj(s["modelInfo"]).get("identifier") for s in metadata if s.get("modelInfo")), "")
        msgs.append(log.message({**row, "content": content, "stats": stats}, model=model))
    yield log.record("lm_studio", "LM Studio", data.get("id") or path.stem, year, msgs,
                     data.get("createdAt"), data.get("lastUsedAt"))


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs if base_dirs is not None else log.env_dirs("LMSTUDIO_HOME", "conversations") + [
        Path.home() / ".lmstudio/conversations", Path.home() / ".cache/lm-studio/conversations"]
    return log.scan(log.paths(roots, "*.json"), year, _parse)
