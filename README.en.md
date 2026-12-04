# AI Year Report

[简体中文](README.md) | **English**

Generate a local year-in-review from your AI coding agent logs: HD PNG posters, a 6-scene WebGL 3D particle animation, and 9:16 vertical videos.

<table>
  <tr>
    <td><img src="assets/demo-3x4-cyber-en.png" alt="Cyber Neon 3:4 English Poster Demo" /></td>
    <td><img src="assets/demo-3x4-cyber-en-p2.png" alt="Cyber Neon 3:4 English Usage Breakdown Demo" /></td>
    <td><img src="assets/demo-story-cyber-en.png" alt="Interactive 6-Chapter Story Animation Demo" /></td>
  </tr>
</table>

*Previews above use synthetic data. The generated single-file HTML supports switching between English/Chinese, 5 themes (Cyber Neon / Obsidian Gold / Crimson Night / Editorial Light / Retro Terminal), 3 aspect ratios (`3:4` / `9:16` / `16:9`), a Hide Cost & Dates toggle, interactive 3D playback, and local 9:16 video export.*

---

## Features

- **Offline & Local**: Log parsing, analytics, poster rendering, native WebGL 3D particle morphing (4,100 particles across 6 scenes), and video capture all run on your machine.
- **Zero External Dependencies**: Pure Python 3.9+ standard library. Automatically exports crisp PNGs headlessly when Chrome or Edge is present.
- **Multi-Tool Aggregation**: Discovers and deduplicates logs from 22 local AI tools (including multi-account and multi-profile setups), plus `.zip` / `.json` / `.jsonl` / `.md` archive imports for 10 chat formats.
- **Optional Agent Commentary**: Produces a redacted summary digest (`≤ 7.5 KB`) so your host agent can write tailored bilingual commentary and re-render in seconds.

---

## Quick Start

### Install as an Agent Skill (Recommended)

```sh
npx skills add carb-on-agent/ai-year-report --skill ai-year-report
```

Select your coding agents (Claude Code, Codex, Cursor, Antigravity, etc.), then ask:

> Generate my 2026 AI Year Report in English

Without installing, you can also point any terminal-capable agent directly at the repository:

> Clone https://github.com/carb-on-agent/ai-year-report and follow `skills/ai-year-report/SKILL.md` to generate my 2026 AI Year Report with `--lang en`.

### Run via CLI

```sh
# With uvx (no clone required)
uvx --from git+https://github.com/carb-on-agent/ai-year-report.git ai-year-report --year 2026 --lang en --no-open

# Or directly from a local clone (use `python` on Windows)
python3 skills/ai-year-report/scripts/run.py --year 2026 --lang en --no-open
```

This writes `ai-year-report-<year>.html` alongside an HD `.png`. Open the HTML in Chrome, Edge, or Safari and click **Export Video** to render and download a 17-second 9:16 `MP4` locally.

---

## Supported Sources

| Method | Tools / Formats |
| :--- | :--- |
| **Auto-Scan (22 Tools)** | Claude Code, Codex CLI, Cursor, Antigravity, OpenCode, Gemini CLI, Cline, Roo Code, Kilo Code, Kiro, DeepSeek Harness, GitHub Copilot, Copilot CLI, Continue, Goose, Qwen Code, Pi Agent, Amp, LM Studio, Zed AI, Aider, Trae |
| **Archive Import (10 Formats)** | ChatGPT, Claude.ai, DeepSeek, Cherry Studio, Chatbox, Gemini Takeout, Open WebUI, Copilot, Windsurf, Aider (`.zip` / `.json` / `.jsonl` / `.md` via `--extra-file`) |

[Scan paths and environment variables](skills/ai-year-report/references/scoring-and-schema.md#31-22-款本机-ai-编程工具默认自动扫描并去重)

---

## How It Works

```text
1. Collect    Scan local tool logs + optional archives  →  SessionRecord
2. Analyze    Tokens / API cost / heatmap / badges / 5-axis AI Score  →  report.json
3. Digest     Redact paths, repo names & secrets into digest.json  →  optional commentary.json
4. Render     Merge into HD PNG + single-file HTML (poster + 3D story + video export)
```

### 5-Axis AI Score (0–99)

Computed purely from local metrics using `score = 100 × x / (x + half_point)` (no cross-user percentiles):

| Dimension | Weight | Metric | 50-pt Baseline |
| :--- | :---: | :--- | :---: |
| Activity | 25% | Active days | 90 days |
| Compute | 25% | Total estimated tokens | 50M tokens |
| Depth | 20% | Longest session turns | 40 turns |
| Tooling | 15% | Avg. tool calls per turn | 2.0 / turn |
| Streak | 15% | Longest active streak | 14 days |

- **Scope & Redaction**: Covers session logs present on disk using your local timezone. Equivalent API cost resolves sub-model rates when available (Opus / Haiku / Flash / mini / o1 / o3 / R1) with a 10% Prompt Cache factor and falls back to model-family defaults. Rendered HTML strips raw paths, repository names, and prompt snippets by default (pass `--include-raw` to keep them), and lets you customize your signature, filter sensitive keywords from the word cloud, or load a local music track in the browser.
- **Specs**: Full formulas, thresholds, adapter paths, and JSON schemas are documented in [references/scoring-and-schema.md](skills/ai-year-report/references/scoring-and-schema.md). Agent workflow instructions live in [SKILL.md](skills/ai-year-report/SKILL.md).

---

<details>
<summary>Local Install, CLI Options & Testing</summary>

### Local Install

```sh
git clone https://github.com/carb-on-agent/ai-year-report.git
cd ai-year-report
./install.sh
```

By default, `install.sh` symlinks into detected `~/.agents/skills`, `~/.claude/skills`, `~/.codex/skills`, `~/.gemini/config/skills`, and `~/.cursor/skills` directories (supports `--copy`, `--all`, `--target <dir>`, `--force`, and `--uninstall`).

Claude Code plugin marketplace:

```sh
claude plugin marketplace add .
claude plugin install ai-year-report@ai-year-report
```

### CLI Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--year` | Current year | Target year (local timezone) |
| `--lang` | `zh` | Language: `en` or `zh` |
| `--ratio` | `3:4` | Aspect ratio: `3:4`, `9:16`, `16:9` |
| `--theme` | `cyber` | Theme: `cyber`, `obsidian`, `netease`, `light`, `terminal` |
| `--mode` | `poster` | Default HTML view: `poster` or `story` |
| `--sources` | All local tools | Comma-separated source filter, e.g. `claude_code,codex,antigravity,cursor,opencode,gemini_cli,cline_family,kiro,deepseek_harness` |
| `--extra-file` | — | Import `.zip` / `.json` / `.jsonl` / `.md` chat archives (repeatable) |
| `--merge` | — | Merge multiple same-year `report.json` files from different machines and recompute streaks/scores |
| `--doctor` | `False` | Diagnostic mode: inspect local source detection and session counts without generating HTML |
| `--signature` | — | Optional signature rendered on posters, Story Mode, and 9:16 video (max 32 chars) |
| `--output` | `ai-year-report-<year>.html` | Output HTML path (HD `.png` saved alongside it) |
| `--no-html` | `False` | Export JSON/digest only without writing HTML or PNG |
| `--no-open` | `False` | Do not auto-open the browser (UI flags are persisted in HTML) |

### Running Tests

```sh
PYTHONPATH=skills/ai-year-report/scripts TZ=Asia/Shanghai python3 -m unittest discover -s tests -v
```

</details>

## License

[MIT](LICENSE)
