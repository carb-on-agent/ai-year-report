"""前端渲染器与单文件 HTML 模板单元测试（纯标准库）。"""

from __future__ import annotations

import base64
import datetime as dt
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai_year_report.renderer import (
    BGM_AUDIO_PATH,
    BGM_URI_PLACEHOLDER,
    DATA_PLACEHOLDER,
    INSIGHTS_VIZ_PLACEHOLDER,
    STORY_AUDIO_PLACEHOLDER,
    render_html,
)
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
        for placeholder in (
            DATA_PLACEHOLDER,
            INSIGHTS_VIZ_PLACEHOLDER,
            STORY_AUDIO_PLACEHOLDER,
            BGM_URI_PLACEHOLDER,
        ):
            self.assertNotIn(placeholder, html)

        # 确认核心数据已注入
        self.assertIn("深夜架构师", html)
        self.assertIn("Project #1", html)
        self.assertIn("secret-finance-bot", html)
        self.assertIn("Generated locally with AI Year Report 2026", html)

        # 确认 5 套皮肤、防社死开关、3 种 Canvas 导出比例、Story 动画、短视频导出、一体数据洞察与双语总结齐全
        for marker in (
            'data-theme-btn="cyber"',
            'data-theme-btn="obsidian"',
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
            'data-share-tab="zh"',
            'data-share-tab="en"',
            "drawInsightsSection",
            "drawRadarCard",
            "drawWordCloudCard",
            "drawMonthlyTrendCard",
            "traceMonotonePath",
            "高频词云",
            "Top Keywords",
            "AIYearReportAudio",
            "createVideoAudioSession",
            "pickVideoMimeWithAudio",
            "StoryBgmController",
            "StorySfxEngine",
            "DEFAULT_VIDEO_SCENES_MS",
            "DEFAULT_VIDEO_TOTAL_MS",
            "VIDEO_SCENES_MS",
            "decodeBase64DataUri",
            "window.__AI_WRAPPED_BGM_URI__",
            "含配乐",
            "computeSegmentWidths",
            "fun.ai_output_chars ??",
            "Synergy Score ${pScore}/99",
            "ui_defaults",
            "drawStoryVideoFrame",
            "drawVideoGlassCard",
            "drawDiagonalSheen",
            "VideoParticle3DEngine",
            "drawVideoHeroWipe",
            "STORY_PARTICLE_VS",
            "story-lens-flare",
            "story-read-scrim",
            "s-glass-panel",
            "playStorySfx",
            "playUiSfx",
            "drawStyledText",
            "detailsToggleBtn",
            "AI Year in Review",
            "drawRoastBanner",
            "API 等价账单",
            "maskSensitive",
        ):
            self.assertIn(marker, html)

        # 确认已清理不存在的 #posterCanvas 死引用、廉价网格背景与固定作者推广水印
        for forbidden in (
            "posterCanvas",
            "carb-on-agent/ai-year-report",
            "GitHub 搜 ai-year-report",
            "npx skills add",
            "story-foot",
            "story-grid-bg",
        ):
            self.assertNotIn(forbidden, html)

        # 确认零外部 CDN 依赖（含 script / link / audio）
        self.assertIsNone(re.search(r'<script[^>]+src=["\']https?://', html, re.IGNORECASE))
        self.assertIsNone(re.search(r'<link[^>]+href=["\']https?://', html, re.IGNORECASE))
        self.assertIsNone(re.search(r'<audio[^>]+src=["\']https?://', html, re.IGNORECASE))

    def test_bgm_data_uri_inline_and_missing_fallback(self) -> None:
        report = _build_mock_report()
        self.assertTrue(BGM_AUDIO_PATH.is_file(), "仓库内置默认配乐 bgm.m4a 缺失")

        html = render_html(report)
        match = re.search(r'window\.__AI_WRAPPED_BGM_URI__\s*=\s*(".*?");', html)
        self.assertIsNotNone(match, "未在生成的 HTML 中找到内嵌 BGM Data URI")
        bgm_uri = json.loads(match.group(1))
        self.assertTrue(bgm_uri.startswith("data:audio/mp4;base64,"), "BGM Data URI MIME 前缀不匹配")

        b64_payload = bgm_uri.split(",", 1)[1]
        decoded = base64.b64decode(b64_payload)
        self.assertEqual(decoded, BGM_AUDIO_PATH.read_bytes(), "内嵌 BGM 解码字节与 bgm.m4a 不一致")
        self.assertGreater(len(decoded), 100_000, "内嵌 BGM 体积异常偏小")

        # 当 bgm.m4a 缺失时，render_html 应优雅回落为空字符串，不抛异常
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_bgm = Path(tmpdir) / "nonexistent.m4a"
            with mock.patch("ai_year_report.renderer.BGM_AUDIO_PATH", missing_bgm):
                html_fallback = render_html(report)
            self.assertNotIn(BGM_URI_PLACEHOLDER, html_fallback)
            self.assertIn('window.__AI_WRAPPED_BGM_URI__ = "";', html_fallback)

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

    def test_export_png_headless_validation_and_missing_deps(self) -> None:
        from unittest import mock
        from ai_year_report.renderer import export_png_headless

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            html_file = tmp / "demo.html"
            png_file = tmp / "demo.png"

            # 1) 缺失无头浏览器
            with mock.patch("ai_year_report.renderer._find_headless_browser", return_value=None):
                ok_bin, msg_bin = export_png_headless(html_file, png_file)
            self.assertFalse(ok_bin)
            self.assertIn("Chrome", msg_bin)

            # 2) HTML 文件不存在
            with mock.patch("ai_year_report.renderer._find_headless_browser", return_value="/usr/bin/chrome"):
                ok_missing, msg_missing = export_png_headless(html_file, png_file)
            self.assertFalse(ok_missing)
            self.assertIn("HTML", msg_missing)

            # 3) 非法 ratio / theme / lang 安全回落为默认值
            html_file.write_text("<html></html>", encoding="utf-8")
            captured_cmds: list[list[str]] = []

            def _fake_run(cmd: list[str], **kwargs: object) -> mock.Mock:
                captured_cmds.append(cmd)
                png_file.write_bytes(b"\x89PNG" + b"0" * 2048)
                res = mock.Mock()
                res.returncode = 0
                res.stderr = b""
                return res

            with (
                mock.patch("ai_year_report.renderer._find_headless_browser", return_value="/usr/bin/chrome"),
                mock.patch("ai_year_report.renderer.subprocess.run", side_effect=_fake_run),
            ):
                ok_fb, _ = export_png_headless(
                    html_file, png_file, ratio="4:3", theme="unknown", lang="fr"
                )
            self.assertTrue(ok_fb)
            url_arg = captured_cmds[0][-1]
            self.assertIn("ratio=3%3A4", url_arg)
            self.assertIn("theme=cyber", url_arg)
            self.assertIn("lang=zh", url_arg)

    def test_frontend_backend_localization_contract_sync(self) -> None:
        from ai_year_report import analytics
        from ai_year_report.renderer import TEMPLATE_PATH

        tpl = TEMPLATE_PATH.read_text(encoding="utf-8")

        def _extract_js_map(var_name: str) -> dict:
            m = re.search(rf"const {var_name} = (\{{.*?\}});", tpl, re.DOTALL)
            self.assertIsNotNone(m, f"未在 template.html 中找到 {var_name}")
            return json.loads(m.group(1))

        source_colors = _extract_js_map("SOURCE_COLORS")
        en_persona = _extract_js_map("EN_PERSONA_MAP")
        en_style = _extract_js_map("EN_STYLE_MAP")
        en_tier = _extract_js_map("EN_TIER_MAP")
        en_holiday = _extract_js_map("EN_HOLIDAY_MAP")
        en_ms_tag = _extract_js_map("EN_MS_TAG_MAP")
        en_ach = _extract_js_map("EN_ACH_MAP")

        # 所有后端 _SOURCE_LABELS 均须在前端 SOURCE_COLORS 中有配色定义
        for src_key in analytics._SOURCE_LABELS:
            self.assertIn(src_key, source_colors, f"前端缺少来源配色: {src_key}")

        # 所有 6 种默认标签、3 种语气标签、6 个用量等级、6 个节日、11 个节点标签、11 项年度记录均须有英文映射
        for title in ("深夜常客", "直接效率派", "长对话深挖派", "多工具并用派", "温和沟通派", "清晰提问派"):
            self.assertIn(title, en_persona)
        for style in ("客气型", "克制型", "直接型"):
            self.assertIn(style, en_style)
        for tok in (0, 500_000, 5_000_000, 30_000_000, 100_000_000, 300_000_000):
            tier = analytics._compute_tier(tok)
            self.assertIn(tier["title"], en_tier)
            self.assertEqual(en_tier[tier["title"]], tier["title_en"])
        for _, h_name, h_name_en, _, _ in analytics._SPECIAL_HOLIDAYS:
            self.assertEqual(en_holiday.get(h_name), h_name_en)
            self.assertEqual(en_ms_tag.get(f"{h_name}彩蛋"), h_name_en)
        for tag in ("首次记录", "最多工具调用", "单日最高峰", "最晚使用记录", "单次最长会话"):
            self.assertIn(tag, en_ms_tag)
        for ach in (
            "最晚记录", "习惯客气", "频繁纠偏", "亿级用量", "千万用量",
            "重度工具", "高频工具", "超长对话", "多模型并用", "连续打卡", "周末常用",
        ):
            self.assertIn(ach, en_ach)

    def test_template_javascript_syntax_valid(self) -> None:
        import shutil
        import subprocess

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node 未安装，跳过前端 JS 语法检查")

        html = render_html(_build_mock_report())
        scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, re.DOTALL | re.IGNORECASE)
        self.assertTrue(scripts, "渲染结果中未找到 <script> 代码块")

        with tempfile.TemporaryDirectory() as tmpdir:
            js_file = Path(tmpdir) / "bundle.js"
            js_file.write_text("\n;\n".join(scripts), encoding="utf-8")
            proc = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"template.html JS 语法检查失败:\n{proc.stderr}")

    def test_story_audio_module_contract(self) -> None:
        import shutil
        import subprocess
        from ai_year_report.renderer import STORY_AUDIO_PATH

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("node 未安装，跳过 story_audio.js 契约测试")

        script = r"""
const fs = require("fs");
const vm = require("vm");
const code = fs.readFileSync(process.argv[1], "utf8");
const sandbox = {
  window: {},
  atob: (s) => Buffer.from(s, "base64").toString("binary"),
  Uint8Array, ArrayBuffer, Promise, Math, Date, Number, String, Array, Boolean, Object,
  setTimeout, clearTimeout, setInterval, clearInterval
};
sandbox.globalThis = sandbox.window;
vm.runInNewContext(code, sandbox);
const A = sandbox.window.AIYearReportAudio;
if (!A) throw new Error("missing AIYearReportAudio");
const sum = A.DEFAULT_VIDEO_SCENES_MS.reduce((a, b) => a + b, 0);
if (sum !== A.DEFAULT_VIDEO_TOTAL_MS || sum !== 23200) {
  throw new Error("unexpected video duration sum: " + sum + " vs " + A.DEFAULT_VIDEO_TOTAL_MS);
}
const sfx = new A.StorySfxEngine();
sfx.setVolume(0.5);
sfx.setMuted(true);
if (!sfx.isMuted()) throw new Error("mute state failed");
sfx.setMuted(false);
sfx.playClick("tap");
sfx.playClick("toggle-on");
sfx.playTransition(1, 1.0);
sfx.playHeroReveal(5);
sfx.playChartReveal();
sfx.playCountTick();
sfx.playFinalePoster();
sfx.dispose();
A.createVideoAudioSession("", A.DEFAULT_VIDEO_TOTAL_MS, { enableSfx: true }).then((sess) => {
  if (sess.hasAudio !== false || !Array.isArray(sess.audioTracks)) {
    throw new Error("expected noop session");
  }
  sess.start();
  sess.stop();
  console.log("AUDIO_CONTRACT_OK");
});
"""
        proc = subprocess.run([node_bin, "-e", script, str(STORY_AUDIO_PATH)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"story_audio.js 契约校验失败:\n{proc.stderr}")
        self.assertIn("AUDIO_CONTRACT_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
