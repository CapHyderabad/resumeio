#!/usr/bin/env bash
set -euo pipefail

# Resumeio local installer for macOS and Linux.
# Installs the Python engine into an isolated virtualenv, sets up the canonical
# Agent Skill, and initializes a user-private workspace outside any git repo.

RESUMEIO_HOME="${RESUMEIO_HOME:-$HOME/.resumeio}"
VENV_DIR="$RESUMEIO_HOME/venv"
SKILL_STORE="$RESUMEIO_HOME/skills/resumeio"
WORKSPACE_DIR="${RESUMEIO_WORKSPACE:-$RESUMEIO_HOME/workspace}"
BIN_DIR="${RESUMEIO_BIN_DIR:-$HOME/.local/bin}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

SOURCE_SPEC="$REPO_ROOT"
LINK_PLATFORMS=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --from)
      SOURCE_SPEC="$2"
      shift 2
      ;;
    --skip-skill-links)
      LINK_PLATFORMS=0
      shift
      ;;
    -h|--help)
      cat <<'EOF'
Usage: install.sh [--from <path-or-package>] [--skip-skill-links]

Installs Resumeio into $HOME/.resumeio/venv, initializes $HOME/.resumeio/workspace,
and links the canonical Resumeio Agent Skill for supported AI assistants.
EOF
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

find_python() {
  for cand in python3.13 python3.12 python3.11 python3; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >/dev/null 2>&1; then
        command -v "$cand"
        return 0
      fi
    fi
  done
  return 1
}

PYTHON_BIN="$(find_python || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "Error: Python 3.11 or newer is required." >&2
  echo "  macOS (Homebrew): brew install python@3.13" >&2
  echo "  Ubuntu/Debian:    sudo apt-get update && sudo apt-get install -y python3.12 python3.12-venv" >&2
  exit 1
fi

echo "Using Python: $PYTHON_BIN ($("$PYTHON_BIN" --version))"
mkdir -p "$RESUMEIO_HOME"
chmod 700 "$RESUMEIO_HOME"

echo "1/4 Creating isolated virtualenv at $VENV_DIR..."
"$PYTHON_BIN" -m venv "$VENV_DIR"

echo "2/4 Installing Resumeio engine from $SOURCE_SPEC..."
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
"$VENV_DIR/bin/python" -m pip install "$SOURCE_SPEC"

mkdir -p "$BIN_DIR"
ln -sf "$VENV_DIR/bin/resumeio" "$BIN_DIR/resumeio"

echo "3/4 Installing canonical Resumeio Agent Skill..."
mkdir -p "$(dirname "$SKILL_STORE")"
if [[ -d "$REPO_ROOT/.agents/skills/resumeio" ]]; then
  rm -rf "$SKILL_STORE"
  cp -R "$REPO_ROOT/.agents/skills/resumeio" "$SKILL_STORE"
fi

if [[ "$LINK_PLATFORMS" -eq 1 && -d "$SKILL_STORE" ]]; then
  for target_root in \
    "$HOME/.claude/skills" \
    "$HOME/.gemini/skills" \
    "$HOME/.gemini/config/skills" \
    "$HOME/.codex/skills"; do
    mkdir -p "$target_root"
    ln -sfn "$SKILL_STORE" "$target_root/resumeio"
  done
fi

echo "4/4 Initializing isolated user workspace at $WORKSPACE_DIR..."
RESUMEIO_WORKSPACE="$WORKSPACE_DIR" "$VENV_DIR/bin/resumeio" init-workspace >/dev/null

echo ""
echo "Resumeio installation complete!"
echo "  CLI binary:   $BIN_DIR/resumeio"
echo "  Workspace:    $WORKSPACE_DIR"
echo "  Agent Skill:  $SKILL_STORE"
echo ""
echo "Ensure $BIN_DIR is on your PATH, then verify:"
echo "  resumeio --help"
echo "  resumeio status"
