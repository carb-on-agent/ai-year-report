#!/usr/bin/env bash
set -euo pipefail

SKILL_NAME="ai-wrapped"
MODE="symlink"
INSTALL_ALL=false
FORCE=false
UNINSTALL=false
CUSTOM_TARGETS=()

# 解析脚本所在真实目录
SOURCE_PATH="${BASH_SOURCE[0]}"
while [ -L "$SOURCE_PATH" ]; do
  DIR="$(cd -P "$(dirname "$SOURCE_PATH")" && pwd)"
  SOURCE_PATH="$(readlink "$SOURCE_PATH")"
  [[ "$SOURCE_PATH" != /* ]] && SOURCE_PATH="$DIR/$SOURCE_PATH"
done
REPO_DIR="$(cd -P "$(dirname "$SOURCE_PATH")" && pwd)"

usage() {
  cat <<'EOF'
AI Wrapped — Agent Skill 一键安装脚本

用法:
  ./install.sh [选项]

选项:
  --copy              复制文件到 Skill 目录（默认使用软链接，方便 git pull 自动更新）
  --all               为全部 4 个常见 Agent 目录安装（即使部分工具尚未在本机初始化）
  --target <dir>      额外指定自定义 Skill 安装父目录（可重复传入）
  --force             若目标路径已存在普通目录或文件，先删除再覆盖
  --uninstall         从已检测到的 Agent Skill 目录卸载 ai-wrapped
  -h, --help          显示本帮助信息

默认自动检测以下本机已存在的 Agent 环境:
  - Claude Code:  ~/.claude/skills/ai-wrapped
  - Codex CLI:    ~/.codex/skills/ai-wrapped
  - Antigravity:  ~/.gemini/config/skills/ai-wrapped
  - Cursor:       ~/.cursor/skills/ai-wrapped
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --copy)
      MODE="copy"
      shift
      ;;
    --all)
      INSTALL_ALL=true
      shift
      ;;
    --force)
      FORCE=true
      shift
      ;;
    --uninstall)
      UNINSTALL=true
      shift
      ;;
    --target)
      if [[ $# -lt 2 ]]; then
        echo "错误: --target 需要传入目录路径" >&2
        exit 1
      fi
      CUSTOM_TARGETS+=("$2")
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "错误: 未知参数 '$1'" >&2
      usage >&2
      exit 1
      ;;
  esac
done

# 校验仓库关键文件
if [[ "$UNINSTALL" == false ]]; then
  if [[ ! -f "$REPO_DIR/SKILL.md" || ! -d "$REPO_DIR/src/ai_wrapped" ]]; then
    echo "错误: 未在 $REPO_DIR 中找到 SKILL.md 或 src/ai_wrapped，请在仓库根目录运行。" >&2
    exit 1
  fi
fi

# 待检测的 Agent 配置根目录 -> 对应的 skills 父目录
AGENT_NAMES=("Claude Code" "Codex CLI" "Antigravity" "Cursor")
AGENT_ROOTS=("$HOME/.claude" "$HOME/.codex" "$HOME/.gemini" "$HOME/.cursor")
AGENT_SKILL_PARENTS=(
  "$HOME/.claude/skills"
  "$HOME/.codex/skills"
  "$HOME/.gemini/config/skills"
  "$HOME/.cursor/skills"
)

TARGET_LABELS=()
TARGET_DIRS=()

for i in "${!AGENT_NAMES[@]}"; do
  name="${AGENT_NAMES[$i]}"
  root="${AGENT_ROOTS[$i]}"
  parent="${AGENT_SKILL_PARENTS[$i]}"
  target="$parent/$SKILL_NAME"

  if [[ "$UNINSTALL" == true ]]; then
    if [[ -L "$target" || -e "$target" ]]; then
      TARGET_LABELS+=("$name")
      TARGET_DIRS+=("$target")
    fi
  elif [[ "$INSTALL_ALL" == true || -d "$root" ]]; then
    TARGET_LABELS+=("$name")
    TARGET_DIRS+=("$target")
  fi
done

for custom_parent in "${CUSTOM_TARGETS[@]+"${CUSTOM_TARGETS[@]}"}"; do
  TARGET_LABELS+=("Custom")
  TARGET_DIRS+=("${custom_parent%/}/$SKILL_NAME")
done

if [[ "$UNINSTALL" == true ]]; then
  if [[ ${#TARGET_DIRS[@]} -eq 0 ]]; then
    echo "未在默认 Agent 目录中找到已安装的 $SKILL_NAME。"
    exit 0
  fi
  for i in "${!TARGET_DIRS[@]}"; do
    label="${TARGET_LABELS[$i]}"
    target="${TARGET_DIRS[$i]}"
    rm -rf "$target"
    echo "[已卸载] $label -> $target"
  done
  exit 0
fi

if [[ ${#TARGET_DIRS[@]} -eq 0 ]]; then
  echo "未检测到 ~/.claude、~/.codex、~/.gemini 或 ~/.cursor 目录。"
  echo "你可以运行 './install.sh --all' 为全部 Agent 创建目录，或使用 '--target <skills_dir>' 指定目标。"
  exit 1
fi

install_copy() {
  local dest="$1"
  mkdir -p "$dest"
  cp "$REPO_DIR/SKILL.md" "$dest/SKILL.md"
  [[ -f "$REPO_DIR/README.md" ]] && cp "$REPO_DIR/README.md" "$dest/README.md"
  [[ -f "$REPO_DIR/pyproject.toml" ]] && cp "$REPO_DIR/pyproject.toml" "$dest/pyproject.toml"
  rm -rf "$dest/src"
  cp -R "$REPO_DIR/src" "$dest/src"
  find "$dest/src" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
  find "$dest/src" -type f -name "*.pyc" -delete 2>/dev/null || true
}

INSTALLED_COUNT=0

echo "正在安装 $SKILL_NAME (模式: $MODE)..."
echo "源目录: $REPO_DIR"
echo ""

for i in "${!TARGET_DIRS[@]}"; do
  label="${TARGET_LABELS[$i]}"
  target="${TARGET_DIRS[$i]}"
  parent_dir="$(dirname "$target")"
  mkdir -p "$parent_dir"

  if [[ -L "$target" ]]; then
    rm -f "$target"
  elif [[ -e "$target" ]]; then
    if [[ "$FORCE" == true || "$MODE" == "copy" ]]; then
      rm -rf "$target"
    else
      echo "[跳过] $label -> $target 已存在非软链目录（如需覆盖请加 --force 或 --copy）"
      continue
    fi
  fi

  if [[ "$MODE" == "copy" ]]; then
    install_copy "$target"
    echo "[已复制] $label -> $target"
  else
    ln -s "$REPO_DIR" "$target"
    echo "[已软链] $label -> $target -> $REPO_DIR"
  fi
  INSTALLED_COUNT=$((INSTALLED_COUNT + 1))
done

echo ""
if [[ "$INSTALLED_COUNT" -eq 0 ]]; then
  echo "没有完成任何安装，请检查上方提示。"
  exit 1
fi

cat <<EOF
安装完成！共安装到 $INSTALLED_COUNT 个 Agent Skill 目录。

接下来你可以：
  1. 在 Claude Code / Codex / Antigravity / Cursor 中直接说：
     「生成我的 2026 AI 年终总结」或「AI Wrapped」

  2. 或者直接在终端纯离线运行（零依赖）：
     PYTHONPATH="$REPO_DIR/src" python3 -m ai_wrapped.cli --year 2026 --output ./ai-wrapped-2026.html
EOF
