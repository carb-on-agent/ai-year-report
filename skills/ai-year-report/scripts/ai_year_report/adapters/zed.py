"""Zed threads.db，支持明文 JSON 与 Zstandard。"""
import json
import shutil
import subprocess
from pathlib import Path

from . import _local as log


def _decompress(blob):
    try:
        from compression import zstd
    except ImportError:
        binary = shutil.which("zstd")
        if not binary:
            return None
        return subprocess.run([binary, "-dc"], input=blob, capture_output=True,
                              check=True, timeout=10).stdout
    try:
        return zstd.decompress(blob)
    except zstd.ZstdError as exc:
        raise ValueError("invalid zstd") from exc


def _parse(path, year, warnings):
    with log.database(path) as db:
        for row in log.table_rows(db, "threads", ("id", "updated_at", "data_type", "data")):
            meta = dict(row)
            data = meta.get("data")
            try:
                if meta.get("data_type") == "zstd" or isinstance(data, bytes) and data.startswith(b"\x28\xb5\x2f\xfd"):
                    data = _decompress(data)
                    if data is None:
                        warnings.append("Zed 压缩记录需要系统 zstd 或 Python 3.14，已跳过")
                        continue
                thread = log.obj(json.loads(data))
            except (OSError, ValueError, TypeError, RecursionError, subprocess.SubprocessError):
                warnings.append("跳过 Zed 数据库中损坏的记录")
                continue
            msgs = []
            for entry in log.objects(thread.get("messages")):
                entry = log.obj(entry.get("message")) or entry
                for tag in ("User", "Agent", "Assistant", "ToolUse"):
                    if tag in entry:
                        value = entry[tag]
                        entry = {**entry, **log.obj(value), "role": tag}
                        entry.setdefault("content", value)
                        break
                if str(entry.get("role") or entry.get("type")).lower() == "tooluse":
                    entry = {**entry, "role": "tool", "toolCalls": 1}
                content = entry.get("content", entry.get("segments", entry.get("text")))
                if isinstance(content, list):
                    blocks = []
                    for part in content:
                        fields = log.obj(part)
                        if "ToolUse" in fields:
                            blocks.append({"type": "tool_use"})
                        elif "Text" in fields:
                            blocks.append({"text": fields["Text"]})
                        else:
                            blocks.append(part)
                    content = blocks
                msgs.append(log.message({**entry, "content": content}))
            yield log.record("zed", "Zed AI", meta.get("id") or thread.get("id"), year, msgs,
                             meta.get("updated_at"), thread.get("updated_at"), model=thread.get("model"))


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    files = log.env_dirs("ZED_THREADS_DB") + [Path.home() / "Library/Application Support/Zed/threads/threads.db",
            Path.home() / ".local/share/zed/threads/threads.db"] + log.env_dirs("XDG_DATA_HOME", "zed/threads/threads.db")
    for env in ("LOCALAPPDATA", "APPDATA"):
        files.extend(log.env_dirs(env, "Zed/threads/threads.db"))
    if base_dirs is not None:
        files = [p / "threads.db" if p.is_dir() else p for p in map(Path, base_dirs)]
    return log.scan(files, year, _parse)
