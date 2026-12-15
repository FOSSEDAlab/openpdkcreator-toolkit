"""Real, open_pdks-format export -- the first concrete piece of native
write-back serialization (see README's own Future Work): takes this
session's in-memory, possibly-edited real structures and writes real,
valid, patched files to a new ``export/`` tree, mirroring each file's
own real relative path under its ``pdk_root`` -- never touching the
real, downloaded ``data/`` copy.

Covers every currently-editable domain: LEF pins (``pdklib/lef_writer.py``'s
own docstring explains exactly how the patching preserves everything
this project's LEF model doesn't capture), DRC Rules
(``pdklib/drc_writer.py``'s own docstring explains the real
``.drc``-script-vs-JSON-config split), Magic Types
(``pdklib/magic_tech_writer.py``), CDL/SPICE/Verilog ports
(``pdklib/netlist_writer.py``/``pdklib/verilog_writer.py``), Liberty
pin/timing-arc data (``pdklib/liberty_writer.py``'s own docstring explains
the per-field diffing discipline; the real lookup-table sub-groups
stay untouched, unmodeled), and Layers (``pdklib/layers_writer.py`` --
only ``name``/``gds_layer``/``gds_datatype``/``frame_color``/
``fill_color`` have any real ``.lyp`` counterpart; every other
editable ``Layer`` field is this project's own metadata, saved via
``project_io.py`` instead). Every other real, non-editable domain
(GDS, Magic Tech's other domains, ...) has no write-back because
there's no editor for it either -- see README's own Future Work.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import eda_tools as eda_tools_mod
from .pdklib import drc as drc_mod
from .pdklib import drc_writer
from .pdklib import extraction as extraction_mod
from .pdklib import klayout_lvs_writer
from .pdklib import layers as layers_mod
from .pdklib import layers_writer
from .pdklib import lef as lef_mod
from .pdklib import lef_writer
from .pdklib import liberty as liberty_mod
from .pdklib import liberty_writer
from .pdklib import magic_tech as magic_tech_mod
from .pdklib import magic_tech_writer
from .pdklib import netlist as netlist_mod
from .pdklib import netlist_writer
from .pdklib import qucs_component_writer
from .pdklib import qucs_sym as qucs_sym_mod
from .pdklib import qucs_sym_writer
from .pdklib import spice_models as spice_models_mod
from .pdklib import spice_models_writer
from .pdklib import tool_env as tool_env_mod
from .pdklib import user_models as user_models_mod
from .pdklib import verilog as verilog_mod
from .pdklib import verilog_writer
from .pdklib import xschem as xschem_mod
from .pdklib import xschem_sch as xschem_sch_mod
from .pdklib import xschem_view_switch as xschem_view_switch_mod
from .pdklib import xschem_sch_writer
from .pdklib import xschem_writer
from .models import DesignRule, Layer

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPORT_ROOT = PROJECT_ROOT / "export"


def export_path_for(pdk_root: Path, source_path: Path, dest_root: Path | None = None) -> Path:
    """*dest_root* defaults to this project's own ``EXPORT_ROOT /
    pdk_root.name`` (the GUI/CLI session-export destination); passed
    explicitly by ``export_full_pdk`` to target an arbitrary directory
    instead (e.g. a smoking-gun round-trip test's own scratch dir)."""

    dest_root = dest_root if dest_root is not None else (EXPORT_ROOT / pdk_root.name)
    return dest_root / source_path.relative_to(pdk_root)


def export_lef_files(
    pdk_root: Path, lef_cache: dict[Path, lef_mod.LefFile], dest_root: Path | None = None,
) -> list[Path]:
    """Every real ``.lef`` file in *lef_cache* (the GUI passes only
    files parsed this session; ``export_full_pdk``/``main.py
    export-lef`` pass every real file, freshly parsed). Returns the
    real export paths written."""

    written = []
    for source_path, parsed in lef_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        lef_writer.export_lef_file(parsed, export_path)
        written.append(export_path)
    return written


def export_spice_lib_files(
    pdk_root: Path, lib_cache: dict[Path, spice_models_mod.SpiceLibFile], dest_root: Path | None = None,
) -> list[Path]:
    """Every real ``.lib`` file in *lib_cache* (the GUI's own
    ``SpiceModelsView.lib_cache`` -- only files parsed this session).
    Returns the real export paths written. Same real shape as
    ``export_lef_files`` above."""

    written = []
    for source_path, parsed in lib_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        spice_models_writer.export_lib_file(parsed, export_path)
        written.append(export_path)
    return written


def export_drc_rules(
    pdk_root: Path, drc_root: Path, design_rules: list[DesignRule],
    layers: list[Layer] | None = None, dest_root: Path | None = None,
) -> tuple[list[Path], list[tuple[str, str]]]:
    """Every real ``.drc`` file with at least one real, resolvable
    rule (grouped by real source file, all real edits in a file
    applied in one pass) plus the one real JSON config file (if any
    rule's value needs patching there). A rule with no real,
    resolvable provenance (hand-authored via New Rule) is instead
    *generated*, not patched, into a separate, entirely tool-owned
    ``custom_rules.drc`` (``pdklib/drc_writer.py``'s own
    ``render_custom_drc_file`` -- see its own docstring for why this
    is a genuinely different write-back discipline from every other
    real file here). *layers* resolves a generated rule's own real
    GDS layer/datatype; not needed by the CLI/``export_full`` (neither
    ever has a hand-authored rule to generate). Every rule that still
    can't be written back either way -- an unsupported *check_type*, a
    missing value, or an unresolvable layer name -- is returned as
    ``(rule_id, reason)`` in the second list, never silently dropped."""

    by_relpath: dict[str, list[DesignRule]] = {}
    new_rules: list[DesignRule] = []
    for rule in design_rules:
        parsed = drc_writer.parse_provenance(rule.source_provenance)
        if parsed is None:
            new_rules.append(rule)
            continue
        relpath, _check_line, _output_line = parsed
        by_relpath.setdefault(relpath, []).append(rule)

    written: list[Path] = []
    failures: list[tuple[str, str]] = []
    all_value_edits: dict[str, float] = {}
    for relpath, rules in by_relpath.items():
        source_path = pdk_root / relpath
        text, value_edits = drc_writer.render_drc_file(source_path, rules)
        all_value_edits.update(value_edits)
        export_path = export_path_for(pdk_root, source_path, dest_root)
        export_path.parent.mkdir(parents=True, exist_ok=True)
        export_path.write_text(text, encoding="utf-8")
        written.append(export_path)

    if new_rules:
        custom_text, custom_failures = drc_writer.render_custom_drc_file(new_rules, layers or [])
        failures.extend(custom_failures)
        custom_path = drc_root / drc_mod.CUSTOM_DRC_FILENAME
        export_custom_path = export_path_for(pdk_root, custom_path, dest_root)
        export_custom_path.parent.mkdir(parents=True, exist_ok=True)
        export_custom_path.write_text(custom_text, encoding="utf-8")
        written.append(export_custom_path)

    json_path = drc_mod.find_json_config_path(drc_root)
    if all_value_edits and json_path is not None:
        json_text = drc_writer.render_json_config(json_path, all_value_edits)
        export_json_path = export_path_for(pdk_root, json_path, dest_root)
        export_json_path.parent.mkdir(parents=True, exist_ok=True)
        export_json_path.write_text(json_text, encoding="utf-8")
        written.append(export_json_path)

    return written, failures


def export_magic_types(
    pdk_root: Path, technologies: dict[str, magic_tech_mod.MagicTechnology], dest_root: Path | None = None,
) -> list[Path]:
    """Every real technology in *technologies* (the GUI passes every
    technology currently loaded; ``export_full_pdk``/``main.py
    export-magic-types`` pass every real technology, freshly parsed).
    Returns the real export paths written."""

    written = []
    for tech in technologies.values():
        export_path = export_path_for(pdk_root, tech.source_path, dest_root)
        magic_tech_writer.export_tech_file(tech, export_path)
        written.append(export_path)
    return written


def export_netlist_files(
    pdk_root: Path, netlist_cache: dict[Path, list[netlist_mod.NetlistCell]], dest_root: Path | None = None,
) -> list[Path]:
    """Every real ``.cdl``/``.spice`` file in *netlist_cache* (the GUI
    passes only files parsed this session via ``App.get_parsed_netlist``;
    ``export_full_pdk``/``main.py export-netlist`` pass every real
    file, freshly parsed). Returns the real export paths written."""

    written = []
    for source_path, cells in netlist_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        netlist_writer.export_netlist_file(cells, source_path, export_path)
        written.append(export_path)
    return written


def export_verilog_files(
    pdk_root: Path, verilog_cache: dict[Path, list[verilog_mod.VerilogModule]], dest_root: Path | None = None,
) -> list[Path]:
    """Every real ``.v`` file in *verilog_cache* (the GUI passes only
    files parsed this session via ``App.get_parsed_verilog``;
    ``export_full_pdk``/``main.py export-verilog`` pass every real
    file, freshly parsed). Returns the real export paths written."""

    written = []
    for source_path, modules in verilog_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        verilog_writer.export_verilog_file(modules, source_path, export_path)
        written.append(export_path)
    return written


def export_layers(
    pdk_root: Path, lyp_path: Path, layers: list[Layer], dest_root: Path | None = None,
) -> Path:
    """The one real ``.lyp`` file this project ever has loaded at once
    (unlike every other domain here, Layers has no per-file cache --
    ``App.lyp_path``/``App.project.layers`` are already singular).
    Returns the real export path written."""

    export_path = export_path_for(pdk_root, lyp_path, dest_root)
    layers_writer.export_lyp_file(layers, lyp_path, export_path)
    return export_path


def export_liberty_files(
    pdk_root: Path, liberty_cache: dict[Path, list[liberty_mod.LibertyCell]], dest_root: Path | None = None,
) -> list[Path]:
    """Every real ``.lib`` file in *liberty_cache* (the GUI passes only
    files parsed this session via ``App.get_parsed_liberty``;
    ``export_full_pdk``/``main.py export-liberty`` pass every real
    file, freshly parsed). Returns the real export paths written."""

    written = []
    for source_path, cells in liberty_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        liberty_writer.export_lib_file(cells, source_path, export_path)
        written.append(export_path)
    return written


def export_xschem_symbols(
    pdk_root: Path, symbol_cache: dict[Path, xschem_mod.XschemSymbol], dest_root: Path | None = None,
) -> list[Path]:
    """Every real ``.sym`` file in *symbol_cache* (the GUI passes only
    files parsed this session; ``main.py export-xschem-sym`` passes
    every real file, freshly parsed). Only pin name/direction are ever
    edited -- see ``pdklib/xschem_writer.py``'s own docstring. Returns the
    real export paths written."""

    written = []
    for source_path, symbol in symbol_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        xschem_writer.export_sym_file(symbol, export_path)
        written.append(export_path)
    return written


def export_xschem_schematics(
    pdk_root: Path, schematic_cache: dict[Path, xschem_sch_mod.XschemSchematic], dest_root: Path | None = None,
) -> list[Path]:
    """Every real ``.sch`` file in *schematic_cache*. Only instance
    name/net-label, wire label, and deletion are ever edited -- see
    ``pdklib/xschem_sch_writer.py``'s own docstring, including the real,
    narrow class of entries/files it safely refuses to touch. Returns
    the real export paths written."""

    written = []
    for source_path, schematic in schematic_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        xschem_sch_writer.export_sch_file(schematic, export_path)
        written.append(export_path)
    return written


def export_qucs_symbols(
    pdk_root: Path, symbol_cache: dict[Path, qucs_sym_mod.QucsSymbolGeometry], dest_root: Path | None = None,
) -> list[Path]:
    """Every real Qucs-S ``.sym`` file in *symbol_cache*. Only real
    ``PortSym`` x/y/type/angle/condition are ever edited -- see
    ``pdklib/qucs_sym_writer.py``'s own docstring. Returns the real
    export paths written."""

    written = []
    for source_path, geometry in symbol_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        qucs_sym_writer.export_symbol_file(geometry, export_path)
        written.append(export_path)
    return written


def export_qucs_components(
    pdk_root: Path, component_cache: dict[Path, qucs_sym_mod.QucsComponent], dest_root: Path | None = None,
) -> list[Path]:
    """Every real Qucs-S component ``.xml`` file in *component_cache*.
    Only a real Parameter's own ``default_value``/``equation`` is ever
    edited -- see ``pdklib/qucs_component_writer.py``'s own docstring.
    Returns the real export paths written."""

    written = []
    for source_path, component in component_cache.items():
        export_path = export_path_for(pdk_root, source_path, dest_root)
        qucs_component_writer.export_component_file(component, export_path)
        written.append(export_path)
    return written


def find_missing_export_paths(pdk_root: Path, dest_root: Path) -> list[Path]:
    """Every real path under *pdk_root* (file, dir or symlink, any
    depth) with no counterpart at the same relative position under
    *dest_root* -- each returned relative to *pdk_root*. Walked with
    ``followlinks=False`` so a real symlinked directory is checked for
    its own existence under *dest_root*, never descended into and
    diffed against its target's contents (the same real
    symlink-vs-target distinction ``export_full_pdk``'s own
    ``symlinks=True`` fix below exists for). A symlink itself (dangling
    or not) counts as present via ``is_symlink()``, not ``exists()``
    alone, which silently follows it to its target.

    This project's own real, found-live safety net for exactly the
    class of bug ``export_full_pdk``'s own docstring already describes
    finding once (a real ``shutil.copytree`` default silently dropping
    real structure) -- a *second* such gap, found later or on a
    different real PDK, now fails loudly here instead of only
    surfacing as a quieter missing-file error somewhere downstream."""

    missing: list[Path] = []
    for source_dir, dirnames, filenames in os.walk(pdk_root, followlinks=False):
        rel_dir = Path(source_dir).relative_to(pdk_root)
        for name in list(dirnames) + filenames:
            rel = rel_dir / name
            dest = dest_root / rel
            if not dest.exists() and not dest.is_symlink():
                missing.append(rel)
    return missing


def _portable_pdk_path(dest_root: Path, target: Path) -> str:
    """*target*'s own path (somewhere under *dest_root*), expressed as
    ``$env(PDK_ROOT)/$env(PDK)/<relpath>`` instead of a concrete,
    machine-specific absolute path -- *dest_root* itself plays the
    role of ``$PDK_ROOT/$PDK`` once the export is copied anywhere else
    and those two real env vars are set to point at it there (the
    same real, confirmed convention IHP's own files already use --
    see ``pdklib/shell_env.py``'s own docstring). Required by A1's own
    "All paths are relative to ``$PDK_ROOT/<pdk>``" rule in
    ``memristor-pdk-needs.md`` -- a concrete *dest_root*-rooted
    absolute path (this function's own first version, found and fixed
    before ever being shipped) is still a real, local filesystem path
    that stops working the moment the export is moved, exactly what
    that rule's own "no exported file may point to the machine where
    it was made" half forbids too.

    **Tcl tools only** (Magic, xschem -- both expand ``$env(NAME)``
    themselves). ngspice does not: it expands a bare ``$NAME`` without
    the ``env()`` wrapper, confirmed live in the container (``osdi
    '$env(PDK_ROOT)/...'`` fails with "env(PDK_ROOT): no such
    variable", found by the FOSSEDAlab-side session actually running
    the exported ``.spiceinit``) -- use ``_ngspice_portable_pdk_path``
    for that file instead."""

    rel = target.relative_to(dest_root).as_posix()
    return f"$env(PDK_ROOT)/$env(PDK)/{rel}"


def _ngspice_portable_pdk_path(dest_root: Path, target: Path) -> str:
    """Same as ``_portable_pdk_path`` above, but in ngspice's own real
    variable-expansion syntax (``$PDK_ROOT/$PDK/<relpath>``, no
    ``env()`` wrapper) -- the form IHP's own real ``.spiceinit`` uses
    for its own ``osdi`` lines, confirmed by reading that file
    directly."""

    rel = target.relative_to(dest_root).as_posix()
    return f"$PDK_ROOT/$PDK/{rel}"


def export_magic_rcfile(
    pdk_root: Path, technologies: dict[str, magic_tech_mod.MagicTechnology], dest_root: Path | None = None,
) -> Path | None:
    """Writes a real, generated ``.magicrc`` into the export for this
    project's own real Magic technology (``tool_env.magic_project_
    rcfile_path`` -- ``<techname>.magicrc`` under ``libs.tech/magic/``,
    the same real convention IHP's own PDK uses), so the exported tree
    is self-contained for Magic even when the project never had one in
    its own working copy (e.g. a from-scratch PDK built entirely
    through this app's Wizard) -- see A1.7 in
    ``memristor-pdk-needs.md``. Returns ``None``, writing nothing, when
    *technologies* is empty (no real Magic tech file to name it after)
    or the export already has its own real, persistent ``.magicrc`` --
    an existing, hand-authored file is only ever copied verbatim by
    ``export_full_pdk``'s own ``copytree`` above, never overwritten or
    duplicated here.

    **Generated from *dest_root* itself, never *pdk_root*, and in
    terms of ``$env(PDK_ROOT)``/``$env(PDK)`` (``_portable_pdk_path``),
    never a concrete absolute path** -- by the time this runs (after
    ``export_magic_types`` above), *dest_root* already holds a
    complete, patched, standalone copy of the real technology, but its
    own real location is still only valid on this one real machine
    until the export is moved -- so the one real ``tech load`` line
    this writes names the real tech file portably instead, same as
    IHP's own real ``.magicrc`` does for ``$PDK_ROOT``/``$PDK``."""

    if not technologies:
        return None
    dest_root = dest_root if dest_root is not None else (EXPORT_ROOT / pdk_root.name)
    tech_file = extraction_mod.default_tech_file(dest_root)
    if tech_file is None:
        return None
    rc_path = tool_env_mod.magic_project_rcfile_path(dest_root)
    if rc_path is None or rc_path.is_file():
        return None
    rc_path.parent.mkdir(parents=True, exist_ok=True)
    rc_path.write_text(
        "#### Real, project-specific Magic startup file.\n"
        "#### Edit freely; this file is only ever read, never overwritten\n"
        "#### by this app once it exists. Set PDK_ROOT (this PDK's own\n"
        "#### parent directory) and PDK (this PDK's own directory name)\n"
        "#### before launching Magic with this file.\n"
        "\n"
        f"tech load {_portable_pdk_path(dest_root, tech_file)}\n",
        encoding="utf-8",
    )
    return rc_path


def export_lvs_deck(
    pdk_root: Path, technologies: dict[str, magic_tech_mod.MagicTechnology], dest_root: Path | None = None,
) -> Path | None:
    """Writes ``libs.tech/klayout/tech/lvs/<pdk>.lvs``: a real KLayout
    LVS deck for this PDK's own real Magic technology, from
    ``pdklib/klayout_lvs_writer.py`` -- see that module's own docstring
    for how it reads a device class from every ``device subcircuit``
    line and connectivity from ``contact``/``connect``, general enough
    for any two-terminal device (memristors, MIM/MOM capacitors, ...),
    never anything PDK-specific. See A1.6 in ``memristor-pdk-needs.md``.

    Like ``export_magic_rcfile`` right above, this names the one real,
    main (non-fragment) technology -- ``extraction_mod.default_tech_
    file``, matched back to its own parsed ``MagicTechnology`` in
    *technologies* by ``source_path`` -- rather than writing one file
    per fragment, since a fragment's own ``device``/``contact``/
    ``connect`` lines already belong to the main file's tech (Magic
    reads a fragment only once ``techfile`` has pulled it in).

    Named after the technology itself (``tech.name``, falling back to
    the tech file's own stem if unnamed) -- the same real
    ``<techname>.lvs`` convention ``tool_env.magic_project_rcfile_
    path`` already established for ``.magicrc`` (matching IHP's own
    ``sg13g2.magicrc``), not after *dest_root*'s own, possibly
    arbitrary directory name.

    Returns ``None``, writing nothing, when there's no real Magic
    technology at all, when the export already has its own real,
    persistent deck of that name (copied verbatim by ``copytree``
    above, never overwritten here -- same "don't clobber a real,
    hand-authored file" rule every other generated-rcfile export in
    this module already follows), or when the deck has no real
    devices at all (``LvsDeck.devices`` empty -- every real ``device``
    line this tech file has, if any, fell into ``LvsDeck.skipped``
    instead, e.g. every device class here is a MOSFET/BJT/resistor,
    none of them a two-terminal device this deck can extract). Such a
    deck can only ever report "LVS incomplete", pure noise with
    nothing to check -- and, flagged live by the FOSSEDAlab-side
    session, a real trap for an importer: a PDK that already has its
    own real, hand-authored deck under a different name (e.g. IHP's
    own ``sg13g2.lvs``) would otherwise also get this tool's own,
    useless ``<techname>.lvs`` sitting right next to it, for
    ``pdk-detect``-style discovery to stumble on.

    The layer list, when this PDK has one (``layers_mod.find_lyp``/
    ``import_layers`` over *pdk_root*), only adds the layer's own name
    as a comment and a cross-check note in the deck's own header --
    never changes which devices or nets the deck finds, since that
    already comes entirely from the tech file's own real GDS numbers
    (``cif_layers``).

    When a device's own ``lvs_class`` (``user_models.DeviceModelParams``,
    from ``user_models/model_params.yaml``) names one of this tech
    file's own device classes, that device's real, simulatable name
    (``device_name``) is accepted as an extra schematic name for it
    (``render_lvs_deck``'s ``schematic_names``) and is what the
    extracted/target netlist writes back out (``output_names``) instead
    of the tech file's own internal class name -- so a schematic that
    instantiates the device under its real model name still matches,
    and the extracted netlist comes out directly simulatable. Its own
    ``lvs_prefix``, when given, becomes that device's element-letter
    prefix in the extracted netlist (``prefixes``, e.g. ``N`` for an
    OSDI/Verilog-A instance instead of the default ``X`` subcircuit
    call). A PDK with no ``model_params.yaml``, or none of whose
    entries name a real device class here, gets the same deck as
    before this existed."""

    dest_root = dest_root if dest_root is not None else (EXPORT_ROOT / pdk_root.name)
    default_path = extraction_mod.default_tech_file(pdk_root)
    if default_path is None:
        return None
    tech = next((t for t in technologies.values() if t.source_path == default_path), None)
    if tech is None:
        return None

    stem = tech.name or default_path.stem
    out_path = dest_root / "libs.tech" / "klayout" / "tech" / "lvs" / f"{stem}.lvs"
    if out_path.is_file():
        return None

    lyp_path = layers_mod.find_lyp(pdk_root)
    layers = layers_mod.import_layers(pdk_root, lyp_path) if lyp_path is not None else None

    device_models = {d.model for d in tech.extract_devices}
    schematic_names: dict[str, list[str]] = {}
    prefixes: dict[str, str] = {}
    output_names: dict[str, str] = {}
    for mp in user_models_mod.load_model_params(PROJECT_ROOT):
        lvs_class = mp.lvs_class or mp.device_name
        if lvs_class not in device_models:
            continue
        schematic_names.setdefault(lvs_class, []).append(mp.device_name)
        output_names[lvs_class] = mp.device_name
        if mp.lvs_prefix:
            prefixes[lvs_class] = mp.lvs_prefix

    deck = klayout_lvs_writer.render_lvs_deck(
        tech, layers, schematic_names=schematic_names, prefixes=prefixes, output_names=output_names,
    )
    if not deck.devices:
        return None

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(deck.text, encoding="utf-8")
    return out_path


def export_xschem_rcfile(pdk_root: Path, dest_root: Path | None = None) -> Path | None:
    """Writes a real, generated ``libs.tech/xschem/xschemrc`` into the
    export for every real PDK with at least one real xschem symbol --
    same "self-contained even for a from-scratch PDK", "generated from
    *dest_root* itself, in terms of ``$env(PDK_ROOT)``/``$env(PDK)``,
    never a concrete absolute path" reasoning as
    ``export_magic_rcfile`` above (run after ``export_xschem_
    schematics``, once *dest_root* already holds every real xschem
    file at its own real location); see A1.2 in
    ``memristor-pdk-needs.md``. Returns ``None``, writing nothing, when
    there are no real xschem symbols yet, or the export already has
    its own real, persistent ``xschemrc`` (``tool_env.xschem_project_
    rcfile_path`` -- copied verbatim by ``copytree``, never overwritten
    here)."""

    dest_root = dest_root if dest_root is not None else (EXPORT_ROOT / pdk_root.name)
    if not xschem_mod.find_sym_files(dest_root):
        return None
    rc_path = tool_env_mod.xschem_project_rcfile_path(dest_root)
    if rc_path.is_file():
        return None
    xschem_dir = dest_root / "libs.tech" / "xschem"
    menu_path = tool_env_mod.xschem_menu_path(dest_root)
    view_switch_path = xschem_dir / xschem_view_switch_mod.MENU_FILENAME
    portable_menu = _portable_pdk_path(dest_root, menu_path)
    portable_view_switch = _portable_pdk_path(dest_root, view_switch_path)
    rc_path.parent.mkdir(parents=True, exist_ok=True)
    rc_path.write_text(
        "#### Real, project-specific xschem startup file.\n"
        "#### Edit freely; this file is only ever read, never overwritten\n"
        "#### by this app once it exists. Set PDK_ROOT (this PDK's own\n"
        "#### parent directory) and PDK (this PDK's own directory name)\n"
        "#### before launching xschem with this file.\n"
        "\n"
        "###########################################################################\n"
        "#### XSCHEM SYSTEM-WIDE DESIGN LIBRARY PATHS (same real defaults as IHP's\n"
        "#### own xschemrc) -- the generic devices/*.sym symbols (vsource, gnd,\n"
        "#### lab_wire...) that ordinary testbench schematics use alongside this\n"
        "#### PDK's own symbols.\n"
        "###########################################################################\n"
        "set XSCHEM_LIBRARY_PATH {}\n"
        "append XSCHEM_LIBRARY_PATH :${XSCHEM_SHAREDIR}/xschem_library/devices\n"
        "append XSCHEM_LIBRARY_PATH :${XSCHEM_SHAREDIR}/xschem_library\n"
        "\n"
        "###########################################################################\n"
        "#### PROJECT SYMBOL LIBRARY PATH\n"
        "###########################################################################\n"
        f"append XSCHEM_LIBRARY_PATH :{_portable_pdk_path(dest_root, xschem_dir)}\n"
        "\n"
        "#### allow a user-specific path add-on\n"
        "if {[info exists ::env(XSCHEM_USER_LIBRARY_PATH)]} {\n"
        "  append XSCHEM_LIBRARY_PATH :$env(XSCHEM_USER_LIBRARY_PATH)\n"
        "}\n"
        "\n"
        "###########################################################################\n"
        "#### DIRECTORY WHERE SIMULATIONS, NETLIST AND SIMULATOR OUTPUTS ARE PLACED\n"
        "###########################################################################\n"
        "set netlist_dir $env(PWD)/simulations\n"
        "\n"
        "###########################################################################\n"
        "#### GENERAL PREFERENCES (same real defaults as IHP's own xschemrc)\n"
        "###########################################################################\n"
        "set zoom_full_center 1\n"
        "set autotrim_wires 1\n"
        "set toolbar_visible 1\n"
        "set tabbed_interface 1\n"
        "set live_cursor2_backannotate 1\n"
        "set to_pdf {ps2pdf -dAutoRotatePages=/None}\n"
        "\n"
        "###########################################################################\n"
        "#### TCL FILES TO LOAD AT STARTUP\n"
        "###########################################################################\n"
        "set tcl_files {}\n"
        "lappend tcl_files ${XSCHEM_SHAREDIR}/ngspice_backannotate.tcl\n"
        "\n"
        "###########################################################################\n"
        "#### PROJECT-SPECIFIC CUSTOM MENU\n"
        "###########################################################################\n"
        "#### Sourced only if this project's own real xschem-menu file exists\n"
        "#### (Library Manager tab's own Xschem Custom Menu row).\n"
        f'if {{[file exists "{portable_menu}"]}} {{\n'
        f'  source "{portable_menu}"\n'
        "}\n"
        "\n"
        "###########################################################################\n"
        "#### PER-INSTANCE VIEW SWITCH (behavioral vs. extracted layout)\n"
        "###########################################################################\n"
        "#### Real, tool-owned -- regenerated on every launch, not hand-edited.\n"
        f'if {{[file exists "{portable_view_switch}"]}} {{\n'
        f'  source "{portable_view_switch}"\n'
        "}\n",
        encoding="utf-8",
    )
    return rc_path


def export_user_models(pdk_root: Path, dest_root: Path | None = None) -> list[Path]:
    """For every real Verilog-A model linked to a real cell
    (``user_models.group_by_cell``): copies its source into
    ``libs.tech/verilog-a/``, compiles it with OpenVAF to
    ``libs.tech/ngspice/osdi/<module>.osdi``, and writes
    ``libs.tech/ngspice/.spiceinit`` with one ``osdi '<path>'`` line
    per model -- the real IHP convention (``user_models.osdi_snippet``'s
    own docstring: ngspice can't load raw ``.va`` source, only a
    compiled OSDI module via that same real command). See A1.3 in
    ``memristor-pdk-needs.md``.

    User models live under this module's own ``PROJECT_ROOT`` (one
    level up from *pdk_root*, next to ``data/``/``export/`` -- see
    ``pdklib/user_models.py``'s own docstring), the same real location
    every other real call site (e.g. ``main.py``'s CLI commands) reads
    them from -- never re-derived from *pdk_root* itself.

    Each ``osdi`` line names its module via ``$PDK_ROOT/$PDK``
    (``_ngspice_portable_pdk_path`` -- ngspice's own real variable
    syntax, not Tcl's ``$env(...)``; using the Tcl form here was a
    real, shipped bug, found live by the FOSSEDAlab-side session
    actually running the exported ``.spiceinit`` in ngspice: "Error:
    env(PDK_ROOT): no such variable"), not a path relative to
    ``libs.tech/ngspice/`` -- this function's own first version used a
    relative path on the (wrong) assumption that ngspice is always
    launched from inside that exact directory; found and fixed before
    ever being shipped (live-tested in the IIC-OSIC-TOOLS container: a
    relative ``osdi 'osdi/<module>.osdi'`` line fails with "No such
    file or directory" the moment ngspice is actually run from
    anywhere else, e.g. via ``SPICE_USERINIT_DIR`` pointed at this
    directory while the simulation itself runs from a testbench
    directory). Matches IHP's own real ``.spiceinit`` exactly (it
    writes ``osdi '$PDK_ROOT/$PDK/libs.tech/ngspice/osdi/psp103.osdi'``
    -- ngspice itself expands both variables), so whoever uses the
    export sets ``PDK_ROOT``/``PDK`` the same real way they already
    would for Magic/xschem above.

    Compiles with ``--target_cpu generic`` (OpenVAF defaults to
    ``native``, tuned for the build machine's own CPU) -- a real,
    shipped bug, found live by the FOSSEDAlab-side session running an
    export's ``.osdi`` on a teaching server with an older CPU (no
    AVX): ngspice died with "internal error -- illegal instruction"
    loading a module built ``native`` on a newer one. An export is
    meant to be copied to other machines (servers, students, GitHub
    releases), so ``generic`` is the only portable default here.

    Returns every real path written (copied sources, compiled ``.osdi``
    files, the ``.spiceinit`` itself) -- empty, writing nothing, if no
    real Verilog-A model is linked to any real cell yet. A model that
    fails to compile (OpenVAF not on ``PATH``, or a real source error)
    still gets its source copied and its own ``osdi`` line written --
    this project's own established "disclosed, not silently broken"
    precedent -- it just has no corresponding ``.osdi`` in the returned
    list."""

    models = user_models_mod.load_user_models(PROJECT_ROOT)
    if not models:
        return []
    links = user_models_mod.load_links(PROJECT_ROOT)
    by_cell = user_models_mod.group_by_cell(PROJECT_ROOT, models, links)

    veriloga_entries: dict[tuple[Path, str], None] = {}
    for entries in by_cell.values():
        for module, file_path, kind in entries:
            if kind == "veriloga":
                veriloga_entries[(file_path, module.name)] = None
    if not veriloga_entries:
        return []

    dest_root = dest_root if dest_root is not None else (EXPORT_ROOT / pdk_root.name)
    va_dir = dest_root / "libs.tech" / "verilog-a"
    osdi_dir = dest_root / "libs.tech" / "ngspice" / "osdi"
    va_dir.mkdir(parents=True, exist_ok=True)

    openvaf_tool = eda_tools_mod._TOOL_BY_ID.get("openvaf")
    openvaf_status = eda_tools_mod.check_tool(openvaf_tool) if openvaf_tool is not None else None
    openvaf_binary = openvaf_status.path if openvaf_status is not None and openvaf_status.found else None

    written: list[Path] = []
    osdi_lines: list[str] = []
    copied_sources: set[Path] = set()
    for file_path, module_name in sorted(veriloga_entries, key=lambda item: (item[0].name, item[1])):
        if file_path not in copied_sources:
            copied_sources.add(file_path)
            dest_src = va_dir / file_path.name
            dest_src.write_text(file_path.read_text(encoding="utf-8"), encoding="utf-8")
            written.append(dest_src)

        osdi_path = osdi_dir / f"{module_name}.osdi"
        if openvaf_binary is not None:
            osdi_dir.mkdir(parents=True, exist_ok=True)
            argv = [
                openvaf_binary,
                "-D__NGSPICE__",
                "--target_cpu",
                "generic",
                "-o",
                str(osdi_path),
                str(file_path),
            ]
            try:
                subprocess.run(argv, capture_output=True, text=True, timeout=120.0)
            except subprocess.TimeoutExpired:
                pass
            if osdi_path.is_file():
                written.append(osdi_path)

        osdi_lines.append(f"osdi '{_ngspice_portable_pdk_path(dest_root, osdi_path)}'\n")

    spiceinit_path = dest_root / "libs.tech" / "ngspice" / ".spiceinit"
    spiceinit_path.parent.mkdir(parents=True, exist_ok=True)
    spiceinit_path.write_text("".join(osdi_lines), encoding="utf-8")
    written.append(spiceinit_path)
    return written


def export_corner_model_library(
    pdk_root: Path, technologies: dict[str, magic_tech_mod.MagicTechnology], dest_root: Path | None = None,
) -> Path | None:
    """Writes ``libs.tech/ngspice/models/<techname>.lib``: one ``.LIB
    <corner> ... .ENDL <corner>`` section per PVT corner this PDK's own
    existing corner file(s) declare, each holding both the corner's raw
    ``.param`` overrides (as before) *and* one real ``.model
    <device> <module> (<params>)`` line per device
    (``user_models.load_model_params`` -- see that function's own
    docstring for why this mapping has to be explicit, general data
    rather than a naming convention this toolkit would otherwise have
    to hard-code). A testbench then only needs ``.lib <pdk>.lib tt``,
    never its own ``.model`` line -- see A1.4 in
    ``memristor-pdk-needs.md``.

    Corner data comes from *pdk_root*'s own existing
    ``libs.tech/ngspice/models/*.lib`` files (``spice_models.
    find_lib_files``/``parse_lib_file``) -- every real ``SpiceCorner``
    found there, merged by corner name (a later file's params win on a
    key clash). The file this function is about to write is itself
    excluded from that scan, so re-running export-full on an export
    this function already produced is stable rather than snowballing.

    Named after the technology itself (``tech.name``, falling back to
    the tech file's own stem if unnamed) -- the same real
    ``<techname>.lib``/``.lvs``/``.magicrc`` convention
    ``export_lvs_deck``/``export_magic_rcfile`` already use, not after
    *dest_root*'s own, possibly arbitrary directory name (a real,
    shipped bug, found live by the FOSSEDAlab-side session: a
    ``--dest`` of e.g. ``memexport`` produced ``memexport.lib``
    instead of the PDK's own real name).

    Returns ``None``, writing nothing, if there's no real Magic
    technology to name the file after, no corner data, or no
    ``model_params.yaml`` at all -- a PDK with none of those needs no
    generated corner library."""

    model_params = user_models_mod.load_model_params(PROJECT_ROOT)
    if not model_params:
        return None

    dest_root = dest_root if dest_root is not None else (EXPORT_ROOT / pdk_root.name)
    default_path = extraction_mod.default_tech_file(pdk_root)
    if default_path is None:
        return None
    tech = next((t for t in technologies.values() if t.source_path == default_path), None)
    if tech is None:
        return None
    out_name = f"{tech.name or default_path.stem}.lib"

    corners_by_name: dict[str, dict[str, str]] = {}
    for lib_path in spice_models_mod.find_lib_files(pdk_root):
        if lib_path.name == out_name:
            continue
        for corner in spice_models_mod.parse_lib_file(lib_path).corners:
            corners_by_name.setdefault(corner.name, {}).update(dict(corner.params))
    if not corners_by_name:
        return None

    lines: list[str] = [
        "* Generated by openPDKcreator -- corner-sectioned model library.\n",
        "* Edit user_models/model_params.yaml to change which parameters\n",
        "* each device's own .model line below pulls from each corner.\n",
    ]
    for corner_name, params in corners_by_name.items():
        lines.append(f"\n.LIB {corner_name}\n")
        for key, value in params.items():
            lines.append(f".param {key} = {value}\n")
        for device in model_params:
            values = {
                model_param: params[corner_key]
                for model_param, corner_key in device.corner_params.items()
                if corner_key in params
            }
            if len(values) != len(device.corner_params):
                continue
            param_text = " ".join(f"{key}={value}" for key, value in values.items())
            lines.append(f".model {device.device_name} {device.module} ({param_text})\n")
        lines.append(f".ENDL {corner_name}\n")

    out_path = dest_root / "libs.tech" / "ngspice" / "models" / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("".join(lines), encoding="utf-8")
    return out_path


_README_FOLDER_GUIDE: tuple[tuple[str, str], ...] = (
    ("libs.tech/magic", "Magic: layout editing, GDS extraction and DRC/LVS device recognition, "
                         "via the technology file(s) below."),
    ("libs.tech/klayout/tech/drc", "KLayout: batch-mode DRC decks (`klayout -b -r <deck> "
                                    "-rd input=<gds> -rd report=<file>`)."),
    ("libs.tech/klayout/tech/lvs", "KLayout: batch-mode LVS decks, generated from the Magic "
                                    "technology file's own device/connectivity rules."),
    ("libs.tech/ngspice", "ngspice: the corner-sectioned model library (`.lib <pdk>.lib <corner>`) "
                           "and this PDK's own compact device models (OSDI), loaded by `.spiceinit`."),
    ("libs.tech/xschem", "xschem: schematic capture, using the symbols below and `xschemrc`."),
    ("libs.ref", "Reference cells, one subdirectory per library: GDS layout, CDL/SPICE netlists, "
                 "Liberty timing and Verilog, as each library provides."),
    ("libs.doc", "Reference documentation this PDK ships as-is (datasheets, rule decks, ...)."),
    ("user_models", "This PDK's own compact device models (Verilog-A/OSDI) and the corner-parameter "
                     "mapping and description text the generated files above and this README draw from."),
)


def export_readme(pdk_root: Path, dest_root: Path | None = None) -> Path | None:
    """Writes a real ``README.md`` at the root of the export: what this
    PDK is for and how far its data is measured or illustrative (the
    PDK's own free text, ``user_models.load_about`` over
    ``PROJECT_ROOT`` -- see that function's own docstring), followed
    by a generated guide to which real tool each top-level folder in
    *this* export serves (``_README_FOLDER_GUIDE`` above -- general,
    toolkit-wide knowledge of its own export layout, never anything
    PDK-specific) -- "the toolkit fills in a template; the PDK
    supplies the text", A1.8 in ``memristor-pdk-needs.md``.

    Only lists a folder that actually exists in *dest_root* once every
    other ``export_*`` function above has already run (this is the
    very last step of ``export_full_pdk``), so an export with no
    xschem symbols, say, gets no xschem line.

    Returns ``None``, writing nothing, when the export already has its
    own real, persistent ``README.md`` -- copied verbatim by
    ``copytree`` above, same "don't clobber a real, hand-authored
    file" rule every other generated export in this module follows."""

    dest_root = dest_root if dest_root is not None else (EXPORT_ROOT / pdk_root.name)
    out_path = dest_root / "README.md"
    if out_path.is_file():
        return None

    about = user_models_mod.load_about(PROJECT_ROOT)
    lines: list[str] = [f"# {dest_root.name}\n"]
    if about:
        lines += ["\n", about, "\n"]
    lines += ["\n## Folder guide\n", "\nGenerated by openPDKcreator (`export_readme`). "
              "Edit the PDK's own `user_models/about.md`, not this file.\n"]
    for rel, text in _README_FOLDER_GUIDE:
        if (dest_root / rel).exists():
            lines.append(f"\n- **`{rel}/`** -- {text}")
    lines.append("\n")
    out_path.write_text("".join(lines), encoding="utf-8")
    return out_path


def export_full_pdk(pdk_root: Path, dest_root: Path) -> None:
    """A complete, real, standalone open_pdks-format PDK tree at
    *dest_root* -- every real file under *pdk_root* copied verbatim
    (``shutil.copytree``, so ``dest_root`` starts as an exact, complete
    clone -- Liberty/GDS/docs/qa/every other real file this project has
    no editor for included, not just the small subset the other
    ``export_*`` functions above touch), then every real LEF/DRC/
    Magic-Types/CDL/SPICE-netlist/Verilog/Layers/xschem-symbol/
    xschem-schematic/Qucs-S-symbol/Qucs-S-component/ngspice-``.lib``
    file is re-rendered on top through its own real writer (for
    ``.lib`` files, just the real ``.LIB ... .ENDL`` corner blocks --
    the one editable piece of that domain), freshly parsed straight
    from *pdk_root* with no GUI session or edits involved -- a real
    no-op patch, but one that exercises every real writer against
    every real file in the whole PDK, not a hand-picked sample.
    Refuses to run if *dest_root* already exists (never silently
    overwrites)."""

    if dest_root.exists():
        raise FileExistsError(f"{dest_root} already exists -- remove it first (this never overwrites blindly).")
    # symlinks=True: a real, confirmed bug found via the smoking-gun
    # round-trip test -- shutil.copytree's own default (symlinks=False)
    # *dereferences* a real symlink (IHP's own
    # libs.tech/ngspice/install.py -> ../xschem/install.py) into a
    # plain file copy of its target, silently losing the real symlink
    # structure. A plain content diff (e.g. 'diff -rq' without
    # --no-dereference) doesn't catch this -- it compares resolved
    # content and reports no difference -- so the bug only surfaced via
    # a real, structural comparison (--no-dereference) across the full
    # exported tree.
    shutil.copytree(pdk_root, dest_root, symlinks=True)

    missing = find_missing_export_paths(pdk_root, dest_root)
    if missing:
        shown = ", ".join(str(path) for path in missing[:10])
        more = f" (+{len(missing) - 10} more)" if len(missing) > 10 else ""
        raise RuntimeError(
            f"export_full_pdk: {len(missing)} real path(s) under {pdk_root} missing from {dest_root} "
            f"right after copytree -- {shown}{more}"
        )

    lef_cache = {path: lef_mod.parse_lef_file(path) for path in lef_mod.find_lef_files(pdk_root)}
    export_lef_files(pdk_root, lef_cache, dest_root)

    drc_root = drc_mod.find_drc_root(pdk_root)
    if drc_root is not None:
        rules, _skipped_extraction = drc_mod.extract_design_rules(pdk_root, drc_root)
        export_drc_rules(pdk_root, drc_root, rules, dest_root=dest_root)

    technologies: dict[str, magic_tech_mod.MagicTechnology] = {}
    for path in magic_tech_mod.find_tech_files(pdk_root):
        tech = magic_tech_mod.parse_tech_file(path)
        # A nameless fragment file (no real tech/version header) is
        # still included -- its own real cifinput content now has a
        # real writer too, so this smoking-gun test genuinely exercises
        # it against every real file, not just the two named ones.
        technologies[tech.name or path.stem] = tech
    export_magic_types(pdk_root, technologies, dest_root)
    export_magic_rcfile(pdk_root, technologies, dest_root)
    export_lvs_deck(pdk_root, technologies, dest_root)

    netlist_cache = {
        path: netlist_mod.find_cells(path)
        for pattern in ("libs.ref/*/cdl/*.cdl", "libs.ref/*/spice/*.spice")
        for path in pdk_root.glob(pattern)
    }
    export_netlist_files(pdk_root, netlist_cache, dest_root)

    verilog_cache = {path: verilog_mod.find_modules(path) for path in pdk_root.glob("libs.ref/*/verilog/*.v")}
    export_verilog_files(pdk_root, verilog_cache, dest_root)

    liberty_cache = {path: liberty_mod.find_cells(path) for path in pdk_root.glob("libs.ref/*/lib/*.lib")}
    export_liberty_files(pdk_root, liberty_cache, dest_root)

    lyp_path = layers_mod.find_lyp(pdk_root)
    if lyp_path is not None:
        export_layers(pdk_root, lyp_path, layers_mod.import_layers(pdk_root, lyp_path), dest_root)

    xschem_sym_cache = {path: xschem_mod.parse_sym_file(path) for path in xschem_mod.find_sym_files(pdk_root)}
    export_xschem_symbols(pdk_root, xschem_sym_cache, dest_root)

    xschem_root = pdk_root / "libs.tech" / "xschem"
    xschem_sch_cache = {
        path: xschem_sch_mod.parse_sch_file(path, xschem_root=xschem_root)
        for path in xschem_sch_mod.find_sch_files(pdk_root)
    }
    export_xschem_schematics(pdk_root, xschem_sch_cache, dest_root)
    export_xschem_rcfile(pdk_root, dest_root)

    qucs_symbol_cache = {
        path: qucs_sym_mod.parse_symbol_geometry(path) for path in qucs_sym_mod.find_symbol_geometry_files(pdk_root)
    }
    export_qucs_symbols(pdk_root, qucs_symbol_cache, dest_root)

    qucs_component_cache = {
        path: qucs_sym_mod.parse_component_file(path) for path in qucs_sym_mod.find_component_files(pdk_root)
    }
    export_qucs_components(pdk_root, qucs_component_cache, dest_root)

    lib_cache = {path: spice_models_mod.parse_lib_file(path) for path in spice_models_mod.find_lib_files(pdk_root)}
    export_spice_lib_files(pdk_root, lib_cache, dest_root)

    export_user_models(pdk_root, dest_root)
    export_corner_model_library(pdk_root, technologies, dest_root)
    export_readme(pdk_root, dest_root)
