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
- Commit `8c3a826` ("Export: complete-copy check, rcfiles, corner model-param lines, LVS deck,
  README (A1.1-A1.8)"): implements every A1 item in
  `/home/rodrigo/Universitat/docencia/microelectronica/claude/fosslab/docs/memristor-pdk-needs.md`
  — completeness check against silent `copytree` drops, generated `.magicrc`/`xschemrc`,
  compact-model packaging + `.spiceinit`, a per-corner model library that now also emits real
  `.model <device> <module> (<params>)` lines (from the PDK's own `user_models/model_params.yaml`
  — see `pdklib/user_models.py`'s `DeviceModelParams`), a generated KLayout LVS deck
  (`pdklib/klayout_lvs_writer.py`, written by the FOSSEDAlab-side session as A1.6 and reviewed
  here), and a generated `README.md`. All verified for real inside the IIC-OSIC-TOOLS container
  against Magic/KLayout/Netgen/xschem, including chained `export-full` round-trips (byte-clean)
  on both IHP SG13G2 and `openMemristorPDK`. A1.5 (unifying the DRC/LVS batch-mode convention on
  `source($input[, $topcell])` + `report($report)`) found and fixed a real bug: KLayout has no
  default cell for `report()` unless the deck itself calls `source()` first — not an issue for
  `run_drc`'s own skeleton or the LVS deck, only for `tests/test_drc_run.py`'s own older local
  fixture, fixed there.
- The FOSSEDAlab-side session ("Handoff.md" in cross-session messages) is working the same
  `memristor-pdk-needs.md` plan from the B-items side (`pdk-detect`, the self-test, post-layout
  simulation from the LVS netlist) — already told it A1 is container-verified.

## Open items

- Whether the user still wants `install_deps.sh` tested on "the other computer" they mentioned,
  and how — no remote/SSH access to it exists from a Claude Code session on this machine.
- No local LaTeX compiler/LibreOffice here; anything in `paper_latex/` goes through Overleaf.
- A2 (optional items only) in `openMemristorPDK`: reference cells under `libs.ref/
  openmemristorpdk_pr/{gds,cdl,spice}` and a crossbar KLayout PCell are explicitly optional in
  the requirements doc — not started, not asked for yet.
