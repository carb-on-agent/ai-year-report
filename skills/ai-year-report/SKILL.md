---
name: ai-year-report
description: >-
  从 Claude Code、Codex、Cursor、Antigravity、OpenCode、Gemini CLI、Cline/Roo/Kilo Code、Kiro、DeepSeek Harness 的本机日志，以及 ChatGPT、Claude.ai、DeepSeek、Cherry Studio、Chatbox 的导出包（.zip/.json），生成本地 AI 年度报告（高清 PNG 海报、3D 粒子动画与 9:16 短视频）。
  适用于“生成我的 AI 年度报告 / AI 年报 / Token 账单”、AI Wrapped、AI year in review 和 annual AI usage poster 等请求。
license: MIT
compatibility: Python 3.9+ standard library only (macOS, Linux, Windows)
---

# AI Year Report

直接执行以下三步生成年度报告，无需追问额外参数。将 `<skill_dir>` 替换为本文件所在目录，`<YYYY>` 替换为目标年份（默认当年）。macOS / Linux 使用 `python3`，Windows 使用 `python`。

## 架构概要

本地 4 阶段流程（采集去重 → 统计聚合 → 脱敏摘要评语 → 离线渲染）。完整评分公式、阈值、数据源路径与 JSON Schema 见 [references/scoring-and-schema.md](references/scoring-and-schema.md)。

| 内容 | 生成方式 | 说明 |
| :--- | :--- | :--- |
| 活跃天、Token、API 估算费用、24h 热力图 | 本地 Python | 基于本机日志与公开阶梯价（含 Prompt Cache 10% 折价）计算 |
| AI 协同分（0–99）、雷达、勋章、节日彩蛋 | 本地 Python | 5 维饱和加权（活跃度 25% / 算力 25% / 深度 20% / 工具 15% / 耐力 15%）；礼貌率 `≥65%` 赛博圣人、`≤35%` 赛博包工头、其余冷静指挥官 |
| 年度人格、双语评语、年度总结 | 宿主 Agent | 读取脱敏后的 `digest.json`（≤7.5KB）写入 `commentary.json`；跳过时使用本地默认文案 |

---

## 执行步骤

### 1. 扫描本机日志并导出脱敏摘要

```sh
python3 "<skill_dir>/scripts/run.py" --year <YYYY> --json-out ./.ai-year-report-tmp/report.json --digest-out ./.ai-year-report-tmp/digest.json --no-html
```

若结果为 **0 次会话**，删除 `./.ai-year-report-tmp/`，告知用户可切换 `--year` 或通过 `--extra-file` 导入 ChatGPT / Claude.ai / DeepSeek / Cherry Studio / Chatbox 的 `.zip` / `.json` 导出包。

### 2. 读取 `digest.json` 并生成 `commentary.json`

读取 `./.ai-year-report-tmp/digest.json`，参考 `overview`、`models`、`sources`、`tone`、`late_night` 与 `fun_summary`。

将合法纯 JSON（不含 Markdown 围栏与注释）写入 `./.ai-year-report-tmp/commentary.json`，始终同时提供中英文字段以支持 HTML 内切换语言：

```json
{
  "persona_title": "4到6字中文年度人格（如：深夜架构师、温和指挥官）",
  "persona_title_en": "2 to 4 word English persona title (e.g. Night Architect, Prompt Alchemist)",
  "roast_line": "1句24到46字中文年度评语，抓住2个真实数据的反差感，犀利但有温度",
  "roast_line_en": "1 punchy English sentence (<110 chars) grounded in the same real stats",
  "share_copy": "2行简明客观的年度总结，自然带上 AI 协同分与核心真实数据，不加评论区互动钩子"
}
```

撰写要点：
- **基于真实指标**：仅使用 `digest.json` 中存在的数字、时间、模型与口头禅；大数换算准确（`1e8 = 1 亿`、`1e7 = 1,000 万`、`1e6 = 100 万`）。
- **保持口径准确**：`synergy_score` 是 0–99 的客观加权分，不表述为全网排名或百分位；`late_sessions == 0` 时不写熬夜/凌晨，`holiday_egg` 为空时不提及节日。
- **风格与隐私**：优先提炼真实行为反差，语句直白克制（全年 `< 5` 次会话用轻量起步口吻）；不写入本机路径、真实项目名、个人账号或 `Project #1` 占位符，并避开在 `roast_line` 中写具体 `$` 账单或完整日期，以兼容 HTML 的「隐去金额与日期」视图。

> 数据极少或用户要求跳过 AI 评语时，可省略第 2 步并在第 3 步去掉 `--commentary`，自动使用本地默认双语评语。

### 3. 合并渲染并清理临时目录

用户使用英文提问或指定英文版时追加 `--lang en`：

```sh
python3 "<skill_dir>/scripts/run.py" --from-json ./.ai-year-report-tmp/report.json --commentary ./.ai-year-report-tmp/commentary.json --output ./ai-year-report-<YYYY>.html --no-open
```

随后删除 `./.ai-year-report-tmp/`，返回生成的 `./ai-year-report-<YYYY>.png` 与 `./ai-year-report-<YYYY>.html` 相对路径，并简要说明：
- 打开 HTML 可切换中英文、5 套皮肤与 3 种画幅，查看/复制双语年度总结，播放 6 幕 3D 粒子动画并本地导出 9:16 `MP4` 短视频；主海报与数据洞察已整合为一体。
- 若未生成 PNG，说明跳过原因并提示在 HTML 中直接保存 PNG。

---

## 可选参数（用户明确要求时追加）

- **第 1 步**：
  - `--sources`：逗号分隔来源名（`claude_code,codex,antigravity,cursor,opencode,gemini_cli,cline_family,cline,roo_code,kilo_code,kiro,deepseek_harness`）。
  - `--extra-file`：外部 `.zip` / `.json` 导出包路径，可重复指定。
- **第 3 步**：
  - `--ratio`：`3:4`（默认）、`9:16`、`16:9`。
  - `--theme`：`cyber`（默认）、`obsidian`、`netease`、`light`、`terminal`。
  - `--mode`：`poster`（默认）或 `story`。
  - `--lang`：`zh`（默认）或 `en`。
  - `--png-out <路径>` / `--no-png`：自定义 PNG 路径或跳过 PNG 导出。

所有日志均在本机处理，回复中不粘贴原始对话或本机项目路径。
