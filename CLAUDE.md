# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Personal dotfiles repository installed by **Seshat**, an embedded, stateful, ownership-aware
installer (Python 3, lives entirely in this repo as `seshat` + `seshatlib/`). Bundles declare
what gets installed; Seshat tracks which bundle owns every file and JSON key in
`.seshat/state.yml` (gitignored, machine-local).

## Commands

```bash
./setup                              # entry point: legacy reaper, then seshat install default --automatic
./seshat install [bundle]            # install default (implied) or an optional bundle
./seshat list [bundle] [--json]      # bundle states: not-installed/current/outdated/modified/missing/blocked/orphaned
./seshat remove <bundle> [--yes]     # remove an optional bundle (default cannot be removed)
```

The `seshat` launcher is a sh+python polyglot: it builds a throwaway venv (stdlib `python -m venv` when `ensurepip` is importable, else upstream's `virtualenv.pyz` — whose latest build dropped Python 3.9 in 2026-12, hence the preference) under
`.seshat/venv` (Jinja2 + PyYAML, pinned inline), re-executes itself inside it, and deletes the
venv on every exit path. Offline it falls back to the system python if the deps happen to be
importable.

Amun clones this repo to `~/.dotfiles` and runs `./setup`. Exit codes: 0 clean, 1 error,
2 blocked/unsafe (a target was locally modified or an unmanaged file is in the way — Seshat
never overwrites those).

## Running tests

```bash
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install pytest Jinja2 PyYAML
/tmp/venv/bin/python -m pytest tests/
```

Tests always run against a temporary HOME (never the real one) and use local `file://` git
origins (no network).

## Architecture

### Bundles

- `bundles/default.yml` — universal baseline, installed automatically. Sources reference the
  existing top-level payload directories (`bashrc/`, `screenrc/`, `tmux.conf/`, `zshenv/`,
  `ideavimrc/`, `aider/`, `vscode/`, `claude/`, `iterm/`, `herdr/`).
  It also clones two third-party tmux plugins as `git_tree` targets (`tmux.resurrect`,
  `tmux.continuum` → `~/.tmux/plugins/`), loaded by `tmux.conf/300Resurrect` with
  `run-shell` — no TPM. Together they make tmux sessions survive reboots: layout, cwd and
  scrollback are saved every 15 min (and on `prefix + Ctrl-s`) to
  `~/.local/share/tmux/resurrect/` (XDG; `~/.tmux/resurrect` only if it pre-exists), and
  restored automatically when a fresh server starts. continuum skips auto-save and auto-restore
  while a second tmux server (`-L`/`-S`) is running. Running processes are not resumed (only
  resurrect's safe default list — vim/less/man/top…). Both upstreams track `master` unpinned,
  like `vim.tree`/`nvim.tree`; `seshat` fast-forwards them on every `./setup`.
- `bundles/<bundle-id>/bundle.yml` + `files/` — optional bundles, installed deliberately:
  `llm.client` points Claude Code (`~/.claude/settings.json#/env` + `#/modelPicker`),
  qwen-code (`~/.qwen/settings.json` + `~/.qwen/.env`) and OpenCode
  (`~/.config/opencode/opencode.json`, rendered everywhere, inert without gear
  `com/opencode`) at the homelab LLM router
  (cn-llmrouter, `https://llmrouter.lab.gn.al`; no secret involved — the router has no key),
  with optional direct llama-server entries via `--set local_host=…`; it replaced
  `llm.claude.bedrock` and `llm.qwen.local` on 2026-10-18 (Bedrock and the local servers are
  router rows now). `localllm.server` renders the gear `localllm` server config — single or
  router mode with up to five aliases — plus a Linux `systemd --user` unit.
- Manifests are strict YAML (unknown fields are errors). Source paths are repo-root-relative.

### Operations

| Operation | Behavior |
|-----------|----------|
| `copy` | One file to one destination; whole-file ownership; optional `mode`, `variants` |
| `combine` | Concatenate regular files in a dir, sorted by name, `\n` after each fragment |
| `link` | Symlink at destination; `target:` is `~/...` or `repo:<path>` |
| `json_merge` | Own declared top-level keys (`owns: [/key]`) in a JSON object; unmanaged keys preserved |
| `git_tree` | Clone/fast-forward an external repo; whole-directory ownership; dirty repo blocks |

Targets support `when:` conditions on facts (`os`, `arch`, `user`, `hostname`) and `variants:`
(first match wins) instead of duplicate destinations. Templates (`template: jinja2`) render with
StrictUndefined and a restricted context (`vars`, `system.*`, `user.*`, `bundle.*`) — no
includes, no environment, no filesystem.

### Ownership rules

- Exactly one owner per managed file or JSON key.
- A default install skips anything owned by an optional bundle (whole files and JSON keys).
- Optional bundles may take over a default target only via explicit `replaces: [default]`;
  removing the bundle restores current default content.
- Locally modified managed content is never overwritten or removed — it blocks (exit 2).
- With no state (fresh machine or state loss), exact matches are adopted; differing content
  blocks. Nothing is ever destructively replaced.

### seshatlib modules

`cli.py` (pipeline orchestration) → `planner.py` (classification → actions, list states,
remove planning) / `installer.py` (staging, validators, path safety, journaled transactions
with rollback + recovery) → `manifest.py` (strict parsing, facts, variants, source digest),
`ownership.py` (pure classifiers), `state.py` (atomic state + lock), `templates.py` (Jinja
sandbox), `providers.py` (kauket + git subprocess), `output.py` (reporter).

Every install re-renders everything to `.seshat/staging/` first, plans against state + the real
filesystem, then applies through a fsynced journal in `.seshat/transactions/<id>/` (backup →
temp file → `os.replace` → verify hash/mode). A crash mid-apply is rolled back on the next run;
an unrecoverable rollback refuses further operations until resolved. State is written last,
atomically, with a `.bak` of the previous version.

`current` vs `outdated` is decided by a per-bundle **source digest** (manifest + payload bytes
of facts-active targets), so unrelated repo changes never mark a bundle outdated. Bundle
variables (nonsecret only) are remembered in state; secrets never touch state or templates —
Kauket installs them directly (e.g. AWS profiles into `~/.aws`).

## Conventions

### bashrc/ Directory

Files are numbered (000-999) for concatenation order:
- `000Header.sh` - Shebang
- `2xx` - Variables, PS1, functions
- `3xx` - Environment variables
- `4xx` - Aliases
- `5xx` - History settings
- `6xx` - Completions
- `7xx` - Includes

### Agent-Friendly Shell

The bashrc detects AI coding agents (Claude Code, Cursor) via environment variables and switches
to a simplified PS1, skipping interactive-only configuration. See `__bashrc_lite_mode()` in
`bashrc/300Variables.sh`.

### zshenv Behavior

The zshenv sets up PATH and redirects interactive zsh sessions to bash (`exec bash -l`).
Non-interactive shells are unaffected.

### Unmanaged payload directories

`obsidian/`, `conky/`, `nvim/init.lua`, and `iterm/iTerm - Black Beast.json` exist in the repo
but are deliberately **not** installed by any bundle. Only manifest declarations create
ownership. `~/.config/nvim` is wholly owned by the external `GonzaloAlvarez/nvim` repository
(the old `nvim/init.lua` copy was shadowed by that clone and has been dropped).

## Termux

Seshat runs unmodified on Termux (Android): the launcher's venv path works on the Termux
python (3.14+), and every destination is `$HOME`-confined by `installer.safe_dest_path()`, so
nothing touches `/etc`, `/usr`, or system services. Facts report `os=linux` there
(`platform.system()`).

- Detection convention (repo-wide, matching amun): the `TERMUX_VERSION` environment variable
  is the ONLY Termux signal — never `$PREFIX` path checks.
- Termux gating is the `flavor` fact: `"termux" | "standard"` (from `TERMUX_VERSION`), a
  defaulted field on the frozen `Facts` dataclass, in `FACT_NAMES`, and in the `platforms:`
  key whitelist in `manifest.py`. Usable in `when:`/`variants:`/`platforms:` like any fact.
  Digest-neutral by construction — the per-bundle source digest hashes resolved targets and
  payload bytes only, never facts or `when:` clauses. First consumer: the default bundle's
  `termux.properties` target (`termux/termux.properties` → `~/.termux/termux.properties`,
  `when: {flavor: [termux]}`).
- Payload conventions for Termux compatibility: no absolute `/usr/...` paths in shell
  fragments (PATH lookup instead); executed payloads use `#!/usr/bin/env bash`, never
  `#!/bin/bash` (only `$PREFIX/bin/bash` exists on Termux; termux-exec translates `env`).
- 2026-08: the PyYAML launcher pin moved to 6.0.3 (Python 3.14 support) and the
  `claude.statusline` / `shell.bashrc` payloads were made Termux-portable — a one-time
  legitimate `outdated → update` on all machines.

## Operational notes

- One authoritative checkout per machine: state lives in `<repo>/.seshat/`, so a second
  checkout has its own empty state (it will adopt identical files and block on divergent ones).
- The iTerm dynamic profile (`iterm/Profiles.json` → `~/Library/Application
  Support/iTerm2/DynamicProfiles/BlackBeast.json`) is Seshat-owned; amun's copy task was
  removed 2026-08-22. Its GUID was rotated on 2026-10-17 (`D6E08B37-…` → `FB7442CC-…`):
  Macs bootstrapped before the dynamic profile existed had the legacy `iterm/iTerm - Black
  Beast.json` imported by hand, leaving a regular saved profile with the old GUID that made
  iTerm2 reject the dynamic one at every launch ("Dynamic profile with Guid … conflicts with
  non-dynamic profile with same Guid"). Amun's `roles/dotfiles/tasks/osx_iterm.yml` sets the
  new GUID as default and runs `iterm_reconcile_profiles.py`, which retires such hand imports
  only when they still match a repo payload file — current or any version in this repo's git
  history, identity keys and iTerm2's Sequoia-deprecated key mappings aside — and only while
  iTerm2 is closed; a GUI-customised copy is kept and reported. Never change this GUID without
  updating `roles/dotfiles/defaults/main.yml` in amun. Same day the profile's `Keyboard Map`
  was emptied: all 40 entries were on iTerm2's `DeprecatedProfileKeyMappings.plist` (modern
  iTerm2 emits those sequences natively) and on macOS 15 every launch asked "A dynamic profile
  was found with a now-deprecated key mapping … Remove the key mappings?". Keep it empty.
- Amun treats Seshat exit codes strictly as of 2026-08-22 (`failed_when: false` dropped):
  exit 2 (blocked) fails provisioning. Amun also removes untouched stock skel/base-files
  copies of `.bashrc`/`.bash_profile` before `./setup` so fresh machines don't block —
  user-modified files still block, by design.
- **Python floor is 3.9** (Raspbian 11 on `plane.lan`). The `toml` validator uses stdlib
  `tomllib` on 3.11+ and the API-identical `tomli` backport below that; the launcher pins
  `tomli` into its venv only on those interpreters. Added 2026-10-06 after `amun update`
  on plane.lan died with `toml validation requires Python 3.11+` (herdr's `config.toml`).
  Prove 3.9 compatibility in a `debian:bullseye` container, not on the host.
- **Pre-Seshat legacy migration** (`seshatlib/legacy.py`, run by `./setup` before the
  launcher, stdlib-only so it needs no venv): machines bootstrapped before the Seshat
  migration carry old config.json-era outputs (combined `.bashrc` etc., and a plain-dir
  `~/.config/nvim` holding the old `init.lua` copy) that block once payloads drift. The
  reaper removes such a file ONLY when it byte-matches a rendering reconstructed from
  this repo's git history (provably untouched) and differs from the current rendering;
  the nvim dir only when every entry matches a historical `nvim/*` blob and it isn't a
  git repo. User-modified content still blocks, by design. Added 2026-08-24 after
  `amun update` on a pre-Seshat devbox failed with two blocked targets.
