---
name: ai-year-report
description: >-
  从 Claude Code、Codex、Cursor、Antigravity、OpenCode、Gemini CLI、Cline/Roo/Kilo Code、Kiro 和 DeepSeek Harness 的本机日志生成 AI 年终总结和 Token 统计海报。
  适用于“生成我的 AI 年度报告”、AI Wrapped、AI year in review 和 annual AI usage poster 等请求。
license: MIT
compatibility: Python 3.9+ standard library only (macOS, Linux, Windows)
---

# AI Year Report

用户只需一句话触发，无需追问额外参数。将 `<skill_dir>` 替换为本文件所在目录，`<YYYY>` 替换为用户指定的年份（默认当年）。macOS 和 Linux 使用 `python3`，Windows 将 `python3` 换成 `python`。

## 执行流程（默认带 AI 专属年度评语）

1. **扫描本机日志并导出脱敏摘要**（在当前工作目录执行一次）：

```sh
python3 "<skill_dir>/scripts/run.py" --year <YYYY> --json-out ./.ai-year-report-tmp/report.json --digest-out ./.ai-year-report-tmp/digest.json --output ./.ai-year-report-tmp/preview.html --no-png --no-open
```

若输出显示 **0 次会话**，清理 `./.ai-year-report-tmp/`，直接提示用户更换 `--year`，或通过 `--extra-file` 提供 ChatGPT、Claude.ai、DeepSeek 或 Cherry Studio 的导出文件（支持 `.zip` 免解压和 `.json`）。

2. **撰写定制年度评语**：读取 `./.ai-year-report-tmp/digest.json`（已严格脱敏），将 JSON 写入 `./.ai-year-report-tmp/commentary.json`：

```json
{
  "persona_title": "4到6字高辨识度中文年度人格",
  "roast_line": "1句24到46字结合真实数据反差的毒舌或走心年度评语",
  "share_copy": "2到3行适合发朋友圈或小红书的短文案，末尾附一句评论区互动钩子"
}
```

评语只引用摘要中的真实数字，不编造事实，不出现任何路径、项目名或原始对话片段。

3. **秒级重渲染最终海报并清理临时目录**：

```sh
python3 "<skill_dir>/scripts/run.py" --from-json ./.ai-year-report-tmp/report.json --commentary ./.ai-year-report-tmp/commentary.json --output ./ai-year-report-<YYYY>.html --no-open
```

随后删除 `./.ai-year-report-tmp/`，将实际生成的 `./ai-year-report-<YYYY>.png` 和同名离线 HTML 以相对路径交给用户，并简短提示：打开 HTML 可播放 **6 幕年度动画**、**一键离线导出 9:16 短视频**（适合抖音/小红书/X）以及一键复制三平台专属文案。默认海报为 3:4 暗黑霓虹版；若命令提示跳过 PNG，说明原因并提示在 HTML 中保存高清 PNG。

## 可选参数（仅在用户明确要求时追加）

- `--ratio` 可选 `3:4`、`9:16` 或 `16:9`（加在第 3 步）。
- `--theme` 可选 `cyber`、`netease`、`light` 或 `terminal`（加在第 3 步）。
- `--mode` 可选 `poster`（默认）或 `story`（打开浏览器时直接进入 6 幕沉浸式年度动画，加在第 3 步）。
- `--lang` 可选 `zh`（中文，默认）或 `en`（英文海报与动画，适合发 X / 海外社区，加在第 3 步）。
- `--sources` 接受逗号分隔的来源名，如 `claude_code,codex,antigravity,cursor,opencode,gemini_cli,cline_family,kiro,deepseek_harness`（加在第 1 步）。
- `--extra-file` 导入用户指定的聊天导出 `.zip` 或 `.json` 文件，可重复传入（加在第 1 步）。

所有日志仅在本机处理。绝不上传原始日志，绝不在回复中粘贴原始对话或真实项目路径。
