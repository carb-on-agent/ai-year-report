# AI Wrapped — 你的 2026 年度 AI 使用总结生成器

> **100% 本地隐私优先 · 零第三方依赖 · 多工具一键聚合 · 交互式单文件报告 · 一键导出小红书 / 朋友圈 / X 高清分享图**

*English Summary: **AI Wrapped** is a 100% local, zero-dependency (Python 3.9+ stdlib only) year-in-review generator for AI power users. It aggregates your local session logs from Claude Code, Codex CLI, Antigravity, Cursor, and exported ChatGPT / Cherry Studio chats into a single interactive offline HTML report — complete with Safe Share Mode redaction, 3 themes, optional AI-crafted roast commentary via Agent Skill, and native Canvas 2D high-res PNG export for social sharing.*

---

## 为什么做 AI Wrapped？

这一年你和 Claude、Codex、Gemini、Cursor 聊了几千轮，凌晨三点改过无数 Bug，说过几百次「谢谢」也吼过几十次「不对，重来」——但这些记录散落在不同的 CLI、IDE 和导出文件里，从来没有一张属于你自己的 **Spotify Wrapped 级年度成绩单**。

**AI Wrapped** 帮你把本机所有 AI 协作足迹聚合成一份高颜值、可交互、敢直接发朋友圈的年度报告：

- **🔒 100% 本地隐私优先**：所有扫描、统计、脱敏与渲染全部在本机完成，**不发任何网络请求、不上传任何原始对话**。
- **🛡️ 防社死一键打码（Safe Share Mode）**：报告默认开启打码模式，自动隐藏真实项目名与敏感片段；想自己复盘时可一键切换回原貌。
- **⚡ 零第三方依赖**：核心引擎仅用 Python 3.9+ 标准库，克隆即跑，不折腾 `pip`、不污染环境。
- **🧩 多工具自动聚合**：自动发现本机 Claude Code、Codex CLI、Antigravity、Cursor 日志，同时支持导入 ChatGPT 与 Cherry Studio / Chatbox 导出文件。
- **🤖 双模式玩法**：既可命令行纯离线秒出报告，也可作为 **Agent Skill** 安装，让你的 AI 结合脱敏摘要写出有温度、带梗的专属毒舌点评与年度攻关复盘。
- **🎨 三套高质感皮肤**：**暗黑赛博（Cyber Dark）** / **极简苹果白（Minimal Light）** / **复古终端绿（Retro Terminal）**，一键切换。
- **📸 纯离线高清分享图**：基于浏览器原生 Canvas 2D 绘制 2x Retina 海报，**不依赖任何外部 CDN**，一键导出 **3:4（小红书/即刻）**、**9:16（朋友圈）**、**16:9（X/GitHub）** 高清 PNG，附带一键复制发圈文案。

---

## 支持矩阵

| 工具 / 数据源 | 接入方式 | 默认读取路径 / 文件格式 |
| :--- | :--- | :--- |
| **Claude Code** | 自动扫描 | `~/.claude/projects/**/*.jsonl` |
| **Codex CLI** | 自动扫描 | `~/.codex/sessions/**/*.jsonl` |
| **Antigravity** | 自动扫描 | `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl` |
| **Cursor** | 自动扫描 | 各平台默认 `state.vscdb`（SQLite `composerData` / `aiService.prompts`） |
| **ChatGPT 导出** | `--extra-file` 导入 | 官方数据导出的 `conversations.json` |
| **Cherry Studio / Chatbox** | `--extra-file` 导入 | 导出的会话备份 JSON |

> 找不到某个工具的日志目录时会自动跳过，绝不报错中断。

---

## 30 秒快速上手

### 方式一：零命令行！直接复制一句话发给你的 AI（最推荐）

打开 **Claude Code / Codex / Antigravity / Cursor**，直接复制下面这句话发送，让 AI 自动克隆、安装并替你生成高清 PNG 海报：

> 帮我克隆 `https://github.com/<your-username>/ai-wrapped`，执行 `./install.sh` 安装 `ai-wrapped` Skill，然后直接用它扫描我本机 2026 年的 AI 对话记录，生成我的年度高清 PNG 海报。

### 方式二：手动安装为跨端 Agent Skill

兼容 **Claude Code**、**Codex CLI**、**Antigravity**、**Cursor**。

```bash
git clone https://github.com/<your-username>/ai-wrapped.git
cd ai-wrapped
./install.sh
```

> `./install.sh` 会自动检测本机已存在的 `~/.claude`、`~/.codex`、`~/.gemini`、`~/.cursor` 目录并完成软链安装（如需复制文件可加 `--copy`，卸载可加 `--uninstall`）。

安装后，在任意支持的 AI 编程工具中直接对它说：

> 「帮我生成我的 2026 AI 年终总结」  
> 或：「AI Wrapped」 / 「统计我今年用了多少 Claude 和 Codex」

Agent 会自动完成三步：本地硬统计 → 读取脱敏轻量摘要撰写专属毒舌点评与年度攻关复盘 → 生成最终交互式 HTML 报告。

---

### 方式二：终端一行命令纯本地离线生成

无需调用任何大模型，零依赖秒出完整报告（内置规则引擎会自动判定年度人格与金句）：

```bash
# 克隆后直接运行（无需 pip install）
PYTHONPATH=src python3 -m ai_wrapped.cli --year 2026 --output ./ai-wrapped-2026.html
```

或者安装为命令行工具后直接运行：

```bash
pip install -e .
ai-wrapped --year 2026 --output ./ai-wrapped-2026.html
```

#### 常用参数一览

| 参数 | 说明 |
| :--- | :--- |
| `--year 2026` | 指定统计年份（默认当前年份） |
| `--output <path>` | 输出交互式单文件 HTML 路径（如 `./ai-wrapped-2026.html`） |
| `--sources <list>` | 仅扫描指定来源，逗号分隔：`claude_code,codex,antigravity,cursor` |
| `--extra-file <path>` | 导入 ChatGPT `conversations.json` 或 Cherry Studio / Chatbox JSON（可多次传入） |
| `--json-out <path>` | 导出完整统计数据 JSON（供二次分析或 `--from-json` 复用） |
| `--digest-out <path>` | 导出脱敏轻量摘要 JSON（约 4–8 KB，供 Agent Skill 撰写点评） |
| `--from-json <path>` | 直接从已有统计 JSON 重新渲染 HTML，无需重扫日志 |
| `--commentary <path>` | 注入自定义 / Agent 生成的 `AICommentary` JSON |
| `--no-open` | 生成后不自动打开浏览器 |

---

## 报告里有什么？

生成的 `ai-wrapped-2026.html` 是一个**完全自包含的单文件网页**（所有 CSS、JS、图表逻辑全部内联，离线双击即可打开）：

### 第一屏：核心 Bento Grid 分享卡（发圈 C 位）
- **年度 AI 人格 & 毒舌金句**：如「深夜架构师」「赛博包工头」「Prompt 诗人」「全栈调度官」等，附专属徽章与特质标签。
- **年度硬核大字报**：总对话轮数、总 Token 消耗、等价重读几套《三体》、估算 API 账单（USD）、活跃天数与最长连续打卡天数。
- **模型宠幸榜**：Claude / Codex(GPT) / Gemini / DeepSeek / Qwen 占比一目了然。
- **GitHub 风格年度热力图**：全年 365/366 天活跃密度悬浮可查。
- **礼貌度 vs 暴躁度双极条**：统计你说过多少次「谢谢/请」vs「不对/重来」，评出「赛博圣人」「冷静指挥官」或「赛博包工头」。
- **最肝时刻 & 年度关键词云**：记录凌晨最晚一次互动、最长连续攻关与年度高频主题词。

### 第二屏：深度故事流（留给自己复盘）
- **24 小时作息分布图**：一眼看出你的灵感峰值在上午还是凌晨 2 点。
- **月度趋势与主力工具迁徙**：回顾这一年你是怎么在不同模型和工具间切换的。
- **年度代表性攻关复盘**：记录今年最值得纪念的几次硬仗。
- **Top 项目分布**：随顶部「防社死打码开关」实时在 `Project #1` 与真实项目名之间切换。

---

## 隐私与安全承诺

我们深知开发者的聊天记录里藏着代码架构、业务思路和各种密钥，因此 **AI Wrapped 从第一行代码就坚持 Local-First**：

1. **只读指定本地日志路径**：仅扫描上文支持矩阵中列出的本地工具日志目录及你手动传入的 `--extra-file`，绝不扫描无关文件夹。
2. **全程零联网**：Python 统计引擎与生成的 HTML 均不发起任何外部 HTTP 请求；连海报导出也使用原生 Canvas 2D 离线绘制，不加载任何外部 CDN。
3. **内置多维自动脱敏**：脱敏引擎自动剥离常见 API Key（`sk-...`、`ghp_...`、`AIza...`、`Bearer ...`）、邮箱、手机号、IP 地址、本机绝对路径与 URL Token 参数，并将项目名映射为 `Project #1`、`Project #2`。
4. **Agent Skill 最小暴露原则**：使用 Skill 模式时，Agent 仅读取 4–8 KB 的已脱敏统计摘要来写点评，不读取也不外传你的原始聊天全文。
5. **仓库防误提交保护**：`.gitignore` 默认屏蔽 `ai-wrapped-*.html`、`wrapped-*.json` 等个人产出文件，避免误传到公开仓库。

---

## 目录结构

```text
ai-wrapped/
├── SKILL.md                  # 跨工具通用 Agent Skill 定义（Claude Code / Codex / Antigravity / Cursor）
├── install.sh                # 一键安装/软链脚本
├── pyproject.toml            # 零依赖标准 Python 包配置
├── README.md                 # 项目说明文档
├── src/ai_wrapped/
│   ├── schema.py             # 共享数据契约（SessionRecord / WrappedReport / AICommentary）
│   ├── adapters/             # 各 AI 工具本地日志与导出文件适配器
│   ├── sanitizer.py          # 敏感信息脱敏与 LLM 轻量摘要生成器
│   ├── analytics.py          # 年度统计引擎与人格判定
│   ├── renderer.py           # 安全 JSON 注入与 HTML 渲染器
│   ├── template.html         # 离线单文件交互式报告与原生 Canvas 海报导出
│   └── cli.py                # 命令行入口
└── tests/                    # 单元测试
```

---

## License

[MIT](LICENSE)
