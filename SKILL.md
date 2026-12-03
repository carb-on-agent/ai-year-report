---
name: ai-wrapped
description: >-
  100% 本地扫描并生成用户的年度 AI 使用总结报告（AI Wrapped）：自动聚合 Claude Code、Codex CLI、
  Antigravity、Cursor 及 ChatGPT/Cherry Studio 导出记录，零依赖生成交互式单文件 HTML 报告与
  小红书/朋友圈/X 高清分享图，并结合脱敏摘要由当前 Agent 生成有温度/毒舌幽默的专属年度点评。
  凡用户说「生成我的AI年终总结」「AI Wrapped」「2026年度AI报告」「统计我今年用了多少Claude/Codex/Cursor」
  「年度AI使用报告」「看看我今年和AI聊了多少」「Generate my AI Wrapped」时使用。
---

# AI Wrapped — 本地年度 AI 使用总结生成器

本 Skill 依托同目录下的零依赖 Python 标准库引擎（`<skill_dir>/src/ai_wrapped`），全程在用户本机完成日志扫描、脱敏统计与单文件交互式 HTML 渲染，并由当前 Agent 基于**轻量脱敏摘要**撰写更具温度与网感的年度点评。

> `<skill_dir>` 指本 `SKILL.md` 所在的目录（其下包含 `src/ai_wrapped`）。执行前请先确认实际路径。

---

## 核心隐私红线（不可突破）

1. **绝不外传原始日志**：严禁将任何未脱敏的原始对话日志（`.jsonl`、`state.vscdb`、导出 JSON）上传至外部网络服务。
2. **绝不泄露隐私原文**：严禁在聊天回复或生成的 `AICommentary` 中出现任何具体论文题目、公司名、仓库名、人名、地名、原始对话敏感正文、本机绝对路径（如 `/Users/<name>/...`）、API Key、Token、邮箱或手机号。只使用抽象领域词（如“深度写作”“代码重构”“自动化调试”）与纯量化可对比数据。
3. **只读脱敏摘要**：Step 2 仅读取引擎产出的 `/tmp/ai-wrapped-digest.json`（已自动脱敏、体积约 4–8 KB），**不要**直接去翻读原始日志全文；渲染 HTML 时默认自动剥离所有 `*_raw` 隐私字段，源码零泄露。
4. **纯中文高对比度表达**：模仿美团年度账单与网易云年度报告的叙事节奏——短句、有反差感、适合网友攀比讨论，不写英文翻译小字与冗长解释。

---

## 标准 3 步执行工作流

默认统计当年（例如 `2026`）；若用户指定了其他年份（如 `2025`），将命令中的 `--year 2026` 与输出文件名同步替换。

### Step 1：运行本地硬统计并产出脱敏摘要

执行以下命令完成 100% 本地扫描、统计、脱敏摘要提取，并先生成一份带默认点评的保底 HTML：

```bash
PYTHONPATH=<skill_dir>/src python3 -m ai_wrapped.cli \
  --year 2026 \
  --json-out /tmp/ai-wrapped-data.json \
  --digest-out /tmp/ai-wrapped-digest.json \
  --output ./ai-wrapped-2026.html \
  --no-open
```

可选参数（仅在用户明确提及时追加）：
- 指定工具来源：`--sources claude_code,codex,antigravity,cursor`
- 导入外部聊天记录（可多次传入）：`--extra-file /path/to/conversations.json`（支持 ChatGPT 官方导出、Cherry Studio / Chatbox 导出 JSON）

**异常处理**：
- 若扫描结果提示 `total_sessions == 0`，告知用户本机默认路径下未发现该年份记录，并询问是否需要切换年份（`--year`）或提供 ChatGPT / Cherry Studio 导出文件路径（`--extra-file`）。

---

### Step 2：读取脱敏摘要，撰写专属 `AICommentary` JSON

1. 读取 `/tmp/ai-wrapped-digest.json`。
2. 结合摘要中的真实数据——总轮数、主力模型、作息峰值与熬夜占比、礼貌/暴躁指数、口头禅、月度走势、脱敏后的代表性攻关片段——用**有温度、带一点毒舌幽默、像懂他的老搭档一样**的口吻，撰写年度点评并写入 `/tmp/ai-wrapped-commentary.json`。

**严格遵循以下 JSON 结构（`AICommentary` 契约）**：

```json
{
  "persona_title": "深夜架构师",
  "persona_subtitle": "白天冷静拆需求，凌晨两点和 Claude 死磕架构的赛博不眠人",
  "roast_line": "这一年你对 AI 说了 412 次「谢谢」，但凌晨 3 点那句「不对，重来」才是你真实的灵魂。",
  "share_copy": "2026 我的 AI 年度总结出炉：和 Claude + Codex 聊了 3,842 轮，字数相当于重读 1.8 套《三体》。\n年度人格【深夜架构师】，凌晨 2 点是我的最高产时刻。\n#AIWrapped2026 #年度AI报告",
  "highlights": [
    {
      "month": "2026-03",
      "title": "重构核心调度链路",
      "summary": "连续 40+ 轮深挖边界条件，硬生生把一团异步回调捋成了清爽的状态机。",
      "tag": "架构攻坚"
    },
    {
      "month": "2026-07",
      "title": "多 Agent 工作流成型",
      "summary": "从单兵对话转向多工具接力协作，工具调用密度直接翻倍。",
      "tag": "效率跃迁"
    },
    {
      "month": "2026-11",
      "title": "深夜排障极限翻盘",
      "summary": "在凌晨 2:40 定位隐蔽竞态问题，顺手补齐了回归测试。",
      "tag": "深夜战神"
    }
  ]
}
```

**字段写作要求**：
- `persona_title`（4–8 字）：有辨识度的年度 AI 人格主标题。
- `persona_subtitle`（15–32 字）：一句话画像，呼应用户的作息、工具偏好或沟通风格。
- `roast_line`（20–50 字）：一句毒舌又走心的金句，尽量引用摘要里的真实数字、口头禅或最晚时刻（不得编造不存在的数据）。
- `share_copy`（3 行短文案）：适合直接发小红书 / 朋友圈 / X，简洁有梗、带话题标签。
- `highlights`（2–4 条）：基于摘要中真实月份与脱敏主题提炼的年度代表性攻关复盘，每条必须包含 `month`（`YYYY-MM`）、`title`、`summary`、`tag` 四个字符串字段，且严禁出现未脱敏路径或真实机密项目名。

---

### Step 3：注入点评并直接生成高清 PNG 海报与一图流工作台

运行以下命令，复用 Step 1 的统计 JSON 秒级渲染，并自动调用本机无头 Chrome/Edge 静默直接导出高清 PNG 成图（默认 `3:4` 竖图，可通过 `--ratio 9:16|16:9` 与 `--theme cyber|netease|light|terminal` 切换）：

```bash
PYTHONPATH=<skill_dir>/src python3 -m ai_wrapped.cli \
  --from-json /tmp/ai-wrapped-data.json \
  --commentary /tmp/ai-wrapped-commentary.json \
  --ratio 3:4 \
  --theme cyber \
  --output ./ai-wrapped-2026.html \
  --png-out ./ai-wrapped-2026.png \
  --no-open
```

---

## 交付给用户

执行完成后，在回复中向用户提供：
1. **核心亮点速览**（3–5 行）：总 Token 量、最晚时刻、主力模型、年度人格标题与 `roast_line` 金句。
2. **直接可发图的 PNG 路径**：明确给出 `./ai-wrapped-2026.png`（无需打开网页滑动，可直接发微信群、小红书、评论区或朋友圈）。
3. **一图流海报工作台**：给出 `./ai-wrapped-2026.html`，打开后一屏所见即所得，可切换 **4 套皮肤**（暗黑霓虹 / 网易红黑 / 极简杂志白 / 复古终端）与 **3 种比例**（3:4 / 9:16 / 16:9），右键直接复制图片或一键复制发圈文案。
