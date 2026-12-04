"""Copilot CLI 的 session-state 事件流。"""
import re
from pathlib import Path

from . import _local as log
from .copilot_chat import parse_events


def _parse(path, year, warnings):
    project = ""
    meta = path.parent / "workspace.yaml"
    if meta.is_file():
        try:
            yaml = meta.read_text(encoding="utf8")
        except (OSError, UnicodeError):
            yaml = ""
            warnings.append("跳过损坏的 Copilot CLI workspace.yaml")
        fields = dict(re.findall(r"^[ \t]*(cwd|workspace|repository):[ \t]*(.+?)[ \t]*$", yaml, re.M))
        project = (fields.get("cwd") or fields.get("workspace") or fields.get("repository") or "").strip("'\"")
    sid = path.parent.name if path.name == "events.jsonl" else path.stem
    yield parse_events(log.rows(path, warnings), year, sid, project, "copilot_cli", "Copilot CLI")


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs if base_dirs is not None else log.env_dirs("COPILOT_HOME", "session-state") + [Path.home() / ".copilot/session-state"]
    return log.scan(log.paths(roots, "*/events.jsonl", "*.jsonl"), year, _parse)
