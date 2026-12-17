# openPDKcreator — setup notes

**New session? Read `HANDOFF.md` first (current state, open work), then
`.claude/skills/openpdkcreator-dev/SKILL.md` (how to start the GUI, install deps, the container
and `--project-root` conventions).**

A general-purpose toolkit for reading, editing and round-trip exporting process design kits
(Magic, KLayout, Netgen, ngspice, xschem, OpenVAF). Verified against a real, full-scale PDK
(IHP SG13G2, `github.com/IHP-GmbH/IHP-Open-PDK`) as the current proving ground, not the
permanent target — see the README's own opening section before assuming anything here is
IHP-specific.

- GitHub: `github.com/FOSSEDAlab/openpdkcreator-toolkit`, branch `main`. An org repo, not a
  personal one — `git fetch` and compare before assuming the local checkout is current.
- Internal package: `openpdkcreator.pdklib` (parsing/writing; renamed from `ihp/`).
- Key paths: `main.py` (CLI + GUI entry), `openpdkcreator/` (pdklib + gui), `requirements.txt`
  / `install_deps.sh` (klayout + PyYAML; `tkinter` is a system package, not pip-installable) /
  `install_deps.bat` (same, for Windows 11 — written but never run on a real Windows machine;
  this host has none to test on), `start_eda_container.sh` (the podman/IIC-OSIC-TOOLS container),
  `tests/`, `paper_latex/` (an academic paper draft — don't compile locally, the user compiles in
  Overleaf), `run_me.bash` (resumes this Claude Code session on another computer via
  `claude --resume`).

## openMemristorPDK/

A nested but **independent** git repo (`github.com/FOSSEDAlab/openMemristorPDK`, branch
`master`) — gitignored here, not a submodule. It holds a demonstration memristor PDK's project
data only; it used to keep its own copy of this tool but no longer does (see its own
`CLAUDE.md`/`HANDOFF.md`). It's served by *this* checkout via `--project-root` — see the skill
file for the exact invocation.

## Gotchas

- `main.py gui` needs a real X11/Xvnc display; this host has none. Always launch it through
  `start_eda_container.sh`, and open the printed URL as `127.0.0.1`, never `localhost` (rootless
  Podman's pasta backend resets real IPv6 `::1`, which `localhost` resolves to first).
- No local LaTeX compiler or LibreOffice on this host.
- `python3 -m pip` works; the plain `pip3` binary is broken.
- A host enforcing PEP 668 refuses a plain `pip install` — `install_deps.sh` already falls back
  to a `.venv/`; never pass `--break-system-packages`.
