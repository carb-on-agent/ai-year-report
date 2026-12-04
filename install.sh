#!/usr/bin/env bash
set -euo pipefail

script=${BASH_SOURCE[0]}
while [[ -L "$script" ]]; do
  directory=$(cd -P "$(dirname "$script")" && pwd)
  script=$(readlink "$script")
  [[ "$script" == /* ]] || script="$directory/$script"
done
REPO_DIR=$(cd -P "$(dirname "$script")" && pwd)
skill_name=ai-year-report
skill_dir="$REPO_DIR/skills/$skill_name"

usage() {
  cat <<'EOF'
用法  ./install.sh [--copy] [--all] [--target <父目录>] [--force] [--uninstall]
默认软链到本机已有的 .agents、.claude、.codex、.gemini、.cursor 环境。
  --all           安装到全部五处
  --target <目录>  追加 Skill 父目录，可重复传入
  --copy          用独立副本替换目标
  --force         允许用软链替换已有目录或文件
  --uninstall     从默认位置和指定目标卸载
EOF
}

mode=link
install_all=false
force=false
uninstall=false
parents=()
while (($#)); do
  case "$1" in
    --copy) mode=copy ;;
    --all) install_all=true ;;
    --force) force=true ;;
    --uninstall) uninstall=true ;;
    --target)
      parents+=("${2:?--target 需要 Skill 父目录}")
      shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数 $1" >&2; usage >&2; exit 1 ;;
  esac
  shift
done

for relative in .agents/skills .claude/skills .codex/skills .gemini/config/skills .cursor/skills; do
  if [[ "$install_all" == true || -d "$HOME/${relative%%/*}" ]]; then
    parents+=("$HOME/$relative")
  fi
done

if [[ "$uninstall" == false ]]; then
  if [[ ! -f "$skill_dir/SKILL.md" ]]; then
    echo "找不到 Skill 定义文件 $skill_dir/SKILL.md" >&2
    exit 1
  fi
  if [[ ! -f "$skill_dir/scripts/run.py" ]]; then
    echo "找不到 Skill 入口 $skill_dir/scripts/run.py" >&2
    exit 1
  fi
fi

# 保持顺序去重，避免同时传 --target 与自动发现默认目录时重复安装同一路径
dedup_parents=()
for p in "${parents[@]}"; do
  norm="${p%/}"
  [[ -n "$norm" ]] || norm="/"
  seen=false
  for existing in ${dedup_parents[@]+"${dedup_parents[@]}"}; do
    if [[ "$existing" == "$norm" ]]; then
      seen=true
      break
    fi
  done
  if [[ "$seen" == false ]]; then
    dedup_parents+=("$norm")
  fi
done
parents=("${dedup_parents[@]}")

installed=0
for i in "${!parents[@]}"; do
  parent=${parents[$i]}
  target="${parent%/}/$skill_name"
  if [[ ! -L "$target" && ( "$target" -ef "$skill_dir" || "$target" -ef "$REPO_DIR" ) ]]; then
    echo "目标是仓库或 Skill 源目录 $target" >&2
    exit 1
  fi
  if [[ "$uninstall" == true ]]; then
    if [[ -e "$target" || -L "$target" ]]; then
      rm -rf -- "$target"
      echo "已卸载 $target"
    fi
    continue
  fi

  mkdir -p -- "$parent"
  if [[ -L "$target" || "$force" == true || "$mode" == copy ]]; then
    rm -rf -- "$target"
  elif [[ -e "$target" ]]; then
    echo "跳过已有目标 ${target}（可用 --force 或 --copy 替换）" >&2
    continue
  fi

  if [[ "$mode" == copy ]]; then
    mkdir -- "$target"
    tar -C "$skill_dir" --exclude='__pycache__' --exclude='*.pyc' --exclude='*.egg-info' -cf - . |
      tar -C "$target" -xf -
  else
    ln -s -- "$skill_dir" "$target"
  fi
  echo "已安装 $target ($mode)"
  installed=$((installed + 1))
done

if [[ "$uninstall" == false && "$installed" -eq 0 ]]; then
  echo "没有安装 Skill。用 --target 指定其他目录，或用 --all 安装到全部五处。" >&2
  exit 1
fi
