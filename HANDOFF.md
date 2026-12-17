# openPDKcreator: handoff (updated 2026-12-17)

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
  simulation from the LVS netlist).
- Done and container-verified, requested by the peer on top of A1: (1) LVS deck
  schematic-name/device-class mapping, (2) `libs.ref/openmemristorpdk_pr/{gds,cdl}` reference
  cells with `BE`/`TE` (and `BE1..`/`TE1..`) pin labels, (3) `xschemrc`'s missing
  `devices/`/`xschem_library` `XSCHEM_LIBRARY_PATH` entries. Root cause for (2): Magic's
  `cifoutput` needs its own `labels <type> port` CIF-layer block per pin layer, mapped via its
  own `calma` line to the *same* layer/datatype as the drawing layer — added to
  `openMemristorPDK/data/openmemristorpdk/libs.tech/magic/openmemristorpdk.tech`. Verified via
  real Magic GDS regen + KLayout shape read + netgen LVS (`crossbar2x2`/`crossbar4x4` "Circuits
  match uniquely"; the 3 single-device cells correctly fail LVS as a *whole circuit* — KLayout's
  `netlist.simplify` folds a trivial 1-device pass-through before comparing, not a bug).
- Fixed a serious, real test-suite bug (not memristor-specific) found while doing the above:
  `main.use_project_root()` mutates module-level globals
  (`export_mod.PROJECT_ROOT`/`EXPORT_ROOT`); 5 GUI test files
  (`test_drc_bridge_gui.py`/`test_drc_layers_selector.py`/`test_drc_ui_polish.py`/
  `test_magic_aliases_compose.py`/`test_magic_contact_via.py`) pointed it at `openMemristorPDK`
  and only restored it *after* constructing `tk.Tk()`/`App(...)` — on a headless host (no
  `$DISPLAY`) that throws before the restore runs, leaving the global stuck. A later-collected
  test file then read it directly and ran its own cleanup
  (`shutil.rmtree(PROJECT_ROOT / "libraries")`, `rmtree(EXPORT_ROOT)`,
  `registry_path.unlink()`) against the *real* `openMemristorPDK`, not its own sandbox — this is
  what actually deleted ~75 tracked files (`libraries/`, `export/`, `library_index.yaml`) during
  this session's own `pytest` run. Fixed by wrapping the display-dependent code in
  `try`/`finally` in all 5 files; verified headless in the container that `PROJECT_ROOT` now
  always restores even when `tk.Tk()` fails. Confirmed via `pgrep -af python` in the container
  no stray process was involved. Recovered the deletion via `git checkout -- libraries/
  library_index.yaml export/` in `openMemristorPDK` (lossless to commit `0d80fe9`) and redid the
  5-cell pin-label regen + the `libs.ref` merge on top — both re-verified exactly as above.
- All of the above committed and pushed: `main` at `1068250` here, `master` at `79cfa9a` in
  `openMemristorPDK`. Also deleted (never committed, so no new commit needed) 4 leftover
  self-written test fixtures under `user_models/` (`my_and2_a.v`/`my_and2_b.v`/
  `my_custom_inverter.va`/`my_res.va` — `test_user_models_v2.py`/`test_user_models_gui.py` each
  recreate these fresh on every run, by their own comments) and 4 scratch LVS self-test
  byproducts under `openMemristorPDK`'s `libs.ref/.../gds/` (confirmed unreferenced anywhere).
- The peer (`Handoff.md`) confirmed FOSSEDAlab's crossbar tutorial kit now builds and passes
  end-to-end on this export (in their scratch): memristor-under-sine corner sweep, crossbar2x2/
  4x4 schematics/symbols using our `libs.ref` cells as the reference layout, and a write/read
  testbench on the 4x4 — DRC and LVS clean, extracted-layout simulation matching the schematic
  (TT: written cell 500 µA, half-selected 6.42 µA, unselected 3.50 µA, margin 142.7). Nothing
  pending from either side.
- The peer's `pdk-detect` tool infers a TOML manifest (`[pex]`/`[selftest]`) by scanning a
  served PDK's own export structure (device-symbol folders, `libs.ref` cell/CDL shape, etc.) —
  no explicit "label" from us, just conventions our export has to keep matching. That's PDK
  content, not toolkit code, so the full rule set is documented in `openMemristorPDK/HANDOFF.md`
  (new "External contract" section) rather than here; worth checking there before changing how
  `export.py`/`klayout_lvs_writer.py` shape `libs.ref` or device symbols for *any* served PDK, in
  case it would silently break that detection for one that relies on it.
- Fixed another real, shipped bug the peer hit testing on actual different hardware: `export.py`'s
  `export_user_models` compiled an export's `.osdi` files with OpenVAF's default
  `--target_cpu native`, tuned for the build machine's own CPU — one built on an AVX-512 machine
  then crashed ngspice elsewhere ("internal error -- illegal instruction") on an older CPU
  without it. Now compiles with `--target_cpu generic`, the only portable choice since an export
  is meant to be copied to other machines. Verified live in the container (compiles cleanly;
  `objdump` confirms no AVX instructions in the output); the peer independently confirmed the
  same fix on the real failing hardware. Deliberately left the other two `openvaf` call sites
  alone: `user_models.py`'s `compile_osdi` (GUI-triggered, writes a gitignored local build
  product under `user_models/` that never leaves the machine — `native` is fine there) and
  `osdi_snippet`'s printed recipe (intentionally verbatim to IHP's own documented
  `openvaf-compile-va.sh`, for a user compiling on their own machine). Pushed: `main` at
  `0bf1085`.

- Added `install_deps.bat`, a Windows port of `install_deps.sh` (same
  scope only: pip-install `klayout`/`PyYAML`, PEP 668 `.venv\` fallback,
  verify the three imports, check `tkinter`), plus a new README
  "Windows" subsection explaining why Windows' own `tkinter` doesn't
  have this host's X11/Xvnc problem (native Win32, not X11) and what's
  still unverified. **Not run on a real Windows machine** — this dev
  host is Rocky Linux with no Windows box to test on; written by
  reading `install_deps.sh` and porting its logic, not executed. Needs
  a real Windows 11 test before trusting it.

## Open items

- `install_deps.bat` (Windows) needs a real run on Windows 11 to confirm
  it actually works — written but unverified, see above. Separately,
  whether `main.py gui` and the real EDA toolchain (Magic/KLayout/
  Netgen/ngspice/xschem) can run on Windows at all (vs. needing the
  Linux container) is also untested; nobody has tried.

- Whether the user still wants `install_deps.sh` tested on "the other computer" they mentioned,
  and how — no remote/SSH access to it exists from a Claude Code session on this machine.
- No local LaTeX compiler/LibreOffice here; anything in `paper_latex/` goes through Overleaf.
- Low priority, deferred, not started: Magic tech file missing `cifinput` section and
  non-electrical types `via1`/`mem_tio2`/`mem_hfo2` (just a warning on extraction, not a
  blocker).
