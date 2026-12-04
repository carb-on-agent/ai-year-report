"""数据源适配器层单元测试（使用临时目录构造 mock 数据，不依赖本机真实日志）。"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from ai_year_report.adapters import (
    aider, amp, continue_dev, copilot_chat, copilot_cli, goose, lm_studio, pi_agent, qwen_code, trae, zed,
    antigravity,
    claude_code,
    cline_family,
    codex,
    collect_sessions,
    cursor,
    deepseek_harness,
    exports,
    gemini_cli,
    kiro,
    opencode,
)


class TestClaudeCodeAdapter(unittest.TestCase):
    def test_parse_stream_dedup_tool_and_year_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            proj_dir = root / "-Users-dev-awesome-app"
            proj_dir.mkdir(parents=True)

            # 非对话 journal.jsonl 应被自动忽略
            (proj_dir / "journal.jsonl").write_text(
                json.dumps({"type": "launched"}) + "\n", encoding="utf-8"
            )

            # 2026 年正常会话 + 损坏行 + 流式分片 token 去重 + tool_result
            lines_2026 = [
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "cc-2026-1",
                        "cwd": "/Users/dev/awesome-app",
                        "timestamp": "2026-06-15T10:00:00Z",
                        "message": {"role": "user", "content": "帮我重构适配器"},
                    }
                ),
                "{bad json line",
                json.dumps(
                    {
                        "type": "assistant",
                        "sessionId": "cc-2026-1",
                        "timestamp": "2026-06-15T10:00:05Z",
                        "message": {
                            "id": "msg_1",
                            "model": "claude-sonnet-4-5",
                            "content": [
                                {"type": "text", "text": "好的，先看代码。"},
                                {"type": "tool_use", "name": "read_file"},
                            ],
                            "usage": {
                                "input_tokens": 1000,
                                "cache_creation_input_tokens": 200,
                                "cache_read_input_tokens": 3000,
                                "output_tokens": 50,
                            },
                        },
                    }
                ),
                # 同一 msg_1 的后续流式块：不应重复累加 input_tokens，仅增量增加 output_tokens
                json.dumps(
                    {
                        "type": "assistant",
                        "sessionId": "cc-2026-1",
                        "timestamp": "2026-06-15T10:00:08Z",
                        "message": {
                            "id": "msg_1",
                            "model": "claude-sonnet-4-5",
                            "content": [{"type": "text", "text": "已完成检查。"}],
                            "usage": {
                                "input_tokens": 1000,
                                "cache_creation_input_tokens": 200,
                                "cache_read_input_tokens": 3000,
                                "output_tokens": 120,
                            },
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "cc-2026-1",
                        "timestamp": "2026-06-15T10:00:10Z",
                        "message": {
                            "role": "user",
                            "content": [{"type": "tool_result", "content": "ok"}],
                        },
                    }
                ),
            ]
            (proj_dir / "session_2026.jsonl").write_text(
                "\n".join(lines_2026) + "\n", encoding="utf-8"
            )

            # 2025 年会话应被过滤（选月中日期避免跨时区落在 2026）
            (proj_dir / "session_2025.jsonl").write_text(
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "cc-2025-1",
                        "cwd": "/Users/dev/old-app",
                        "timestamp": "2025-12-15T12:00:00Z",
                        "message": {"role": "user", "content": "去年的对话"},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            sessions, scanned, warnings = claude_code.collect_sessions(
                year=2026, base_dirs=[root]
            )
            self.assertEqual(scanned, 2)
            self.assertEqual(len(sessions), 1)
            self.assertTrue(any("损坏 JSON" in w for w in warnings))

            s = sessions[0]
            self.assertEqual(s.session_id, "cc-2026-1")
            self.assertEqual(s.source, "claude_code")
            self.assertEqual(s.source_label, "Claude Code")
            self.assertEqual(s.model_family, "Claude")
            self.assertEqual(s.project_raw, "awesome-app")
            self.assertEqual(s.input_tokens, 4200)
            self.assertEqual(s.cached_input_tokens, 3000)
            self.assertEqual(s.output_tokens, 120)
            self.assertEqual(s.tool_calls, 1)
            self.assertEqual(s.started_at, "2026-06-15T10:00:00Z")
            self.assertEqual(s.ended_at, "2026-06-15T10:00:10Z")

    def test_dedup_duplicate_sessions_and_preserve_subagent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            proj = root / "-Users-dev-proj"
            sub = proj / "subagents"
            sub.mkdir(parents=True)

            base_line = json.dumps(
                {
                    "type": "user",
                    "sessionId": "dup-1",
                    "timestamp": "2026-07-01T10:00:00Z",
                    "message": {"role": "user", "content": "主会话提问"},
                }
            )
            asst_line = json.dumps(
                {
                    "type": "assistant",
                    "sessionId": "dup-1",
                    "timestamp": "2026-07-01T10:00:05Z",
                    "message": {
                        "id": "m1",
                        "model": "claude-sonnet-4-5",
                        "content": [{"type": "text", "text": "完成"}],
                        "usage": {"input_tokens": 500, "output_tokens": 100},
                    },
                }
            )
            (proj / "copy_a.jsonl").write_text(base_line + "\n", encoding="utf-8")
            (proj / "copy_b.jsonl").write_text(base_line + "\n" + asst_line + "\n", encoding="utf-8")
            (sub / "agent-1.jsonl").write_text(base_line + "\n" + asst_line + "\n", encoding="utf-8")

            sessions, _, _ = claude_code.collect_sessions(year=2026, base_dirs=[root])
            by_id = {s.session_id: s for s in sessions}
            # 主会话两份副本去重保留更完整的一份，同时保留子代理会话
            self.assertEqual(len(sessions), 2)
            self.assertEqual(by_id["dup-1"].input_tokens, 500)
            self.assertIn("dup-1::subagent::agent-1", by_id)


class TestCodexAdapter(unittest.TestCase):
    def test_parse_codex_session_and_token_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sessions" / "2026" / "05"
            root.mkdir(parents=True)

            lines = [
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:00Z",
                        "type": "session_meta",
                        "payload": {
                            "id": "cx-sess-1",
                            "cwd": "/Users/dev/codex-proj",
                            "timestamp": "2026-05-01T08:00:00Z",
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:01Z",
                        "type": "turn_context",
                        "payload": {"model": "gpt-5.4-codex", "cwd": "/Users/dev/codex-proj"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:02Z",
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "role": "developer",
                            "content": [{"type": "input_text", "text": "system prompt"}],
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:03Z",
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [
                                {"type": "input_text", "text": "<environment_context>ignored</environment_context>"},
                                {"type": "input_text", "text": "请修复单元测试"},
                            ],
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:04Z",
                        "type": "response_item",
                        "payload": {"type": "function_call", "name": "shell"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:05Z",
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "已修复并通过测试。"}],
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:06Z",
                        "type": "token_usage_record",
                        "payload": {
                            "usage": {
                                "input_tokens": 5000,
                                "cached_input_tokens": 3500,
                                "output_tokens": 300,
                            }
                        },
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:06Z",
                        "type": "event_msg",
                        "payload": {
                            "type": "token_count",
                            "info": {
                                "total_token_usage": {
                                    "input_tokens": 5000,
                                    "cached_input_tokens": 3500,
                                    "output_tokens": 300,
                                },
                                "last_token_usage": {
                                    "input_tokens": 5000,
                                    "cached_input_tokens": 3500,
                                    "output_tokens": 300,
                                },
                            },
                        },
                    }
                ),
                # 第二轮累计 token_count，验证取最大值而非逐轮累加，同时保留完整输入与缓存字段
                json.dumps(
                    {
                        "timestamp": "2026-05-01T08:00:10Z",
                        "type": "event_msg",
                        "payload": {
                            "type": "token_count",
                            "info": {
                                "total_token_usage": {
                                    "input_tokens": 12000,
                                    "cached_input_tokens": 9000,
                                    "output_tokens": 500,
                                },
                                "last_token_usage": {
                                    "input_tokens": 7000,
                                    "cached_input_tokens": 5500,
                                    "output_tokens": 200,
                                },
                            },
                        },
                    }
                ),
            ]
            (root / "rollout-1.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

            sessions, scanned, warnings = codex.collect_sessions(
                year=2026, base_dirs=[Path(tmp) / "sessions"]
            )
            self.assertEqual(scanned, 1)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 1)

            s = sessions[0]
            self.assertEqual(s.session_id, "cx-sess-1")
            self.assertEqual(s.source, "codex")
            self.assertEqual(s.model_raw, "gpt-5.4-codex")
            self.assertEqual(s.model_family, "Codex/GPT")
            self.assertEqual(s.project_raw, "codex-proj")
            self.assertEqual(s.input_tokens, 12000)
            self.assertEqual(s.cached_input_tokens, 9000)
            self.assertEqual(s.output_tokens, 500)
            self.assertEqual(s.tool_calls, 1)
            self.assertEqual(len(s.messages), 2)
            self.assertEqual(s.messages[0].text, "请修复单元测试")

            # 年份不匹配应返回空
            sessions_other, _, _ = codex.collect_sessions(
                year=2025, base_dirs=[Path(tmp) / "sessions"]
            )
            self.assertEqual(sessions_other, [])

    def test_parse_codex_zst_and_missing_zstd_warning(self) -> None:
        import shutil
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "archived_sessions"
            root.mkdir()
            raw_jsonl = "\n".join(
                [
                    json.dumps(
                        {
                            "timestamp": "2026-10-13T10:00:00Z",
                            "type": "session_meta",
                            "payload": {"id": "cx-zst-1", "cwd": "/Users/dev/zst-proj"},
                        }
                    ),
                    json.dumps(
                        {
                            "timestamp": "2026-10-13T10:00:01Z",
                            "type": "response_item",
                            "payload": {
                                "type": "message",
                                "role": "user",
                                "content": [{"type": "input_text", "text": "帮我检查压缩日志"}],
                            },
                        }
                    ),
                    json.dumps(
                        {
                            "timestamp": "2026-10-13T10:00:02Z",
                            "type": "event_msg",
                            "payload": {
                                "type": "token_count",
                                "info": {
                                    "total_token_usage": {
                                        "input_tokens": 50000,
                                        "cached_input_tokens": 45000,
                                        "output_tokens": 800,
                                    }
                                },
                            },
                        }
                    ),
                ]
            )
            zst_path = root / "rollout-2026-10-13T10-00-00-cx-zst-1.jsonl.zst"
            zstd_bin = shutil.which("zstd")
            if zstd_bin:
                subprocess.run(
                    [zstd_bin, "-q", "-o", str(zst_path)],
                    input=raw_jsonl.encode("utf-8"),
                    check=True,
                )
                sessions, scanned, warnings = codex.collect_sessions(year=2026, base_dirs=[root])
                self.assertEqual(scanned, 1)
                self.assertEqual(warnings, [])
                self.assertEqual(len(sessions), 1)
                self.assertEqual(sessions[0].input_tokens, 50000)
                self.assertEqual(sessions[0].cached_input_tokens, 45000)
                self.assertEqual(sessions[0].output_tokens, 800)
            else:
                zst_path.write_bytes(b"placeholder")

            # 无解压工具时应汇总输出单条明确警告，不静默吞掉
            with mock.patch.object(codex.shutil, "which", return_value=None):
                with mock.patch.dict("sys.modules", {"compression": None, "compression.zstd": None, "zstandard": None}):
                    sessions_miss, _, warns_miss = codex.collect_sessions(year=2026, base_dirs=[root])
            self.assertEqual(sessions_miss, [])
            self.assertTrue(any(".jsonl.zst" in w for w in warns_miss))


class TestAntigravityAdapter(unittest.TestCase):
    def test_parse_transcript_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            log_dir = brain / "conv-uuid-123" / ".system_generated" / "logs"
            log_dir.mkdir(parents=True)

            lines = [
                json.dumps(
                    {
                        "step_index": 0,
                        "type": "USER_INPUT",
                        "created_at": "2026-08-20T14:00:00Z",
                        "content": (
                            "<ADDITIONAL_METADATA>meta</ADDITIONAL_METADATA>\n"
                            "<USER_SETTINGS_CHANGE>cfg</USER_SETTINGS_CHANGE>\n"
                            "<USER_REQUEST>分析年度报告架构</USER_REQUEST>"
                        ),
                    }
                ),
                # 纯系统消息 USER_INPUT 剥离后为空，不应计为 user 消息
                json.dumps(
                    {
                        "step_index": 1,
                        "type": "USER_INPUT",
                        "created_at": "2026-08-20T14:00:05Z",
                        "content": (
                            "The following is a <SYSTEM_MESSAGE> not actually sent by the user.\n"
                            "<SYSTEM_MESSAGE>[swarm] new board message #1</SYSTEM_MESSAGE>"
                        ),
                    }
                ),
                json.dumps(
                    {
                        "step_index": 2,
                        "type": "PLANNER_RESPONSE",
                        "created_at": "2026-08-20T14:00:10Z",
                        "model": "gemini-3-pro",
                        "input_tokens": 8000,
                        "cache_read_tokens": 20000,
                        "output_tokens": 600,
                        "content": "已整理三层架构方案。",
                        "tool_calls": [{"name": "read_file"}, {"name": "write_file"}],
                    }
                ),
            ]
            (log_dir / "transcript.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

            sessions, scanned, warnings = antigravity.collect_sessions(
                year=2026, base_dirs=[brain]
            )
            self.assertEqual(scanned, 1)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 1)

            s = sessions[0]
            self.assertEqual(s.session_id, "conv-uuid-123")
            self.assertEqual(s.source, "antigravity")
            self.assertEqual(s.model_family, "Gemini")
            self.assertEqual(s.input_tokens, 28000)
            self.assertEqual(s.cached_input_tokens, 20000)
            self.assertEqual(s.output_tokens, 600)
            self.assertEqual(s.tool_calls, 2)
            self.assertEqual(len(s.messages), 2)
            self.assertEqual(s.messages[0].text, "分析年度报告架构")


class TestCursorAdapter(unittest.TestCase):
    def test_parse_sqlite_and_graceful_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws_dir = Path(tmp) / "ws1"
            ws_dir.mkdir()
            (ws_dir / "workspace.json").write_text(
                json.dumps({"folder": "file:///Users/dev/cursor-proj"}), encoding="utf-8"
            )
            db_path = ws_dir / "state.vscdb"
            conn = sqlite3.connect(str(db_path))
            conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value TEXT)")

            composer_payload = {
                "allComposers": [
                    {
                        "composerId": "comp-1",
                        "createdAt": 1770000000000,  # 2026-02-02T02:40:00Z
                        "modelConfig": {"modelName": "claude-3.7-sonnet"},
                        "conversation": [
                            {"type": 1, "text": "写一个快排", "createdAt": "2026-02-02T02:40:00Z"},
                            {
                                "type": 2,
                                "text": "这是快排实现",
                                "createdAt": "2026-02-02T02:40:05Z",
                                "tokenCount": {"inputTokens": 400, "outputTokens": 150},
                            },
                        ],
                    }
                ]
            }
            conn.execute(
                "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
                ("composer.composerData", json.dumps(composer_payload)),
            )

            # cursorDiskKV 中再放一个 2026 composer + bubble
            conn.execute(
                "INSERT INTO cursorDiskKV (key, value) VALUES (?, ?)",
                (
                    "composerData:comp-2",
                    json.dumps({"composerId": "comp-2", "createdAt": "2026-03-10T12:00:00Z"}),
                ),
            )
            conn.execute(
                "INSERT INTO cursorDiskKV (key, value) VALUES (?, ?)",
                (
                    "bubbleId:comp-2:b1",
                    json.dumps({"type": 1, "text": "检查 SQL 查询", "createdAt": "2026-03-10T12:00:01Z"}),
                ),
            )
            conn.commit()
            conn.close()

            # 构造一个缺表的 SQLite，验证平滑跳过并产出 warning
            bad_db = Path(tmp) / "empty.vscdb"
            c2 = sqlite3.connect(str(bad_db))
            c2.execute("CREATE TABLE OtherTable (id INT)")
            c2.commit()
            c2.close()

            missing_db = Path(tmp) / "nonexistent.vscdb"

            sessions, scanned, warnings = cursor.collect_sessions(
                year=2026, db_paths=[db_path, bad_db, missing_db]
            )
            self.assertEqual(scanned, 3)
            self.assertEqual(len(sessions), 2)
            self.assertGreaterEqual(len(warnings), 2)

            by_id = {s.session_id: s for s in sessions}
            self.assertIn("cursor-comp-1", by_id)
            self.assertEqual(by_id["cursor-comp-1"].model_family, "Claude")
            self.assertEqual(by_id["cursor-comp-1"].project_raw, "cursor-proj")
            self.assertEqual(by_id["cursor-comp-1"].input_tokens, 400)
            self.assertEqual(by_id["cursor-comp-1"].output_tokens, 150)
            self.assertIn("cursor-comp-2", by_id)

    def test_prompts_not_double_counted_when_composer_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "state.vscdb"
            conn = sqlite3.connect(str(db_path))
            conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
            composer_payload = {
                "allComposers": [
                    {
                        "composerId": "c1",
                        "createdAt": "2026-04-01T10:00:00Z",
                        "conversation": [
                            {"type": 1, "text": "写单测", "createdAt": "2026-04-01T10:00:00Z"}
                        ],
                    }
                ]
            }
            conn.execute(
                "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
                ("composer.composerData", json.dumps(composer_payload)),
            )
            conn.execute(
                "INSERT INTO ItemTable (key, value) VALUES (?, ?)",
                ("aiService.prompts", json.dumps([{"text": "写单测", "timestamp": "2026-04-01T10:00:00Z"}])),
            )
            conn.commit()
            conn.close()

            sessions, _, _ = cursor.collect_sessions(year=2026, db_paths=[db_path])
            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0].session_id, "cursor-c1")


class TestExportsAndUnifiedCollector(unittest.TestCase):
    def test_chatgpt_cherry_chatbox_and_collect_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1) ChatGPT conversations.json
            chatgpt_file = Path(tmp) / "conversations.json"
            chatgpt_data = [
                {
                    "id": "gpt-conv-1",
                    "create_time": 1775000000.0,  # 2026-03-31T23:33:20Z
                    "default_model_slug": "gpt-4o",
                    "mapping": {
                        "n1": {
                            "message": {
                                "author": {"role": "user"},
                                "create_time": 1775000000.0,
                                "content": {"parts": ["帮我润色论文摘要"]},
                            }
                        },
                        "n2": {
                            "message": {
                                "author": {"role": "assistant"},
                                "create_time": 1775000010.0,
                                "metadata": {"model_slug": "gpt-4o"},
                                "content": {"parts": ["以下是润色后的版本。"]},
                            }
                        },
                    },
                },
                {
                    "id": "gpt-conv-old",
                    "create_time": 1704067200.0,  # 2024-01-01
                    "mapping": {
                        "n1": {
                            "message": {
                                "author": {"role": "user"},
                                "create_time": 1704067200.0,
                                "content": {"parts": ["旧年份对话"]},
                            }
                        }
                    },
                },
            ]
            chatgpt_file.write_text(json.dumps(chatgpt_data), encoding="utf-8")

            # 2) Cherry Studio export
            cherry_file = Path(tmp) / "cherry.json"
            cherry_data = {
                "indexedDB": {
                    "topics": [
                        {
                            "id": "topic-1",
                            "createdAt": "2026-04-12T09:00:00Z",
                            "messages": [
                                {
                                    "role": "user",
                                    "content": "对比 DeepSeek R1 与 Qwen",
                                    "createdAt": "2026-04-12T09:00:00Z",
                                },
                                {
                                    "role": "assistant",
                                    "content": "两者各有侧重。",
                                    "createdAt": "2026-04-12T09:00:05Z",
                                    "model": {"id": "deepseek-r1"},
                                    "usage": {"prompt_tokens": 300, "completion_tokens": 120},
                                },
                            ],
                        }
                    ]
                }
            }
            cherry_file.write_text(json.dumps(cherry_data), encoding="utf-8")

            # 3) Chatbox export
            chatbox_file = Path(tmp) / "chatbox.json"
            chatbox_data = {
                "chat-sessions": [
                    {
                        "id": "cb-1",
                        "messages": [
                            {
                                "role": "user",
                                "content": "解释事件循环",
                                "timestamp": "2026-09-01T20:00:00Z",
                            },
                            {
                                "role": "assistant",
                                "content": "事件循环负责调度异步回调。",
                                "timestamp": "2026-09-01T20:00:03Z",
                                "model": "qwen-max",
                                "tokenCount": 88,
                            },
                        ],
                    }
                ]
            }
            chatbox_file.write_text(json.dumps(chatbox_data), encoding="utf-8")

            # 4) 无效文件与缺失文件
            unknown_file = Path(tmp) / "unknown.json"
            unknown_file.write_text(json.dumps({"hello": "world"}), encoding="utf-8")
            missing_file = Path(tmp) / "missing.json"

            sessions, scanned, warnings = exports.collect_sessions(
                year=2026,
                extra_files=[
                    str(chatgpt_file),
                    str(cherry_file),
                    str(chatbox_file),
                    str(unknown_file),
                    str(missing_file),
                ],
            )
            self.assertEqual(scanned, 5)
            self.assertEqual(len(sessions), 3)
            self.assertEqual(len(warnings), 2)

            by_id = {s.session_id: s for s in sessions}
            self.assertEqual(by_id["chatgpt-gpt-conv-1"].model_family, "Codex/GPT")
            self.assertEqual(by_id["cherry_studio-topic-1"].source, "cherry_studio")
            self.assertEqual(by_id["cherry_studio-topic-1"].model_family, "DeepSeek")
            self.assertEqual(by_id["cherry_studio-topic-1"].input_tokens, 300)
            self.assertEqual(by_id["chatbox-cb-1"].source, "chatbox")
            self.assertEqual(by_id["chatbox-cb-1"].source_label, "Chatbox")
            self.assertEqual(by_id["chatbox-cb-1"].model_family, "Qwen")
            self.assertEqual(by_id["chatbox-cb-1"].output_tokens, 88)

            # 测试统一入口 collect_sessions（mock 掉本机目录，仅测 sources=[] + extra_files + 未知 source）
            with mock.patch.object(claude_code, "collect_sessions", return_value=([], 0, [])):
                all_sessions, meta = collect_sessions(
                    year=2026,
                    sources=["claude_code", "unknown_client"],
                    extra_files=[str(chatgpt_file)],
                )
            self.assertEqual(len(all_sessions), 1)
            self.assertEqual(meta["sources_found"], ["chatgpt_export"])
            self.assertEqual(meta["total_files_scanned"], 1)
            self.assertTrue(any("unknown_client" in w for w in meta["warnings"]))

    def test_zip_claude_deepseek_and_cross_file_dedup(self) -> None:
        import zipfile

        with tempfile.TemporaryDirectory() as tmp:
            # 1) Claude.ai 官方导出打包为 .zip
            claude_zip = Path(tmp) / "claude-export.zip"
            claude_data = [
                {
                    "uuid": "cl-1",
                    "name": "架构评审",
                    "created_at": "2026-06-01T11:00:00Z",
                    "chat_messages": [
                        {"sender": "human", "text": "帮我检查并发边界", "created_at": "2026-06-01T11:00:00Z"},
                        {"sender": "assistant", "text": "建议加锁保护共享状态。", "created_at": "2026-06-01T11:00:05Z"},
                    ],
                }
            ]
            with zipfile.ZipFile(claude_zip, "w") as zf:
                zf.writestr("users.json", json.dumps([{"uuid": "u1"}]))
                zf.writestr("conversations.json", json.dumps(claude_data))

            # 2) DeepSeek 官方导出（含 mapping.fragments）
            deepseek_file = Path(tmp) / "deepseek.json"
            deepseek_data = [
                {
                    "id": "ds-1",
                    "inserted_at": "2026-07-10T15:00:00Z",
                    "mapping": {
                        "1": {
                            "message": {
                                "inserted_at": "2026-07-10T15:00:00Z",
                                "model": "deepseek-reasoner",
                                "fragments": [
                                    {"type": "REQUEST", "content": "推导一下复杂度"},
                                    {"type": "RESPONSE", "content": "时间复杂度为 O(n log n)。"},
                                ],
                            }
                        }
                    },
                }
            ]
            deepseek_file.write_text(json.dumps(deepseek_data), encoding="utf-8")

            # 传入两遍 claude_zip 验证跨文件 session_id 自动去重
            sessions, scanned, warnings = exports.collect_sessions(
                year=2026,
                extra_files=[str(claude_zip), str(claude_zip), str(deepseek_file)],
            )
            self.assertEqual(scanned, 3)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 2)
            by_id = {s.session_id: s for s in sessions}
            self.assertEqual(by_id["claude-web-cl-1"].model_family, "Claude")
            self.assertEqual(by_id["claude-web-cl-1"].source_label, "Claude Web")
            self.assertEqual(by_id["deepseek-ds-1"].model_family, "DeepSeek")
            self.assertEqual(by_id["deepseek-ds-1"].source_label, "DeepSeek")


class TestOpenCodeAdapter(unittest.TestCase):
    def test_parse_sqlite_and_legacy_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "opencode"
            root.mkdir()
            db_path = root / "opencode.db"
            conn = sqlite3.connect(str(db_path))
            conn.execute(
                "CREATE TABLE session (id TEXT PRIMARY KEY, directory TEXT, time_created INTEGER, time_updated INTEGER, model TEXT, tokens_input INTEGER, tokens_output INTEGER)"
            )
            conn.execute(
                "CREATE TABLE message (id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, data TEXT)"
            )
            conn.execute(
                "CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, data TEXT)"
            )
            conn.execute(
                "INSERT INTO session VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("ses_1", "/Users/dev/oc-app", 1775000000000, 1775000060000, '{"id":"claude-sonnet-4-5"}', 0, 0),
            )
            conn.execute(
                "INSERT INTO message VALUES (?, ?, ?, ?)",
                ("m1", "ses_1", 1775000000000, json.dumps({"role": "user", "time": {"created": 1775000000000}})),
            )
            conn.execute(
                "INSERT INTO message VALUES (?, ?, ?, ?)",
                (
                    "m2",
                    "ses_1",
                    1775000005000,
                    json.dumps(
                        {
                            "role": "assistant",
                            "modelID": "claude-sonnet-4-5",
                            "tokens": {
                                "input": 1250,
                                "output": 310,
                                "reasoning": 40,
                                "cache": {"read": 1000, "write": 250},
                            },
                            "time": {"created": 1775000005000},
                        }
                    ),
                ),
            )
            conn.execute("INSERT INTO part VALUES (?, ?, ?)", ("p1", "m1", json.dumps({"type": "text", "text": "优化 SQLite 查询"})))
            conn.execute("INSERT INTO part VALUES (?, ?, ?)", ("p2", "m2", json.dumps({"type": "text", "text": "已补充索引。"})))
            conn.execute("INSERT INTO part VALUES (?, ?, ?)", ("p3", "m2", json.dumps({"type": "tool", "tool": "bash"})))
            conn.commit()
            conn.close()

            sessions, scanned, warnings = opencode.collect_sessions(year=2026, base_dirs=[root])
            self.assertEqual(scanned, 1)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 1)
            s = sessions[0]
            self.assertEqual(s.source, "opencode")
            self.assertEqual(s.model_family, "Claude")
            self.assertEqual(s.project_raw, "oc-app")
            # OpenCode input 已包含 cache.read，绝不能重复相加
            self.assertEqual(s.input_tokens, 1250)
            self.assertEqual(s.cached_input_tokens, 1000)
            self.assertEqual(s.output_tokens, 350)
            self.assertEqual(s.tool_calls, 1)


class TestGeminiCliAdapter(unittest.TestCase):
    def test_parse_jsonl_json_and_skip_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            chats = Path(tmp) / "projhash1" / "chats"
            chats.mkdir(parents=True)

            lines = [
                json.dumps({"sessionId": "g-1", "timestamp": "2026-08-01T12:00:00Z", "type": "user", "content": "帮我写正则"}),
                json.dumps(
                    {
                        "sessionId": "g-1",
                        "timestamp": "2026-08-01T12:00:05Z",
                        "type": "gemini",
                        "model": "gemini-2.5-pro",
                        "content": "这是完整正则。",
                        "toolCalls": [{"name": "shell_execute"}],
                        "tokens": {"input": 1250, "output": 340, "cached": 512, "thought": 120, "total": 1590},
                    }
                ),
            ]
            (chats / "session-20260801-g1.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
            # checkpoint 快照不应被重复扫描
            (chats / "checkpoint-backup.json").write_text(json.dumps({"sessionId": "g-1", "messages": []}), encoding="utf-8")

            sessions, scanned, warnings = gemini_cli.collect_sessions(year=2026, base_dirs=[Path(tmp)])
            self.assertEqual(scanned, 1)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 1)
            s = sessions[0]
            self.assertEqual(s.source, "gemini_cli")
            self.assertEqual(s.model_family, "Gemini")
            self.assertEqual(s.input_tokens, 1250)
            self.assertEqual(s.cached_input_tokens, 512)
            self.assertEqual(s.output_tokens, 340)
            self.assertEqual(s.tool_calls, 1)


class TestClineFamilyAdapter(unittest.TestCase):
    def test_parse_cline_and_roo_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cline_tasks = Path(tmp) / "cline_tasks"
            t1 = cline_tasks / "1775000000000"  # 2026-03-31
            t1.mkdir(parents=True)
            ui_msgs = [
                {"ts": 1775000000000, "type": "say", "say": "text", "text": "<task>用 DeepSeek 重构接口</task><environment_details>noise</environment_details>"},
                {
                    "ts": 1775000002000,
                    "type": "say",
                    "say": "api_req_started",
                    "text": json.dumps({"tokensIn": 400, "tokensOut": 200, "cacheWrites": 100, "cacheReads": 1500, "model": "deepseek-chat"}),
                },
                {"ts": 1775000003000, "type": "ask", "ask": "tool", "text": "read_file"},
                {"ts": 1775000005000, "type": "say", "say": "text", "text": "已完成重构。"},
            ]
            (t1 / "ui_messages.json").write_text(json.dumps(ui_msgs), encoding="utf-8")

            roo_tasks = Path(tmp) / "roo_tasks"
            t2 = roo_tasks / "1775100000000"
            t2.mkdir(parents=True)
            (t2 / "ui_messages.json").write_text(
                json.dumps([{"ts": 1775100000000, "type": "say", "say": "text", "text": "检查前端样式"}]),
                encoding="utf-8",
            )

            sessions, scanned, warnings = cline_family.collect_sessions(
                year=2026,
                task_roots=[(cline_tasks, "cline", "Cline"), (roo_tasks, "roo_code", "Roo Code")],
            )
            self.assertEqual(scanned, 2)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 2)
            by_src = {s.source: s for s in sessions}
            c = by_src["cline"]
            self.assertEqual(c.model_family, "DeepSeek")
            self.assertEqual(c.input_tokens, 2000)  # 400 + 100 + 1500
            self.assertEqual(c.cached_input_tokens, 1500)
            self.assertEqual(c.output_tokens, 200)
            self.assertEqual(c.tool_calls, 1)
            self.assertEqual(c.messages[0].text, "用 DeepSeek 重构接口")


class TestKiroAdapter(unittest.TestCase):
    def test_parse_cli_sqlite_and_ide_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "data.sqlite3"
            conn = sqlite3.connect(str(db_path))
            conn.execute(
                "CREATE TABLE conversations_v2 (key TEXT, conversation_id TEXT, value TEXT, created_at INTEGER, updated_at INTEGER)"
            )
            conv_payload = {
                "sessionId": "kiro-s1",
                "cwd": "/Users/dev/kiro-proj",
                "metadata": {"model": "claude-sonnet-4.6"},
                "history": [
                    {"role": "user", "content": "生成 API 规范", "timestamp": 1777132901},
                    {
                        "role": "assistant",
                        "content": "已生成 OpenAPI 定义。",
                        "toolCalls": [{"tool": "fs_write"}],
                        "timestamp": 1777132905,
                    },
                ],
            }
            conn.execute(
                "INSERT INTO conversations_v2 VALUES (?, ?, ?, ?, ?)",
                ("/Users/dev/kiro-proj", "kiro-s1", json.dumps(conv_payload), 1777132900, 1777132960),
            )
            conn.commit()
            conn.close()

            ide_dir = Path(tmp) / "kiro.kiroagent" / "ws1"
            ide_dir.mkdir(parents=True)
            (ide_dir / "chat1.chat").write_text(
                json.dumps(
                    {
                        "sessionId": "kiro-ide-1",
                        "messages": [
                            {"role": "user", "content": "排查构建错误", "timestamp": "2026-09-10T09:00:00Z"},
                            {"role": "assistant", "content": "缺少类型导出。", "timestamp": "2026-09-10T09:00:08Z"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            sessions, scanned, warnings = kiro.collect_sessions(
                year=2026, cli_db_paths=[db_path], ide_dirs=[Path(tmp) / "kiro.kiroagent"]
            )
            self.assertEqual(scanned, 2)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 2)
            by_id = {s.session_id: s for s in sessions}
            self.assertEqual(by_id["kiro-kiro-s1"].model_family, "Claude")
            self.assertEqual(by_id["kiro-kiro-s1"].project_raw, "kiro-proj")
            self.assertEqual(by_id["kiro-kiro-s1"].tool_calls, 1)
            self.assertIn("kiro-kiro-ide-1", by_id)


class TestDeepSeekHarnessAdapter(unittest.TestCase):
    def test_parse_multiframe_zstd_and_projcache(self) -> None:
        import shutil
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            dsh_home = Path(tmp) / ".dsh"
            sess_dir = dsh_home / "sessions" / "--Users-dev-dsh-repo--" / "sess-abc"
            sess_dir.mkdir(parents=True)
            proj_dir = dsh_home / "storages" / "session_projcache" / "sessions"
            proj_dir.mkdir(parents=True)

            # 写入 projection cache 汇总 token
            (proj_dir / "sess-abc.json").write_text(
                json.dumps(
                    {
                        "uncachedInputTokens": 2000,
                        "cacheReadTokens": 18000,
                        "cacheWriteTokens": 500,
                        "outputTokens": 1200,
                    }
                ),
                encoding="utf-8",
            )

            ev0 = json.dumps({"seq": 0, "time": "2026-11-01T20:59:59Z", "type": "user/message", "data": {"content": "Time sampled...", "source": {"kind": "time-context"}}}) + "\n"
            ev1 = json.dumps({"seq": 1, "time": "2026-11-01T21:00:00Z", "type": "user/message", "data": {"content": "帮我做压测脚本", "source": {"kind": "user"}}}) + "\n"
            ev2 = json.dumps({"seq": 2, "time": "2026-11-01T21:00:04Z", "type": "tool/call", "data": {"name": "shell"}}) + "\n"
            ev3 = json.dumps({"seq": 3, "time": "2026-11-01T21:00:08Z", "type": "assistant/message", "data": {"content": "已完成压测脚本。", "model": "deepseek-reasoner", "usage": {"inputTokens": 1175, "outputTokens": 146, "cacheReadTokens": 12544, "cacheWriteTokens": 0, "totalTokens": 13865}}}) + "\n"

            zstd_bin = shutil.which("zstd")
            zstd_path = sess_dir / "session.v3.jsonl.zstd"
            if zstd_bin:
                # 构造两个独立 Zstd 帧拼接，验证跨帧读取不截断
                frame1 = subprocess.check_output([zstd_bin, "-q", "-c"], input=(ev0 + ev1).encode("utf-8"))
                frame2 = subprocess.check_output([zstd_bin, "-q", "-c"], input=(ev2 + ev3).encode("utf-8"))
                zstd_path.write_bytes(frame1 + frame2)
            else:
                (sess_dir / "session.v3.jsonl").write_text(ev0 + ev1 + ev2 + ev3, encoding="utf-8")

            sessions, scanned, warnings = deepseek_harness.collect_sessions(year=2026, base_dirs=[dsh_home])
            self.assertEqual(scanned, 1)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 1)
            s = sessions[0]
            self.assertEqual(s.source, "deepseek_harness")
            self.assertEqual(s.source_label, "DeepSeek Harness")
            self.assertEqual(s.model_family, "DeepSeek")
            self.assertEqual(s.input_tokens, 20500)  # 2000 + 18000 + 500
            self.assertEqual(s.cached_input_tokens, 18000)
            self.assertEqual(s.output_tokens, 1200)
            self.assertEqual(s.tool_calls, 1)
            self.assertEqual(len(s.messages), 2)

            if zstd_bin:
                with mock.patch.object(deepseek_harness.shutil, "which", return_value=None):
                    with mock.patch.dict("sys.modules", {"compression": None, "compression.zstd": None, "zstandard": None}):
                        miss, _, warns = deepseek_harness.collect_sessions(year=2026, base_dirs=[dsh_home])
                self.assertEqual(miss, [])
                self.assertTrue(any(".jsonl.zstd" in w for w in warns))


class TestAdapterBoundariesAndHelpers(unittest.TestCase):
    def test_normalize_model_family_boundaries(self) -> None:
        from ai_year_report.schema import normalize_model_family

        self.assertEqual(normalize_model_family("gemini-v3"), "Gemini")
        self.assertEqual(normalize_model_family("qwen-v3-max"), "Qwen")
        self.assertEqual(normalize_model_family("glm-4-pro1"), "Other")
        self.assertEqual(normalize_model_family("deepseek-r1"), "DeepSeek")
        self.assertEqual(normalize_model_family("distill-r1-70b"), "DeepSeek")
        self.assertEqual(normalize_model_family("o3-mini"), "Codex/GPT")
        self.assertEqual(normalize_model_family("o4-mini-high"), "Codex/GPT")
        self.assertEqual(normalize_model_family("", source="chatgpt_export"), "Codex/GPT")
        self.assertEqual(normalize_model_family("", source="antigravity"), "Gemini")

    def test_parse_timestamp_edges_and_local_tz_year(self) -> None:
        from datetime import datetime
        from ai_year_report.adapters import parse_timestamp

        # 异常值/布尔/非正数应安全返回 (None, None)
        self.assertEqual(parse_timestamp(None), (None, None))
        self.assertEqual(parse_timestamp(True), (None, None))
        self.assertEqual(parse_timestamp(False), (None, None))
        self.assertEqual(parse_timestamp(0), (None, None))
        self.assertEqual(parse_timestamp(-100), (None, None))
        self.assertEqual(parse_timestamp("not-a-date"), (None, None))

        # 毫秒与秒时间戳均支持
        iso_s, yr_s = parse_timestamp(1775000000)
        iso_ms, yr_ms = parse_timestamp(1775000000000)
        self.assertEqual(iso_s, iso_ms)
        self.assertEqual(yr_s, yr_ms)

        # Python 3.9 兼容：1 位和 9 位小数秒 ISO 字符串
        _, yr_1 = parse_timestamp("2026-06-01T10:00:00.5Z")
        _, yr_9 = parse_timestamp("2026-06-01T10:00:00.123456789Z")
        self.assertEqual(yr_1, 2026)
        self.assertEqual(yr_9, 2026)

        # UTC 跨年时刻应与本机时区转换后的年份完全一致
        utc_boundary = "2025-12-31T20:00:00Z"
        expected_local_year = datetime.fromisoformat("2025-12-31T20:00:00+00:00").astimezone().year
        _, parsed_year = parse_timestamp(utc_boundary)
        self.assertEqual(parsed_year, expected_local_year)

    def test_sources_dedup_and_cross_adapter_dedup(self) -> None:
        from ai_year_report.schema import MessageRecord, SessionRecord

        s_small = SessionRecord(
            session_id="same-id",
            source="claude_code",
            source_label="Claude Code",
            started_at="2026-06-01T10:00:00Z",
            messages=[MessageRecord(role="user", text="hi", timestamp="2026-06-01T10:00:00Z")],
            input_tokens=100,
            output_tokens=50,
        )
        s_big = SessionRecord(
            session_id="same-id",
            source="claude_code",
            source_label="Claude Code",
            started_at="2026-06-01T10:00:00Z",
            messages=[
                MessageRecord(role="user", text="hi", timestamp="2026-06-01T10:00:00Z"),
                MessageRecord(role="assistant", text="hello", timestamp="2026-06-01T10:00:05Z"),
            ],
            input_tokens=900,
            output_tokens=300,
        )

        with mock.patch.object(claude_code, "collect_sessions", return_value=([s_small, s_big], 2, [])) as cc_mock:
            with mock.patch.object(cline_family, "collect_sessions", return_value=([], 0, [])) as cf_mock:
                sessions, meta = collect_sessions(
                    year=2026,
                    sources=["claude_code", "claude_code", "cline_family", "cline", "roo_code"],
                )
        # 重复来源名与被 cline_family 覆盖的子别名只调用一次
        self.assertEqual(cc_mock.call_count, 1)
        self.assertEqual(cf_mock.call_count, 1)
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0].input_tokens, 900)
        self.assertEqual(meta["sources_found"], ["claude_code"])

    def test_deterministic_export_fallback_ids_and_chatbox_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 无 id/uuid 字段的导出会话应产出跨次一致的 SHA-1 兜底 ID
            chatgpt_file = Path(tmp) / "no_id_chatgpt.json"
            chatgpt_file.write_text(
                json.dumps(
                    [
                        {
                            "title": "Untitled Chat",
                            "create_time": 1775000000.0,
                            "mapping": {
                                "n1": {
                                    "message": {
                                        "author": {"role": "user"},
                                        "create_time": 1775000000.0,
                                        "content": {"parts": ["测试稳定 ID"]},
                                    }
                                }
                            },
                        }
                    ]
                ),
                encoding="utf-8",
            )
            s1, _, _ = exports.collect_sessions(year=2026, extra_files=[str(chatgpt_file)])
            s2, _, _ = exports.collect_sessions(year=2026, extra_files=[str(chatgpt_file)])
            self.assertEqual(len(s1), 1)
            self.assertEqual(s1[0].session_id, s2[0].session_id)
            self.assertTrue(s1[0].session_id.startswith("chatgpt-"))

            # 同 ID 的 Cherry Studio 与 Chatbox 导出不会互相覆盖
            cherry_file = Path(tmp) / "cherry.json"
            cherry_file.write_text(
                json.dumps(
                    {
                        "indexedDB": {
                            "topics": [
                                {
                                    "id": "shared-1",
                                    "messages": [{"role": "user", "content": "来自 Cherry", "createdAt": "2026-06-01T10:00:00Z"}],
                                }
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            chatbox_file = Path(tmp) / "chatbox.json"
            chatbox_file.write_text(
                json.dumps(
                    {
                        "chat-sessions": [
                            {
                                "id": "shared-1",
                                "messages": [{"role": "user", "content": "来自 Chatbox", "timestamp": "2026-06-01T11:00:00Z"}],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            merged, _, _ = exports.collect_sessions(
                year=2026, extra_files=[str(cherry_file), str(chatbox_file)]
            )
            self.assertEqual({s.source for s in merged}, {"cherry_studio", "chatbox"})
            self.assertEqual(len(merged), 2)

    def test_cursor_aichat_and_prompts_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1) aichat.chatdata tabs
            db_chat = Path(tmp) / "aichat.vscdb"
            conn = sqlite3.connect(str(db_chat))
            conn.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute(
                "INSERT INTO ItemTable VALUES (?, ?)",
                (
                    "workbench.panel.aichat.view.aichat.chatdata",
                    json.dumps(
                        {
                            "tabs": [
                                {
                                    "tabId": "t1",
                                    "timestamp": "2026-05-10T10:00:00Z",
                                    "bubbles": [{"type": "user", "text": "优化 SQL 索引"}],
                                }
                            ]
                        }
                    ),
                ),
            )
            conn.commit()
            conn.close()

            # 2) 无 composer / aichat 时回退到 aiService.prompts + aiService.generations
            db_prompts = Path(tmp) / "prompts.vscdb"
            conn2 = sqlite3.connect(str(db_prompts))
            conn2.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value TEXT)")
            conn2.execute(
                "INSERT INTO ItemTable VALUES (?, ?)",
                ("aiService.prompts", json.dumps([{"text": "帮我补单测"}])),
            )
            conn2.execute(
                "INSERT INTO ItemTable VALUES (?, ?)",
                ("aiService.generations", json.dumps([{"unixMs": 1775000000000}])),
            )
            conn2.commit()
            conn2.close()

            sessions, scanned, warnings = cursor.collect_sessions(
                year=2026, db_paths=[db_chat, db_prompts]
            )
            self.assertEqual(scanned, 2)
            self.assertEqual(warnings, [])
            self.assertEqual(len(sessions), 2)
            ids = {s.session_id for s in sessions}
            self.assertIn("cursor-chat-t1", ids)
            self.assertTrue(any(sid.startswith("cursor-prompts-") for sid in ids))

    def test_opencode_legacy_json_and_gemini_legacy_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # OpenCode 旧版 JSON 目录结构
            oc_root = Path(tmp) / "opencode"
            msg_dir = oc_root / "storage" / "message" / "ses_legacy"
            part_dir = oc_root / "storage" / "part" / "m1"
            info_dir = oc_root / "storage" / "session" / "info"
            msg_dir.mkdir(parents=True)
            part_dir.mkdir(parents=True)
            info_dir.mkdir(parents=True)
            (info_dir / "ses_legacy.json").write_text(
                json.dumps({"directory": "/Users/dev/legacy-oc", "time": {"created": 1775000000000}}),
                encoding="utf-8",
            )
            (msg_dir / "m1.json").write_text(
                json.dumps({"id": "m1", "role": "user", "modelID": "claude-sonnet-4", "time": {"created": 1775000000000}}),
                encoding="utf-8",
            )
            (part_dir / "p1.json").write_text(
                json.dumps({"type": "text", "text": "重构遗留代码"}),
                encoding="utf-8",
            )
            oc_sessions, _, oc_warns = opencode.collect_sessions(year=2026, base_dirs=[oc_root])
            self.assertEqual(oc_warns, [])
            self.assertEqual(len(oc_sessions), 1)
            self.assertEqual(oc_sessions[0].project_raw, "legacy-oc")
            self.assertEqual(oc_sessions[0].model_family, "Claude")

            # Gemini CLI 旧版单文件 .json 会话
            g_chats = Path(tmp) / "gemini" / "hash1" / "chats"
            g_chats.mkdir(parents=True)
            (g_chats / "session-20260802-legacy.json").write_text(
                json.dumps(
                    {
                        "sessionId": "g-legacy-1",
                        "startTime": "2026-08-02T10:00:00Z",
                        "messages": [
                            {"type": "user", "content": "解释协程调度", "timestamp": "2026-08-02T10:00:00Z"},
                            {"type": "gemini", "model": "gemini-2.5-flash", "content": "协程基于事件循环。", "timestamp": "2026-08-02T10:00:04Z"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            g_sessions, _, g_warns = gemini_cli.collect_sessions(year=2026, base_dirs=[Path(tmp) / "gemini"])
            self.assertEqual(g_warns, [])
            self.assertEqual(len(g_sessions), 1)
            self.assertEqual(g_sessions[0].session_id, "gemini-cli-g-legacy-1")
            self.assertEqual(g_sessions[0].model_family, "Gemini")

    def test_cline_history_fallback_kilo_and_kiro_legacy_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Kilo Code 缺失 ui_messages 时回退 api_conversation_history.json + task_metadata.json
            kilo_root = Path(tmp) / "kilo_tasks"
            task_dir = kilo_root / "1775200000000"
            task_dir.mkdir(parents=True)
            (task_dir / "api_conversation_history.json").write_text(
                json.dumps(
                    [
                        {"role": "user", "content": [{"type": "text", "text": "优化构建脚本"}]},
                        {
                            "role": "assistant",
                            "content": [
                                {"type": "text", "text": "正在修改。"},
                                {"type": "tool_use", "name": "write_to_file"},
                            ],
                        },
                    ]
                ),
                encoding="utf-8",
            )
            (task_dir / "task_metadata.json").write_text(
                json.dumps({"model_usage": [{"model_id": "qwen-2.5-coder"}]}),
                encoding="utf-8",
            )
            cline_root = Path(tmp) / "cline_tasks"
            cline_root.mkdir()
            sessions, _, warns = cline_family.collect_sessions(
                year=2026,
                task_roots=[(cline_root, "cline", "Cline"), (kilo_root, "kilo_code", "Kilo Code")],
                only_sources=["kilo_code"],
            )
            self.assertEqual(warns, [])
            self.assertEqual(len(sessions), 1)
            self.assertEqual(sessions[0].source, "kilo_code")
            self.assertEqual(sessions[0].model_family, "Qwen")
            self.assertEqual(sessions[0].tool_calls, 1)

            # Kiro 旧版 conversations 表（无 conversation_id）使用稳定 SHA-1 兜底 ID
            db_path = Path(tmp) / "kiro_legacy.sqlite3"
            conn = sqlite3.connect(str(db_path))
            conn.execute("CREATE TABLE conversations (key TEXT, value TEXT)")
            payload = {
                "history": [
                    {"role": "user", "content": "检查部署配置", "timestamp": "2026-07-01T10:00:00Z"},
                ]
            }
            conn.execute("INSERT INTO conversations VALUES (?, ?)", ("/Users/dev/k-app", json.dumps(payload)))
            conn.commit()
            conn.close()

            k1, _, kw1 = kiro.collect_sessions(year=2026, cli_db_paths=[db_path], ide_dirs=[])
            k2, _, _ = kiro.collect_sessions(year=2026, cli_db_paths=[db_path], ide_dirs=[])
            self.assertEqual(kw1, [])
            self.assertEqual(len(k1), 1)
            self.assertEqual(k1[0].session_id, k2[0].session_id)
            self.assertTrue(k1[0].session_id.startswith("kiro-legacy-"))


class TestExpandedSources(unittest.TestCase):
    ts = "2026-06-01T12:00:00Z"
    history = "# aider chat started at 2026-06-01 12:00:00\n#### question\n#### continued\nanswer\n> Tokens: 1.2k sent, 3.5M received\n> Applied edit\n"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def file(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf8")
        return path

    def lines(self, name, data):
        return self.file(name, "\n".join(map(json.dumps, data)))

    def check_local(self, module, name, broken, *, tokens=None, tools=None, project=None):
        # 第二个根目录包含同一份会话副本与坏文件，模拟重复安装或备份。
        import shutil
        backup = self.root / "copy"
        dest = backup / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.root / name, dest)
        bad = backup / broken
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_bytes(b"\xff{")
        roots = [self.root, backup]
        records, _, warnings = module.collect_sessions(2026, roots)
        self.assertTrue(warnings)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec.source, module.__name__.split(".")[-1])
        self.assertTrue(any(m.text.startswith("question") for m in rec.messages if m.role == "user"))
        self.assertEqual(module.collect_sessions(2025, roots)[0], [])
        if tokens is not None:
            self.assertEqual((rec.input_tokens, rec.output_tokens), tokens)
        if tools is not None:
            self.assertEqual(rec.tool_calls, tools)
        if project is not None:
            self.assertEqual(rec.project_raw, project)
        return rec

    def test_copilot_chat(self):
        name = "workspaceStorage/id/chatSessions/test.json"
        self.file("workspaceStorage/id/workspace.json", {"folder": "file:///tmp/a%20b"})
        self.file(name, self.snapshot())
        self.check_local(copilot_chat, name, "workspaceStorage/b/chatSessions/broken.json",
                         tokens=(2, 3), tools=1, project="a b")

    def snapshot(self):
        return {"sessionId": "s", "creationDate": self.ts, "requests": [
            {"message": {"parts": [{"text": "question"}]}, "response": [{"value": "answer"},
             {"kind": "toolInvocationSerialized"}], "modelId": "gpt-4", "result": {
                 "metadata": {"usage": {"prompt_tokens": 2, "completion_tokens": 3}}}}]}

    def test_copilot_cli(self):
        name = "foo/events.jsonl"
        self.file("foo/workspace.yaml", 'cwd: "/tmp/demo"')
        self.lines(name, [{"type": "session.start", "timestamp": self.ts, "data": {"sessionId": "foo"}},
                          {"type": "user.message", "data": {"content": "question"}},
                          {"type": "assistant.message", "data": {"content": "answer", "toolRequests": [{"id": "r"}]}},
                          {"type": "tool.execution_start", "data": {"toolCallId": "r"}},
                          {"type": "assistant.usage", "data": {"inputTokens": 3, "outputTokens": 4}}])
        self.check_local(copilot_cli, name, "broken.jsonl", project="demo", tokens=(3, 4), tools=1)

    def test_continue_dev(self):
        self.file("sessions.json", [{"sessionId": "s", "dateCreated": self.ts, "workspaceDirectory": "file:///tmp/demo"}])
        self.file("s.json", {"sessionId": "s", "history": [{"message": {"role": "user", "content": [{"text": "question"}]}}]})
        rec = self.check_local(continue_dev, "s.json", "broken.json", project="demo")
        self.assertEqual(rec.started_at, self.ts)

    def test_goose_database(self):
        with sqlite3.connect(self.root / "sessions.db") as db:
            db.execute("create table sessions(id, working_directory, updated_at, total_tokens, output_tokens)")
            db.execute("insert into sessions values ('s','/tmp/demo',?,10,4)", (self.ts,))
            db.execute("create table messages(session_id,role,content_json,created_timestamp)")
            db.execute("insert into messages values ('s','user',?,?)", (json.dumps([{"text": "question"}]), self.ts))
            db.execute("insert into messages values ('s','assistant',?,?)", (json.dumps([{"type": "tool_request"}]), self.ts))
        self.check_local(goose, "sessions.db", "bad.jsonl", tokens=(6, 4), tools=1, project="demo")

    def test_qwen_code(self):
        name = "project/chats/session-s.json"
        data = {"sessionId": "s", "startTime": self.ts, "messages": [{"type": "user", "content": "question"}]}
        self.file(name, data)
        self.file("checkpoints/demo/chats/session-no.json", {**data, "sessionId": "no"})
        rec = self.check_local(qwen_code, name, "bad.jsonl")
        self.assertEqual(rec.model_family, "Qwen")

    def test_pi_agent(self):
        name = "project/s.jsonl"
        self.lines(name, [{"type": "session", "id": "s", "cwd": "/tmp/demo", "timestamp": self.ts},
                          {"type": "model_change", "modelId": "claude-test"},
                          {"type": "message", "message": {"role": "user", "content": "question"}},
                          {"type": "message", "message": {"role": "assistant", "content": [{"type": "toolCall"}],
                                                          "usage": {"input": 2, "output": 4, "cacheRead": 5}}}])
        rec = self.check_local(pi_agent, name, "broken.jsonl", tools=1, tokens=(7, 4), project="demo")
        self.assertEqual(rec.cached_input_tokens, 5)
        self.assertEqual(rec.model_family, "Claude")

    def test_amp(self):
        self.file("t.json", {"id": "t", "created": self.ts, "env": {"trees": [{"uri": "file:///tmp/demo"}]},
                             "messages": [{"role": "user", "content": "question"}, {"role": "assistant",
                             "content": [{"type": "tool_use"}], "usage": {"input_tokens": 42}}]})
        self.check_local(amp, "t.json", "bad.json", tokens=(42, 0), tools=1, project="demo")

    def test_lm_studio(self):
        name = "test.conversation.json"
        self.file(name, {"createdAt": 1780315200000, "messages": [{"role": "user", "content": "question"},
                  {"currentlySelected": 1, "versions": [{"role": "assistant", "content": "discard"},
                   {"role": "assistant", "steps": [{"content": [{"text": "answer"}]}],
                    "modelInfo": {"identifier": "qwen-test"}, "stats": {"promptTokensCount": 3, "predictedTokensCount": 8}}]}]})
        rec = self.check_local(lm_studio, name, "bad.json", tokens=(3, 8))
        self.assertEqual([m.text for m in rec.messages], ["question", "answer"])
        self.assertEqual(rec.model_raw, "qwen-test")

    def test_zed(self):
        with sqlite3.connect(self.root / "threads.db") as db:
            db.execute("create table threads(id,updated_at,data_type,data)")
            db.execute("insert into threads values ('s',?,'json',?)", (self.ts, json.dumps({
                "messages": [{"User": {"content": "question"}}, {"ToolUse": {}}]})))
            db.execute("insert into threads values ('bad',?,'json','broken')", (self.ts,))
        # Zed 发现固定文件名，因此把另一份损坏的库作为独立根传入。
        with tempfile.TemporaryDirectory() as bad:
            (Path(bad) / "threads.db").write_bytes(b"not sqlite")
            recs, _, issues = zed.collect_sessions(2026, [self.root, Path(bad), self.root])
            self.assertTrue(issues)
            self.assertEqual([(r.tool_calls, r.messages[0].text) for r in recs], [(1, "question")])
            self.assertEqual(zed.collect_sessions(2025, [self.root])[0], [])

    def test_aider(self):
        name = "demo/.aider.chat.history.md"
        self.file(name, self.history)
        self.file("node_modules/skip/.aider.chat.history.md", self.history.replace("question", "wrong"))
        rec = self.check_local(aider, name, "bad/.aider.chat.history.md", tokens=(1200, 3500000), project="demo")
        self.assertEqual([m.text for m in rec.messages], ["question\ncontinued", "answer"])

    def test_trae(self):
        name = "workspaceStorage/s/state.vscdb"
        self.file("workspaceStorage/s/workspace.json", {"workspace": "file:///tmp/demo"})
        with sqlite3.connect(self.root / name) as db:
            db.execute("create table ItemTable(key,value)")
            db.executemany("insert into ItemTable values (?,?)", [
                ("icube.chat", json.dumps({"id": "s", "messages": [{"role": "user", "content": "question", "timestamp": self.ts}]})),
                ("chat.encrypted", b"\xff"), ("other", json.dumps({"messages": []}))])
        self.check_local(trae, name, "globalStorage/state.vscdb", project="demo")

    def check_export(self, name, payload, source):
        import zipfile
        path = self.file(name, payload)
        zip_path = self.root / "copy.zip"
        with zipfile.ZipFile(zip_path, "w") as archive:
            archive.write(path, name)
            archive.writestr("broken.json", "{")
        files = [str(path), str(zip_path)]
        records, _, warnings = exports.collect_sessions(2026, files)
        self.assertTrue(warnings)
        self.assertEqual([r.source for r in records], [source])
        self.assertEqual(records[0].messages[0].text, "question")
        self.assertEqual(exports.collect_sessions(2025, files)[0], [])
        return records[0]

    def test_gemini_takeout(self):
        activity = {"header": "Gemini Apps", "titleUrl": "https://gemini.google.com/app/x", "time": self.ts,
                    "title": "已提示：question", "safeHtmlItem": [{"html": "<p>hello &amp; bye</p>"}]}
        rec = self.check_export("Takeout/My Activity/Gemini Apps/MyActivity.json", [activity], "gemini_takeout")
        self.assertEqual(rec.messages[-1].text, "hello & bye")

    def test_open_webui(self):
        tree = {"u": {"role": "user", "content": "question"}, "x": {"role": "assistant", "content": "discard"},
                "a": {"parentId": "u", "role": "assistant", "content": "answer"}}
        data = {"id": "demo", "created_at": self.ts, "chat": {"models": ["llama"], "history": {"messages": tree, "currentId": "a"}}}
        rec = self.check_export("web.jsonl", json.dumps(data) + "\n{", "open_webui")
        self.assertEqual([m.text for m in rec.messages], ["question", "answer"])

    def test_copilot_export(self):
        rec = self.check_export("chat.json", self.snapshot(), "copilot_export")
        self.assertEqual(rec.tool_calls, 1)

    def test_windsurf_export(self):
        rec = self.check_export("trajectory.md", f"## User ({self.ts})\nquestion\n## Planner\nanswer\n## Tool\nsearch", "windsurf_export")
        self.assertEqual(rec.tool_calls, 1)

    def test_copilot_journal_and_transcript(self):
        # 初始快照为空，后续数组截断和字段删除应当反映在最终会话里。
        snap = self.snapshot()
        req = snap["requests"][0]
        self.lines("globalStorage/emptyWindowChatSessions/s.jsonl", [
            {"kind": 0, "v": {**snap, "requests": []}}, {"kind": 2, "k": ["requests"], "v": [req, req]},
            {"kind": 2, "k": ["requests"], "i": 1},
            {"kind": 1, "k": ["requests", 0, "message"], "v": {"text": "correct"}},
            {"kind": 3, "k": ["requests", 0, "result"]}])
        self.lines("workspaceStorage/ws/GitHub.copilot-chat/transcripts/t.jsonl", [
            {"type": "session.start", "data": {"sessionId": "t"}, "timestamp": self.ts},
            {"type": "user.message", "data": {"content": "transcript"}}])
        records, count, issues = copilot_chat.collect_sessions(2026, [self.root])
        self.assertEqual((count, issues), (2, []))
        self.assertEqual(sorted(m.text for r in records for m in r.messages if m.role == "user"), ["correct", "transcript"])
        self.assertEqual(sum(r.input_tokens for r in records), 0)

    def test_qwen_grouped_logs_and_jsonl(self):
        row = {"type": "user", "message": "question", "timestamp": self.ts}
        self.file("project/logs.json", [{**row, "sessionId": "s1"}, {**row, "sessionId": "s2"}])
        self.lines("project/x.jsonl", [{"type": "assistant", "sessionId": "s3", "timestamp": self.ts,
                                        "message": {"role": "model", "parts": [{"text": "answer"}]}}])
        records, _, issues = qwen_code.collect_sessions(2026, [self.root])
        self.assertEqual(issues, [])
        self.assertEqual(sorted(m.text for r in records for m in r.messages), ["answer", "question", "question"])

    def test_goose_legacy_survives_locked_db(self):
        path = self.root / "sessions.db"
        with sqlite3.connect(path) as db:
            db.execute("begin exclusive")
            self.lines("legacy.jsonl", [{"role": "user", "content": [{"text": "question"}], "created": self.ts}])
            records, _, issues = goose.collect_sessions(2026, [self.root])
        self.assertTrue(issues)
        self.assertEqual([r.messages[0].text for r in records], ["question"])

    def test_zed_zstd_and_missing_decoder(self):
        import shutil
        import subprocess
        blob = b"\x28\xb5\x2f\xfd"
        binary = shutil.which("zstd")
        if binary:
            blob = subprocess.run([binary, "-cq"], input=b'{"messages":[{"User":"question"}]}',
                                  capture_output=True, check=True).stdout
        with sqlite3.connect(self.root / "threads.db") as db:
            db.execute("create table threads(id, updated_at, data)")
            db.executemany("insert into threads values (?, ?, ?)", [(n, self.ts, blob) for n in ("a", "b")])
        with mock.patch.dict("sys.modules", {"compression": None}), mock.patch.object(zed.shutil, "which", return_value=None):
            records, _, issues = zed.collect_sessions(2026, [self.root])
        self.assertEqual((len(records), len(issues)), (0, 1))
        if binary:
            records, _, issues = zed.collect_sessions(2026, [self.root])
            self.assertEqual((len(records), issues), (2, []))

    def test_aider_depth_cutoff(self):
        self.file("a/b/c/.aider.chat.history.md", self.history)
        self.file("a/b/c/d/.aider.chat.history.md", self.history.replace("question", "over depth"))
        records, count, issues = aider.collect_sessions(2026, [self.root])
        self.assertEqual((len(records), count, issues), (1, 1, []))

    def test_windsurf_fallback_and_year_boundary(self):
        import os
        path = self.file("only.md", "# User Input\nquestion\n# Planner Response\nreply")
        os.utime(path, (1780315200, 1780315200))
        self.assertEqual(len(exports.parse_export_file(path, 2026)[0]), 1)
        self.file("only.md", "# User 2025-01-05T12:00:00Z\nold\n# Assistant\nreply")
        os.utime(path, (1780315200, 1780315200))
        self.assertEqual(exports.parse_export_file(path, 2026)[0], [])

    def test_same_session_from_disk_and_export(self):
        path = self.file("demo/.aider.chat.history.md", self.history)
        with mock.patch.dict("os.environ", {"AIDER_HISTORY_PATHS": str(path)}), mock.patch.object(Path, "home", return_value=self.root):
            records, meta = collect_sessions(2026, sources=["aider"], extra_files=[str(path)])
        self.assertEqual([r.source for r in records], ["aider"])
        self.assertEqual(meta["warnings"], [])

    def test_aider_export(self):
        rec = self.check_export(".aider.chat.history.md", self.history.replace("#### continued\n", ""), "aider_export")
        self.assertEqual(rec.output_tokens, 3500000)


if __name__ == "__main__":
    unittest.main()
