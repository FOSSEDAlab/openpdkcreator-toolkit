"""pdklib/klayout_lvs_writer.py: the KLayout LVS deck written from a Magic
technology file, run for real with KLayout in batch mode.

1. openMemristorPDK: the deck has its three two-terminal devices. On the
   2x2 and 4x4 crossbars (a copy with pin labels added) it matches the
   cells' own netlists, written either with X lines or with N (OSDI)
   lines, and it fails when one device is missing or has its two
   terminals swapped (the device has a polarity). The extracted netlist
   has one device per crossing and the pins by name.
2. IHP SG13G2 (if its data is here): the deck is written, runs, and does
   not report a match, because it does not extract transistors.

Run inside the IIC-OSIC-TOOLS container (klayout, klayout.db):
    python3 tests/test_klayout_lvs_writer.py
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import klayout.db as db  # noqa: E402

from openpdkcreator.pdklib import klayout_lvs_writer as w  # noqa: E402
from openpdkcreator.pdklib import layers as layers_mod  # noqa: E402
from openpdkcreator.pdklib import magic_tech as magic_tech_mod  # noqa: E402

MEM_ROOT = ROOT / "openMemristorPDK" / "data" / "openmemristorpdk"
MEM_LIB = ROOT / "openMemristorPDK" / "libraries" / "openmemristorpdk_pr"
IHP_ROOT = ROOT / "data" / "ihp-sg13g2" / "ihp-sg13g2"


def run_lvs(deck: Path, gds: Path, cell: str, schematic: Path, out: Path) -> str:
    r = subprocess.run(
        ["klayout", "-b", "-r", str(deck), "-rd", f"input={gds}", "-rd", f"topcell={cell}",
         "-rd", f"schematic={schematic}", "-rd", f"report={out / (cell + '.lvsdb')}",
         "-rd", f"target_netlist={out / (cell + '_extracted.spice')}"],
        capture_output=True, text=True, timeout=120)
    text = r.stdout + r.stderr
    assert "ERROR" not in text, text
    verdicts = [line for line in text.splitlines() if line.startswith("Netlists")]
    assert len(verdicts) == 1, text
    return verdicts[0]


def labelled_copy(src: Path, dst: Path) -> None:
    """The crossbar layout with labels BE1.. (rows, bottom to top) and TE1..
    (columns, left to right), as the cell's netlist names its pins."""
    ly = db.Layout()
    ly.read(str(src))
    top = ly.top_cell()
    for (layer, prefix, key) in ((10, "BE", lambda b: (b.center().y, b.center().x)),
                                 (20, "TE", lambda b: (b.center().x, b.center().y))):
        li = ly.layer(layer, 0)
        boxes = sorted((s.bbox() for s in top.shapes(li).each()), key=key)
        for k, b in enumerate(boxes, 1):
            top.shapes(li).insert(db.Text(f"{prefix}{k}", db.Trans(b.center())))
    ly.write(str(dst))


# --- 1. openMemristorPDK -----------------------------------------------------------
tech = magic_tech_mod.parse_tech_file(MEM_ROOT / "libs.tech" / "magic" / "openmemristorpdk.tech")
layers = layers_mod.import_layers(MEM_ROOT, layers_mod.find_lyp(MEM_ROOT))
deck = w.render_lvs_deck(tech, layers,
                         schematic_names={"memristor_tio2_au_prim": ["memristor_tio2_au"]})
assert [d.model for d in deck.devices] == [
    "memristor_tio2_au_prim", "memristor_tio2_ti_prim", "memristor_hfo2_al_prim"], deck.devices
assert [(d.first, d.second) for d in deck.devices] == [
    ("be_au", "te_au"), ("be_au", "te_ti"), ("be_au", "te_al")], deck.devices
assert deck.skipped == [], deck.skipped
assert "polygons(10, 0)   # BE_Au.drawing" in deck.text
assert "connect(be_au, via1)" in deck.text and "connect(te_au, via1)" in deck.text

with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp)
    deck_path = out / "openmemristorpdk.lvs"
    deck_path.write_text(deck.text)
    for n in (2, 4):
        cell = f"crossbar{n}x{n}_tio2_au"
        gds = out / f"{cell}.gds"
        labelled_copy(MEM_LIB / f"{cell}.gds", gds)
        lines = (MEM_LIB / f"{cell}.cdl").read_text().splitlines()
        assert sum(line.startswith("X") for line in lines) == n * n

        variants = {
            "x": lines,
            "n": [("N" + line[1:]).replace("memristor_tio2_au_prim", "memristor_tio2_au")
                  if line.startswith("X") else line for line in lines],
            "swapped": [f"X1 {line.split()[2]} {line.split()[1]} {line.split()[3]}"
                        if line.startswith("X1 ") else line for line in lines],
            "missing": [line for line in lines if not line.startswith("X2 ")],
        }
        expect = {"x": "Netlists match", "n": "Netlists match",
                  "swapped": "Netlists don't match", "missing": "Netlists don't match"}
        for tag, text in variants.items():
            sch = out / f"{cell}_{tag}.cdl"
            sch.write_text("\n".join(text) + "\n")
            got = run_lvs(deck_path, gds, cell, sch, out)
            assert got == expect[tag], f"{cell} {tag}: {got}"

        ext = (out / f"{cell}_extracted.spice").read_text()
        pins = re.search(rf"^\.SUBCKT {cell} (.*)$", ext, re.M | re.I).group(1).split()
        assert sorted(pins) == sorted([f"BE{k}" for k in range(1, n + 1)] + [f"TE{k}" for k in range(1, n + 1)]), pins
        devs = re.findall(r"^X\S+ (BE\d) (TE\d) memristor_tio2_au_prim$", ext, re.M)
        assert len(devs) == n * n and len(set(devs)) == n * n, ext
        print(f"{cell}: {n * n} devices, LVS verdicts as expected")

# --- 2. IHP SG13G2: written, runs, never claims a match ------------------------------
ihp_tech = IHP_ROOT / "libs.tech" / "magic" / "ihp-sg13g2.tech"
if ihp_tech.is_file():
    t = magic_tech_mod.parse_tech_file(ihp_tech)
    d = w.render_lvs_deck(t)
    assert d.skipped and any("msubcircuit" in s for s in d.skipped), d.skipped
    assert "LVS incomplete" in d.text and 'puts(compare ? "Netlists match"' not in d.text
    gds = IHP_ROOT / "libs.ref" / "sg13g2_stdcell" / "gds" / "sg13g2_stdcell.gds"
    cdl = IHP_ROOT / "libs.ref" / "sg13g2_stdcell" / "cdl" / "sg13g2_stdcell.cdl"
    if gds.is_file() and cdl.is_file():
        with tempfile.TemporaryDirectory() as tmp:
            deck_path = Path(tmp) / "ihp.lvs"
            deck_path.write_text(d.text)
            got = run_lvs(deck_path, gds, "sg13g2_inv_1", cdl, Path(tmp))
            assert got.startswith("Netlists don't match (LVS incomplete"), got
    print(f"IHP SG13G2: {len(d.skipped)} device lines not extracted, no match claimed")
else:
    print("IHP SG13G2 data not here: part 2 skipped")

print("PASS")
