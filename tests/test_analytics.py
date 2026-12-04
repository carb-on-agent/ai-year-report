"""脱敏引擎、年度统计引擎与 CLI 入口单元测试。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ai_year_report.analytics import analyze_sessions, merge_commentary
from ai_year_report.cli import main as cli_main
from ai_year_report.sanitizer import (
    build_llm_digest,
    build_safe_project_map,
    is_synthetic_user_message,
    sanitize_text,
)
from ai_year_report.schema import MessageRecord, SessionRecord


class TestSanitizer(unittest.TestCase):
    def test_sanitize_text_redacts_secrets_and_pii(self) -> None:
        raw = (
            "key1=sk-proj-1234567890abcdef1234567890 "
            "gh=ghp_abcdefghijklmnopqrstuvwxyz123456 "
            "google=AIzaSyD1234567890abcdef1234567890 "
            "auth=Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sig1234567890 "
            "mail=alice.dev@example.com phone=13812345678 ip=192.168.10.42 "
            "mac=/Users/alice/Documents/secret-repo/app.py "
            r"win=C:\Users\bob\workspace\private.env "
            "url=https://api.example.com/v1/data?token=secret999&api_key=abc123&ok=1"
        )
        safe = sanitize_text(raw)
        for sensitive in (
            "sk-proj-1234567890",
            "ghp_abcdef",
            "AIzaSyD",
            "eyJhbGciOiJIUzI1NiJ9",
            "alice.dev@example.com",
            "13812345678",
            "192.168.10.42",
            "/Users/alice",
            "secret-repo",
            r"C:\Users\bob",
            "secret999",
            "abc123",
        ):
            self.assertNotIn(sensitive, safe, f"敏感信息未被脱敏: {sensitive}")

        self.assertIn("[REDACTED_KEY]", safe)
        self.assertIn("[REDACTED_EMAIL]", safe)
        self.assertIn("[REDACTED_PHONE]", safe)
        self.assertIn("[REDACTED_IP]", safe)
        self.assertIn("[REDACTED_PATH]", safe)
        self.assertIn("token=[REDACTED]", safe)
        self.assertIn("api_key=[REDACTED]", safe)
        self.assertIn("&ok=1", safe)

    def test_build_safe_project_map(self) -> None:
        mapping = build_safe_project_map(["alpha", "", "beta", "alpha", "  gamma  "])
        self.assertEqual(
            mapping,
            {"alpha": "Project #1", "beta": "Project #2", "gamma": "Project #3"},
        )

    def test_build_llm_digest_size_and_privacy(self) -> None:
        sessions = []
        for idx in range(1, 13):
            sessions.append(
                SessionRecord(
                    session_id=f"s-{idx}",
                    source="claude_code",
                    source_label="Claude Code",
                    started_at=f"2026-{idx:02d}-10T02:15:00",
                    model_raw="claude-3-7-sonnet",
                    model_family="Claude",
                    project_raw=f"secret-proj-{idx}",
                    messages=[
                        MessageRecord(
                            role="user",
                            text=(
                                f"请帮我重构 /Users/alice/secret-proj-{idx}/main.py "
                                "并使用 sk-proj-9999999999999999999999 调试 "
                                + "详细上下文内容 " * 20
                            ),
                            timestamp=f"2026-{idx:02d}-10T02:15:00",
                        ),
                        MessageRecord(
                            role="assistant",
                            text="好的，我已经帮你完成了重构与测试。",
                            timestamp=f"2026-{idx:02d}-10T02:16:00",
                        ),
                    ],
                    tool_calls=5,
                )
            )
        report = analyze_sessions(sessions, year=2026)
        digest = build_llm_digest(sessions, report, max_bytes=7500)
        encoded = json.dumps(digest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

        self.assertLessEqual(len(encoded), 7500)
        text_dump = encoded.decode("utf-8")
        self.assertNotIn("secret-proj-", text_dump)
        self.assertNotIn("sk-proj-99999999", text_dump)
        self.assertNotIn("/Users/alice", text_dump)
        self.assertTrue(digest["monthly_samples"])
        self.assertTrue(digest["notable_sessions"])
        self.assertIn("fun_summary", digest)
        self.assertNotIn("snippet_raw", digest["late_night"]["latest_moment"])

    def test_sanitize_pem_basic_and_url_credentials(self) -> None:
        raw = (
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEAtoken\n-----END RSA PRIVATE KEY-----\n"
            "Authorization: Basic dXNlcjpzdXBlcnNlY3JldA== "
            "db=postgres://admin:s3cr3tPass@db.internal:5432/prod"
        )
        safe = sanitize_text(raw)
        self.assertNotIn("MIIEowIBAAKCAQEAtoken", safe)
        self.assertNotIn("dXNlcjpzdXBlcnNlY3JldA", safe)
        self.assertNotIn("s3cr3tPass", safe)
        self.assertIn("[REDACTED_PRIVATE_KEY]", safe)
        self.assertIn("Basic [REDACTED_TOKEN]", safe)
        self.assertIn("postgres://admin:[REDACTED]@db.internal:5432/prod", safe)

    def test_digest_project_alignment_year_filter_and_strict_max_bytes(self) -> None:
        sessions = [
            SessionRecord(
                session_id="y2025",
                source="claude_code",
                source_label="Claude Code",
                started_at="2025-11-11T10:00:00",
                model_family="Claude",
                project_raw="/Users/alice/dev/old-secret",
                messages=[MessageRecord(role="user", text="去年的敏感会话", timestamp="2025-11-11T10:00:00")],
            ),
        ]
        for month in range(1, 13):
            sessions.append(
                SessionRecord(
                    session_id=f"m-{month}",
                    source="claude_code",
                    source_label="Claude Code",
                    started_at=f"2026-{month:02d}-10T10:00:00",
                    model_family="Claude",
                    project_raw="/Users/alice/dev/core-app" if month == 1 else f"/Users/alice/dev/p-{month}",
                    messages=[
                        MessageRecord(
                            role="user",
                            text=f"第 {month} 月核心功能开发与性能压测详细上下文 " * 4,
                            timestamp=f"2026-{month:02d}-10T10:00:00",
                            tool_calls=5 if month == 1 else 1,
                        ),
                        MessageRecord(
                            role="user",
                            text=f"继续验证第 {month} 月边界条件",
                            timestamp=f"2026-{month:02d}-10T10:05:00",
                        ),
                    ],
                )
            )
        report = analyze_sessions(sessions, year=2026)
        digest = build_llm_digest(sessions, report, max_bytes=7500)
        # 2025 年会话不应混入 notable_sessions，且完整路径 project_raw 与 projects_safe 编号一致
        self.assertTrue(all(ns["date"].startswith("2026-") for ns in digest["notable_sessions"]))
        first_ns = next(ns for ns in digest["notable_sessions"] if ns["month"] == "2026-01")
        self.assertEqual(first_ns["project_safe"], "Project #1")
        self.assertEqual(first_ns["tool_calls"], 5)

        # 紧凑预算下自动触发逐级裁切（包括裁剪 monthly_samples），严格满足 <= max_bytes
        tight = build_llm_digest(sessions, report, max_bytes=2800)
        tight_bytes = len(json.dumps(tight, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        self.assertLessEqual(tight_bytes, 2800)
        self.assertLess(len(tight["monthly_samples"]), len(digest["monthly_samples"]))

    def test_synthetic_user_message_filtering_and_keyword_stopwords(self) -> None:
        self.assertTrue(is_synthetic_user_message("<SYSTEM_MESSAGE>ping</SYSTEM_MESSAGE>"))
        self.assertTrue(is_synthetic_user_message("[Orca] worker dispatched"))
        self.assertTrue(is_synthetic_user_message("────────────"))
        self.assertTrue(is_synthetic_user_message("# Diff comments\nfoo"))
        self.assertTrue(is_synthetic_user_message("Look around: repo files"))
        self.assertTrue(is_synthetic_user_message("prefix <external_codex_review> body"))
        self.assertFalse(is_synthetic_user_message("帮我用 React 和 PostgreSQL 重构接口"))

        sessions = [
            SessionRecord(
                session_id="syn-1",
                source="antigravity",
                source_label="Antigravity",
                started_at="2026-06-10T02:10:00",
                model_family="Gemini",
                project_raw="my-app",
                messages=[
                    MessageRecord(
                        role="user",
                        text="<SYSTEM_MESSAGE>new board message</SYSTEM_MESSAGE>",
                        timestamp="2026-06-10T02:30:00",
                    ),
                    MessageRecord(
                        role="user",
                        text="[Orca] task update",
                        timestamp="2026-06-10T02:31:00",
                    ),
                    MessageRecord(
                        role="user",
                        text="[Orca] task update",
                        timestamp="2026-06-10T02:32:00",
                    ),
                    MessageRecord(
                        role="user",
                        text="Look around: inspect const tool output await exec local json http data result string path action",
                        timestamp="2026-06-10T02:33:00",
                    ),
                    MessageRecord(
                        role="user",
                        text="帮我用 FastAPI 和 PostgreSQL 写一个接口，const tool output await json http data",
                        timestamp="2026-06-10T02:15:00",
                    ),
                    MessageRecord(
                        role="assistant",
                        text="const result = await exec(tool, output, path, action, json, string, local);",
                        timestamp="2026-06-10T02:16:00",
                    ),
                ],
            )
        ]

        report = analyze_sessions(sessions, year=2026)
        digest = build_llm_digest(sessions, report)

        # 伪用户消息不应污染真实对话轮数与小时统计
        self.assertEqual(report.overview["total_turns"], 1)
        self.assertEqual(sum(report.hourly), 1)

        # 口头禅、最晚互动、月度抽样、攻关片段均不应出现伪用户消息
        catchphrases = [c["phrase"] for c in report.tone["catchphrases"]]
        for bad in ("[Orca] task update", "<SYSTEM_MESSAGE>", "Look around:"):
            self.assertFalse(any(bad in p for p in catchphrases))
        # snippet_safe 严禁暴露对话原文，仅保留时间与工具摘要；snippet_raw 供离线留念
        self.assertIn("02:15", report.late_night["latest_moment"]["snippet_safe"])
        self.assertNotIn("FastAPI", report.late_night["latest_moment"]["snippet_safe"])
        self.assertIn("FastAPI", report.late_night["latest_moment"]["snippet_raw"])
        self.assertNotIn("Orca", report.late_night["latest_moment"]["snippet_safe"])

        for m in digest["monthly_samples"]:
            for p in m["sample_prompts"]:
                self.assertNotIn("SYSTEM_MESSAGE", p)
                self.assertNotIn("[Orca]", p)
                self.assertNotIn("Look around:", p)
        for ns in digest["notable_sessions"]:
            for p in ns["sample_user_snippets"]:
                self.assertNotIn("SYSTEM_MESSAGE", p)
                self.assertNotIn("[Orca]", p)

        # 关键词仅来自真实用户消息且剔除通用噪点词
        kw_words = {k["word"] for k in report.top_keywords}
        self.assertIn("FastAPI", kw_words)
        self.assertIn("PostgreSQL", kw_words)
        for noise in ("const", "tool", "output", "await", "json", "http", "data", "exec", "local", "result", "string", "path", "action"):
            self.assertNotIn(noise, {w.lower() for w in kw_words})


class TestAnalytics(unittest.TestCase):
    def _sample_sessions(self) -> list[SessionRecord]:
        return [
            SessionRecord(
                session_id="s1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-03-01T10:00:00",
                model_raw="claude-3-7-sonnet",
                model_family="Claude",
                project_raw="/Users/alice/dev/ai-wrapped",
                input_tokens=1200,
                output_tokens=2400,
                tool_calls=4,
                messages=[
                    MessageRecord(
                        role="user",
                        text="谢谢，请帮我用 Python 写一个数据统计脚本",
                        timestamp="2026-03-01T10:00:00",
                    ),
                    MessageRecord(
                        role="assistant",
                        text="没问题，以下是完整的 Python 统计实现。",
                        timestamp="2026-03-01T10:01:00",
                    ),
                    MessageRecord(
                        role="user",
                        text="继续优化一下单元测试",
                        timestamp="2026-03-01T10:05:00",
                    ),
                    MessageRecord(
                        role="assistant",
                        text="已补充 unittest 测试用例。",
                        timestamp="2026-03-01T10:06:00",
                    ),
                ],
            ),
            SessionRecord(
                session_id="s2",
                source="codex",
                source_label="Codex CLI",
                started_at="2026-03-02T03:42:00",
                model_raw="gpt-5-codex",
                model_family="Codex/GPT",
                project_raw="ai-wrapped",
                # 故意留 0 触发中英文字符 token 估算
                input_tokens=0,
                output_tokens=0,
                tool_calls=3,
                messages=[
                    MessageRecord(
                        role="user",
                        text="不对，重写这个 Docker 部署脚本，token=secret123 别写死在 /Users/alice/app.py",
                        timestamp="2026-03-02T03:42:00",
                    ),
                    MessageRecord(
                        role="assistant",
                        text="抱歉，我来重新编写并改为环境变量读取。",
                        timestamp="2026-03-02T03:43:00",
                    ),
                    MessageRecord(
                        role="user",
                        text="继续优化一下",
                        timestamp="2026-03-02T03:45:00",
                    ),
                    MessageRecord(
                        role="assistant",
                        text="已优化完成。",
                        timestamp="2026-03-02T03:46:00",
                    ),
                    MessageRecord(
                        role="user",
                        text="继续优化一下",
                        timestamp="2026-03-02T03:48:00",
                    ),
                ],
            ),
            # 跨年会话应被 2026 过滤
            SessionRecord(
                session_id="s-old",
                source="cursor",
                source_label="Cursor",
                started_at="2025-12-31T23:50:00",
                model_raw="gemini-2.5-pro",
                model_family="Gemini",
                project_raw="legacy",
                messages=[
                    MessageRecord(
                        role="user",
                        text="这是去年年底的对话",
                        timestamp="2025-12-31T23:50:00",
                    )
                ],
            ),
        ]

    def test_analyze_sessions_core_metrics(self) -> None:
        report = analyze_sessions(
            self._sample_sessions(),
            year=2026,
            meta_extra={"total_files_scanned": 7, "warnings": ["cursor db missing"]},
        )
        data = report.to_dict()

        self.assertEqual(data["meta"]["year"], 2026)
        self.assertEqual(data["meta"]["total_files_scanned"], 7)
        self.assertEqual(data["meta"]["warnings"], ["cursor db missing"])

        ov = data["overview"]
        self.assertEqual(ov["total_sessions"], 2)
        self.assertEqual(ov["user_messages"], 5)
        self.assertEqual(ov["assistant_messages"], 4)
        self.assertEqual(ov["total_turns"], 5)
        self.assertEqual(ov["active_days"], 2)
        self.assertEqual(ov["longest_streak"], 2)
        self.assertEqual(ov["tool_calls"], 7)
        self.assertGreater(ov["estimated_tokens"], 3600)
        self.assertGreater(ov["estimated_cost_usd"], 0.0)
        self.assertEqual(ov["books_label"], "《三体》全集")

        # 热力图覆盖 2026 全年 365 天
        self.assertEqual(len(data["heatmap"]), 365)
        mar1 = next(d for d in data["heatmap"] if d["date"] == "2026-03-01")
        mar2 = next(d for d in data["heatmap"] if d["date"] == "2026-03-02")
        self.assertEqual(mar1["count"], 2)
        self.assertEqual(mar2["count"], 3)
        self.assertGreaterEqual(mar2["level"], 1)

        # 24 小时与 12 个月结构完整
        self.assertEqual(len(data["hourly"]), 24)
        self.assertEqual(len(data["monthly"]), 12)
        mar_month = data["monthly"][2]
        self.assertEqual(mar_month["month"], "2026-03")
        self.assertEqual(mar_month["sessions"], 2)
        self.assertEqual(mar_month["turns"], 5)

        # 深夜统计与脱敏
        ln = data["late_night"]
        self.assertEqual(ln["late_sessions"], 1)
        self.assertEqual(ln["late_pct"], 50.0)
        self.assertEqual(ln["latest_moment"]["time"], "03:48")
        self.assertEqual(ln["longest_session"]["turns"], 3)
        self.assertEqual(ln["longest_session"]["project_raw"], "ai-wrapped")
        self.assertEqual(ln["longest_session"]["project_safe"], "Project #1")

        # 口头禅、礼貌/纠偏词、关键词与双语默认点评
        self.assertGreaterEqual(data["tone"]["polite_count"], 2)
        self.assertGreaterEqual(data["tone"]["impatient_count"], 2)
        catchphrases = {c["phrase"] for c in data["tone"]["catchphrases"]}
        self.assertIn("继续优化一下", catchphrases)

        kw_words = {k["word"] for k in data["top_keywords"]}
        self.assertIn("Python", kw_words)
        self.assertIn("Docker", kw_words)

        self.assertEqual(data["projects_raw"][0]["name"], "ai-wrapped")
        self.assertEqual(data["projects_safe"][0]["name"], "Project #1")
        self.assertTrue(data["persona"]["title_en"])
        self.assertTrue(data["ai_commentary"]["persona_title_en"])
        self.assertTrue(data["ai_commentary"]["roast_line"])
        self.assertTrue(data["ai_commentary"]["roast_line_en"])
        self.assertIn("综合分", data["ai_commentary"]["share_copy"])
        self.assertGreaterEqual(len(data["ai_commentary"]["highlights"]), 1)

    def test_leap_year_heatmap_and_empty_sessions(self) -> None:
        report = analyze_sessions([], year=2024)
        self.assertEqual(len(report.heatmap), 366)
        self.assertEqual(report.overview["total_sessions"], 0)
        self.assertEqual(report.hourly, [0] * 24)
        self.assertEqual(len(report.monthly), 12)
        self.assertEqual(report.persona["code"], "PROMPT-POET")
        self.assertEqual(report.persona["title_en"], "Clear Prompter")
        self.assertTrue(report.ai_commentary["roast_line_en"])

    def test_persona_variants(self) -> None:
        # 1. 深夜架构师
        night_sessions = [
            SessionRecord(
                session_id="n1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-05-01T02:30:00",
                model_family="Claude",
                messages=[MessageRecord(role="user", text="写个路由", timestamp="2026-05-01T02:30:00")],
            )
        ]
        self.assertEqual(analyze_sessions(night_sessions, 2026).persona["code"], "NIGHT-ARCHITECT")

        # 2. 赛博包工头
        foreman_sessions = [
            SessionRecord(
                session_id="f1",
                source="codex",
                source_label="Codex CLI",
                started_at="2026-05-02T14:00:00",
                model_family="Codex/GPT",
                messages=[
                    MessageRecord(
                        role="user",
                        text="不对，错了，重来，别瞎编，还是不行，wrong again",
                        timestamp="2026-05-02T14:00:00",
                    )
                ],
            )
        ]
        self.assertEqual(analyze_sessions(foreman_sessions, 2026).persona["code"], "CYBER-FOREMAN")

        # 3. 极限调试狂魔
        debug_msgs = [
            MessageRecord(role="user", text=f"排查第 {i} 个问题", timestamp="2026-05-03T15:00:00")
            for i in range(15)
        ]
        debug_sessions = [
            SessionRecord(
                session_id="d1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-05-03T15:00:00",
                model_family="Claude",
                messages=debug_msgs,
            )
        ]
        self.assertEqual(analyze_sessions(debug_sessions, 2026).persona["code"], "DEBUG-BERSERKER")

        # 4. 全栈调度官
        dispatch_sessions = [
            SessionRecord(
                session_id="p1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-05-04T11:00:00",
                model_family="Claude",
                tool_calls=6,
                messages=[MessageRecord(role="user", text="执行流水线", timestamp="2026-05-04T11:00:00")],
            )
        ]
        self.assertEqual(
            analyze_sessions(dispatch_sessions, 2026).persona["code"], "FULLSTACK-DISPATCHER"
        )

        # 5. 温柔共创者
        gentle_sessions = [
            SessionRecord(
                session_id="g1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-05-05T10:00:00",
                model_family="Claude",
                messages=[
                    MessageRecord(
                        role="user",
                        text="谢谢，请麻烦帮忙看一下，辛苦了，拜托 thanks please",
                        timestamp="2026-05-05T10:00:00",
                    )
                ],
            )
        ]
        self.assertEqual(
            analyze_sessions(gentle_sessions, 2026).persona["code"], "GENTLE-COCREATOR"
        )

    def test_merge_commentary(self) -> None:
        base = analyze_sessions([], year=2026).to_dict()
        custom = {
            "persona_title": "赛博炼丹宗师",
            "persona_title_en": "Cyber Alchemist",
            "persona_subtitle": "全年与三大模型深度共舞",
            "roast_line": "凌晨两点还在给 AI 发「辛苦了」，你真的很温柔。",
            "roast_line_en": "Still saying thanks to AI at 2 AM — peak velvet-glove engineering.",
            "share_copy": "Line 1\nLine 2\nLine 3 #AIWrapped2026",
            "highlights": [
                {
                    "month": "2026-08",
                    "title": "通宵拿下发布",
                    "summary": "连续 42 轮把所有边界测试跑绿。",
                    "tag": "高光时刻",
                }
            ],
        }
        merged = merge_commentary(base, custom)
        self.assertEqual(merged["ai_commentary"]["persona_title"], "赛博炼丹宗师")
        self.assertEqual(merged["ai_commentary"]["persona_title_en"], "Cyber Alchemist")
        self.assertEqual(merged["persona"]["title"], "赛博炼丹宗师")
        self.assertEqual(merged["persona"]["title_en"], "Cyber Alchemist")
        self.assertEqual(merged["ai_commentary"]["roast_line"], custom["roast_line"])
        self.assertEqual(merged["ai_commentary"]["roast_line_en"], custom["roast_line_en"])
        self.assertEqual(len(merged["ai_commentary"]["highlights"]), 1)
        self.assertEqual(merged["ai_commentary"]["highlights"][0]["month"], "2026-08")

    def test_cached_input_tokens_tiered_cost(self) -> None:
        s = SessionRecord(
            session_id="cached-cost-1",
            source="codex",
            source_label="Codex CLI",
            started_at="2026-10-10T10:00:00",
            model_raw="gpt-5.4-codex",
            model_family="Codex/GPT",
            messages=[
                MessageRecord(role="user", text="帮我跑测试", timestamp="2026-10-10T10:00:00"),
                MessageRecord(role="assistant", text="已完成。", timestamp="2026-10-10T10:00:05"),
            ],
            input_tokens=10_000_000,
            cached_input_tokens=9_000_000,
            output_tokens=1_000_000,
        )
        report = analyze_sessions([s], year=2026)
        self.assertEqual(report.overview["input_tokens"], 10_000_000)
        self.assertEqual(report.overview["cached_input_tokens"], 9_000_000)
        self.assertEqual(report.overview["estimated_tokens"], 11_000_000)
        # Codex/GPT: 1M uncached * $2.50 + 9M cached * $0.25 + 1M output * $10.00 = $14.75
        self.assertAlmostEqual(report.overview["estimated_cost_usd"], 14.75, places=2)

    def test_generic_catchphrases_filtered_with_fallback(self) -> None:
        sessions = [
            SessionRecord(
                session_id="cp-1",
                source="codex",
                source_label="Codex CLI",
                started_at="2026-10-10T10:00:00",
                model_family="Codex/GPT",
                messages=[
                    MessageRecord(role="user", text="可以", timestamp="2026-10-10T10:00:00"),
                    MessageRecord(role="user", text="可以", timestamp="2026-10-10T10:01:00"),
                    MessageRecord(role="user", text="好的", timestamp="2026-10-10T10:02:00"),
                    MessageRecord(role="user", text="好的", timestamp="2026-10-10T10:03:00"),
                    MessageRecord(role="user", text="先跑单测", timestamp="2026-10-10T10:04:00"),
                    MessageRecord(role="user", text="先跑单测", timestamp="2026-10-10T10:05:00"),
                ],
            )
        ]
        report = analyze_sessions(sessions, year=2026)
        phrases = [c["phrase"] for c in report.tone["catchphrases"]]
        self.assertEqual(phrases[0], "先跑单测")
        self.assertNotIn("可以", phrases)

        # 若全为泛化确认词，兜底保留以防卡片留空
        only_generic = [
            SessionRecord(
                session_id="cp-2",
                source="codex",
                source_label="Codex CLI",
                started_at="2026-10-11T10:00:00",
                model_family="Codex/GPT",
                messages=[
                    MessageRecord(role="user", text="可以", timestamp="2026-10-11T10:00:00"),
                    MessageRecord(role="user", text="可以", timestamp="2026-10-11T10:01:00"),
                ],
            )
        ]
        fallback_report = analyze_sessions(only_generic, year=2026)
        self.assertEqual(fallback_report.tone["catchphrases"][0]["phrase"], "可以")

    def test_daytime_only_milestones_and_default_roast_accuracy(self) -> None:
        sessions = [
            SessionRecord(
                session_id="day-1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-04-15T14:30:00",
                model_family="Claude",
                tool_calls=2,
                messages=[
                    MessageRecord(role="user", text="帮我整理一下周报", timestamp="2026-04-15T14:30:00"),
                    MessageRecord(role="assistant", text="已整理完成。", timestamp="2026-04-15T14:31:00"),
                ],
            )
        ]
        report = analyze_sessions(sessions, year=2026)
        self.assertEqual(report.late_night["late_sessions"], 0)
        latest_ms = next(m for m in report.milestones if m["tag"] == "最晚使用记录")
        # 14:30 白天不应错误拼接“凌晨”前缀，且具备中英双语字段
        self.assertEqual(latest_ms["headline"], "14:30")
        self.assertEqual(latest_ms["headline_en"], "14:30")
        self.assertEqual(latest_ms["tag_en"], "Latest Active")
        self.assertNotIn("凌晨", report.ai_commentary["roast_line"])
        self.assertNotIn("midnight", report.ai_commentary["roast_line_en"].lower())

    def test_missing_started_at_and_message_tool_calls_consistency(self) -> None:
        sessions = [
            SessionRecord(
                session_id="no-start-1",
                source="codex",
                source_label="Codex CLI",
                started_at=None,
                ended_at=None,
                model_family="Codex/GPT",
                tool_calls=0,
                messages=[
                    MessageRecord(
                        role="user",
                        text="批量运行回归脚本",
                        timestamp="2026-07-20T16:10:00",
                        tool_calls=0,
                    ),
                    MessageRecord(
                        role="assistant",
                        text="执行完毕。",
                        timestamp="2026-07-20T16:11:00",
                        tool_calls=25,
                    ),
                ],
            )
        ]
        report = analyze_sessions(sessions, year=2026)
        self.assertEqual(report.overview["tool_calls"], 25)
        self.assertEqual(report.fun_stats["busiest_day"]["date"], "2026-07-20")
        self.assertEqual(report.fun_stats["busiest_day"]["tool_calls"], 25)
        self.assertEqual(report.fun_stats["peak_tool_session"]["tool_calls"], 25)
        self.assertTrue(any(m["tag"] == "最多工具调用" for m in report.milestones))

    def test_multi_holiday_picks_highest_turns(self) -> None:
        sessions = [
            SessionRecord(
                session_id="h-jan",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-01-01T10:00:00",
                model_family="Claude",
                messages=[
                    MessageRecord(role="user", text="新年第一问", timestamp="2026-01-01T10:00:00"),
                ],
            ),
            SessionRecord(
                session_id="h-nov",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-11-11T10:00:00",
                model_family="Claude",
                messages=[
                    MessageRecord(role="user", text=f"双十一排查 #{i}", timestamp=f"2026-11-11T10:0{i}:00")
                    for i in range(4)
                ],
            ),
        ]
        report = analyze_sessions(sessions, year=2026)
        self.assertEqual(report.fun_stats["holiday_egg"]["name"], "双十一")
        self.assertEqual(report.fun_stats["holiday_egg"]["name_en"], "Singles' Day")
        self.assertEqual(report.fun_stats["holiday_egg"]["turns"], 4)
        holiday_ms = [m for m in report.milestones if m["tag"].endswith("彩蛋")]
        self.assertEqual(len(holiday_ms), 1)
        self.assertEqual(holiday_ms[0]["tag"], "双十一彩蛋")
        self.assertEqual(holiday_ms[0]["tag_en"], "Singles' Day")

    def test_aware_timestamp_local_timezone_conversion(self) -> None:
        from datetime import datetime

        raw_ts = "2026-06-15T12:34:56.123456789+00:00"
        expected_local = datetime.fromisoformat("2026-06-15T12:34:56.123456+00:00").astimezone()
        sessions = [
            SessionRecord(
                session_id="tz-1",
                source="codex",
                source_label="Codex CLI",
                started_at=raw_ts,
                model_family="Codex/GPT",
                messages=[MessageRecord(role="user", text="检查时区解析", timestamp=raw_ts)],
            )
        ]
        report = analyze_sessions(sessions, year=2026)
        self.assertEqual(report.overview["total_sessions"], 1)
        self.assertEqual(report.late_night["latest_moment"]["time"], expected_local.strftime("%H:%M"))

    def test_keyword_extraction_filters_framework_noise_and_keeps_tech_terms(self) -> None:
        sessions = [
            SessionRecord(
                session_id="kw-clean-1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-08-12T15:00:00",
                model_family="Claude",
                messages=[
                    MessageRecord(
                        role="user",
                        text=(
                            "请帮我用 Python 和 gurobi 求解论文里的调度算法模型，并用 Canvas 可视化实验预测数据，"
                            "顺便结合 Prompt 和 Agent 优化审稿回复；"
                            "忽略 orca_session_id attachment attached folders instructions documents "
                            "coordinator png image file path tmp task number title order "
                            "orchestration distinguish mentioned asks helper ask finish editor scripts "
                            "workflow harness explicitly prefer separate specify "
                            "screenshot.png app.py https://example.com/report/order <attached_file>v1.2.3</attached_file>"
                        ),
                        timestamp="2026-08-12T15:00:00",
                    )
                ],
            )
        ]
        report = analyze_sessions(sessions, year=2026)
        kw_words = {k["word"] for k in report.top_keywords}
        kw_lower = {w.lower() for w in kw_words}

        for expected in ("Python", "Gurobi", "Canvas", "Prompt", "Agent", "模型", "论文", "数据", "算法", "实验", "预测", "优化", "审稿"):
            self.assertIn(expected, kw_words, f"期望保留真实技术/领域关键词: {expected}")

        for noise in (
            "orca_session_id",
            "orca",
            "attachment",
            "attached",
            "folders",
            "instructions",
            "documents",
            "coordinator",
            "png",
            "image",
            "file",
            "path",
            "tmp",
            "task",
            "number",
            "title",
            "order",
            "orchestration",
            "distinguish",
            "mentioned",
            "asks",
            "helper",
            "ask",
            "finish",
            "editor",
            "scripts",
            "workflow",
            "harness",
            "explicitly",
            "prefer",
            "separate",
            "specify",
            "screenshot.png",
            "app.py",
            "attached_file",
            "v1.2.3",
        ):
            self.assertNotIn(noise, kw_lower, f"框架或通用噪点词不应进入关键词列表: {noise}")


class TestCLI(unittest.TestCase):
    def test_cli_from_json_with_commentary_and_outputs(self) -> None:
        report = analyze_sessions([], year=2026).to_dict()
        commentary = {
            "persona_title": "测试注入人格",
            "persona_title_en": "Test Persona",
            "roast_line": "这是一句来自 Agent Skill 的定制毒舌点评。",
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            in_json = tmp / "wrapped-data.json"
            comm_json = tmp / "commentary.json"
            out_json = tmp / "merged.json"
            out_digest = tmp / "digest.json"
            out_html = tmp / "report.html"

            in_json.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
            comm_json.write_text(json.dumps(commentary, ensure_ascii=False), encoding="utf-8")

            captured_payloads: list[dict] = []

            def _fake_render_html(report_dict: dict, output_path: str | None = None) -> str:
                captured_payloads.append(report_dict)
                html = f"<html><body>{report_dict['ai_commentary']['roast_line']}</body></html>"
                if output_path:
                    Path(output_path).write_text(html, encoding="utf-8")
                return html

            with (
                mock.patch("ai_year_report.renderer.render_html", side_effect=_fake_render_html),
                mock.patch("ai_year_report.renderer.export_png_headless", return_value=(False, "mocked")),
            ):
                rc = cli_main(
                    [
                        "--from-json",
                        str(in_json),
                        "--commentary",
                        str(comm_json),
                        "--json-out",
                        str(out_json),
                        "--digest-out",
                        str(out_digest),
                        "--output",
                        str(out_html),
                        "--theme",
                        "light",
                        "--ratio",
                        "9:16",
                        "--mode",
                        "story",
                        "--lang",
                        "en",
                        "--no-open",
                    ]
                )

            self.assertEqual(rc, 0)
            self.assertTrue(out_html.is_file())
            self.assertIn("定制毒舌点评", out_html.read_text(encoding="utf-8"))
            merged_data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(merged_data["ai_commentary"]["persona_title"], "测试注入人格")
            self.assertEqual(merged_data["persona"]["title_en"], "Test Persona")
            # ui_defaults 仅注入渲染载荷，不污染 --json-out 原始报告
            self.assertNotIn("ui_defaults", merged_data["meta"])
            self.assertEqual(
                captured_payloads[0]["meta"]["ui_defaults"],
                {"theme": "light", "ratio": "9:16", "mode": "story", "lang": "en"},
            )
            self.assertTrue(out_digest.is_file())

    def test_cli_no_html_and_strip_raw_vs_include_raw(self) -> None:
        sessions = [
            SessionRecord(
                session_id="raw-1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-08-10T02:30:00",
                model_family="Claude",
                project_raw="/Users/alice/top-secret-repo",
                messages=[
                    MessageRecord(role="user", text="排查权限边界问题", timestamp="2026-08-10T02:30:00")
                ],
            )
        ]
        report = analyze_sessions(sessions, year=2026).to_dict()

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            in_json = tmp / "report.json"
            in_json.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")

            # 1) --no-html 仅导出 JSON/摘要，不生成 HTML 与 PNG
            out_digest = tmp / "digest.json"
            out_html_skipped = tmp / "should-not-exist.html"
            rc_no_html = cli_main(
                [
                    "--from-json",
                    str(in_json),
                    "--digest-out",
                    str(out_digest),
                    "--output",
                    str(out_html_skipped),
                    "--no-html",
                ]
            )
            self.assertEqual(rc_no_html, 0)
            self.assertTrue(out_digest.is_file())
            self.assertFalse(out_html_skipped.exists())

            # 2) 默认渲染严格剥离 *_raw 字段（projects_raw / project_raw / snippet_raw）
            safe_html = tmp / "safe.html"
            rc_safe = cli_main(
                ["--from-json", str(in_json), "--output", str(safe_html), "--no-png", "--no-open"]
            )
            self.assertEqual(rc_safe, 0)
            safe_text = safe_html.read_text(encoding="utf-8")
            self.assertNotIn("top-secret-repo", safe_text)
            self.assertNotIn("排查权限边界问题", safe_text)

            # 3) --include-raw 显式保留 *_raw 字段
            raw_html = tmp / "raw.html"
            rc_raw = cli_main(
                [
                    "--from-json",
                    str(in_json),
                    "--output",
                    str(raw_html),
                    "--include-raw",
                    "--no-png",
                    "--no-open",
                ]
            )
            self.assertEqual(rc_raw, 0)
            raw_text = raw_html.read_text(encoding="utf-8")
            self.assertIn("top-secret-repo", raw_text)
            self.assertIn("排查权限边界问题", raw_text)

    def test_cli_error_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            bad_json = tmp / "bad.json"
            bad_json.write_text("{broken", encoding="utf-8")
            list_json = tmp / "list.json"
            list_json.write_text("[]", encoding="utf-8")

            self.assertEqual(cli_main(["--from-json", str(tmp / "missing.json"), "--no-html"]), 1)
            self.assertEqual(cli_main(["--from-json", str(bad_json), "--no-html"]), 1)
            self.assertEqual(cli_main(["--from-json", str(list_json), "--no-html"]), 1)

    def test_fun_stats_radar_achievements_and_milestones(self) -> None:
        sessions = [
            SessionRecord(
                session_id="s-fun-1",
                source="codex",
                source_label="Codex CLI",
                started_at="2026-11-11T03:20:00",
                ended_at="2026-11-11T03:45:00",
                model_raw="gpt-5-codex",
                model_family="Codex/GPT",
                input_tokens=12_000_000,
                output_tokens=2_000_000,
                tool_calls=6000,
                messages=[
                    MessageRecord(
                        role="user",
                        text="请帮我排查这个性能瓶颈？谢谢！",
                        timestamp="2026-11-11T03:20:00",
                    ),
                    MessageRecord(
                        role="assistant",
                        text="已定位问题并给出优化方案" * 30,
                        timestamp="2026-11-11T03:22:00",
                    ),
                ],
            )
        ]
        report = analyze_sessions(sessions, year=2026)
        fs = report.fun_stats
        self.assertEqual(len(fs["weekday_turns"]), 7)
        self.assertEqual(len(fs["radar"]), 5)
        self.assertGreaterEqual(fs["question_count"], 1)
        self.assertGreaterEqual(fs["exclamation_count"], 1)
        self.assertGreater(fs["coffee_cups"], 0)
        self.assertIn("level", fs["tier"])
        self.assertIn("title_en", fs["tier"])
        ach_titles = [a["title"] for a in fs["achievements"]]
        self.assertIn("最晚记录", ach_titles)
        # 6000 次工具调用对应「高频工具」，未达 10000 不应虚颁「重度工具」
        self.assertIn("高频工具", ach_titles)
        self.assertNotIn("重度工具", ach_titles)
        # 礼貌词样本不足 5 次不应虚颁「习惯客气」
        self.assertNotIn("习惯客气", ach_titles)

        # 验证 >= 10000 工具调用与 >= 5 礼貌样本正确解锁对应高阶记录
        sessions_high = [
            SessionRecord(
                session_id="s-fun-2",
                source="codex",
                source_label="Codex CLI",
                started_at="2026-11-11T03:20:00",
                model_family="Codex/GPT",
                input_tokens=12_000_000,
                output_tokens=2_000_000,
                tool_calls=12000,
                messages=[
                    MessageRecord(
                        role="user",
                        text="谢谢，请麻烦帮忙看下，辛苦了，拜托 thanks",
                        timestamp="2026-11-11T03:20:00",
                    ),
                ],
            )
        ]
        high_titles = [a["title"] for a in analyze_sessions(sessions_high, year=2026).fun_stats["achievements"]]
        self.assertIn("重度工具", high_titles)
        self.assertIn("习惯客气", high_titles)

        ms_tags = [m["tag"] for m in report.milestones]
        self.assertIn("双十一彩蛋", ms_tags)
        breakdown = fs["synergy_breakdown"]
        self.assertEqual(len(breakdown), 5)
        self.assertAlmostEqual(sum(item["weight"] for item in breakdown), 1.0, places=6)
        expected_score = int(round(sum(item["score"] * item["weight"] for item in breakdown)))
        self.assertEqual(fs["synergy_score"], expected_score)
        self.assertTrue(1 <= fs["synergy_score"] <= 99)
        self.assertEqual(fs["holiday_egg"]["name"], "双十一")
        digest = build_llm_digest(sessions, report)
        self.assertEqual(digest["fun_summary"]["synergy_score"], fs["synergy_score"])
        self.assertEqual(len(digest["fun_summary"]["synergy_breakdown"]), 5)
        self.assertEqual(digest["fun_summary"]["holiday_egg"]["name"], "双十一")
        self.assertGreaterEqual(len(digest["fun_summary"]["achievements"]), 1)
        empty_report = analyze_sessions([], year=2026)
        self.assertEqual(empty_report.fun_stats["synergy_score"], 0)

    def test_submodel_pricing_and_cache_savings(self) -> None:
        sessions = [
            SessionRecord(
                session_id="opus-1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-04-01T10:00:00",
                model_raw="claude-opus-4-1-20260101",
                model_family="Claude",
                input_tokens=2_000_000,
                cached_input_tokens=1_000_000,
                output_tokens=100_000,
                messages=[
                    MessageRecord(role="user", text="分析架构", timestamp="2026-04-01T10:00:00"),
                    MessageRecord(role="assistant", text="完成。", timestamp="2026-04-01T10:00:10"),
                ],
            ),
            SessionRecord(
                session_id="flash-1",
                source="gemini_cli",
                source_label="Gemini CLI",
                started_at="2026-04-02T11:00:00",
                model_raw="gemini-2.5-flash",
                model_family="Gemini",
                input_tokens=2_000_000,
                cached_input_tokens=0,
                output_tokens=1_000_000,
                messages=[
                    MessageRecord(role="user", text="总结日志", timestamp="2026-04-02T11:00:00"),
                    MessageRecord(role="assistant", text="好的。", timestamp="2026-04-02T11:00:05"),
                ],
            ),
            SessionRecord(
                session_id="r1-1",
                source="deepseek_harness",
                source_label="DeepSeek Harness",
                started_at="2026-04-03T12:00:00",
                model_raw="deepseek-reasoner",
                model_family="DeepSeek",
                input_tokens=1_000_000,
                cached_input_tokens=0,
                output_tokens=1_000_000,
                messages=[
                    MessageRecord(role="user", text="推导公式", timestamp="2026-04-03T12:00:00"),
                    MessageRecord(role="assistant", text="推导如下。", timestamp="2026-04-03T12:00:05"),
                ],
            ),
        ]
        report = analyze_sessions(sessions, year=2026)
        # Opus: 1M * 15 + 1M * 1.5 + 0.1M * 75 = 24.00; cache saved = 1M * 13.5 = 13.50
        # Flash: 2M * 0.15 + 1M * 0.60 = 0.90
        # DeepSeek R1: 1M * 0.55 + 1M * 2.19 = 2.74
        self.assertAlmostEqual(report.overview["estimated_cost_usd"], 27.64, places=2)
        self.assertAlmostEqual(report.fun_stats["cache_saved_usd"], 13.50, places=2)
        self.assertAlmostEqual(report.fun_stats["cache_hit_pct"], 20.0, places=1)
        digest = build_llm_digest(sessions, report)
        self.assertAlmostEqual(digest["fun_summary"]["cache_saved_usd"], 13.50, places=2)
        self.assertAlmostEqual(digest["fun_summary"]["cache_hit_pct"], 20.0, places=1)
        self.assertEqual(report.fun_stats["model_journey"], [{"from": "2026-04", "to": "2026-04", "model": "Claude", "months": 1}])
        self.assertGreater(report.fun_stats["avg_daily_turns"], 0.0)

    def test_model_journey_cache_achievement_and_thousand_separator(self) -> None:
        sessions = [
            SessionRecord(
                session_id="mj-1",
                source="claude_code",
                source_label="Claude Code",
                started_at="2026-02-10T01:30:00",
                model_raw="claude-opus-4-6",
                model_family="Claude",
                input_tokens=5_000_000,
                cached_input_tokens=4_000_000,
                output_tokens=200_000,
                messages=[
                    MessageRecord(role="user", text="不对 重来 错了 " * 5, timestamp="2026-02-10T01:30:00"),
                    MessageRecord(role="assistant", text="已按要求重写核心模块。" * 120, timestamp="2026-02-10T01:31:00"),
                ],
            ),
            SessionRecord(
                session_id="mj-2",
                source="codex",
                source_label="Codex CLI",
                started_at="2026-07-10T02:10:00",
                model_raw="gpt-5.4-codex",
                model_family="Codex/GPT",
                input_tokens=4_000_000,
                cached_input_tokens=3_000_000,
                output_tokens=200_000,
                messages=[
                    MessageRecord(role="user", text="还是不行 重写", timestamp="2026-07-10T02:10:00"),
                    MessageRecord(role="assistant", text="已修复边界问题。" * 100, timestamp="2026-07-10T02:11:00"),
                ],
            ),
            SessionRecord(
                session_id="mj-3",
                source="antigravity",
                source_label="Antigravity",
                started_at="2026-11-11T03:05:00",
                model_raw="gemini-2.5-pro",
                model_family="Gemini",
                input_tokens=2_000_000,
                cached_input_tokens=1_200_000,
                output_tokens=200_000,
                messages=[
                    MessageRecord(role="user", text="继续优化性能", timestamp="2026-11-11T03:05:00"),
                    MessageRecord(role="assistant", text="性能优化完成。" * 100, timestamp="2026-11-11T03:06:00"),
                ],
            ),
        ]
        report = analyze_sessions(sessions, year=2026)
        fs = report.fun_stats
        self.assertEqual([p["model"] for p in fs["model_journey"]], ["Claude", "Codex/GPT", "Gemini"])
        self.assertGreater(fs["a4_pages"], 0)
        self.assertAlmostEqual(fs["avg_daily_turns"], 1.0, places=1)
        ach_map = {a["title"]: a["proof"] for a in fs["achievements"]}
        self.assertIn("缓存省钱", ach_map)
        self.assertIn("省了 $", ach_map["缓存省钱"])
        self.assertIn("缓存命中", report.ai_commentary["share_copy"])

    def test_merge_reports_multi_device_and_streak_recalc(self) -> None:
        from ai_year_report.analytics import merge_reports

        dev_a = analyze_sessions(
            [
                SessionRecord(
                    session_id="a1",
                    source="claude_code",
                    source_label="Claude Code",
                    started_at="2026-05-01T10:00:00",
                    model_raw="claude-sonnet-4",
                    model_family="Claude",
                    project_raw="/Users/alice/work-app",
                    input_tokens=1_000_000,
                    cached_input_tokens=500_000,
                    output_tokens=200_000,
                    tool_calls=8,
                    messages=[
                        MessageRecord(role="user", text="请帮忙优化 Python 性能", timestamp="2026-05-01T10:00:00"),
                        MessageRecord(role="assistant", text="已优化。", timestamp="2026-05-01T10:00:08"),
                    ],
                ),
                SessionRecord(
                    session_id="a2",
                    source="claude_code",
                    source_label="Claude Code",
                    started_at="2026-05-02T23:30:00",
                    model_raw="claude-sonnet-4",
                    model_family="Claude",
                    input_tokens=500_000,
                    output_tokens=100_000,
                    tool_calls=4,
                    messages=[
                        MessageRecord(role="user", text="谢谢，再跑下测试", timestamp="2026-05-02T23:30:00"),
                        MessageRecord(role="assistant", text="全部通过。", timestamp="2026-05-02T23:30:05"),
                    ],
                ),
            ],
            year=2026,
        ).to_dict()

        dev_b = analyze_sessions(
            [
                SessionRecord(
                    session_id="b1",
                    source="codex",
                    source_label="Codex CLI",
                    started_at="2026-05-03T02:45:00",
                    model_raw="gpt-5-codex",
                    model_family="Codex/GPT",
                    project_raw="/Users/alice/home-lab",
                    input_tokens=2_000_000,
                    cached_input_tokens=1_000_000,
                    output_tokens=300_000,
                    tool_calls=15,
                    messages=[
                        MessageRecord(role="user", text="重构 Python 模块", timestamp="2026-05-03T02:45:00"),
                        MessageRecord(role="user", text="不错，继续补单测", timestamp="2026-05-03T02:50:00"),
                        MessageRecord(role="assistant", text="已补全。", timestamp="2026-05-03T02:51:00"),
                    ],
                ),
                SessionRecord(
                    session_id="b2",
                    source="codex",
                    source_label="Codex CLI",
                    started_at="2026-05-04T14:00:00",
                    model_raw="gpt-5-codex",
                    model_family="Codex/GPT",
                    input_tokens=500_000,
                    output_tokens=100_000,
                    tool_calls=3,
                    messages=[
                        MessageRecord(role="user", text="写发布脚本", timestamp="2026-05-04T14:00:00"),
                        MessageRecord(role="assistant", text="完成。", timestamp="2026-05-04T14:00:05"),
                    ],
                ),
            ],
            year=2026,
        ).to_dict()

        merged = merge_reports([dev_a, dev_b])
        self.assertEqual(merged["meta"]["merged_reports"], 2)
        self.assertEqual(merged["overview"]["total_sessions"], 4)
        self.assertEqual(merged["overview"]["total_turns"], 5)
        self.assertEqual(merged["overview"]["active_days"], 4)
        self.assertEqual(merged["overview"]["longest_streak"], 4)
        self.assertEqual(merged["overview"]["tool_calls"], 30)
        self.assertEqual(merged["late_night"]["latest_moment"]["time"], "02:50")
        self.assertEqual(merged["late_night"]["longest_session"]["turns"], 2)
        self.assertGreater(merged["fun_stats"]["cache_saved_usd"], 0.0)
        self.assertGreater(merged["fun_stats"]["synergy_score"], 0)
        self.assertEqual(len(merged["models"]), 2)
        self.assertEqual(len(merged["sources"]), 2)

        dev_other_year = analyze_sessions([], year=2025).to_dict()
        with self.assertRaises(ValueError):
            merge_reports([dev_a, dev_other_year])

    def test_cli_doctor_merge_and_signature(self) -> None:
        import io
        from contextlib import redirect_stdout
        from unittest import mock

        from ai_year_report import cli

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            r1 = tmp / "r1.json"
            r2 = tmp / "r2.json"
            out_html = tmp / "merged.html"

            rep1 = analyze_sessions(
                [
                    SessionRecord(
                        session_id="m1",
                        source="claude_code",
                        source_label="Claude Code",
                        started_at="2026-06-01T09:00:00",
                        model_family="Claude",
                        input_tokens=100_000,
                        output_tokens=50_000,
                        messages=[MessageRecord(role="user", text="写测试", timestamp="2026-06-01T09:00:00")],
                    )
                ],
                year=2026,
            ).to_dict()
            rep2 = analyze_sessions(
                [
                    SessionRecord(
                        session_id="m2",
                        source="codex",
                        source_label="Codex CLI",
                        started_at="2026-06-02T09:00:00",
                        model_family="Codex/GPT",
                        input_tokens=200_000,
                        output_tokens=50_000,
                        messages=[MessageRecord(role="user", text="跑测试", timestamp="2026-06-02T09:00:00")],
                    )
                ],
                year=2026,
            ).to_dict()
            r1.write_text(json.dumps(rep1, ensure_ascii=False), encoding="utf-8")
            r2.write_text(json.dumps(rep2, ensure_ascii=False), encoding="utf-8")

            # 1) --merge + --signature 端到端渲染
            rc = cli.main(
                [
                    "--merge", str(r1), str(r2),
                    "--signature", "  @dev_alice  ",
                    "--output", str(out_html),
                    "--no-png", "--no-open",
                ]
            )
            self.assertEqual(rc, 0)
            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn("@dev_alice", html_text)
            self.assertIn('"merged_reports":2', html_text)

            # 2) --from-json 与 --merge 互斥报错
            rc_err = cli.main(["--from-json", str(r1), "--merge", str(r2), "--no-html"])
            self.assertEqual(rc_err, 1)

            # 3) --doctor 诊断模式
            fake_diag = {
                "year": 2026,
                "items": [
                    {
                        "source": "claude_code",
                        "status": "ok",
                        "files_scanned": 5,
                        "sessions": 3,
                        "turns": 12,
                        "estimated_tokens": 50000,
                        "sub_sources": ["Claude Code"],
                        "warnings": [],
                    }
                ],
                "totals": {"files_scanned": 5, "sessions": 3, "turns": 12, "estimated_tokens": 50000},
                "warnings": [],
            }
            buf = io.StringIO()
            with mock.patch("ai_year_report.adapters.inspect_sources", return_value=fake_diag):
                with redirect_stdout(buf):
                    rc_doc = cli.main(["--doctor", "--year", "2026", "--sources", "claude_code"])
            self.assertEqual(rc_doc, 0)
            out_doc = buf.getvalue()
            self.assertIn("本地数据源体检", out_doc)
            self.assertIn("claude_code", out_doc)
            self.assertIn("5.0 万", out_doc)


if __name__ == "__main__":
    unittest.main()
