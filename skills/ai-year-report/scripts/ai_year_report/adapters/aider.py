"""Aider Markdown 会话和有界的项目目录扫描。"""
import hashlib
import os
import re
from pathlib import Path

from . import _local as log

HEADER = re.compile(r"^# aider chat started at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d).*?$", re.M | re.I)
_TOKENS = re.compile(r"^>\s*Tokens:\s*([\d.,]+[km]?) sent,\s*([\d.,]+[km]?) received", re.I)
_SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target", "Library", ".cache", "Applications"}
_HISTORY = ".aider.chat.history.md"


def _token_count(raw):
    raw = raw.lower().replace(",", "")
    scale = {"k": 1000, "m": 1000000}.get(raw[-1], 1)
    return int(float(raw.rstrip("km")) * scale)


def parse_aider_markdown(text, file_path, year, *, source="aider"):
    records = []
    sections = HEADER.split(text)
    for ts, body in zip(sections[1::2], sections[2::2]):
        messages = []
        role = None
        lines = []
        sent = received = 0
        fenced = False

        def flush():
            content = "\n".join(lines).strip()
            if content or sent or received:
                messages.append(log.message({"content": content, "input_tokens": sent, "output_tokens": received},
                                            role=role, timestamp=ts))
            lines.clear()

        for line in body.splitlines():
            if line.startswith("#### ") and not fenced:
                if role != "user":
                    flush()
                    sent = received = 0
                role = "user"
                lines.append(line[5:])
            elif role:
                if role == "user":
                    flush()
                    role = "assistant"
                usage = _TOKENS.match(line)
                if usage and not fenced:
                    sent += _token_count(usage[1])
                    received += _token_count(usage[2])
                elif fenced or not line.startswith(">"):
                    lines.append(line)
                if line.startswith("\x60\x60\x60"):
                    fenced = not fenced
        flush()
        first_prompt = next((m.text for m in messages if m and m.role == "user"), "")
        sid = ts + "-" + hashlib.sha256(first_prompt.encode()).hexdigest()[:16]
        record = log.record(source, "Aider", sid, year, messages, ts, project=str(Path(file_path).parent))
        if record:
            records.append(record)
    return records


def _files(roots, warnings):
    visited = set()
    for root in roots:
        root = Path(root).expanduser()
        if root.is_file():
            yield root
            continue
        stack = [(root, 0)]
        while stack and len(visited) < 1500:
            folder, depth = stack.pop()
            if folder in visited or not folder.is_dir():
                continue
            visited.add(folder)
            try:
                with os.scandir(folder) as entries:
                    for entry in entries:
                        if entry.name == _HISTORY and entry.is_file(follow_symlinks=False):
                            yield Path(entry.path)
                        elif depth < 3 and entry.name not in _SKIP and entry.is_dir(follow_symlinks=False):
                            stack.append((Path(entry.path), depth + 1))
            except OSError:
                warnings.append(f"无法读取 Aider 项目目录 {folder.name}")


def collect_sessions(year: int, base_dirs=None) -> log.CollectionResult:
    roots = base_dirs
    if roots is None:
        roots = [Path(p) for p in os.environ.get("AIDER_HISTORY_PATHS", "").split(os.pathsep) if p]
        roots.extend(Path.home() / d for d in ("Documents", "Projects", "projects", "code", "dev",
                                               "workspace", "src", "repos", "Desktop"))
    issues = []
    def parse(path, year, warnings):
        text = path.read_text(encoding="utf8")
        if text.strip() and not HEADER.search(text):
            warnings.append(f"Aider 历史缺少会话标题，已跳过 {path.name}")
        return parse_aider_markdown(text, path, year)
    records, count, warnings = log.scan(_files(roots, issues), year, parse)
    return records, count, issues + warnings
