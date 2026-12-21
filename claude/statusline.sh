#!/usr/bin/env bash
input=$(cat)

MODEL=$(echo "$input" | jq -r '.model.display_name')
DIR=$(echo "$input" | jq -r '.workspace.current_dir')
COST=$(echo "$input" | jq -r '.cost.total_cost_usd // 0')
PCT=$(echo "$input" | jq -r '.context_window.used_percentage // 0' | cut -d. -f1)
DURATION_MS=$(echo "$input" | jq -r '.cost.total_duration_ms // 0')
SESSION_ID=$(echo "$input" | jq -r '.session_id // empty')

CYAN='\033[36m'; GREEN='\033[32m'; YELLOW='\033[33m'; RED='\033[31m'; DIM='\033[2m'; RESET='\033[0m'
FULL_BLOCKS='██████████'; EMPTY_BLOCKS='░░░░░░░░░░'

if [ "$PCT" -ge 90 ]; then BAR_COLOR="$RED"
elif [ "$PCT" -ge 70 ]; then BAR_COLOR="$YELLOW"
else BAR_COLOR="$GREEN"; fi

[ "$PCT" -lt 0 ] && PCT=0; [ "$PCT" -gt 100 ] && PCT=100
FILLED=$((PCT / 10)); EMPTY=$((10 - FILLED))
# Slice from literal strings: `tr` is byte-oriented and mangles multibyte chars.
BAR="${FULL_BLOCKS:0:FILLED}${EMPTY_BLOCKS:0:EMPTY}"

MINS=$((DURATION_MS / 60000)); SECS=$(((DURATION_MS % 60000) / 1000))

BRANCH=""
git rev-parse --git-dir > /dev/null 2>&1 && BRANCH=" | 🌿 $(git branch --show-current 2>/dev/null)"

# Session id, right-aligned on line 1. Claude Code passes the terminal width in
# COLUMNS and reserves 4 columns plus twice statusLine.padding (claude/settings.json).
PADDING=2
RIGHT=""
if [ -n "$SESSION_ID" ]; then
    LEFT_PLAIN="[$MODEL] 📁 ${DIR##*/}$BRANCH"
    # ${#var} counts characters; each emoji (📁, 🌿) occupies two columns.
    LEFT_W=$((${#LEFT_PLAIN} + 1)); [ -n "$BRANCH" ] && LEFT_W=$((LEFT_W + 1))
    GAP=$((${COLUMNS:-0} - 4 - 2 * PADDING - LEFT_W - ${#SESSION_ID}))
    [ "$GAP" -lt 2 ] && GAP=2
    RIGHT="$(printf '%*s' "$GAP" '')${DIM}${SESSION_ID}${RESET}"
fi

echo -e "${CYAN}[$MODEL]${RESET} 📁 ${DIR##*/}$BRANCH${RIGHT}"
COST_FMT=$(printf '$%.2f' "$COST")
echo -e "${BAR_COLOR}${BAR}${RESET} ${PCT}% | ${YELLOW}${COST_FMT}${RESET} | ⏱️ ${MINS}m ${SECS}s"
