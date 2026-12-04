# AI Year Report · 你的 2026 AI 年度报告

把本机的年度 AI 对话记录做成一张高清海报，并让你的 AI 结合数据给你写一句年度评语。

- **100% 本地离线**：统计与画图全部在本机完成，绝不上传原始对话。
- **零第三方依赖**：仅需 Python 3.9+ 标准库；检测到 Chrome / Edge 时后台直出高清 PNG。
- **自动多端去重**：自动扫描 **Claude Code、Codex CLI、Antigravity、Cursor**（含多账号 / 多 Profile），也支持直接拖入 **ChatGPT、Claude.ai、DeepSeek** 官方导出 `.zip`（免解压）。

<table>
  <tr>
    <td><img src="assets/demo-3x4-cyber.png" alt="暗黑霓虹 3:4 示范海报" /></td>
    <td><img src="assets/demo-3x4-light.png" alt="极简杂志白 3:4 示范海报" /></td>
  </tr>
</table>

> 以上为合成数据示范图。打开生成的离线 HTML 可一键切换 **4 套皮肤**（暗黑霓虹 / 网易红黑 / 极简杂志白 / 复古终端）、**3 种画幅**（小红书 `3:4` / 朋友圈 `9:16` / 横图 `16:9`），并支持一键**「隐去金额与日期」**方便发工作群。

---

## 怎么用（最简单的方式）

### 方式一：装成 Skill，之后一句话出图（推荐）

```sh
npx skills add carb-on-agent/ai-year-report --skill ai-year-report
```

安装时勾选你的 AI 工具（Claude Code、Codex、Cursor、Antigravity 等）。装好后直接对它说：

> 生成我的 2026 AI 年度报告

Agent 会自动统计本机日志、写一句专属年度评语，并把高清 `PNG` 和离线 `HTML` 直接交给你。

### 方式二：不想装任何东西，直接复制一句话给 AI

> 克隆 https://github.com/carb-on-agent/ai-year-report 到本机，按仓库里的 skills/ai-year-report/SKILL.md 生成我的 2026 AI 年度报告，把 PNG 和 HTML 给我。

想把手机和网页版对话（ChatGPT / Claude.ai / DeepSeek）一起算进去？把官网导出的 `.zip` 路径一并发给 AI 即可，无需解压，多账号导出包会自动去重合并。

---

## 隐私与统计边界

- 所有统计与渲染都在本机完成，默认不输出任何原始对话片段、API Key 或真实项目路径。
- 本地 Coding 工具仅统计本机仍保留的历史日志；网页与 App 端数据通过各平台官方导出的 `.zip` / `.json` 补齐（一份官网导出包天然汇总你手机与多台电脑的云端对话）。
- 账单栏按公开 API 价格与 Prompt Cache 折价换算为「API 等价账单」，仅供订阅回本参考。

---

<details>
<summary>命令行直接运行、参数表与本地安装（进阶）</summary>

### 1. 用 `uvx` 一行直出（无需手动克隆）

```sh
uvx --from git+https://github.com/carb-on-agent/ai-year-report.git ai-year-report --year 2026 --output ./ai-year-report-2026.html --no-open
```

本地仓库目录运行时，把 `--from git+...` 换成 `--from .` 即可。也可以直接用 Python 运行：

```sh
python3 skills/ai-year-report/scripts/run.py --year 2026 --output ./ai-year-report-2026.html --no-open
```

Windows PowerShell / CMD 将 `python3` 换为 `python`。

### 2. 用 `install.sh` 或 Claude Code Marketplace 本地安装

```sh
git clone https://github.com/carb-on-agent/ai-year-report.git
cd ai-year-report
./install.sh
```

`install.sh` 默认在已检测到的 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`、`~/.gemini/config/skills`、`~/.cursor/skills` 创建软链（支持 `--copy`、`--all`、`--target <目录>`、`--force`、`--uninstall`）。

Claude Code 原生插件市场也可在仓库根目录注册：

```sh
claude plugin marketplace add .
claude plugin install ai-year-report@ai-year-report
```

### 3. 常用参数

| 选项 | 说明 |
| :--- | :--- |
| `--year` | 统计年份，默认当年 |
| `--ratio` | `3:4` 小红书/评论区（默认）、`9:16` 朋友圈、`16:9` 横图 |
| `--theme` | `cyber` 暗黑霓虹（默认）、`netease` 网易红黑、`light` 极简杂志白、`terminal` 复古终端 |
| `--sources` | 逗号限定扫描来源，如 `claude_code,codex,antigravity,cursor` |
| `--extra-file` | 导入 ChatGPT、Claude.ai、DeepSeek、Cherry Studio 或 Chatbox 的 `.zip` / `.json` 导出文件，可重复指定 |
| `--output` | HTML 输出路径，PNG 默认存为同目录同名文件 |
| `--no-open` | 后台静默生成，完成后不自动打开浏览器 |

### 4. 运行单元测试

```sh
PYTHONPATH=skills/ai-year-report/scripts python3 -m unittest discover -s tests -v
```

</details>

## License

MIT
