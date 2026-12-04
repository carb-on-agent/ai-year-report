# AI Year Report · Your 2026 AI Year in Review

[简体中文](README.md) | **English**

Turn your local AI coding logs into an **HD Wrapped Poster**, a **6-Chapter Interactive 3D Story Animation**, and an **Offline 9:16 Vertical Video** — complete with a custom roast written by your own AI.

- **100% Local-First & Private**: Stats, posters, 3D animations, and vertical video rendering all run offline on your machine. Raw chats are never uploaded.
- **Zero External Dependencies**: Pure Python 3.9+ standard library only. Auto-exports crisp PNGs when Chrome/Edge is detected, and lets you play interactive animations & export 9:16 MP4/WebM videos right inside the single-file offline HTML.
- **Auto-Scans & Deduplicates 11 AI Coding Tools**: Automatically discovers local logs across **Claude Code, Codex CLI, Cursor, Antigravity, OpenCode, Gemini CLI, Cline / Roo Code / Kilo Code, Kiro, and DeepSeek Harness** (including multi-account & multi-profile setups).

<table>
  <tr>
    <td><img src="assets/demo-3x4-cyber-en.png" alt="Cyber Neon 3:4 English Poster Demo" /></td>
    <td><img src="assets/demo-story-cyber-en.png" alt="Interactive 6-Chapter Story Animation Demo" /></td>
  </tr>
</table>

> Generated from synthetic demo data. Open the offline HTML to play the **6-chapter interactive Story Mode**, **render a 9:16 vertical video offline** (ready for X / TikTok / Reels / Shorts), switch between **English & Chinese**, **4 themes** (Cyber Neon / Crimson Night / Editorial Light / Retro Terminal), **3 aspect ratios** (`3:4` / `9:16` / `16:9`), and toggle **Hide Cost & Dates** for privacy-safe sharing.

---

## Quick Start (One Sentence)

### Option 1: Install as an Agent Skill (Recommended)

```sh
npx skills add carb-on-agent/ai-year-report --skill ai-year-report
```

Select your AI coding agents (Claude Code, Codex, Cursor, Antigravity, etc.), then simply ask:

> Generate my 2026 AI Year Report in English

Your agent will scan your local logs, write a personalized roast based strictly on anonymized metrics, and hand back your HD `PNG` + offline interactive `HTML`.

### Option 2: Zero-Install Prompt

Paste this directly into Claude Code / Cursor / Codex:

> Clone https://github.com/carb-on-agent/ai-year-report locally, follow `skills/ai-year-report/SKILL.md` to generate my 2026 AI Year Report with `--lang en`, and give me the PNG and HTML.

---

## Privacy & Accounting Notes

- Everything runs 100% locally. By default, raw prompts, API keys, and real repository paths are stripped before rendering.
- Only local session logs still present on your machine are counted. The "API Value" column estimates equivalent public API pricing (with Prompt Cache discounts) for subscription ROI reference.

---

<details>
<summary>CLI Usage, Flags & Local Install (Advanced)</summary>

### 1. Run directly with `uvx`

```sh
uvx --from git+https://github.com/carb-on-agent/ai-year-report.git ai-year-report --year 2026 --lang en --output ./ai-year-report-2026.html --no-open
```

Or run directly with Python 3.9+ from a cloned repo:

```sh
python3 skills/ai-year-report/scripts/run.py --year 2026 --lang en --output ./ai-year-report-2026.html --no-open
```

### 2. Local install via `install.sh` or Claude Code Marketplace

```sh
git clone https://github.com/carb-on-agent/ai-year-report.git
cd ai-year-report
./install.sh
```

### 3. CLI Options

| Flag | Description |
| :--- | :--- |
| `--year` | Target year (defaults to current year) |
| `--lang` | `en` (English) or `zh` (Chinese, default) |
| `--ratio` | `3:4` Portrait (default), `9:16` Story/Vertical, `16:9` Wide (great for X) |
| `--theme` | `cyber` (default), `netease`, `light`, `terminal` |
| `--mode` | `poster` (default) or `story` (launch directly into the 6-chapter animation) |
| `--sources` | Comma-separated source filter, e.g. `claude_code,codex,cursor,opencode,gemini_cli,cline_family,kiro,deepseek_harness` |
| `--extra-file` | Import exported `.zip` / `.json` archives from ChatGPT, Claude.ai, DeepSeek, Cherry Studio, or Chatbox (repeatable) |
| `--output` | Output HTML path (HD PNG is saved alongside it by default) |
| `--no-open` | Do not auto-open browser after generation |

### 4. Run Unit Tests

```sh
PYTHONPATH=skills/ai-year-report/scripts python3 -m unittest discover -s tests -v
```

</details>

## License

MIT
