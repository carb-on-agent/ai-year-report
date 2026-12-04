"""AI Year Report 命令行入口（纯标准库，支持本地扫描、摘要导出与点评二次注入渲染）。"""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlencode

from ai_year_report import __version__
from ai_year_report.analytics import analyze_sessions, merge_commentary, merge_reports
from ai_year_report.sanitizer import build_llm_digest
from ai_year_report.schema import SessionRecord


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    parser = argparse.ArgumentParser(
        prog="ai-year-report",
        description="本地优先的 AI 使用记录年度总结生成器（零第三方依赖、不上传原始日志）。",
    )
    parser.add_argument(
        "--year",
        type=int,
        default=datetime.now().year,
        help="统计的目标年份（默认当前年份）",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="输出单文件交互式 HTML 路径（默认 ai-year-report-<year>.html）",
    )
    parser.add_argument(
        "--json-out",
        type=str,
        default=None,
        help="可选：导出完整 WrappedReport JSON 的文件路径",
    )
    parser.add_argument(
        "--digest-out",
        type=str,
        default=None,
        help="可选：导出面向 Agent Skill 的轻量脱敏摘要 JSON 路径",
    )
    parser.add_argument(
        "--commentary",
        type=str,
        default=None,
        help="可选：读取 Agent 生成的 AICommentary JSON 并合并进报告",
    )
    parser.add_argument(
        "--from-json",
        type=str,
        default=None,
        help="可选：直接从已有 WrappedReport JSON 加载数据（配合 --commentary 秒级重渲染）",
    )
    parser.add_argument(
        "--merge",
        action="extend",
        nargs="+",
        default=None,
        help="可选：合并多台设备生成的同一年份 report.json（支持传入多个路径或多次指定）",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="诊断模式：逐项检查本机各 AI 工具日志扫描状态并打印汇总，不生成报告",
    )
    parser.add_argument(
        "--extra-file",
        action="append",
        default=None,
        help="导入 ChatGPT、Claude.ai、DeepSeek、Cherry Studio、Chatbox、Gemini Takeout、Open WebUI、Copilot、Windsurf 或 Aider 导出文件（.zip/.json/.jsonl/.md，可重复指定）",
    )
    parser.add_argument(
        "--sources",
        type=str,
        default=None,
        help=(
            "可选：限定扫描的数据源，逗号分隔（可选 claude_code,codex,antigravity,cursor,"
            "opencode,gemini_cli,cline_family,cline,roo_code,kilo_code,kiro,deepseek_harness,"
            "copilot_chat,copilot_cli,continue_dev,goose,qwen_code,pi_agent,amp,lm_studio,zed,aider,trae）"
        ),
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="生成 HTML 后不自动在浏览器中打开",
    )
    parser.add_argument(
        "--no-html",
        action="store_true",
        help="仅统计并导出 JSON/摘要，不生成 HTML 与 PNG（适合分步 Pipeline 第 1 阶段）",
    )
    parser.add_argument(
        "--include-raw",
        action="store_true",
        help="可选：在 HTML 中保留原始项目名与原文片段（默认严格脱敏，不写入任何原始隐私字段）",
    )
    parser.add_argument(
        "--png-out",
        type=str,
        default=None,
        help="可选：指定高清 PNG 海报输出路径（默认自动导出与 HTML 同名的 .png 文件）",
    )
    parser.add_argument(
        "--ratio",
        type=str,
        choices=("3:4", "9:16", "16:9"),
        default="3:4",
        help="海报比例：3:4（竖版，默认）、9:16（长图）、16:9（横版）",
    )
    parser.add_argument(
        "--theme",
        type=str,
        choices=("cyber", "obsidian", "netease", "light", "terminal"),
        default="cyber",
        help="海报皮肤：cyber（暗黑霓虹）、obsidian（黑曜黑金）、netease（绯红暗夜）、light（极简杂志白）、terminal（复古终端）",
    )
    parser.add_argument(
        "--mode",
        type=str,
        choices=("poster", "story"),
        default="poster",
        help="交互式 HTML 默认打开视图：poster（海报工作台，默认）或 story（6 幕沉浸式年度动画）",
    )
    parser.add_argument(
        "--lang",
        type=str,
        choices=("zh", "en"),
        default="zh",
        help="海报与动画界面语言：zh（中文，默认）或 en（英文，适合发 X / 海外社区）",
    )
    parser.add_argument(
        "--signature",
        type=str,
        default="",
        help="可选：海报与动画页眉署名（如 @yourname 或昵称，最多 32 字符）",
    )
    parser.add_argument(
        "--no-png",
        action="store_true",
        help="仅生成 HTML，不调用无头浏览器直接导出 PNG",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def _write_json(path_str: str, payload: Dict[str, Any]) -> Path:
    path = Path(path_str).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _load_json(path_str: str, label: str) -> Dict[str, Any]:
    path = Path(path_str).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"{label} 文件不存在: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} JSON 格式无效 ({path}): {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{label} JSON 顶层必须是对象: {path}")
    return data


def _parse_sources(raw: Optional[str]) -> Optional[List[str]]:
    if not raw:
        return None
    items = [part.strip() for part in raw.split(",") if part.strip()]
    return items or None


def _strip_raw_fields(report_dict: Dict[str, Any]) -> Dict[str, Any]:
    """默认严格脱敏：渲染 HTML 前剥离所有 *_raw 隐私字段，确保源码零泄露。"""
    cleaned = json.loads(json.dumps(report_dict, ensure_ascii=False))
    cleaned["projects_raw"] = []
    late_night = cleaned.get("late_night")
    if isinstance(late_night, dict):
        latest = late_night.get("latest_moment")
        if isinstance(latest, dict):
            latest["snippet_raw"] = ""
        longest = late_night.get("longest_session")
        if isinstance(longest, dict):
            longest["project_raw"] = ""
    return cleaned


def _clean_signature(raw: Optional[str]) -> str:
    """规范化用户署名：折叠空白并限制最大长度，避免撑破海报刊头排版。"""
    if not raw:
        return ""
    cleaned = " ".join(str(raw).split()).strip()
    return cleaned[:32]


def _format_token_short(tokens: int) -> str:
    if tokens >= 100_000_000:
        return f"{tokens / 1e8:.2f} 亿"
    if tokens >= 10_000:
        return f"{tokens / 1e4:.1f} 万"
    return f"{tokens:,}"


def _display_width(text: str) -> int:
    """估算终端等宽字体下的显示列宽（CJK 宽字符计 2 列）。"""
    import unicodedata

    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def _pad_cell(text: str, width: int, *, right: bool = False) -> str:
    pad = max(0, width - _display_width(text))
    return (" " * pad + text) if right else (text + " " * pad)


def _print_doctor_report(diag: Dict[str, Any]) -> None:
    """输出清晰的终端体检表，帮助快速排查哪些工具日志已命中或缺失。"""
    year = diag.get("year")
    items = diag.get("items") or []
    totals = diag.get("totals") or {}
    print(f"[ai-year-report] 本地数据源体检（目标年份：{year}）")
    print("-" * 78)
    header = " ".join(
        [
            _pad_cell("数据源", 22),
            _pad_cell("状态", 8),
            _pad_cell("扫描文件", 10, right=True),
            _pad_cell("会话", 8, right=True),
            _pad_cell("轮数", 10, right=True),
            _pad_cell("估算Token", 14, right=True),
        ]
    )
    print(header)
    print("-" * 78)
    status_map = {"ok": "OK", "empty": "EMPTY", "error": "ERROR", "unknown": "UNKNOWN"}
    for item in items:
        st_label = status_map.get(str(item.get("status") or ""), "UNKNOWN")
        src = str(item.get("source") or "")
        subs = item.get("sub_sources") or []
        if subs and src == "cline_family":
            src = f"{src}({','.join(subs[:2])})"
        if len(src) > 22:
            src = src[:19] + "..."
        row = " ".join(
            [
                _pad_cell(src, 22),
                _pad_cell(st_label, 8),
                _pad_cell(f"{int(item.get('files_scanned') or 0):,}", 10, right=True),
                _pad_cell(f"{int(item.get('sessions') or 0):,}", 8, right=True),
                _pad_cell(f"{int(item.get('turns') or 0):,}", 10, right=True),
                _pad_cell(_format_token_short(int(item.get("estimated_tokens") or 0)), 14, right=True),
            ]
        )
        print(row)
    print("-" * 78)
    total_row = " ".join(
        [
            _pad_cell("合计", 22),
            _pad_cell("", 8),
            _pad_cell(f"{int(totals.get('files_scanned') or 0):,}", 10, right=True),
            _pad_cell(f"{int(totals.get('sessions') or 0):,}", 8, right=True),
            _pad_cell(f"{int(totals.get('turns') or 0):,}", 10, right=True),
            _pad_cell(_format_token_short(int(totals.get("estimated_tokens") or 0)), 14, right=True),
        ]
    )
    print(total_row)
    if int(totals.get("sessions") or 0) == 0:
        print(
            "[ai-year-report] 提示：未在本机命中目标年份会话，可尝试切换 --year，"
            "或通过 --extra-file 导入 ChatGPT / Claude.ai / DeepSeek / Gemini Takeout / Open WebUI / "
            "Copilot / Windsurf / Aider / Cherry Studio / Chatbox 导出包。"
        )
    for warn in diag.get("warnings") or []:
        print(f"[ai-year-report] warning: {warn}", file=sys.stderr)


def _prepare_render_payload(
    report_dict: Dict[str, Any],
    *,
    include_raw: bool,
    theme: str,
    ratio: str,
    mode: str,
    lang: str,
    signature: str = "",
) -> Dict[str, Any]:
    """构造注入 HTML 的安全载荷，并持久化 CLI 指定的默认展示参数（URL 参数仍具更高优先级）。"""
    payload = (
        json.loads(json.dumps(report_dict, ensure_ascii=False))
        if include_raw
        else _strip_raw_fields(report_dict)
    )
    meta = payload.get("meta")
    if not isinstance(meta, dict):
        meta = {}
        payload["meta"] = meta
    ui_defaults: Dict[str, str] = {
        "theme": theme,
        "ratio": ratio,
        "mode": mode,
        "lang": lang,
    }
    clean_sig = _clean_signature(signature)
    if clean_sig:
        ui_defaults["signature"] = clean_sig
    meta["ui_defaults"] = ui_defaults
    return payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI 主入口，返回进程退出码。"""
    parser = build_parser()
    args = parser.parse_args(argv)

    sessions: List[SessionRecord] = []
    report_dict: Dict[str, Any]

    try:
        if args.doctor:
            from ai_year_report.adapters import inspect_sources

            sources = _parse_sources(args.sources)
            diag = inspect_sources(
                year=args.year,
                sources=sources,
                extra_files=args.extra_file,
            )
            _print_doctor_report(diag)
            return 0

        if args.from_json and args.merge:
            raise ValueError("--from-json 与 --merge 不能同时指定，请二选一")

        if args.merge:
            loaded_reports = [
                _load_json(path_str, f"--merge[{idx + 1}]")
                for idx, path_str in enumerate(args.merge)
            ]
            report_dict = merge_reports(loaded_reports)
            print(f"[ai-year-report] 已合并 {len(loaded_reports)} 份设备报告")
        elif args.from_json:
            report_dict = _load_json(args.from_json, "--from-json")
        else:
            # 延迟导入适配器层，避免在独立测试统计/脱敏模块时产生强耦合
            from ai_year_report.adapters import collect_sessions

            sources = _parse_sources(args.sources)
            sessions, meta_extra = collect_sessions(
                year=args.year,
                sources=sources,
                extra_files=args.extra_file,
            )
            report = analyze_sessions(sessions=sessions, year=args.year, meta_extra=meta_extra)
            report_dict = report.to_dict()

        if args.commentary:
            commentary_data = _load_json(args.commentary, "--commentary")
            report_dict = merge_commentary(report_dict, commentary_data)

        if args.json_out:
            json_path = _write_json(args.json_out, report_dict)
            print(f"[ai-year-report] 已导出完整报告 JSON: {json_path}")

        if args.digest_out:
            digest = build_llm_digest(sessions=sessions, report=report_dict)
            digest_path = _write_json(args.digest_out, digest)
            print(f"[ai-year-report] 已导出脱敏摘要 JSON: {digest_path}")

        output_path: Optional[Path] = None
        if not args.no_html:
            output_str = args.output
            if output_str is None:
                year_val = (report_dict.get("meta") or {}).get("year", args.year)
                output_str = f"ai-year-report-{year_val}.html"

            # 延迟导入前端渲染器
            import ai_year_report.renderer as renderer_mod

            output_path = Path(output_str).expanduser()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            clean_signature = _clean_signature(args.signature)
            render_payload = _prepare_render_payload(
                report_dict,
                include_raw=args.include_raw,
                theme=args.theme,
                ratio=args.ratio,
                mode=args.mode,
                lang=args.lang,
                signature=clean_signature,
            )
            renderer_mod.render_html(render_payload, output_path=str(output_path))
            print(f"[ai-year-report] 已生成海报工作台 HTML: {output_path.resolve()}")

            if not args.no_png:
                export_fn = getattr(renderer_mod, "export_png_headless", None)
                if callable(export_fn):
                    png_target = Path(args.png_out).expanduser() if args.png_out else output_path.with_suffix(".png")
                    export_kwargs: Dict[str, Any] = {
                        "html_path": output_path,
                        "png_path": png_target,
                        "ratio": args.ratio,
                        "theme": args.theme,
                        "lang": args.lang,
                    }
                    if clean_signature:
                        export_kwargs["signature"] = clean_signature
                    ok, info = export_fn(**export_kwargs)
                    if ok:
                        print(f"[ai-year-report] 已直接导出高清 PNG 海报 ({args.ratio}/{args.theme}/{args.lang}): {info}")
                    else:
                        print(f"[ai-year-report] 跳过直出 PNG（{info}）")

        overview = report_dict.get("overview") or {}
        est_tok = int(overview.get("estimated_tokens") or 0)
        tok_label = f"{est_tok / 1e8:.2f} 亿" if est_tok >= 1e8 else (f"{est_tok / 1e4:.1f} 万" if est_tok >= 1e4 else str(est_tok))
        print(
            f"[ai-year-report] 统计完成：{overview.get('total_sessions', 0):,} 次会话 / "
            f"{overview.get('total_turns', 0):,} 轮对话 / {tok_label} Token / "
            f"{overview.get('active_days', 0)} 活跃天"
        )

        warnings = (report_dict.get("meta") or {}).get("warnings") or []
        for warn in warnings:
            print(f"[ai-year-report] warning: {warn}", file=sys.stderr)

        if not args.no_open and output_path is not None:
            try:
                open_uri = output_path.resolve().as_uri()
                query_params: Dict[str, str] = {}
                if args.theme and args.theme != "cyber":
                    query_params["theme"] = args.theme
                if args.ratio and args.ratio != "3:4":
                    query_params["ratio"] = args.ratio
                if args.mode == "story":
                    query_params["mode"] = "story"
                if args.lang == "en":
                    query_params["lang"] = "en"
                clean_sig = _clean_signature(args.signature)
                if clean_sig:
                    query_params["sig"] = clean_sig
                if query_params:
                    open_uri = f"{open_uri}?{urlencode(query_params)}"
                webbrowser.open(open_uri)
            except Exception:
                pass

        return 0
    except (FileNotFoundError, ValueError, ImportError) as exc:
        print(f"[ai-year-report] error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
