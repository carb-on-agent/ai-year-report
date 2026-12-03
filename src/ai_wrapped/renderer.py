"""单文件交互式 HTML 年度报告渲染器（纯标准库，离线安全）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional, Union

DATA_PLACEHOLDER = "/*__WRAPPED_DATA__*/"
TEMPLATE_PATH = Path(__file__).with_name("template.html")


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


def render_html(
    report_dict: Mapping[str, Any],
    output_path: Optional[Union[str, Path]] = None,
) -> str:
    """将 WrappedReport 字典注入单文件 HTML 模板，可选写入磁盘并返回 HTML 字符串。"""
    if not isinstance(report_dict, Mapping):
        raise TypeError("report_dict 必须为字典或 Mapping 类型")

    if not TEMPLATE_PATH.is_file():
        raise FileNotFoundError(f"未找到 HTML 模板文件: {TEMPLATE_PATH}")

    template_text = TEMPLATE_PATH.read_text(encoding="utf-8")
    if DATA_PLACEHOLDER not in template_text:
        raise ValueError(f"模板文件缺少数据占位符: {DATA_PLACEHOLDER}")

    safe_json = _serialize_json_for_script(report_dict)
    rendered = template_text.replace(DATA_PLACEHOLDER, safe_json, 1)

    if output_path is not None:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rendered, encoding="utf-8")

    return rendered
