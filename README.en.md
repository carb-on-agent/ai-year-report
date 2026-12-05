# AI Year Report

[简体中文](README.md) | **English**

Generate a local year-in-review from your AI coding agent logs: HD PNG posters, a 6-scene WebGL 3D particle animation, and 9:16 vertical videos.

<table>
  <tr>
    <td><img src="assets/demo-3x4-cyber-en.png" alt="Cyber Neon 3:4 English Report Demo" /></td>
    <td><img src="assets/demo-3x4-cyber-en-p2.png" alt="Cyber Neon 3:4 English Usage Profile Demo" /></td>
    <td><img src="assets/demo-story-cyber-en.png" alt="Interactive 6-Chapter Story Animation Demo" /></td>
  </tr>
</table>

*Previews above use synthetic data. The generated single-file HTML supports switching between English/Chinese, 5 themes (Cyber Neon / Obsidian Gold / Crimson Night / Editorial Light / Retro Terminal), 3 aspect ratios (`3:4` / `9:16` / `16:9`), a Privacy Mask toggle, HD exports (single PNG, combined 2-page long PNG, 8-image 3:4 story pack ZIP), and local 9:16 `MP4` rendering (23s full recap or 6s motion poster).*

---

## Features

- **Offline & Local**: Log parsing, analytics, dual-page poster rendering, native WebGL 3D particle morphing (4,100 particles across 6 scenes), zero-dependency ZIP story pack export, and video capture all run on your machine.
- **Deep Real-Log Insights**: Beyond tokens, heatmaps, and the 5-axis score, automatically mines Prompt Cache hit rate & savings, longest offline break, AI code lines & top languages, pasted error count, active companion hours, one-shot rate, and per-model politeness contrast.
- **Zero External Dependencies**: Pure Python 3.9+ standard library. Automatically exports crisp PNGs headlessly when Chrome or Edge is present.
- **Multi-Tool Aggregation**: Discovers and deduplicates logs from 11 local AI coding tools (including multi-account and multi-profile setups), plus `.zip` / `.json` archive imports for 5 chat clients.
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

This writes `ai-year-report-<year>.html` alongside an HD `.png`. Open the HTML in Chrome, Edge, or Safari:
- Click **Save PNG ▾** in the top toolbar to save the current HD PNG, stitch a **Combined 2-Page Long PNG**, or download an **8-Image Story Pack (ZIP)** (6 3:4 story slides + P1/P2 posters);
- Click **Video** to switch between **Full Recap (23s)** and **Motion Poster (6s)** and render a 9:16 `MP4` locally with the built-in warm retrospective soundtrack and beat-synced SFX (Story Mode and UI controls also include offline tactile SFX).

---

## Supported Sources

| Method | Tools / Formats |
| :--- | :--- |
| **Auto-Scan (11 Tools)** | Claude Code, Codex CLI, Cursor, Antigravity, OpenCode, Gemini CLI, Cline, Roo Code, Kilo Code, Kiro, DeepSeek Harness |
| **Archive Import (5 Formats)** | ChatGPT, Claude.ai, DeepSeek, Cherry Studio, Chatbox (`.zip` / `.json` via `--extra-file`) |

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

- **Scope & Redaction**: Covers session logs present on disk using your local timezone. Equivalent API cost uses public model-family rates with a 10% Prompt Cache factor. Rendered HTML strips raw paths, repository names, and prompt snippets by default (pass `--include-raw` to keep them).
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
| `--extra-file` | — | Import `.zip` / `.json` chat archives (repeatable) |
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
