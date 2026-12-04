# AI Year Report 评分公式、数据源与数据契约参考

本文档是 `skills/ai-year-report/SKILL.md` 的补充参考规范，作为**统计口径、评分阈值、数据源路径与 JSON 契约**的单一事实来源（对应实现：`scripts/ai_year_report/schema.py`、`adapters/`、`analytics.py`、`sanitizer.py`、`cli.py`）。

---

## 1. 4 阶段本地优先架构与隐私边界

```text
[1. 采集与去重]   22 款本地 AI 编程工具 + 可选 --extra-file (.zip/.json/.jsonl/.md)  →  SessionRecord
        ↓
[2. 确定性硬统计] Token / API 价格 / 热力图 / 5 维 AI 协同分 / 雷达 / 勋章 / 节日彩蛋 → report.json
        ↓
[3. 脱敏摘要评语] sanitizer 剥离凭据/路径/原始项目名生成 ≤7.5KB digest.json → 宿主 Agent 生成 commentary.json
        ↓
[4. 离线重渲染]   merge 合并 → 高清 PNG + 单文件离线 HTML（6 幕 3D 粒子动画 + 9:16 短视频）
```

### 隐私与脱敏规则
- **离线处理**：扫描、统计、HTML 渲染、WebGL 3D 粒子动画与 9:16 短视频导出均在本机完成，不依赖外部网络。
- **默认剥离 `*_raw` 字段**：渲染 HTML 前默认清空 `projects_raw`、`late_night.latest_moment.snippet_raw`、`late_night.longest_session.project_raw`（传入 `--include-raw` 时保留）。
- **正则脱敏（`sanitizer.sanitize_text`）**：自动替换为安全占位符：
  - PEM 私钥区块/头 → `[REDACTED_PRIVATE_KEY]`
  - JWT Token → `[REDACTED_JWT]`
  - `Bearer` / `Basic` 认证凭据 → `[REDACTED_TOKEN]`
  - URL 内嵌账号密码（`scheme://user:pass@host`）→ `scheme://user:[REDACTED]@host`
  - `sk-` / `ghp_` / `github_pat_` / `AIza` / `AKIA` / `xox*` 密钥 → `[REDACTED_KEY]`
  - URL 查询参数敏感字段（`token` / `api_key` / `secret` / `password` 等）→ `[REDACTED]`
  - 邮箱 → `[REDACTED_EMAIL]`；本机绝对路径（macOS/Linux/Windows）→ `[REDACTED_PATH]`
  - IPv4 → `[REDACTED_IP]`；中国大陆及国际手机号 → `[REDACTED_PHONE]`
- **项目代号稳定映射**：按会话轮数降序将末级目录名稳定映射为 `Project #1`、`Project #2`…，`digest.json` 的 `projects_safe` 与 `notable_sessions[*].project_safe` 使用同一归一化目录名。
- **伪用户消息过滤（`is_synthetic_user_message`）**：自动排除 `<SYSTEM_MESSAGE>`、`<environment_context>`、`<external_codex_...>`、`[Orca...]`、`# Diff comments` 等框架注入消息，避免虚增对话轮数与凌晨统计。
- **摘要体积上限**：`digest.json` 经逐级裁切控制在 `≤ 7,500 bytes`（UTF-8 紧凑 JSON）。

---

## 2. 评分公式与确定性规则

### 2.1 AI 协同分（`fun_stats.synergy_score`，0–99 分）
基于本机客观数据计算（不涉及跨用户排名）。每个维度通过同一饱和映射计算单维分 `score = clamp(round(100 × x / (x + half_point)), 1, 99)`（`x <= 0` 时为 `0`），再按权重加权求和（无对话时总分为 `0`，有对话时为 `1–99`）：

| Key | 维度 | 权重 | 指标 | 50 分半饱和点 (`half_point`) |
| :--- | :--- | :---: | :--- | :---: |
| `activity` | 活跃度 (`Activity`) | 25% | 全年活跃天数 (`active_days`) | 90 天 |
| `compute` | 算力规模 (`Compute`) | 25% | 总估算 Token (`estimated_tokens`) | 50,000,000 |
| `depth` | 协作深度 (`Depth`) | 20% | 单次最长对话轮数 (`longest_session.turns`) | 40 轮 |
| `tooling` | 工具调度 (`Tooling`) | 15% | 轮均工具调用 (`tool_calls / total_turns`) | 2.0 次 / 轮 |
| `streak` | 习惯耐力 (`Streak`) | 15% | 最长连续活跃天数 (`longest_streak`) | 14 天 |

### 2.2 五维能力雷达（`fun_stats.radar`）
- 饱和函数：`_sat(val, half_point, floor=12, cap=98) = clamp(round(98 × val / (val + half_point)), 12, 98)`（`val <= 0` 时取 `12`）。
- 5 个维度：
  1. `熬夜指数`：`_sat(late_pct, 14.0)`
  2. `礼貌指数`：`clamp(round(polite_ratio × 100), 10, 99)`
  3. `指挥欲`：`_sat(tools_per_turn, 2.2)`
  4. `死磕度`：`_sat(longest_turns, 45.0)`
  5. `专一度`：`clamp(round(top_model_pct), 15, 99)`

### 2.3 算力段位（`fun_stats.tier`）

| 等级 | 中文称号 | 英文称号 | 图标 | 净 Token 门槛 (`estimated_tokens`) |
| :---: | :--- | :--- | :---: | :--- |
| `Lv.6` | 算力吞金兽 | Compute Titan | 🌌 | `≥ 300,000,000` (300M) |
| `Lv.5` | 重度炼丹师 | Heavy Alchemist | 🔥 | `≥ 100,000,000` (100M) |
| `Lv.4` | 高频 AI 驭手 | Power Pilot | ⚡ | `≥ 30,000,000` (30M) |
| `Lv.3` | 效率觉醒者 | Velocity Builder | 🚀 | `≥ 5,000,000` (5M) |
| `Lv.2` | AI 深度同行者 | Deep Collaborator | ✨ | `≥ 500,000` (500K) |
| `Lv.1` | 赛博探索者 | Cyber Explorer | 🌱 | `< 500,000` |

### 2.4 语气标签与作息规则
- **礼貌率**：`polite_ratio = polite_count / (polite_count + impatient_count)`（分母为 0 时默认 `0.5`）。
- **语气标签（`tone.style_label`）**：
  - `polite_ratio >= 0.65` → `赛博圣人` (`Cyber Saint`)
  - `polite_ratio <= 0.35` → `赛博包工头` (`Cyber Foreman`)
  - 其余 → `冷静指挥官` (`Calm Commander`)
- **凌晨口径区分**：
  - `late_night.late_sessions` / `late_pct` / `latest_moment` 优先级：本地时间 **00:00–04:59**（`0 <= hour < 5`）。
  - `fun_stats.daypart_pct` 三段昼夜分布：白天 `06:00–17:59` (`day`)、晚上 `18:00–23:59` (`evening`)、凌晨 `00:00–05:59` (`late`)。
- **时区口径**：所有带时区时间戳（含 `Z` 或偏移量）统一转换为**本机本地时区**后再判定年份、日期与小时，确保本地跨年与熬夜时段准确一致。

### 2.5 默认年度人格（`persona`，按优先级自上而下首次命中）

| 优先级 | `code` | 中文人格 | 英文人格 (`title_en`) | 判定阈值 |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `NIGHT-ARCHITECT` | 深夜架构师 | Night Architect | `late_pct >= 18.0` 或（有会话且 `peak_hour ∈ {0,1,2,3,4}`） |
| 2 | `CYBER-FOREMAN` | 赛博包工头 | Cyber Foreman | `polite_ratio <= 0.35` 且 `impatient_count >= 5` |
| 3 | `DEBUG-BERSERKER` | 极限调试狂魔 | Debug Berserker | `longest_turns >= 40` 或 `avg_turns_per_session >= 12.0` |
| 4 | `FULLSTACK-DISPATCHER` | 全栈调度官 | Full-Stack Dispatcher | `tool_calls / total_turns >= 1.2` 或 `len(sources) >= 3` 或 `len(models) >= 3` |
| 5 | `GENTLE-COCREATOR` | 温柔共创者 | Gentle Co-Creator | `polite_ratio >= 0.70` 且 `polite_count >= 5` |
| 6 | `PROMPT-POET` | Prompt 诗人 | Prompt Poet | 兜底默认 |

### 2.6 年度成就勋章（`fun_stats.achievements`，按顺序最多解锁 6 枚）

| 图标 | 勋章名 | 解锁条件 |
| :---: | :--- | :--- |
| 🌙 | 修仙大成 | `latest_moment.time < "05:00"` |
| 😇 | 赛博圣人 | `polite_ratio >= 0.72` 且 `polite_count + impatient_count >= 5` |
| 💢 | 铁血甲方 | 未命中赛博圣人，且 `impatient_count >= 30` |
| 🌌 | 算力吞金兽 | `estimated_tokens >= 100,000,000` |
| ⚡ | 千万级玩家 | 未命中算力吞金兽，且 `estimated_tokens >= 10,000,000` |
| 🔧 | 万次指挥官 | `tool_calls >= 10,000` |
| 🛠️ | 工具指挥官 | 未命中万次指挥官，且 `tool_calls >= 2,000` |
| 🐉 | 百轮死磕王 | `longest_session.turns >= 100` |
| 🎭 | 多模型端水大师 | `len(models) >= 2` 且第二模型占比 `>= 15.0%` |
| 🔥 | 连击不掉线 | `longest_streak >= 7` |
| 🗓️ | 周末也在卷 | `weekend_pct >= 20.0` |

### 2.7 特殊节日彩蛋（`fun_stats.holiday_egg`）
检测 6 个固定公历日期：`01-01`（元旦）、`02-14`（情人节）、`05-01`（劳动节）、`10-01`（国庆节）、`11-11`（双十一）、`12-25`（圣诞节）。命中多个节日时选取**当日对话轮数最高**的节日（轮数相同时按公历先后），并与 `milestones` 中的节日彩蛋保持一致。

### 2.8 API 价格、字数与时间折算
- **Token 估算回落**：若日志无真实 Token 字段，按中文字符 `1.5 字/token`、其他字符 `4 字/token` 估算。
- **公开 API 阶梯参考价（USD / 1M tokens）**：
  - 优先按子型号匹配：`Claude Opus`（`$15.00 / $75.00`）、`Claude Haiku`（`$0.80 / $4.00`）、`Claude Sonnet`（`$3.00 / $15.00`）、`Gemini Flash-Lite`（`$0.10 / $0.40`）、`Gemini Flash`（`$0.15 / $0.60`）、`GPT/Codex nano`（`$0.10 / $0.40`）、`GPT/Codex mini`（`$0.25 / $2.00`）、`o1/o3`（`$10.00 / $40.00`）、`DeepSeek R1/Reasoner`（`$0.55 / $2.19`）。
  - 未命中子型号时回落至模型家族默认价：`Claude`（`$3.00 / $15.00`）、`Codex/GPT`（`$2.50 / $10.00`）、`Gemini`（`$1.25 / $5.00`）、`DeepSeek`（`$0.27 / $1.10`）、`Qwen`（`$0.40 / $1.20`）、`Other`（`$1.50 / $6.00`）。
  - **Prompt Cache 折价与省钱估算**：`cached_input_tokens` 按对应模型输入单价的 **10%** 计费，并同步在 `fun_stats` 中产出 `cache_saved_usd`（按 90% 差价估算省下的费用）与 `cache_hit_pct`（缓存命中率）。
- **生活化换算**：
  - `books_equivalent`：`total_chars / 880,000`（《三体》全集约 88 万字）
  - `saved_hours`：`ai_output_chars / 2,500`（按 2,500 字符/小时估算节省打字时间），`saved_workdays = saved_hours / 8`
  - `coffee_cups`：`round(estimated_cost_usd × 7.2 / 15)`（`$1 ≈ ¥7.2`，单杯咖啡 `¥15`）

---

## 3. 支持的数据源与 CLI 参数

### 3.1 22 款本机 AI 编程工具（默认自动扫描并去重）

| `--sources` 名称 | `SessionRecord.source` | 默认路径 / 环境变量 |
| :--- | :--- | :--- |
| `claude_code` | `claude_code` | `$CLAUDE_CONFIG_DIR/projects`、`~/.claude/projects`、`$XDG_CONFIG_HOME/claude/projects`、`~/.config/claude/projects` |
| `codex` | `codex` | `$CODEX_HOME/{sessions,archived_sessions}`（默认 `~/.codex/`，支持 `.jsonl` / `.jsonl.zst`） |
| `antigravity` | `antigravity` | `~/.gemini/{antigravity-cli,antigravity,antigravity-ide}/brain/*/.system_generated/logs/transcript.jsonl` |
| `cursor` | `cursor` | Cursor `User/globalStorage/state.vscdb` 与 `workspaceStorage/*/state.vscdb`（macOS / Linux / Windows） |
| `opencode` | `opencode` | `$XDG_DATA_HOME/opencode`、`~/.local/share/opencode` 等下的 `opencode.db` 与旧版 JSON 存储 |
| `gemini_cli` | `gemini_cli` | `$GEMINI_DATA_DIR` 或 `~/.gemini/tmp`（支持新版 `chats/session-*.json` 与旧版 `.json`） |
| `cline_family`（或单独 `cline` / `roo_code` / `kilo_code`） | `cline` / `roo_code` / `kilo_code` | Code / Code - Insiders / Cursor / Windsurf / VSCodium / Trae / Trae CN 下对应扩展 `globalStorage/*/tasks/` |
| `kiro` | `kiro` | Kiro CLI `kiro-cli/data.sqlite3` 与 Kiro IDE `globalStorage/kiro.kiroagent/` |
| `deepseek_harness` | `deepseek_harness` | `$DSH_HOME/sessions`（默认 `~/.dsh`，支持 `.jsonl.zstd` 与 `projcache`） |
| `copilot_chat` | `copilot_chat` | Code、Code - Insiders、VSCodium 的 User 下 `workspaceStorage/*/{chatSessions,GitHub.copilot-chat/transcripts}` 与 `globalStorage/emptyWindowChatSessions` |
| `copilot_cli` | `copilot_cli` | `$COPILOT_HOME/session-state` 或 `~/.copilot/session-state` |
| `continue_dev` | `continue_dev` | `$CONTINUE_GLOBAL_DIR/sessions` 或 `~/.continue/sessions` |
| `goose` | `goose` | `$GOOSE_SESSION_DIR`、`$XDG_DATA_HOME/goose/sessions`、`~/.local/share/goose/sessions`、`%APPDATA%/Block/goose/data/sessions` |
| `qwen_code` | `qwen_code` | `$QWEN_DATA_DIR`、`~/.qwen/{tmp,projects}` |
| `pi_agent` | `pi_agent` | `$PI_CODING_AGENT_SESSION_DIR`、`$PI_CODING_AGENT_DIR/sessions`、`~/.pi/agent/sessions` |
| `amp` | `amp` | `$AMP_DATA_DIR/threads`、`$XDG_DATA_HOME/amp/threads`、`~/.local/share/amp/threads`、`%APPDATA%/amp/threads` |
| `lm_studio` | `lm_studio` | `$LMSTUDIO_HOME/conversations`、`~/.lmstudio/conversations`、`~/.cache/lm-studio/conversations` |
| `zed` | `zed` | `$ZED_THREADS_DB`，或 Zed 数据目录下 `threads/threads.db`（macOS Application Support、Linux XDG_DATA_HOME、Windows LOCALAPPDATA / APPDATA） |
| `aider` | `aider` | `$AIDER_HISTORY_PATHS` 或常用开发目录下的 `.aider.chat.history.md`（深度 3，最多 1500 个目录） |
| `trae` | `trae` | Trae、Trae CN 的 `User/{globalStorage,workspaceStorage/*}/state.vscdb` |

### 3.2 10 种外部导出格式（通过 `--extra-file` 导入，支持 `.zip` 免解压与 `.json` / `.jsonl` / `.md`）

| 客户端 | `SessionRecord.source` | `source_label` |
| :--- | :--- | :--- |
| ChatGPT 官方导出 | `chatgpt_export` | `ChatGPT` |
| Claude.ai 官方导出 | `claude_export` | `Claude Web` |
| DeepSeek 官方导出 | `deepseek_export` | `DeepSeek` |
| Cherry Studio 备份 | `cherry_studio` | `Cherry Studio` |
| Chatbox 备份 | `chatbox` | `Chatbox` |
| Google Takeout · Gemini Apps | `gemini_takeout` | `Gemini Web` |
| Open WebUI | `open_webui` | `Open WebUI` |
| VS Code Chat Export | `copilot_export` | `GitHub Copilot` |
| Windsurf Cascade Markdown | `windsurf_export` | `Windsurf` |
| Aider Markdown | `aider_export` | `Aider` |

### 3.3 完整 CLI 参数表（`run.py` / `ai-year-report`）

| 参数 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `--year` | 当前年份 | 统计的目标年份（按本地时区） |
| `--output` | `ai-year-report-<year>.html` | 输出单文件交互式 HTML 路径 |
| `--json-out` | `None` | 导出完整 `WrappedReport` JSON 路径 |
| `--digest-out` | `None` | 导出 ≤7.5KB 脱敏 `digest.json` 路径 |
| `--commentary` | `None` | 读取并合并宿主 Agent 生成的 `commentary.json` |
| `--from-json` | `None` | 从已有 `report.json` 直接加载（配合 `--commentary` 秒级重渲染） |
| `--merge` | `None` | 合并多台设备生成的同一年份 `report.json`（支持传入多个路径，与 `--from-json` 互斥） |
| `--doctor` | `False` | 诊断模式：逐项检查本机各工具日志扫描状态并打印汇总，不生成报告 |
| `--extra-file` | `None` | 额外导入外部 `.zip`/`.json`/`.jsonl`/`.md` 聊天导出，可重复指定 |
| `--sources` | 全部 22 款工具 | 逗号限定本地数据源（自动去重，已选 `cline_family` 时忽略子别名） |
| `--ratio` | `3:4` | 海报画幅：`3:4` / `9:16` / `16:9` |
| `--theme` | `cyber` | 海报皮肤：`cyber` / `obsidian` / `netease` / `light` / `terminal` |
| `--mode` | `poster` | 默认打开视图：`poster`（海报工作台）或 `story`（6 幕 3D 动画） |
| `--lang` | `zh` | 界面与海报语言：`zh` / `en` |
| `--signature` | `""` | 可选海报与动画页眉署名（如 `@yourname`，最多 32 字符） |
| `--png-out` | 与 HTML 同名 `.png` | 指定高清 PNG 输出路径 |
| `--no-png` | `False` | 跳过无头浏览器 PNG 直出 |
| `--no-html` | `False` | 仅统计与导出 JSON/摘要，不生成 HTML 与 PNG（适合分步第 1 阶段） |
| `--no-open` | `False` | 生成完成后不自动打开浏览器 |
| `--include-raw` | `False` | 在 HTML 中保留 `*_raw` 原始项目名与片段（默认严格剥离） |
| `--version` | — | 输出版本号 |

> 通过 `--theme` / `--ratio` / `--mode` / `--lang` 指定的参数会持久化写入 HTML 载荷的 `meta.ui_defaults`，即使开启 `--no-open` 后由用户双击打开 HTML 依然生效；打开时 URL Query 参数拥有更高优先级。

---

## 4. JSON 数据契约摘要

### 4.1 `WrappedReport`（`report.json` 顶层字段）
- `meta`: `year`, `generated_at`, `version`, `sources_found`, `total_files_scanned`, `warnings`（渲染进 HTML 时额外注入 `ui_defaults`）
- `overview`: `total_sessions`, `total_turns`, `user_messages`, `assistant_messages`, `total_chars`, `estimated_tokens`, `input_tokens`, `cached_input_tokens`, `output_tokens`, `estimated_cost_usd`, `books_equivalent`, `books_label`, `active_days`, `longest_streak`, `tool_calls`, `avg_turns_per_session`
- `models`: `[{family, sessions, turns, tokens, pct}]`
- `sources`: `[{source, label, sessions, turns, pct}]`
- `heatmap`: 全年 365/366 天 `[{date, count, level}]`（`level` 为 `0..4` 四分位）
- `hourly`: 长度 24 的整数组（0..23 点真实用户发言分布）
- `monthly`: 固定 12 个月 `[{month, sessions, turns, top_source, top_model}]`
- `tone`: `polite_count`, `impatient_count`, `polite_ratio`, `style_label`, `top_polite_words`, `top_impatient_words`, `catchphrases`
- `late_night`: `late_sessions`, `late_pct`, `peak_hour`, `chronotype`, `latest_moment`, `longest_session`
- `persona`: `code`, `title`, `title_en`, `badge`, `traits`, `summary`
- `top_keywords` / `projects_raw` / `projects_safe`
- `ai_commentary`: 见 4.3
- `fun_stats`: 25 个扩展趣味统计字段（`weekend_pct`, `daypart_pct`, `tier`, `radar`, `achievements`, `busiest_day`, `synergy_score`, `synergy_breakdown`, `holiday_egg` 等）
- `milestones`: 双语年度客观节点列表 `[{date, tag, tag_en, headline, headline_en, detail, detail_en}]`

### 4.2 `digest.json`（喂给宿主 Agent 的脱敏摘要）
顶层字段：`year`, `sources_found`, `overview`, `models`, `sources`, `tone`, `late_night`（已剔除 `*_raw`）, `persona_default`, `fun_summary`（含 `synergy_score`, `synergy_breakdown`, `achievements`, `holiday_egg`, `tier`, `weekend_pct`, `busiest_weekday`, `busiest_day`, `coffee_cups`）, `top_keywords`, `projects_safe`, `monthly_samples`, `notable_sessions`。

### 4.3 `commentary.json`（宿主 Agent 生成并回灌的点评契约）

```json
{
  "persona_title": "4到6字中文年度人格（同步覆盖 persona.title）",
  "persona_title_en": "2 to 4 word English persona title (syncs persona.title_en)",
  "roast_line": "1句24到46字中文年度评语，抓住2个真实数据的反差感",
  "roast_line_en": "1 punchy English sentence (<110 chars) grounded in the same real stats",
  "share_copy": "2行简明客观的年度总结（在 HTML 顶栏「总结」弹窗中提供一键复制）"
}
```

> 可选向后兼容扩展字段：`persona_subtitle`（字符串）、`highlights`（对象数组，每项含 `month`/`title`/`summary`/`tag`，最多保留 5 条）。当前海报与动画主视图不强依赖这两个扩展字段，保持精简 5 字段即可。
