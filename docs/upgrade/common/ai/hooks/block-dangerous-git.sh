#!/bin/sh
# PreToolUse hook for the Bash tool (registered in .claude/settings.json).
#
# Denies git operations that must never run under this repository's workflow
# (AGENTS.md) and asks for user confirmation on destructive ones, so the
# guard also works in auto-accept permission modes.
#
# Limits: the hook matches the command text with regular expressions. It is a
# second line of defence that catches the usual spellings, not a sandbox; a
# command can reach the same effect by a spelling the patterns do not know
# (variables, aliases, scripts, other tools). Server-side branch protection
# on main is what actually keeps main safe.
#
# Requires jq to parse the hook payload (jq is a prerequisite tool of this repository). If jq is missing or the payload does not parse, the hook asks
# instead of deciding, so the guard fails safe rather than silently
# allowing everything.

input=$(cat)

emit() {
  # $1: permission decision (deny|ask), $2: reason (escaped by jq)
  jq -cn --arg decision "$1" --arg reason "$2" \
    '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: $decision, permissionDecisionReason: $reason}}'
  exit 0
}

if ! command -v jq >/dev/null 2>&1; then
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"jq is required by this hook but was not found. Install jq (jq is a prerequisite tool of this repository)."}}\n'
  exit 0
fi

cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // empty' 2>/dev/null) ||
  emit ask "Failed to parse the hook payload as JSON. Confirm with the user first."

[ -n "$cmd" ] || exit 0

has() {
  printf '%s' "$cmd" | grep -Eq "$1"
}

is_push=false
if has 'git[[:space:]]+push'; then is_push=true; fi

force_push=false
if [ "$is_push" = true ]; then
  # A refspec that starts with + forces the update as --force does.
  if has 'git[[:space:]]+push[^|;&]*--force' || has 'git[[:space:]]+push[^|;&]*[[:space:]]-f([[:space:]]|$)' ||
    has 'git[[:space:]]+push[^|;&]*[[:space:]]\+[^[:space:]]'; then
    force_push=true
  fi
fi

touches_main=false
if has '[[:space:]:](main|master)([^[:alnum:]_-]|$)'; then touches_main=true; fi

# --- Never allowed ------------------------------------------------------

if [ "$force_push" = true ] && [ "$touches_main" = true ]; then
  emit deny "Force-pushing to main/master is not allowed (AGENTS.md: development flow)."
fi

# The destination of a refspec is what follows its colon, with or without
# refs/heads/ (feature/x:main, +HEAD:refs/heads/main, +main, and :main to delete).
if has 'git[[:space:]]+push[^|;&]*[[:space:]]\+?([^[:space:]:]*:)?(refs/heads/)?(main|master)([^[:alnum:]_/-]|$)'; then
  emit deny "Direct push to main/master is not allowed. Use a feature branch and a pull request (AGENTS.md)."
fi

if has 'git[[:space:]]+(commit|push)[^|;&]*--no-verify'; then
  emit deny "--no-verify skips hooks and checks, and is not allowed."
fi

if has '(^|[;&|[:space:]"])rm[[:space:]]+-[[:alnum:]]*r[[:alnum:]]*[[:space:]]+(/|~/?)([[:space:]"]|$)'; then
  emit deny "Refusing to delete the filesystem root or the home directory."
fi

# --- Ask the user first ---------------------------------------------------

if [ "$force_push" = true ]; then
  emit ask "Force push detected. Confirm with the user first; prefer --force-with-lease on feature branches (AGENTS.md)."
fi

# A push that names no destination goes where git's settings say. Ask when
# that is main/master: the current branch is main/master, or its push target
# (@{push}) is. Over-asking on an explicit feature-branch push from main is
# the intended failure direction.
if [ "$is_push" = true ]; then
  branch=$(git branch --show-current 2>/dev/null || true)
  target=$(git rev-parse --abbrev-ref --symbolic-full-name '@{push}' 2>/dev/null || true)
  case "$branch" in main | master)
    emit ask "Pushing from $branch. Direct pushes to main/master are not allowed (AGENTS.md). Confirm with the user first." ;;
  esac
  case "$target" in */main | */master)
    emit ask "This push goes to $target by default. Direct pushes to main/master are not allowed (AGENTS.md). Confirm with the user first." ;;
  esac
fi

# --all, --branches and --mirror push every branch, main included, whatever
# @{push} says.
if has 'git[[:space:]]+push[^|;&]*[[:space:]]--(all|branches|mirror)([[:space:]=]|$)'; then
  emit ask "Pushing every branch (main/master included). Confirm with the user first (AGENTS.md)."
fi

if has 'git[[:space:]]+reset[^|;&]*--hard'; then
  emit ask "git reset --hard discards local changes. Confirm with the user first (AGENTS.md)."
fi

if has 'git[[:space:]]+clean[^|;&]*[[:space:]]-[[:alnum:]]*f'; then
  emit ask "git clean -f deletes untracked files. Confirm with the user first (AGENTS.md)."
fi

if has 'git[[:space:]]+branch[^|;&]*[[:space:]](-[[:alnum:]]*[dD][[:alnum:]]*|--delete)([[:space:]]|$)'; then
  emit ask "Deleting a branch. Confirm with the user first (AGENTS.md)."
fi

if has 'git[[:space:]]+push[^|;&]*[[:space:]](--delete|-d)([[:space:]]|$)' ||
  has 'git[[:space:]]+push[^|;&]*[[:space:]]\+?:[^[:space:]]'; then
  emit ask "Deleting a remote branch. Confirm with the user first (AGENTS.md)."
fi

if has 'git[[:space:]]+commit'; then
  current_branch=$(git branch --show-current 2>/dev/null || true)
  if [ "$current_branch" = "main" ] || [ "$current_branch" = "master" ]; then
    emit ask "Committing directly on $current_branch. The workflow requires a feature branch (AGENTS.md). Confirm with the user first."
  fi
fi

if has '(curl|wget)[^|;&]*\|[[:space:]]*(sudo[[:space:]]+)?[a-z]*sh([[:space:]]|$)'; then
  emit ask "Piping a downloaded script directly into a shell. Inspect the script and confirm with the user first (AGENTS.md: security)."
fi

# Templates (.env.example and its siblings) are taken out first, so naming one
# in the same command does not excuse another .env file.
without_templates=$(printf '%s' "$cmd" |
  sed -E 's/\.env\.(example|sample|template)([^[:alnum:]_.-]|$)/TEMPLATE\2/g')
if printf '%s' "$without_templates" | grep -Eq 'git[[:space:]]+add[^|;&]*\.env([^[:alnum:]]|$)'; then
  emit ask "Staging a .env file. Secrets must not be committed (AGENTS.md: security). Confirm with the user first."
fi

exit 0
