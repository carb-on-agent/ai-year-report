"""DeepSeek Harness (dsh) 本地会话适配器（~/.dsh/sessions/**/session.*.jsonl.zstd 与 projcache）。"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from ai_year_report.adapters import (
    build_session_record,
    extract_project_name,
    parse_timestamp,
)
from ai_year_report.schema import MessageRecord, SessionRecord

SOURCE = "deepseek_harness"
SOURCE_LABEL = "DeepSeek Harness"

_CWD_DIR_RE = re.compile(r"^--(.+)--$")


class _ZstdUnavailableError(RuntimeError):
    """当前环境既无 Python compression.zstd / zstandard 也无 zstd 命令行工具。"""


def default_dsh_homes() -> List[Path]:
    """返回 DeepSeek Harness 默认主目录（$DSH_HOME 或 ~/.dsh）。"""
    candidates: List[Path] = []
    env_home = os.environ.get("DSH_HOME")
    if env_home:
        candidates.append(Path(env_home).expanduser())
    candidates.append(Path.home() / ".dsh")

    unique: List[Path] = []
    seen = set()
    for p in candidates:
        key = str(p)
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _iter_raw_lines(path: Path, zstd_bin: Optional[str] = None) -> Iterator[bytes]:
    """流式读取 .jsonl 或多帧拼接 .jsonl.zstd / .jsonl.zst 原始字节行。

    DeepSeek Harness 每次 flush 追加一个新的 Zstd 帧，因此必须采用跨帧流式解压。
    """
    suffix = path.suffix.lower()
    if suffix not in (".zstd", ".zst"):
        with path.open("rb") as fh:
            yield from fh
        return

    try:
        from compression import zstd as stdlib_zstd  # type: ignore[import-not-found]
    except ImportError:
        stdlib_zstd = None

    if stdlib_zstd is not None:
        with stdlib_zstd.open(path, "rb") as fh:
            yield from fh
        return

    cmd_bin = zstd_bin if zstd_bin is not None else shutil.which("zstd")
    if cmd_bin:
        proc = subprocess.Popen(
            [cmd_bin, "-dc", "--", str(path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        assert proc.stdout is not None
        try:
            yield from proc.stdout
        finally:
            proc.stdout.close()
            proc.wait()
        return

    try:
        import zstandard  # type: ignore[import-not-found]
    except ImportError as exc:
        raise _ZstdUnavailableError("missing zstd") from exc

    with path.open("rb") as fh:
        with zstandard.ZstdDecompressor().stream_reader(fh, read_across_frames=True) as reader:
            buf = b""
            while True:
                chunk = reader.read(65536)
                if not chunk:
                    if buf:
                        yield buf
                    break
                buf += chunk
                parts = buf.split(b"\n")
                buf = parts.pop()
                for part in parts:
                    yield part


def _extract_event_text(payload: Any) -> str:
    """从 DeepSeek Harness 事件载荷中提取文本。"""
    if isinstance(payload, str):
        return payload.strip()
    if isinstance(payload, list):
        parts: List[str] = []
        for item in payload:
            t = _extract_event_text(item)
            if t:
                parts.append(t)
        return "\n".join(parts).strip()
    if isinstance(payload, dict):
        for key in ("content", "text", "message", "body"):
            val = payload.get(key)
            if val is not None:
                t = _extract_event_text(val)
                if t:
                    return t
    return ""


def _extract_dsh_usage(obj: Any) -> Tuple[int, int, int]:
    """提取 DeepSeek Harness 用量：(total_input_inclusive, cached_input, output)。"""
    if not isinstance(obj, dict):
        return 0, 0, 0

    # DeepSeek Harness SessionEvent / projcache 驼峰字段风格
    if any(
        k in obj
        for k in (
            "inputTokens",
            "uncachedInputTokens",
            "cacheReadTokens",
            "cacheWriteTokens",
            "outputTokens",
        )
    ):
        raw_in = max(0, int(obj.get("uncachedInputTokens") or obj.get("inputTokens") or 0))
        cache_read = max(0, int(obj.get("cacheReadTokens") or 0))
        cache_write = max(0, int(obj.get("cacheWriteTokens") or 0))
        out_tok = max(0, int(obj.get("outputTokens") or 0))
        total_tok = max(0, int(obj.get("totalTokens") or 0))
        # 若 totalTokens 等于 raw_in + out_tok，说明 raw_in 已含缓存；否则按 uncached + cacheRead + cacheWrite 汇总
        if total_tok > 0 and raw_in + out_tok == total_tok and cache_read > 0:
            total_in = max(raw_in, cache_read)
        else:
            total_in = raw_in + cache_read + cache_write
        return total_in, min(total_in, cache_read), out_tok

    # 兼容 OpenAI / DeepSeek API 原生蛇形 usage 字段
    raw_in = max(0, int(obj.get("input_tokens") or obj.get("prompt_tokens") or 0))
    cached = max(
        0,
        int(
            obj.get("cached_input_tokens")
            or obj.get("prompt_cache_hit_tokens")
            or obj.get("cache_read_input_tokens")
            or 0
        ),
    )
    out_tok = max(0, int(obj.get("output_tokens") or obj.get("completion_tokens") or 0))
    total_in = max(raw_in, cached)
    return total_in, min(total_in, cached), out_tok


def _decode_project_from_parent(path: Path) -> str:
    """从 sessions/--<cwd>--/<session_id>/session.v3.jsonl.zstd 提取项目名。"""
    for parent in path.parents:
        m = _CWD_DIR_RE.match(parent.name)
        if m:
            inner = m.group(1).strip("-")
            if inner:
                parts = [p for p in re.split(r"[-/\\]+", inner) if p]
                if parts:
                    return parts[-1]
    return ""


def _load_projcache_tokens(dsh_home: Path, session_id: str) -> Optional[Tuple[int, int, int]]:
    """读取可选的 storages/session_projcache/sessions/<sessionId>.json 汇总 token。"""
    cache_file = dsh_home / "storages" / "session_projcache" / "sessions" / f"{session_id}.json"
    if not cache_file.is_file():
        return None
    try:
        data = json.loads(cache_file.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None

    for candidate in (data, data.get("usage"), data.get("tokens"), data.get("totals")):
        in_tok, cached_tok, out_tok = _extract_dsh_usage(candidate)
        if in_tok > 0 or out_tok > 0:
            return in_tok, cached_tok, out_tok
    return None


def parse_file(
    path: Path,
    year: int,
    *,
    dsh_home: Optional[Path] = None,
    zstd_bin: Optional[str] = None,
) -> Tuple[Optional[SessionRecord], List[str]]:
    """流式解析单个 DeepSeek Harness 会话事件日志。"""
    warnings: List[str] = []
    messages: List[MessageRecord] = []
    fallback_timestamps: List[Optional[str]] = []
    extra_models: List[str] = []

    session_id = path.parent.name or path.stem
    cwd = ""
    tool_calls_total = 0
    stream_in = 0
    stream_cached = 0
    stream_out = 0
    bad_json = 0

    try:
        for raw_line in _iter_raw_lines(path, zstd_bin=zstd_bin):
            line = raw_line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                bad_json += 1
                continue
            if not isinstance(obj, dict):
                continue

            ts_iso, _ = parse_timestamp(obj.get("time") or obj.get("timestamp") or obj.get("createdAt"))
            if ts_iso:
                fallback_timestamps.append(ts_iso)

            ev_type = str(obj.get("type") or "").lower().strip()
            data = obj.get("data") if isinstance(obj.get("data"), dict) else obj

            if ev_type == "session":
                sid = obj.get("id")
                if isinstance(sid, str) and sid.strip():
                    session_id = sid.strip()

            if not cwd:
                raw_cwd = data.get("cwd") or obj.get("cwd")
                if isinstance(raw_cwd, str) and raw_cwd.strip():
                    cwd = raw_cwd.strip()

            model = str(data.get("model") or obj.get("model") or "").strip()
            if model:
                extra_models.append(model)

            # 提取事件级用量（request/header、step/end、assistant/message 等）
            for u_cand in (data.get("usage"), obj.get("usage"), data.get("tokens"), data):
                if isinstance(u_cand, dict) and u_cand is not data:
                    u_in, u_cached, u_out = _extract_dsh_usage(u_cand)
                    if u_in or u_out:
                        stream_in += u_in
                        stream_cached += u_cached
                        stream_out += u_out
                        break
            else:
                if ev_type in ("step/end", "turn/end", "request/header", "usage"):
                    u_in, u_cached, u_out = _extract_dsh_usage(data)
                    stream_in += u_in
                    stream_cached += u_cached
                    stream_out += u_out

            if ev_type == "user/message":
                # 仅保留真实用户输入（排除 time-context / runtime-context / agent-instructions / skill-catalog 等注入项）
                src = data.get("source")
                if isinstance(src, dict) and src.get("kind") not in (None, "user"):
                    continue
                text = _extract_event_text(data)
                if text:
                    messages.append(MessageRecord(role="user", text=text, timestamp=ts_iso))
            elif ev_type in ("assistant/message", "assistant/attempt"):
                text = _extract_event_text(data)
                if text:
                    messages.append(
                        MessageRecord(role="assistant", text=text, timestamp=ts_iso, model=model)
                    )
            elif ev_type == "tool/call":
                tool_calls_total += 1
    except _ZstdUnavailableError:
        raise
    except OSError as exc:
        return None, [f"读取 DeepSeek Harness 日志失败 ({path.name}): {exc}"]

    if bad_json > 0:
        warnings.append(f"DeepSeek Harness 日志含 {bad_json} 行损坏 JSON，已跳过 ({session_id})")

    # 结合 session_projcache（若汇总 token 更完整则优先采用）
    proj_in, proj_cached, proj_out = (0, 0, 0)
    if dsh_home is not None:
        cached_totals = _load_projcache_tokens(dsh_home, session_id)
        if cached_totals is not None:
            proj_in, proj_cached, proj_out = cached_totals

    if (proj_in + proj_out) > (stream_in + stream_out):
        in_ov, cached_ov, out_ov = proj_in, proj_cached, proj_out
    elif stream_in > 0 or stream_out > 0:
        in_ov, cached_ov, out_ov = stream_in, stream_cached, stream_out
    else:
        in_ov = cached_ov = out_ov = None

    project_raw = extract_project_name(cwd) if cwd else _decode_project_from_parent(path)
    record = build_session_record(
        session_id=f"dsh-{session_id}",
        source=SOURCE,
        source_label=SOURCE_LABEL,
        messages=messages,
        year=year,
        fallback_timestamps=fallback_timestamps,
        extra_models=extra_models or ["deepseek"],
        project_raw=project_raw,
        input_tokens_override=in_ov,
        cached_input_tokens_override=cached_ov,
        output_tokens_override=out_ov,
        tool_calls_override=tool_calls_total,
    )
    return record, warnings


def collect_sessions(
    year: int,
    base_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[List[SessionRecord], int, List[str]]:
    """扫描 DeepSeek Harness 本地会话目录（~/.dsh/sessions）。"""
    homes = list(base_dirs) if base_dirs is not None else default_dsh_homes()
    zstd_bin = shutil.which("zstd")
    by_session_id: Dict[str, SessionRecord] = {}
    warnings: List[str] = []
    files_scanned = 0
    skipped_zstd = 0
    seen_files = set()

    for home_dir in homes:
        if not home_dir.is_dir():
            continue
        sess_root = home_dir / "sessions" if (home_dir / "sessions").is_dir() else home_dir
        for pattern in ("*.jsonl.zstd", "*.jsonl.zst", "*.jsonl"):
            for path in sorted(sess_root.rglob(pattern)):
                if not path.is_file():
                    continue
                resolved = str(path.resolve())
                if resolved in seen_files:
                    continue
                seen_files.add(resolved)
                files_scanned += 1
                try:
                    rec, warns = parse_file(path, year=year, dsh_home=home_dir, zstd_bin=zstd_bin)
                except _ZstdUnavailableError:
                    skipped_zstd += 1
                    continue
                warnings.extend(warns)
                if rec is not None:
                    prev = by_session_id.get(rec.session_id)
                    if prev is None or (
                        rec.input_tokens + rec.output_tokens,
                        len(rec.messages),
                    ) > (prev.input_tokens + prev.output_tokens, len(prev.messages)):
                        by_session_id[rec.session_id] = rec

    if skipped_zstd > 0:
        warnings.append(
            f"跳过 {skipped_zstd} 个 DeepSeek Harness .jsonl.zstd 压缩日志（未检测到 zstd；macOS 可运行 brew install zstd，Windows 可运行 winget install facebook.zstd，或升级 Python 3.14+）"
        )

    sessions = sorted(by_session_id.values(), key=lambda s: (s.started_at or "", s.session_id))
    return sessions, files_scanned, warnings
