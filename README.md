# AI Year Report

**简体中文** | [English](README.en.md)

从本机 AI 编程工具日志生成个人年度报告：高清 PNG 海报、WebGL 3D 粒子 6 幕动画与 9:16 竖屏短视频。

<table>
  <tr>
    <td><img src="assets/demo-3x4-cyber.png" alt="暗黑霓虹 3:4 主海报示例" /></td>
    <td><img src="assets/demo-3x4-cyber-p2.png" alt="暗黑霓虹 3:4 使用明细示例" /></td>
    <td><img src="assets/demo-3x4-light.png" alt="极简杂志白 3:4 示例海报" /></td>
    <td><img src="assets/demo-story-cyber.png" alt="6 幕 3D 粒子动画示例" /></td>
  </tr>
</table>

*示例图由合成数据生成。打开生成的单文件 HTML 可切换中/英文、5 套主题（暗黑霓虹 / 黑曜黑金 / 绯红暗夜 / 极简杂志白 / 复古终端）、3 种比例（`3:4` / `9:16` / `16:9`）、隐去金额与日期、自定义署名/词云隐私筛选/本地配乐，并播放 3D 粒子动画或导出 9:16 短视频。*

---

## 特性

- **本地离线运行**：日志扫描、统计聚合、海报绘制、WebGL 3D 粒子动画（4,100 粒子 / 6 幕形态）与短视频录制均在本机完成。
- **零第三方依赖**：纯 Python 3.9+ 标准库实现；检测到本机 Chrome / Edge 时自动导出高清 PNG。
- **多端聚合去重**：自动发现本机 22 款主流 AI 编程工具日志（含多账号 / 多 Profile），支持通过 `--extra-file` 导入 10 种常见客户端的 `.zip` / `.json` / `.jsonl` / `.md` 导出包。
- **Agent 评语协作**：可将脱敏压缩后的指标摘要（`≤ 7.5 KB`）交由宿主 Agent 生成中英双语年度评语，再秒级回灌渲染。

---

## 快速开始

### 作为 Agent Skill 安装（推荐）

```sh
npx skills add carb-on-agent/ai-year-report --skill ai-year-report
```

安装时勾选你的 AI 工具（Claude Code、Codex、Cursor、Antigravity 等），完成后直接对话触发：

> 生成我的 2026 AI 年度报告

不想安装时，也可以直接把仓库交给支持终端的 Agent：

> 克隆 https://github.com/carb-on-agent/ai-year-report，按 `skills/ai-year-report/SKILL.md` 生成我的 2026 AI 年度报告。

### 直接通过命令行运行

```sh
# 使用 uvx（无需手动克隆）
uvx --from git+https://github.com/carb-on-agent/ai-year-report.git ai-year-report --year 2026 --no-open

# 或在本地仓库直接运行（Windows 将 python3 换为 python）
python3 skills/ai-year-report/scripts/run.py --year 2026 --no-open
```

生成完成后会输出 `ai-year-report-<year>.html` 和同名高清 `.png`。用 Chrome、Edge 或 Safari 打开 HTML，点击顶栏 **「导出短视频」** 即可在本地录制并下载 17 秒 9:16 `MP4` 视频。

---

## 支持的数据源

| 方式 | 支持工具 / 格式 |
| :--- | :--- |
| **本机自动扫描（22 款）** | Claude Code、Codex CLI、Cursor、Antigravity、OpenCode、Gemini CLI、Cline、Roo Code、Kilo Code、Kiro、DeepSeek Harness、GitHub Copilot、Copilot CLI、Continue、Goose、Qwen Code、Pi Agent、Amp、LM Studio、Zed AI、Aider、Trae |
| **导出包导入（10 种）** | ChatGPT、Claude.ai、DeepSeek、Cherry Studio、Chatbox、Gemini Takeout、Open WebUI、Copilot、Windsurf、Aider（`.zip` / `.json` / `.jsonl` / `.md`，通过 `--extra-file` 指定） |

[扫描路径与环境变量](skills/ai-year-report/references/scoring-and-schema.md#31-22-款本机-ai-编程工具默认自动扫描并去重)

---

## 工作原理

```text
1. 采集去重   本地日志 / 外部导出包  →  统一 SessionRecord
2. 本地统计   Token / API 估算费用 / 热力图 / 年度记录 / 5 维综合分  →  report.json
3. 脱敏摘要   剥离路径、项目名与常见凭据生成 digest.json  →  可选 Agent commentary.json
4. 离线渲染   合并输出高清 PNG + 单文件离线 HTML（海报 + 3D 动画 + 短视频导出）
```

### 年度综合分（0–99）

由 5 项本地客观指标按饱和函数 `score = 100 × x / (x + 半饱和基准)` 加权得出，不涉及跨用户排名：

| 维度 | 权重 | 指标 | 50 分基准 |
| :--- | :---: | :--- | :---: |
| 活跃天数 | 25% | 全年活跃天数 | 90 天 |
| 总用量 | 25% | 估算总 Token | 5,000 万 |
| 对话深度 | 20% | 单次最长轮数 | 40 轮 |
| 工具调用 | 15% | 轮均工具调用 | 2.0 次 / 轮 |
| 连续打卡 | 15% | 最长连续天数 | 14 天 |

- **数据边界**：统计仅覆盖本机现存日志，按本机时区归属年份；「API 价格」优先按子型号公开价（如 Opus / Haiku / Flash / mini / o1 / o3 / R1）与 Prompt Cache 10% 折价估算，未命中时回落至模型家族参考价；渲染 HTML 时默认剥离原始路径、项目名与对话原文（可通过 `--include-raw` 保留）。
- **详细规范**：评分公式、勋章阈值、数据源路径与 JSON Schema 见 [references/scoring-and-schema.md](skills/ai-year-report/references/scoring-and-schema.md)；Agent 工作流定义见 [SKILL.md](skills/ai-year-report/SKILL.md)。

---

<details>
<summary>本地安装、CLI 参数与开发测试</summary>

### 本地安装

```sh
git clone https://github.com/carb-on-agent/ai-year-report.git
cd ai-year-report
./install.sh
```

`install.sh` 默认软链到已检测到的 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`、`~/.gemini/config/skills`、`~/.cursor/skills`（支持 `--copy`、`--all`、`--target <dir>`、`--force`、`--uninstall`）。

Claude Code 插件市场安装：

```sh
claude plugin marketplace add .
claude plugin install ai-year-report@ai-year-report
```

### CLI 参数

| 参数 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `--year` | 当年 | 目标统计年份（本机时区） |
| `--ratio` | `3:4` | 海报比例：`3:4`、`9:16`、`16:9` |
| `--theme` | `cyber` | 主题皮肤：`cyber`、`obsidian`、`netease`、`light`、`terminal` |
| `--mode` | `poster` | 默认打开视图：`poster` 或 `story` |
| `--lang` | `zh` | 界面与海报语言：`zh` 或 `en` |
| `--sources` | 全部本机工具 | 逗号分隔限定数据源，如 `claude_code,codex,antigravity,cursor,opencode,gemini_cli,cline_family,kiro,deepseek_harness` |
| `--extra-file` | — | 导入 `.zip` / `.json` / `.jsonl` / `.md` 聊天导出文件，可重复指定 |
| `--merge` | — | 合并多台设备生成的同一年份 `report.json`（支持多个路径），无损重算热力图与连续天数 |
| `--doctor` | `False` | 诊断模式：逐项检查本机各工具日志扫描状态并打印汇总，不生成文件 |
| `--signature` | — | 可选海报与动画署名（如 `@yourname`，最多 32 字符） |
| `--output` | `ai-year-report-<year>.html` | HTML 输出路径，同目录默认生成同名 `.png` |
| `--no-html` | `False` | 仅导出 JSON / 摘要，不生成 HTML 与 PNG |
| `--no-open` | `False` | 生成后不自动打开浏览器（样式参数会写入 HTML 默认配置） |

### 运行测试

```sh
PYTHONPATH=skills/ai-year-report/scripts TZ=Asia/Shanghai python3 -m unittest discover -s tests -v
```

</details>

## License

[MIT](LICENSE)
