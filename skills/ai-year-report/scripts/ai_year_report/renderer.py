"""单文件交互式 HTML 年度报告渲染器（纯标准库，离线安全）。"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple, Union
from urllib.parse import urlencode

DATA_PLACEHOLDER = "/*__WRAPPED_DATA__*/"
INSIGHTS_VIZ_PLACEHOLDER = "/*__INSIGHTS_VIZ_JS__*/"
STORY_AUDIO_PLACEHOLDER = "/*__STORY_AUDIO_JS__*/"
BGM_URI_PLACEHOLDER = "/*__BGM_DATA_URI__*/"

TEMPLATE_PATH = Path(__file__).with_name("template.html")
INSIGHTS_VIZ_PATH = Path(__file__).with_name("insights_viz.js")
STORY_AUDIO_PATH = Path(__file__).with_name("story_audio.js")
BGM_AUDIO_PATH = Path(__file__).with_name("bgm.m4a")

POSTER_DIMENSIONS = {
    "3:4": (1500, 2000),
    "9:16": (1440, 3100),
    "16:9": (2400, 1350),
}
VALID_THEMES = ("cyber", "obsidian", "netease", "light", "terminal")


def _serialize_json_for_script(data: Mapping[str, Any]) -> str:
    """将报告字典安全序列化为可嵌入 <script> 标签的 JSON 字面量。

    转义 `<`、`>`、`&` 及行分隔符 U+2028/U+2029，彻底防止 `</script>` 截断、
    HTML 注释注入和 XSS 风险，同时保持 100% 合法 JSON / JS 语义。
    """
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _sanitize_inline_js(code: str) -> str:
    """防止内联 JS 中意外包含 `</script>` 闭合标签截断 HTML 文档。"""
    return re.sub(r"</(script)", r"<\/\1", code, flags=re.IGNORECASE)


def _load_bgm_data_uri(bgm_path: Path = BGM_AUDIO_PATH) -> str:
    """读取仓库内置默认配乐文件并编码为离线 base64 data URI；缺失时安全返回空串。"""
    if not bgm_path.is_file():
        return ""
    raw = bgm_path.read_bytes()
    if not raw:
        return ""
    ext = bgm_path.suffix.lower()
    mime = {
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
        ".mp3": "audio/mpeg",
        ".ogg": "audio/ogg",
        ".wav": "audio/wav",
    }.get(ext, "audio/mp4")
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def render_html(
    report_dict: Mapping[str, Any],
    output_path: Optional[Union[str, Path]] = None,
) -> str:
    """将 WrappedReport 字典与离线可视化/配乐模块注入单文件 HTML 模板，可选写入磁盘并返回 HTML 字符串。"""
    if not isinstance(report_dict, Mapping):
        raise TypeError("report_dict 必须为字典或 Mapping 类型")

    if not TEMPLATE_PATH.is_file():
        raise FileNotFoundError(f"未找到 HTML 模板文件: {TEMPLATE_PATH}")
    if not INSIGHTS_VIZ_PATH.is_file():
        raise FileNotFoundError(f"未找到洞察可视化模块: {INSIGHTS_VIZ_PATH}")
    if not STORY_AUDIO_PATH.is_file():
        raise FileNotFoundError(f"未找到离线音频引擎模块: {STORY_AUDIO_PATH}")

    template_text = TEMPLATE_PATH.read_text(encoding="utf-8")
    for placeholder in (
        DATA_PLACEHOLDER,
        INSIGHTS_VIZ_PLACEHOLDER,
        STORY_AUDIO_PLACEHOLDER,
        BGM_URI_PLACEHOLDER,
    ):
        if placeholder not in template_text:
            raise ValueError(f"模板文件缺少占位符: {placeholder}")

    safe_json = _serialize_json_for_script(report_dict)
    bgm_uri_literal = json.dumps(_load_bgm_data_uri(BGM_AUDIO_PATH), ensure_ascii=True)
    insights_viz_js = _sanitize_inline_js(INSIGHTS_VIZ_PATH.read_text(encoding="utf-8"))
    story_audio_js = _sanitize_inline_js(STORY_AUDIO_PATH.read_text(encoding="utf-8"))

    rendered = (
        template_text.replace(DATA_PLACEHOLDER, safe_json, 1)
        .replace(BGM_URI_PLACEHOLDER, bgm_uri_literal, 1)
        .replace(INSIGHTS_VIZ_PLACEHOLDER, insights_viz_js, 1)
        .replace(STORY_AUDIO_PLACEHOLDER, story_audio_js, 1)
    )

    if output_path is not None:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rendered, encoding="utf-8")

    return rendered


def _find_headless_browser() -> Optional[str]:
    """按常见安装位置查找本机 Chromium 内核浏览器，用于纯后台静默导出 PNG。"""
    candidates = []
    if sys.platform == "darwin":
        candidates.extend(
            [
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
            ]
        )
    elif os.name == "nt":
        for root in (os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("LOCALAPPDATA", "")):
            if not root:
                continue
            candidates.extend(
                [
                    os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"),
                    os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"),
                ]
            )
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def export_png_headless(
    html_path: Union[str, Path],
    png_path: Union[str, Path],
    ratio: str = "3:4",
    theme: str = "cyber",
    lang: str = "zh",
    signature: str = "",
    timeout: int = 25,
) -> Tuple[bool, str]:
    """调用本机无头 Chrome/Edge 静默将海报 HTML 导出为无损高清 PNG（不弹窗、不抢焦点）。"""
    browser = _find_headless_browser()
    if not browser:
        return False, "未检测到本机 Chrome/Edge，已保留交互式 HTML 供浏览器一键导出 PNG"

    html_resolved = Path(html_path).expanduser().resolve()
    if not html_resolved.is_file():
        return False, f"HTML 文件不存在: {html_resolved}"

    png_dest = Path(png_path).expanduser().resolve()
    png_dest.parent.mkdir(parents=True, exist_ok=True)

    ratio_key = ratio if ratio in POSTER_DIMENSIONS else "3:4"
    theme_key = theme if theme in VALID_THEMES else "cyber"
    lang_key = lang if lang in ("zh", "en") else "zh"
    sig_clean = " ".join(str(signature or "").split()).strip()[:32]
    width, height = POSTER_DIMENSIONS[ratio_key]
    def _capture(target: Path, extra_query: Optional[Dict[str, str]] = None) -> Tuple[int, str]:
        q = {"poster-only": "1", "ratio": ratio_key, "theme": theme_key, "lang": lang_key}
        if sig_clean:
            q["sig"] = sig_clean
        if extra_query:
            q.update(extra_query)
        url = f"{html_resolved.as_uri()}?{urlencode(q)}"
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--window-size={width},{height}",
            f"--screenshot={target}",
            url,
        ]
        proc = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stderr.decode("utf-8", errors="ignore").strip()[-160:]

    try:
        rc, err_tail = _capture(png_dest)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"无头导出超时或失败: {exc}"

    if rc == 0 and png_dest.is_file() and png_dest.stat().st_size > 1024:
        # 3:4 与 16:9 采用严格比例双图（P1 主报告 + P2 详细数据洞察放大页），自动同步导出 P2
        if ratio_key in ("3:4", "16:9"):
            p2_dest = png_dest.with_name(f"{png_dest.stem}-p2{png_dest.suffix}")
            try:
                rc2, _ = _capture(p2_dest, {"page": "2"})
                if rc2 == 0 and p2_dest.is_file() and p2_dest.stat().st_size > 1024:
                    return True, f"{png_dest} & {p2_dest}"
            except (OSError, subprocess.TimeoutExpired):
                pass
        return True, str(png_dest)

    return False, f"无头浏览器退出码 {rc}: {err_tail}"
