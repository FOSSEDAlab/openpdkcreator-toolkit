---
name: openpdkcreator-dev
description: Use when starting the openPDKcreator GUI/CLI (on the default IHP SG13G2 PDK or on the nested openMemristorPDK project), installing its Python deps, or touching the IIC-OSIC-TOOLS podman container. Covers --project-root/--pdk-root, the container's naming/port conventions, the 127.0.0.1-not-localhost gotcha, and the PEP 668 venv fallback used by the install scripts.
---

# openPDKcreator dev workflow

This repo (`openpdkcreator-toolkit`) is a general-purpose PDK editing tool. It can also serve a
*separate* project directory (like the nested `openMemristorPDK/`, its own independent git repo)
via `--project-root`, instead of that project keeping its own copy of the tool.

**This is a readable copy of this project skill (`.claude/skills/openpdkcreator-dev/SKILL.md`),
which Claude Code loads automatically. If you change one, change the other.**

## Starting the GUI

`main.py gui` needs a real X11/Xvnc display; this host has none (`$DISPLAY` unset, no Xvfb).
Always go through the container script:

| Task | Command |
|---|---|
| Start the container only (no GUI) | `./start_eda_container.sh` |
| GUI on the default IHP SG13G2 PDK | `./start_eda_container.sh --gui` |
| GUI on openMemristorPDK | `./start_eda_container.sh --gui-memristor` (or `cd openMemristorPDK && ./start_gui.sh`, a thin wrapper around the same thing) |

Either `--gui*` form prints `http://127.0.0.1:8081/?password=abc123&autoconnect=true&resize=scale`
first — **use the `127.0.0.1` form, never `localhost`**: rootless Podman's pasta network backend
resets real IPv6 (`::1`), which `localhost` resolves to first in most browsers.

Container name: `iic-osic-tools_openpdkcreator_uid_<uid>` (own name/ports — 8081 not 8080, 5902
not 5901 — so this and OpenPDKCreator's own container can run side by side). Get a shell inside
it with `podman exec -it iic-osic-tools_openpdkcreator_uid_$(id -u) bash`; `/foss/designs` inside
the container is this repo's root.

## --project-root / --pdk-root

`main.py`'s own `--pdk-root` default points at `data/ihp-sg13g2/ihp-sg13g2` — it is **not**
openMemristorPDK's PDK. To run any `main.py` command against a different project (saves/,
user_models/, libraries/, library_index.yaml, export/) without duplicating the tool there:

```
python3 main.py --project-root openMemristorPDK --pdk-root openMemristorPDK/data/openmemristorpdk gui
```

(`--project-root` and `--pdk-root` are both global flags, placed before the subcommand.) This is
exactly what `start_eda_container.sh --gui-memristor` runs inside the container.

## Installing Python deps

`bash install_deps.sh` installs `klayout` + `PyYAML` (the only non-stdlib imports, confirmed by
parsing every real import in `openpdkcreator/` and `main.py`; `tkinter` is a separate OS package,
not pip-installable — the script only checks for it and prints OS-specific guidance). On a host
where plain `pip install --user` is refused with `externally-managed-environment` (PEP 668), it
falls back to an isolated `.venv/` automatically — never pass `--break-system-packages`.

`install_deps.bat` is a Windows 11 port of the same script (same two packages, same PEP 668
`.venv\` fallback, a `tkinter` presence check). **Written but never run on a real Windows
machine** — this dev host is Rocky Linux with no Windows box to test on. See README.md's
"Windows" subsection for what it does and doesn't cover (the real EDA toolchain on Windows is
untested too).

## Gotchas

- No local LaTeX compiler or LibreOffice on this host; `paper_latex/` and any `.tex` deck are
  meant for Overleaf, not local compilation.
- `python3 -m pip` works; the plain `pip3` binary is broken.
- The GUI's recorded Magic/KLayout launch presets point at IHP's own files under `data/` — they
  only apply when the IHP PDK is the one open, not when serving another project via
  `--project-root`.
