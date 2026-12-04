"""前端渲染器与单文件 HTML 模板单元测试（纯标准库）。"""

from __future__ import annotations

import datetime as dt
import json
import re
import tempfile
import unittest
from pathlib import Path

from ai_year_report.renderer import DATA_PLACEHOLDER, render_html
from ai_year_report.schema import AICommentary, WrappedReport


def _build_mock_report() -> dict:
    """构造一份完整、符合 schema.py 契约的 mock WrappedReport 字典。"""
    start = dt.date(2026, 1, 1)
    heatmap = []
    for i in range(365):
        day = start + dt.timedelta(days=i)
        cnt = (i * 7) % 35
        level = 0 if cnt == 0 else min(4, (cnt // 8) + 1)
        heatmap.append({"date": day.isoformat(), "count": cnt, "level": level})

    report = WrappedReport(
        meta={
            "year": 2026,
            "generated_at": "2026-12-31T23:59:59+08:00",
            "version": "0.1.0",
            "sources_found": ["Claude Code", "Codex", "Antigravity"],
            "total_files_scanned": 128,
        },
        overview={
            "total_sessions": 412,
            "total_turns": 6840,
            "user_messages": 6840,
            "assistant_messages": 6840,
            "total_chars": 18_500_000,
            "estimated_tokens": 12_850_000,
            "input_tokens": 8_200_000,
            "output_tokens": 4_650_000,
            "estimated_cost_usd": 148.65,
            "books_equivalent": 14.2,
            "books_label": "《三体》全集",
            "active_days": 286,
            "longest_streak": 42,
            "tool_calls": 9320,
            "avg_turns_per_session": 16.6,
        },
        models=[
            {"family": "Claude", "sessions": 220, "turns": 3620, "tokens": 6_900_000, "pct": 52.9},
            {"family": "Codex/GPT", "sessions": 110, "turns": 1820, "tokens": 3_400_000, "pct": 26.6},
            {"family": "Gemini", "sessions": 52, "turns": 890, "tokens": 1_650_000, "pct": 13.0},
            {"family": "DeepSeek", "sessions": 20, "turns": 350, "tokens": 600_000, "pct": 5.1},
            {"family": "Qwen", "sessions": 10, "turns": 160, "tokens": 300_000, "pct": 2.4},
        ],
        sources=[
            {"source": "claude_code", "label": "Claude Code", "sessions": 210, "turns": 3500, "pct": 51.2},
            {"source": "codex", "label": "Codex", "sessions": 120, "turns": 1980, "pct": 28.9},
            {"source": "antigravity", "label": "Antigravity", "sessions": 82, "turns": 1360, "pct": 19.9},
        ],
        heatmap=heatmap,
        hourly=[
            180, 140, 95, 52, 20, 10,
            15, 35, 110, 260, 390, 420,
            310, 340, 450, 480, 460, 390,
            280, 240, 350, 510, 620, 440,
        ],
        monthly=[
            {"month": f"2026-{m:02d}", "sessions": 25 + m * 2, "turns": 400 + m * 30,
             "top_source": "Claude Code" if m % 2 else "Codex",
             "top_model": "Claude" if m <= 6 else ("Codex/GPT" if m <= 9 else "Gemini")}
            for m in range(1, 13)
        ],
        tone={
            "polite_count": 620,
            "impatient_count": 215,
            "polite_ratio": 0.7425,
            "style_label": "冷静指挥官",
            "top_polite_words": [{"word": "谢谢", "count": 240}, {"word": "请帮我", "count": 190}],
            "top_impatient_words": [{"word": "不对", "count": 98}, {"word": "重来", "count": 46}],
            "catchphrases": [{"phrase": "先跑单测", "count": 64}],
        },
        late_night={
            "late_sessions": 94,
            "late_pct": 22.8,
            "peak_hour": 22,
            "chronotype": "深夜架构师",
            "latest_moment": {
                "date": "2026-08-19",
                "time": "03:42",
                "source": "Claude Code",
                "snippet_safe": "正在调试核心渲染管线与并发边界条件…",
                "snippet_raw": "排查 internal-secret-repo 里的内存泄漏问题",
            },
            "longest_session": {
                "date": "2026-10-12",
                "turns": 148,
                "source": "Antigravity",
                "project_safe": "Project #1",
                "project_raw": "ai-wrapped-core",
            },
        },
        persona={
            "code": "NIGHT-ARCHITECT",
            "title": "深夜架构师",
            "badge": "⚡ 2026 年度人格",
            "traits": ["深夜高产", "多模型切换大师", "冷静指挥官"],
            "summary": "白天审需求，凌晨两点用 AI 改完整个架构。",
        },
        top_keywords=[
            {"word": "重构", "count": 312},
            {"word": "单测", "count": 265},
            {"word": "Python", "count": 240},
            {"word": "Canvas", "count": 180},
            {"word": "性能", "count": 152},
        ],
        projects_raw=[
            {"name": "ai-wrapped-core", "sessions": 120, "turns": 2200},
            {"name": "secret-finance-bot", "sessions": 85, "turns": 1450},
        ],
        projects_safe=[
            {"name": "Project #1", "sessions": 120, "turns": 2200},
            {"name": "Project #2", "sessions": 85, "turns": 1450},
        ],
        ai_commentary=AICommentary(
            persona_title="深夜架构师",
            persona_subtitle="与多模型并肩作战的本地优先极客",
            roast_line="凌晨三点还在对 AI 说“再改一版”，你比编译器还执着。",
            share_copy="2026 AI Wrapped：全年 6,840 轮对话，烧掉 12.85M Tokens（≈14.2 套《三体》）。\n年度人格【深夜架构师】，最晚熬到 03:42。\n本地离线生成，零数据上传 #AIWrapped",
            highlights=[
                {
                    "month": "2026-03",
                    "title": "零依赖引擎重构",
                    "summary": "用纯 Python 标准库替换掉所有重型依赖，启动时间缩短到 40ms。",
                    "tag": "架构升级",
                },
                {
                    "month": "2026-10",
                    "title": "148 轮马拉松攻关",
                    "summary": "单次会话连战 148 轮，打通多端日志解析与离线可视化。",
                    "tag": "极限攻关",
                },
            ],
        ).__dict__,
    )
    return report.to_dict()


class TestRenderer(unittest.TestCase):
    def test_render_html_structure_and_data_injection(self) -> None:
        report = _build_mock_report()
        html = render_html(report)

        self.assertTrue(html.lstrip().startswith("<!DOCTYPE html>"))
        self.assertIn("</html>", html)
        self.assertNotIn(DATA_PLACEHOLDER, html)

        # 确认核心数据已注入
        self.assertIn("深夜架构师", html)
        self.assertIn("Project #1", html)
        self.assertIn("secret-finance-bot", html)
        self.assertIn("Generated locally with AI Year Report 2026", html)

        # 确认 4 套皮肤、防社死开关、3 种 Canvas 导出比例、Story 动画、短视频导出与三平台文案齐全
        for marker in (
            'data-theme-btn="cyber"',
            'data-theme-btn="netease"',
            'data-theme-btn="light"',
            'data-theme-btn="terminal"',
            'id="safeToggleBtn"',
            'data-export="3:4"',
            'data-export="9:16"',
            'data-export="16:9"',
            'id="copyShareBtn"',
            'id="playStoryBtn"',
            'id="exportVideoBtn"',
            'id="langToggleBtn"',
            'id="storyOverlay"',
            'id="story3dCanvas"',
            "StoryParticle3DEngine",
            "generate3DFormation",
            "drawVideo3DParticles",
            'data-share-tab="xhs"',
            'data-share-tab="x"',
            'data-share-tab="douyin"',
            "drawStoryVideoFrame",
            "AI Year in Review",
            "carb-on-agent/ai-year-report",
            "drawRoastBanner",
            "API 等价账单",
            "maskSensitive",
        ):
            self.assertIn(marker, html)

        # 确认零外部 CDN 依赖
        self.assertIsNone(re.search(r'<script[^>]+src=["\']https?://', html, re.IGNORECASE))
        self.assertIsNone(re.search(r'<link[^>]+href=["\']https?://', html, re.IGNORECASE))

    def test_script_tag_xss_escaping_and_json_roundtrip(self) -> None:
        report = _build_mock_report()
        xss_payload = '</script><script>alert("xss")</script><!-- </SCRIPT> -->\u2028\u2029'
        report["ai_commentary"]["roast_line"] = xss_payload
        report["late_night"]["latest_moment"]["snippet_raw"] = xss_payload

        html = render_html(report)

        # 提取注入的 JSON 字面量
        match = re.search(r"const REPORT = (\{.*?\});", html, re.DOTALL)
        self.assertIsNotNone(match, "未在生成的 HTML 中找到注入的 REPORT JSON 字面量")
        injected_literal = match.group(1)

        # 字面量内部绝不能出现未转义的 </script> 或 HTML 尖括号
        self.assertNotIn("</script>", injected_literal.lower())
        self.assertNotIn("<", injected_literal)
        self.assertNotIn(">", injected_literal)
        self.assertNotIn("\u2028", injected_literal)
        self.assertNotIn("\u2029", injected_literal)

        # JSON 解析后必须无损还原原始内容
        parsed = json.loads(injected_literal)
        self.assertEqual(parsed["ai_commentary"]["roast_line"], xss_payload)
        self.assertEqual(parsed["late_night"]["latest_moment"]["snippet_raw"], xss_payload)

    def test_render_html_writes_output_file(self) -> None:
        report = _build_mock_report()
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "nested" / "report.html"
            html = render_html(report, output_path=out_file)
            self.assertTrue(out_file.is_file())
            self.assertEqual(out_file.read_text(encoding="utf-8"), html)

    def test_render_html_rejects_non_mapping(self) -> None:
        with self.assertRaises(TypeError):
            render_html(["not", "a", "dict"])  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
