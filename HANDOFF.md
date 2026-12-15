# openPDKcreator: handoff (updated 2026-12-15)

Read this first in a new conversation. `CLAUDE.md` has setup background;
`.claude/skills/openpdkcreator-dev/SKILL.md` has the exact commands.

## What the project is

A general-purpose PDK editing toolkit, currently proven against IHP SG13G2. Also serves the
nested, independent `openMemristorPDK/` repo as a separate project via `--project-root` (added
in commit `e877835`) — that repo no longer keeps its own copy of the tool (see its own
`HANDOFF.md`).

- Code: `/home/rodrigo/Desktop/gent/codex/openPDKcreator`, branch `main`.
- Repo: `github.com/FOSSEDAlab/openpdkcreator-toolkit` (an org repo; `git fetch` and compare
  before assuming local is current — both were in sync as of this update).

## Current state

- `install_deps.sh` installs the tool's two real non-stdlib deps (`klayout`, `PyYAML`), with a
  PEP 668 `.venv/` fallback. Tested live on this host.
- `--project-root` support, `start_eda_container.sh --gui-memristor`, Verilog-A auto-compile at
  startup, a Library Manager Delete-Cell button, and various README/credits updates have landed
  since — all already committed and pushed; nothing known broken.
- `run_me.bash` resumes this Claude Code session (`claude --resume <id>`) on another computer,
  copied wherever needed. **Not verified:** whether `~/.claude` itself (session history) also
  needs to be copied/synced for `--resume` to find the session, vs. just this project directory.

## Open items

- Whether the user still wants `install_deps.sh` tested on "the other computer" they mentioned,
  and how — no remote/SSH access to it exists from a Claude Code session on this machine.
- No local LaTeX compiler/LibreOffice here; anything in `paper_latex/` goes through Overleaf.
