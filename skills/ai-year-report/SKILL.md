---
name: ai-year-report
description: >-
  从 Claude Code、Codex、Antigravity 和 Cursor 的本机日志生成 AI 年终总结和 Token 统计海报。
  适用于“生成我的 AI 年度报告”、AI Wrapped、AI year in review 和 annual AI usage poster 等请求。
license: MIT
compatibility: Python 3.9+ standard library only (macOS, Linux, Windows)
---

# AI Year Report

在当前工作目录执行一次。将 `<skill_dir>` 替换为本文件所在目录，`<YYYY>` 替换为用户指定的年份，默认当年。macOS 和 Linux 使用 `python3`，Windows 将命令开头的 `python3` 换成 `python`。

```sh
python3 "<skill_dir>/scripts/run.py" --year <YYYY> --output ./ai-year-report-<YYYY>.html --no-open
```

若输出显示 **0 次会话**，直接提示用户更换 `--year`，或通过 `--extra-file` 提供 ChatGPT 或 Cherry Studio 的导出文件。

找到会话后，将实际生成的 `./ai-year-report-<YYYY>.png` 和同名离线 HTML 以相对路径交给用户。默认海报为 3:4 暗黑霓虹版。若命令提示跳过 PNG，说明原因，并提示从 HTML 中保存高清 PNG。

仅在用户明确提出时追加相应参数。

- `--ratio` 可选 `3:4`、`9:16` 或 `16:9`。
- `--theme` 可选 `cyber`、`netease`、`light` 或 `terminal`。
- `--sources` 接受逗号分隔的来源名，如 `claude_code,codex,antigravity,cursor`。
- `--extra-file` 导入用户指定的聊天导出文件，可重复传入。

所有日志仅在本机处理。绝不上传原始日志，绝不在回复中粘贴原始对话或真实项目路径。
