---
name: ai-year-report
description: >-
  从 Claude Code、Codex、Cursor、Antigravity、OpenCode、Gemini CLI、Cline/Roo/Kilo Code、Kiro 和 DeepSeek Harness 的本机日志生成 AI 年终总结、3D 粒子动画与 Token 统计海报。
  适用于“生成我的 AI 年度报告”、AI Wrapped、AI year in review 和 annual AI usage poster 等请求。
license: MIT
compatibility: Python 3.9+ standard library only (macOS, Linux, Windows)
---

# AI Year Report

用户只需一句话触发，无需追问额外参数。将 `<skill_dir>` 替换为本文件所在目录，`<YYYY>` 替换为用户指定的年份（默认当年）。macOS 和 Linux 使用 `python3`，Windows 将 `python3` 换成 `python`。

## Pipeline 总览（4 阶段本地优先架构）

整个报告严格分为 **本地确定性计算（1–2 步）**、**脱敏摘要评语生成（第 3 步）** 与 **本地离线渲染（第 4 步）**，所有原始对话永不上传、永不外泄：

```text
[1. 采集与去重]  11 款本地工具日志 + 可选 --extra-file (.zip/.json)  →  统一 SessionRecord
        ↓
[2. 硬统计与评分] Token/API 价格/24h 节律/热力图 + 5 维正向 AI 协同分(0-99) + 勋章/节日彩蛋 → report.json
        ↓
[3. 脱敏与 AI 评语] sanitizer 生成 ≤7.5KB 脱敏 digest.json → 宿主 Agent 按下方规范产出 commentary.json
        ↓
[4. 离线重渲染]  merge 合并 → 高清 PNG 海报 + 单文件离线 HTML（6 幕 3D 粒子变形动画 + 9:16 短视频）
```

### 内容来源边界（哪些是本地公式硬算，哪些由 AI 生成）

| 模块 | 来源 | 规则与公式 |
| :--- | :---: | :--- |
| **核心数字**（活跃天、Token、API 价格、省下时间、咖啡折算、最晚熬夜、口头禅） | 本地 Python | 100% 由本机日志精确聚合与公开 API 阶梯价折算 |
| **AI 协同分（0–99）** | 本地 Python | 5 维正向饱和加权，每个维度按 `100 × x / (x + 半饱和点)` 映射到 0–99：<br>① 活跃度 25%（活跃天，基准 90 天）② 算力规模 25%（总 Token，基准 5,000 万）③ 协作深度 20%（最长单次轮数，基准 40 轮）④ 工具调度 15%（轮均工具调用，基准 2.0 次/轮）⑤ 习惯耐力 15%（最长连续天，基准 14 天）。零虚构全网排名 |
| **语气标签 / 成就勋章 / 节日彩蛋** | 本地 Python | 确定性阈值规则：礼貌率 `≥72%` 赛博圣人 / `≤38%` 赛博包工头 / 其余冷静指挥官；动态解锁最多 6 枚勋章（如修仙大成、百轮死磕王等）；自动检测元旦/情人节/劳动节/国庆/双十一/圣诞节使用彩蛋 |
| **年度人格 / 毒舌评语 / 分享文案** | 宿主 Agent | 仅读取脱敏后的 `digest.json` 生成 `commentary.json`（若跳过此步则自动回落到本地默认文案） |

---

## 执行流程（默认带 AI 专属年度评语）

### 第 1 步：扫描本机日志并导出脱敏摘要

在当前工作目录执行一次：

```sh
python3 "<skill_dir>/scripts/run.py" --year <YYYY> --json-out ./.ai-year-report-tmp/report.json --digest-out ./.ai-year-report-tmp/digest.json --output ./.ai-year-report-tmp/preview.html --no-png --no-open
```

若输出显示 **0 次会话**，清理 `./.ai-year-report-tmp/`，直接提示用户更换 `--year`，或通过 `--extra-file` 提供 ChatGPT、Claude.ai、DeepSeek、Cherry Studio 或 Chatbox 的导出文件（支持 `.zip` 免解压和 `.json`）。

### 第 2 步：读取脱敏摘要并撰写 `commentary.json`

读取 `./.ai-year-report-tmp/digest.json`（已剥离 API Key、真实路径、原始项目名与敏感对话），重点参考以下真实素材：
- `overview`（活跃天、会话数、对话轮数、Token、最长连击、工具调用）
- `models` / `sources`（主力模型与工具分布）
- `tone`（礼貌率、语气标签、高频口头禅）
- `late_night`（最晚时刻、熬夜占比、单次最长轮数）
- `fun_summary`（`synergy_score`、`synergy_breakdown`、`achievements`、`holiday_egg`、`coffee_cups`）

严格按以下 Schema 将 JSON 写入 `./.ai-year-report-tmp/commentary.json`：

```json
{
  "persona_title": "4到6字高辨识度中文年度人格（如：深夜架构师、赛博炼丹师、温和指挥官）",
  "roast_line": "1句24到46字中文年度评语，抓住2个真实数据的反差感，犀利但有温度",
  "roast_line_en": "Optional 1-sentence punchy English roast (<110 chars) matching the same real stats (include when --lang en or bilingual)",
  "share_copy": "2到3行可直接发小红书/朋友圈的短文案，自然带上 AI 协同分与1个记忆点数字，末尾附一句轻松互动收尾"
}
```

**写作规范（必须遵守）**：
1. **零幻觉**：只引用 `digest.json` 中真实存在的数字、时间、模型名与口头禅，绝不编造百分比、排名或未出现的事件。
2. **反差优先**：优先组合有戏剧张力的真实反差（例如“凌晨 03:46 还在逼 AI 跑单测，礼貌率却高达 82%”、“双十一当天聊了 142 轮”），避免空洞吹捧或模板化套话。
3. **直白克制**：不使用难懂的生造缩写或黑话，句子一眼能读懂。
4. **隐私红线**：绝不出现任何本机路径、真实仓库/项目名、邮箱、账号或原始长对话片段。

### 第 3 步：秒级重渲染最终产物并清理临时目录

```sh
python3 "<skill_dir>/scripts/run.py" --from-json ./.ai-year-report-tmp/report.json --commentary ./.ai-year-report-tmp/commentary.json --output ./ai-year-report-<YYYY>.html --no-open
```

随后删除 `./.ai-year-report-tmp/`，将实际生成的 `./ai-year-report-<YYYY>.png` 和同名离线 HTML 以相对路径交给用户，并简短提示：打开 HTML 可播放 **6 幕 3D 粒子年度动画**、**一键离线导出 9:16 短视频**（适合抖音/小红书/X）以及一键复制三平台专属文案。默认海报为 3:4 暗黑霓虹版；若命令提示跳过 PNG，说明原因并提示在 HTML 中保存高清 PNG。

---

## 可选参数（仅在用户明确要求时追加）

- `--ratio` 可选 `3:4`、`9:16` 或 `16:9`（加在第 3 步）。
- `--theme` 可选 `cyber`、`netease`、`light` 或 `terminal`（加在第 3 步）。
- `--mode` 可选 `poster`（默认）或 `story`（打开浏览器时直接进入 6 幕沉浸式年度动画，加在第 3 步）。
- `--lang` 可选 `zh`（中文，默认）或 `en`（英文海报与动画，适合发 X / 海外社区，加在第 3 步）。
- `--sources` 接受逗号分隔的来源名，如 `claude_code,codex,antigravity,cursor,opencode,gemini_cli,cline_family,kiro,deepseek_harness`（加在第 1 步）。
- `--extra-file` 导入用户指定的聊天导出 `.zip` 或 `.json` 文件，可重复传入（加在第 1 步）。

所有日志仅在本机处理。绝不上传原始日志，绝不在回复中粘贴原始对话或真实项目路径。
