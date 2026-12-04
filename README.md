# AI Year Report · 你的 2026 AI 年度报告

**简体中文** | [English](README.en.md)

把本机的年度 AI 对话记录做成**高清海报** + **WebGL 3D 立体粒子 6 幕年度动画** + **9:16 竖屏短视频**，并让你的 AI 结合数据给你写一句毒舌/走心年度评语。

- **100% 本地离线**：统计、画图、3D 粒子动画与短视频合成全部在本机完成，绝不上传原始对话。
- **零第三方依赖**：仅需 Python 3.9+ 标准库；检测到 Chrome / Edge 时后台直出高清 PNG，打开离线 HTML 还能直接体验 **纯原生 WebGL 3D 粒子变形宇宙（1,900+ 景深发光粒子 + 6 幕几何形态）** 并**一键离线导出 9:16 短视频**（直发抖音 / 小红书 / X）。
- **自动多端去重**：自动扫描本机 **Claude Code、Codex CLI、Cursor、Antigravity、OpenCode、Gemini CLI、Cline / Roo Code / Kilo Code、Kiro、DeepSeek Harness** 共 11 款主流 AI 编程工具（含同机多账号与多 Profile）。

<table>
  <tr>
    <td><img src="assets/demo-3x4-cyber.png" alt="暗黑霓虹 3:4 示范海报" /></td>
    <td><img src="assets/demo-3x4-light.png" alt="极简杂志白 3:4 示范海报" /></td>
    <td><img src="assets/demo-story-cyber.png" alt="6 幕沉浸式年度动画与 9:16 短视频示范" /></td>
  </tr>
</table>

> 以上为合成数据示范图。打开生成的离线 HTML 可一键体验 **6 幕年度回忆动画**、**本地合成 9:16 竖屏短视频**、一键切换 **中/英文（EN）**、**4 套皮肤**（暗黑霓虹 / 网易红黑 / 极简杂志白 / 复古终端）与 **3 种画幅**（小红书 `3:4` / 抖音朋友圈 `9:16` / X 横图 `16:9`），内置**小红书 / X / 抖音专属文案**与**「隐去金额与日期」**防社死开关。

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

---

## 工作原理与评分说明

整个生成流程分为 **4 个透明阶段**，所有原始日志仅在本机处理：

```text
1. 本地扫描去重   11 款 AI 编程工具日志 / 可选导入 zip/json  →  统一 SessionRecord
2. 确定性硬统计   Token / API 价格 / 热力图 / 勋章 / 5 维 AI 协同分  →  report.json
3. 脱敏 AI 评语   剥离路径/项目名/密钥压缩为 ≤7.5KB digest.json  →  Agent 写 1 句毒舌评语
4. 离线交互渲染   合并输出高清 PNG + 单文件 HTML（6 幕 3D 粒子变形动画 + 9:16 短视频）
```

### AI 协同分（0–99 分）完全公开公式

本项目 100% 离线运行，**绝不编造“打败全国 99% 用户”之类的假排名**。终页展示的「AI 协同分」由 5 个正向客观维度加权计算，每个维度使用同一饱和映射 `score = 100 × x / (x + 基准值)`：

| 维度 | 权重 | 指标 | 50 分基准值 |
| :--- | :---: | :--- | :---: |
| **活跃度** | 25% | 全年活跃天数 | 90 天 |
| **算力规模** | 25% | 总 Token 消耗 | 5,000 万 Token |
| **协作深度** | 20% | 单次最长对话轮数 | 40 轮 |
| **工具调度** | 15% | 轮均工具调用次数 | 2.0 次 / 轮 |
| **习惯耐力** | 15% | 最长连续活跃天数 | 14 天 |

> 完整规则、标签阈值与 Agent 评语 Prompt 规范见 [skills/ai-year-report/SKILL.md](skills/ai-year-report/SKILL.md)。

---

## 隐私与统计边界

- 所有统计与渲染都在本机完成，默认不输出任何原始对话片段、API Key 或真实项目路径。
- 仅统计本机仍保留的本地会话日志；账单栏按公开 API 价格与 Prompt Cache 折价换算为「API 价格」，仅供订阅回本参考。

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
| `--ratio` | `3:4` 小红书/图文（默认）、`9:16` 抖音/朋友圈、`16:9` X/横图 |
| `--theme` | `cyber` 暗黑霓虹（默认）、`netease` 网易红黑、`light` 极简杂志白、`terminal` 复古终端 |
| `--mode` | `poster` 海报工作台（默认）或 `story`（打开浏览器直进 6 幕沉浸式年度动画） |
| `--lang` | `zh` 中文（默认）或 `en` 英文海报与动画（适合发 X / 海外社区） |
| `--sources` | 逗号限定扫描来源，如 `claude_code,codex,cursor,opencode,gemini_cli,cline_family,kiro,deepseek_harness` |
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
