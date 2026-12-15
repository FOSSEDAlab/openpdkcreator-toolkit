import sys
sys.path.insert(0, "/foss/designs")
# openPDKcreator from this checkout, pointed at the openMemristorPDK project
# (same as main.py --project-root openMemristorPDK).
from main import use_project_root as _use_project_root  # noqa: E402
_use_project_root(__import__("pathlib").Path("/foss/designs/openMemristorPDK"))
import tkinter as tk
from pathlib import Path

from openpdkcreator.gui.app import App
from openpdkcreator.pdklib import extraction as ext_mod
from openpdkcreator.pdklib import magic_tech as mt, magic_tech_writer as mtw

PDK_ROOT = Path("/foss/designs/openMemristorPDK/data/openmemristorpdk")
TECH_PATH = PDK_ROOT / "libs.tech" / "magic" / "openmemristorpdk.tech"

# --- real, direct parse: the m1/m2/active_tio2 aliases and the
# active_tio2 compose statement are real, not stale-save artifacts ---------
# Real Magic alias syntax is <new_alias_name> <existing_real_type> --
# confirmed live (not guessed) via a real Magic parse error
# ("Type alias 'be_au' shadows a defined type") when this was
# originally authored the other way around.
tech = mt.parse_tech_file(TECH_PATH)
print("real aliases:", [(a.name, a.members_raw) for a in tech.aliases])
assert [(a.name, a.members_raw) for a in tech.aliases] == [
    ("m1", "be_au"), ("m2", "te_au"), ("active_tio2", "mem_tio2"),
]
print("PASS: openmemristorpdk's own real aliases (m1->be_au, m2->te_au, active_tio2->mem_tio2) parse correctly.")

# The former `compose active_tio2 te_au mem_tio2` statement is gone on
# purpose: active_tio2 is only an alias of mem_tio2, so the rule made
# Magic merge every Au top electrode drawn over TiO2 into the oxide --
# exactly the memristor_tio2_au stack -- and the top electrode vanished
# from layouts and from the exported GDS.
print("real compose:", [(c.verb, c.args) for c in tech.compose])
assert tech.compose == []
print("PASS: openmemristorpdk has no compose rules (none that would eat the TiO2 device's top electrode).")

# --- no-edit export stays byte-identical ----------------------------------
rendered = mtw.render_tech_file(TECH_PATH, tech)
original = TECH_PATH.read_text(encoding="utf-8", errors="replace")
if not original.endswith("\n"):
    original += "\n"
assert rendered == original
print("PASS: no-edit export of the real, edited .tech file is still byte-identical.")

# --- real, live: loaded end-to-end through the app, not shadowed by a
# stale saves/*.yaml override (the same real bug found and fixed for
# magic_contacts/magic_drc_checks/magic_drc_angle_checks/magic_cif_layers) -
# Restore -- this mutates a shared module-level global
# (export_mod.PROJECT_ROOT/EXPORT_ROOT), and pytest imports every test
# file before running any of them, so leaving it pointed at
# openMemristorPDK here used to make later-collected test modules
# (which assume the toolkit's own default project root) shutil.rmtree()
# the real openMemristorPDK libraries/ and export/ directories instead
# of their own throwaway ones -- a real, shipped bug that deleted ~75
# tracked files. app.load() is the last thing that needs it; try/finally
# so a headless tk.Tk() failure (no $DISPLAY) still restores it instead
# of leaving it stuck for whichever test module collects next.
try:
    root = tk.Tk()
    app = App(root, PDK_ROOT)
    app.load()
finally:
    _use_project_root(__import__("pathlib").Path("/foss/designs"))
root.update()

mtv = app.magic_tech_view
mtv.tech_var.set("openmemristorpdk")
mtv._refresh_all()
root.update()

print("real, live Aliases rows:", len(mtv.aliases_editor.tree.get_children()))
assert len(mtv.aliases_editor.tree.get_children()) == 3
print("real, live Compose rows:", len(mtv.compose_editor.tree.get_children()))
assert len(mtv.compose_editor.tree.get_children()) == 0
print("PASS: real, live -- Aliases/Compose tabs show their real content (3 aliases, no compose rules) "
      "after a real app.load(), not shadowed by a stale save.")

root.destroy()

# --- real, live: this project's own parser is more lenient than real
# Magic's own -- content that parses cleanly here previously still got
# rejected on a real load (a real, found-live bug: Contacts/Aliases/
# Compose all had real Magic syntax errors despite parsing fine
# through pdklib/magic_tech.py). Never trust that alone again --
# always also confirm a real Magic batch load produces zero real
# section errors for the whole file, not just this session's edits. ---
tech_file = ext_mod.default_tech_file(PDK_ROOT).resolve()
# Reuse any real, already-registered .mag cell purely as a load target --
# what's under test is the real .tech file's own section content, not
# this specific cell's own geometry. Sorted, not just glob's own
# unordered result, so which real .gds gets a real, harmless re-export
# timestamp touch is deterministic across real runs, not whichever the
# filesystem happens to list first.
import glob
mag_candidates = sorted(glob.glob("/foss/designs/openMemristorPDK/libraries/**/*.mag", recursive=True))
assert mag_candidates, "no real .mag file found to use as a real Magic load target"
gds_result = ext_mod.run_gds_export(Path(mag_candidates[0]).resolve(), tech_file, "magic")
assert "Unrecognized layer" not in gds_result.log
assert "contained errors" not in gds_result.log
print(f"PASS: real Magic itself loads the full, real .tech file with zero section errors "
      f"(checked via {Path(mag_candidates[0]).name}).")

