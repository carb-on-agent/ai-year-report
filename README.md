# AI Year Report

**简体中文** | [English](README.en.md)

本地优先、零第三方依赖的个人 AI 年度使用报告生成器。自动聚合本机多款 AI 编程工具的年度对话日志，离线生成**高清统计海报（PNG）**、**WebGL 3D 粒子 6 幕交互动画**与 **9:16 竖屏短视频**，并由宿主 Agent 基于脱敏指标撰写专属年度评语。

<table>
  <tr>
    <td><img src="assets/demo-3x4-cyber.png" alt="暗黑霓虹 3:4 示范海报" /></td>
    <td><img src="assets/demo-3x4-light.png" alt="极简杂志白 3:4 示范海报" /></td>
    <td><img src="assets/demo-story-cyber.png" alt="6 幕交互式年度动画示范" /></td>
  </tr>
</table>

> 以上示例均由合成数据生成。打开产出的单文件离线 HTML，即可播放 **6 幕 3D 粒子年度动画**、**本地合成 9:16 竖屏短视频**，并实时切换 **中/英文界面**、**5 套主题皮肤**（暗黑霓虹 / 黑曜黑金 / 网易红黑 / 极简杂志白 / 复古终端）、**3 种画幅比例**（`3:4` / `9:16` / `16:9`）、**中英双语年度总结**与**「隐去金额与日期」**隐私分享模式。

---

## 核心特性

- **100% 本地离线**：日志扫描、统计聚合、海报渲染、WebGL 3D 粒子动画（4,100 颗粒子 / 6 幕形态变换）与短视频合成均在本机完成，不向外部上传原始对话。
- **零第三方依赖**：核心引擎仅依赖 Python 3.9+ 标准库；检测到本机 Chrome / Edge 时自动静默导出高清 PNG，未检测到时也可在离线 HTML 中一键导出。
- **多端自动聚合与去重**：内置 11 款主流 AI 编程工具适配器（兼容同机多账号与多 Profile），同时支持导入 5 种主流聊天客户端的 `.zip` / `.json` 导出归档。

### 支持的数据源

| 类型 | 支持列表 |
| :--- | :--- |
| **本机自动扫描（11 款）** | Claude Code、Codex CLI、Cursor、Antigravity、OpenCode、Gemini CLI、Cline、Roo Code、Kilo Code、Kiro、DeepSeek Harness |
| **手动导出导入（5 种，支持 `.zip` / `.json`）** | ChatGPT、Claude.ai、DeepSeek、Cherry Studio、Chatbox（通过 `--extra-file` 指定） |

---

## 快速开始

### 方式一：安装为 Agent Skill（推荐）

```sh
npx skills add carb-on-agent/ai-year-report --skill ai-year-report
```

按提示选择目标 AI 工具（Claude Code、Codex、Cursor、Antigravity 等）。安装完成后，直接向 Agent 发送指令：

> 生成我的 2026 AI 年度报告

Agent 将自动扫描本机日志、读取脱敏后的指标摘要生成中英双语评语，并返回高清 `PNG` 海报与单文件离线 `HTML`。

### 方式二：免安装直接调用

在 Claude Code、Cursor 或 Codex 等支持终端工具的 Agent 中直接发送以下指令：

> 克隆 https://github.com/carb-on-agent/ai-year-report 到本机，按仓库中的 `skills/ai-year-report/SKILL.md` 生成我的 2026 AI 年度报告，并返回生成的 PNG 和 HTML 文件路径。

### 导出与发布 9:16 短视频

1. 用新版 Chrome、Edge 或 Safari 双击打开生成的 `ai-year-report-<年份>.html`（可先切换皮肤、语言或开启「隐去金额与日期」）。
2. 点击顶部 **「导出短视频」**，等待约 17 秒，自动在本地下载 9:16 竖屏 `MP4` 视频。
3. 直接拖入小红书 / 抖音 / 视频号 / X 网页端发布，或通过 AirDrop / 微信文件传输助手传至手机，在 App 内配上背景音乐后发布。

---

## 工作原理与评分体系

生成流程分为 **4 个独立阶段**，确保原始对话数据始终留在本地：

```text
1. 采集与去重     扫描 11 款本地工具日志 + 可选 --extra-file (.zip/.json)  →  SessionRecord
2. 确定性统计     汇总 Token / API 等价费用 / 24h 热力图 / 勋章 / 5 维协同分 →  report.json
3. 脱敏摘要评语   剥离路径、项目名与凭据并压缩为 ≤7.5KB digest.json       →  commentary.json
4. 离线交互渲染   合并输出高清 PNG + 单文件 HTML（3D 粒子动画 + 9:16 短视频）
```

### AI 协同分（0–99 分）公式说明

引擎完全离线运行，**不虚构任何全网排名或百分位**。终页展示的「AI 协同分」由 5 项客观指标按权重汇总，单项均采用平滑饱和函数 `score = 100 × x / (x + 半饱和基准)` 计算：

| 维度 | 权重 | 指标口径 | 50 分半饱和基准 |
| :--- | :---: | :--- | :---: |
| **活跃度** | 25% | 全年活跃天数 | 90 天 |
| **算力规模** | 25% | 估算总 Token 数 | 5,000 万 Token |
| **协作深度** | 20% | 单次会话最长轮数 | 40 轮 |
| **工具调度** | 15% | 轮均工具调用次数 | 2.0 次 / 轮 |
| **习惯耐力** | 15% | 最长连续活跃天数 | 14 天 |

> 完整评分公式、标签与勋章阈值、适配器路径及 JSON 数据契约见 [skills/ai-year-report/references/scoring-and-schema.md](skills/ai-year-report/references/scoring-and-schema.md)；Agent 执行流程与评语 Prompt 规范见 [skills/ai-year-report/SKILL.md](skills/ai-year-report/SKILL.md)。

---

## 隐私与统计说明

- **隐私保护**：所有解析、统计与渲染均在本机执行。默认渲染 HTML 时会剥离原始项目名、本机路径、API Key、私钥与原始对话片段；喂给宿主 Agent 的 `digest.json` 经过严格脱敏且体积控制在 `≤ 7.5 KB`。
- **统计口径**：仅统计本机现存的历史会话日志，时间戳统一按本机时区归属年份与时段；「API 价格」依据各模型家族公开 API 阶梯价及 Prompt Cache 10% 折价估算，仅作订阅价值与用量参考。

---

<details>
<summary>CLI 直接运行、本地安装与参数参考（进阶）</summary>

### 1. 通过 `uvx` 或 Python 直接运行

无需手动克隆仓库，使用 `uvx` 即可运行：

```sh
uvx --from git+https://github.com/carb-on-agent/ai-year-report.git ai-year-report --year 2026 --output ./ai-year-report-2026.html --no-open
```

在本地仓库根目录执行时，可将 `--from git+...` 替换为 `--from .`，或直接使用 Python 3.9+ 运行（Windows 环境请将 `python3` 替换为 `python`）：

```sh
python3 skills/ai-year-report/scripts/run.py --year 2026 --output ./ai-year-report-2026.html --no-open
```

### 2. 本地安装（`install.sh` / Claude Code Marketplace）

```sh
git clone https://github.com/carb-on-agent/ai-year-report.git
cd ai-year-report
./install.sh
```

`install.sh` 默认在已检测到的 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`、`~/.gemini/config/skills`、`~/.cursor/skills` 目录下创建软链接，支持 `--copy`、`--all`、`--target <目录>`、`--force` 与 `--uninstall`。

也可在仓库根目录通过 Claude Code 原生插件市场安装：

```sh
claude plugin marketplace add .
claude plugin install ai-year-report@ai-year-report
```

### 3. 常用 CLI 参数

| 参数 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `--year` | 当年 | 统计目标年份（按本机时区归属） |
| `--ratio` | `3:4` | 海报比例：`3:4`（竖版）、`9:16`（长图）、`16:9`（横版） |
| `--theme` | `cyber` | 主题皮肤：`cyber`（暗黑霓虹）、`obsidian`（黑曜黑金）、`netease`（网易红黑）、`light`（极简杂志白）、`terminal`（复古终端） |
| `--mode` | `poster` | HTML 默认视图：`poster`（海报工作台）或 `story`（直接进入 6 幕年度动画） |
| `--lang` | `zh` | 海报与界面语言：`zh`（中文）或 `en`（英文） |
| `--sources` | 全部本机工具 | 逗号分隔限定扫描来源，如 `claude_code,codex,antigravity,cursor,opencode,gemini_cli,cline_family,kiro,deepseek_harness` |
| `--extra-file` | — | 导入 ChatGPT、Claude.ai、DeepSeek、Cherry Studio 或 Chatbox 的 `.zip` / `.json` 导出文件（可重复指定） |
| `--output` | `ai-year-report-<year>.html` | HTML 输出路径，默认在同目录生成同名 `.png` 海报 |
| `--no-html` | `False` | 仅统计并导出 JSON / 摘要，不生成 HTML 与 PNG（适用于分步 Pipeline 第 1 阶段） |
| `--no-open` | `False` | 生成完成后不自动打开浏览器（CLI 指定的 `--theme` / `--ratio` / `--mode` / `--lang` 会持久化写入 HTML） |

### 4. 运行单元测试

```sh
PYTHONPATH=skills/ai-year-report/scripts TZ=Asia/Shanghai python3 -m unittest discover -s tests -v
```

</details>

---

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
