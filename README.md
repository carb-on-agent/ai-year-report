# AI Year Report（AI 年度报告 / AI Wrapped）

AI Year Report 把本机的年度 AI 使用记录汇成一张高清 PNG 海报。它自动读取 Claude Code、Codex、Antigravity 和 Cursor 的本地记录，也支持手动导入聊天备份。统计、绘图与导出在本机运行。

需要 Python 3.9 或更高版本。引擎仅用标准库。直接导出 PNG 需要本机有可用的 Chromium 系浏览器，如 Chrome 或 Edge。未检测到浏览器时，命令会保留离线 HTML，打开后点「保存高清 PNG」即可。

## 快速开始

以下示例以 `carb-on-agent/ai-year-report` 为 GitHub 发布地址。远程安装需要可访问的仓库，已有本地仓库时可直接使用各节的本地命令。

### 1. 用 npx 安装 Agent Skill

```sh
npx skills add carb-on-agent/ai-year-report --skill ai-year-report
```

选择 Claude Code、Codex、Cursor、Antigravity 或 GitHub Copilot 等目标 Agent。安装后对它说「生成我的 2026 AI 年度报告」。在本地仓库根目录安装时使用 `npx skills add . --skill ai-year-report`。

### 2. 用 uvx 直接出图

```sh
uvx --from git+https://github.com/carb-on-agent/ai-year-report.git ai-year-report --year 2026 --output ./ai-year-report-2026.html --no-open
```

在本地仓库根目录，把 `--from git+https://github.com/carb-on-agent/ai-year-report.git` 换成 `--from .` 即可。也可以在 Python 虚拟环境中运行 `python -m pip install .`，然后使用同一个 `ai-year-report` 命令。

### 3. 复制一句话给 AI

> 克隆 https://github.com/carb-on-agent/ai-year-report 到本机，用 Python 运行仓库里的 skills/ai-year-report/scripts/run.py，传入 --year 2026 --output ./ai-year-report-2026.html --no-open，把生成的 PNG 和 HTML 给我。

已克隆时可以直接运行下面的命令。Windows PowerShell 和 CMD 使用 `python` 代替 `python3`。

```sh
python3 skills/ai-year-report/scripts/run.py --year 2026 --output ./ai-year-report-2026.html --no-open
```

### 4. 用 install.sh 安装本地 Skill

在 macOS、Linux 或已安装 Bash 的环境中执行。

```sh
git clone https://github.com/carb-on-agent/ai-year-report.git
cd ai-year-report
./install.sh
```

默认在已检测到的 Agent 中创建软链。支持的 Skill 父目录为 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`、`~/.gemini/config/skills` 和 `~/.cursor/skills`。用 `--copy` 安装独立副本，`--all` 安装到全部五处，`--target <父目录>` 追加安装位置，`--force` 覆盖已有目标，`--uninstall` 卸载。自定义位置卸载时传入同一个 `--target`。

Claude Code 的原生 marketplace 也可以从本地仓库注册。运行 `claude plugin marketplace add .`，再运行 `claude plugin install ai-year-report@ai-year-report`。

## 海报和数据

上述 2026 年示例在输出目录生成 `ai-year-report-2026.png` 和 `ai-year-report-2026.html`。海报展示年度人格与 AI 年度评语、Token 用量（含缓存命中率与 API 等价账单）、按 Token 占比的模型分布、按轮数占比的工具分布、最晚使用时间、单次最长对话和活跃日历。使用 Agent Skill 运行时，Agent 会自动基于脱敏摘要写入一句定制年度评语；离线直跑也会自动生成默认评语。HTML 支持切换 4 套皮肤、3 种画幅、一键「隐去金额与日期」脱敏模式并保存高清 PNG。

| 选项 | 可用值 |
| --- | --- |
| `--ratio` | `3:4` 小红书／评论区（默认）、`9:16` 朋友圈、`16:9` 横图 |
| `--theme` | `cyber` 暗黑霓虹（默认）、`netease` 网易红黑、`light` 极简杂志白、`terminal` 复古终端 |
| `--year` | 统计年份，默认为当年 |
| `--sources` | 用逗号限定自动扫描的来源，如 `claude_code,codex` |
| `--extra-file` | 导入 ChatGPT 的 `conversations.json` 或 Cherry Studio／Chatbox 的 JSON 备份，可重复使用 |
| `--output` | HTML 输出路径，PNG 默认存为同目录同名文件 |
| `--no-open` | 后台生成文件，完成后不打开浏览器 |

统计范围是本机仍保留的日志及手动导入的文件。Token 优先取日志计数，缺失时按文本估算。若结果为 0 次会话，可更换年份或导入聊天备份。

## 源码与测试

Skill 位于 [skills/ai-year-report](skills/ai-year-report)。Skill、CLI 和 Python 包共用其 `scripts/ai_year_report/` 下的源码与海报模板。在仓库根目录执行以下测试命令。

```sh
PYTHONPATH=skills/ai-year-report/scripts python3 -m unittest discover -s tests -v
```

Windows 也可先在虚拟环境中执行 `python -m pip install .`，再运行 `python -m unittest discover -s tests -v`。

## 许可证

MIT
