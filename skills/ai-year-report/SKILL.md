---
name: ai-year-report
description: >-
  从 Claude Code、Codex、Cursor、Antigravity、OpenCode、Gemini CLI、Cline/Roo/Kilo Code、Kiro、DeepSeek Harness 的本机日志，以及 ChatGPT、Claude.ai、DeepSeek、Cherry Studio、Chatbox 的导出文件（.zip/.json），生成 100% 本地离线的 AI 年度报告、高清 PNG 海报、3D 粒子 6 幕动画与 9:16 短视频。
  适用于“生成我的 AI 年度报告 / AI 年报 / Token 账单”、AI Wrapped、AI year in review 和 annual AI usage poster 等请求。
license: MIT
compatibility: Python 3.9+ standard library only (macOS, Linux, Windows)
---

# AI Year Report

用户只需一句话触发，无需追问额外参数。将 `<skill_dir>` 替换为本文件所在目录，`<YYYY>` 替换为用户指定的年份（默认当年）。macOS 和 Linux 使用 `python3`，Windows 将 `python3` 换成 `python`。

## Pipeline 总览与内容边界

4 阶段本地优先架构：**原始对话永不上传、永不外泄**。完整公式、阈值、数据源路径与 JSON 契约见 [references/scoring-and-schema.md](references/scoring-and-schema.md)。

| 模块 | 来源 | 口径概要 |
| :--- | :---: | :--- |
| **核心指标 / API 价格 / 24h 热力图** | 本地 Python | 100% 由本机日志精确聚合，公开 API 阶梯价 + Prompt Cache 10% 折价估算 |
| **AI 协同分（0–99）/ 雷达 / 勋章 / 节日彩蛋** | 本地 Python | 5 维正向饱和加权（活跃度 25%、算力规模 25%、协作深度 20%、工具调度 15%、习惯耐力 15%），零虚构排名；礼貌率 `≥65%` 赛博圣人 / `≤35%` 赛博包工头 / 其余冷静指挥官 |
| **年度人格 / 双语评语 / 分享文案** | 宿主 Agent | 仅读取 ≤7.5KB 脱敏 `digest.json` 生成 `commentary.json`（跳过或数据极少时自动回落到本地默认文案） |

---

## 执行流程

### 第 1 步：扫描本机日志并导出脱敏摘要

在当前工作目录执行一次（使用 `--no-html` 跳过中间 HTML 渲染）：

```sh
python3 "<skill_dir>/scripts/run.py" --year <YYYY> --json-out ./.ai-year-report-tmp/report.json --digest-out ./.ai-year-report-tmp/digest.json --no-html
```

若输出显示 **0 次会话**，立即删除 `./.ai-year-report-tmp/`，直接提示用户更换 `--year`，或通过 `--extra-file` 提供 ChatGPT、Claude.ai、DeepSeek、Cherry Studio、Chatbox 的 `.zip` / `.json` 导出文件。

### 第 2 步：读取脱敏摘要并撰写 `commentary.json`

读取 `./.ai-year-report-tmp/digest.json`（已剥离 API Key、私钥、真实路径、原始项目名与敏感对话），重点参考：
- `overview`（活跃天、会话数、对话轮数、Token、最长连击、工具调用）
- `models` / `sources`（主力模型与工具分布）
- `tone`（礼貌率、语气标签、高频口头禅）
- `late_night`（`late_sessions`、`latest_moment`、`longest_session`）
- `fun_summary`（`synergy_score`、`synergy_breakdown`、`achievements`、`holiday_egg`、`coffee_cups`）

将**严格合法的纯 JSON**（不要包裹 Markdown 代码块，不要附加注释）写入 `./.ai-year-report-tmp/commentary.json`；**无论用户用中文还是英文提问，始终补齐中英双语字段**，确保 HTML 内一键切换语言无缝衔接：

```json
{
  "persona_title": "4到6字高辨识度中文年度人格（如：深夜架构师、赛博炼丹师、温和指挥官）",
  "persona_title_en": "2 to 4 word English persona title (e.g. Night Architect, Prompt Alchemist)",
  "roast_line": "1句24到46字中文年度评语，抓住2个真实数据的反差感，犀利但有温度",
  "roast_line_en": "1 punchy English sentence (<110 chars) grounded in the same real stats",
  "share_copy": "2行简明客观的年度总结，自然带上 AI 协同分与核心真实数据，不加评论区互动钩子"
}
```

**写作规范（必须遵守）**：
1. **零幻觉与严守口径**：
   - 只引用 `digest.json` 中真实存在的数字、时间、模型名与口头禅，绝不编造未出现事件。
   - **禁止**把 `synergy_score` 写成“超越全网 X% 用户”或“排名第 X”，它只是 0–99 的客观加权协同分。
   - 当 `late_night.late_sessions == 0` 时，**禁止**强行写“熬夜 / 凌晨 / 通宵”；当 `fun_summary.holiday_egg` 为空 `{}` 时，**禁止**虚构节日使用记录。
   - 换算大数字务必精确：`1e8 = 1 亿`、`1e7 = 1,000 万`、`1e6 = 100 万`（或直接写 `M` / `K`）。
2. **反差优先、直白克制**：优先组合有戏剧张力的真实反差（如“最晚 03:46 还在跑单测，礼貌率却高达 82%”），不使用生造缩写或空洞吹捧；若全年会话 `< 5` 次，改用轻松鼓励的“刚起步”口吻。
3. **隐私红线与防社死兼容**：
   - 绝不出现本机路径、真实仓库/项目名、邮箱、账号或原始长对话；也不要把脱敏占位符 `Project #1` 当成真实项目名写进评语。
   - 尽量不在 `roast_line` / `roast_line_en` 中写入具体 `$` 美元账单或完整日历日期，避免用户开启 HTML「隐去金额与日期」开关后评语与画面冲突。

> 若数据极少（例如仅 1 条会话）或用户明确要求跳过 AI 评语，可直接省略第 2 步并在第 3 步去掉 `--commentary`，引擎会自动使用零幻觉本地默认双语评语。

### 第 3 步：秒级重渲染最终产物并清理临时目录

若用户用英文提问（或明确要求英文版），追加 `--lang en`；其余样式参数见下方可选参数表：

```sh
python3 "<skill_dir>/scripts/run.py" --from-json ./.ai-year-report-tmp/report.json --commentary ./.ai-year-report-tmp/commentary.json --output ./ai-year-report-<YYYY>.html --no-open
```

随后删除 `./.ai-year-report-tmp/`，将实际生成的 `./ai-year-report-<YYYY>.png` 和同名离线 HTML 以相对路径交给用户，并简短提示：
- 打开离线 HTML 可体验 **6 幕 3D 粒子年度动画**、**一键离线导出 9:16 短视频**、一键切换中英文 / 5 套皮肤 / 3 种画幅，以及查看并复制中英双语**年度总结**；主海报与详细数据洞察已合为一体，所见即导出。
- 默认海报为 `3:4` 暗黑霓虹版；通过 `--theme` / `--ratio` / `--mode` / `--lang` 指定的偏好会自动保存到 HTML 中，直接双击打开即可生效。若命令提示跳过 PNG，说明原因并提示在 HTML 中点击保存高清 PNG。

---

## 可选参数（仅在用户明确要求时追加）

- **加在第 1 步**：
  - `--sources`：逗号分隔来源名，支持 `claude_code,codex,antigravity,cursor,opencode,gemini_cli,cline_family,cline,roo_code,kilo_code,kiro,deepseek_harness`。
  - `--extra-file`：导入外部 `.zip` 或 `.json` 聊天导出文件，可重复传入。
- **加在第 3 步**：
  - `--ratio`：`3:4`（默认）、`9:16`、`16:9`。
  - `--theme`：`cyber`（默认）、`obsidian`、`netease`、`light`、`terminal`。
  - `--mode`：`poster`（默认）或 `story`（打开 HTML 直接进入 6 幕沉浸式年度动画）。
  - `--lang`：`zh`（默认）或 `en`（英文海报与动画）。
  - `--png-out <路径>` / `--no-png`：自定义 PNG 路径或跳过 PNG 导出。

所有日志仅在本机处理。绝不上传原始日志，绝不在回复中粘贴原始对话或真实项目路径。
