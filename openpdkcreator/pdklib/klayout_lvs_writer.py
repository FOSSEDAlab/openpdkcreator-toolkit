"""A KLayout LVS deck written from a PDK's own Magic technology file.

General, not tied to one kind of device: everything comes from data the
toolkit already parses (``pdklib/magic_tech.py``).

- GDS layer of each Magic type: the ``cifoutput`` ``calma`` lines
  (``MagicTechnology.cif_layers``, ``recipe_types``), i.e. what Magic itself
  writes to GDS. The Layers data model (``.lyp``) is only used for the
  layer names written as comments, and to warn when it disagrees.
- Connectivity: every ``contact <cut> <type1> <type2>`` (type1 - cut - type2),
  and every ``connect`` rule between two different types.
- Devices: every ``device subcircuit <model> <type> <type>`` line, i.e. a
  two-terminal device found where its two layers overlap, with terminal A
  on the first layer and B on the second. That covers any stacked
  two-terminal device (memristors, MIM/MOM capacitors, ...). Other device
  classes (MOSFETs, resistors, ``msubcircuit`` ...) are not translated:
  they are listed in ``LvsDeck.skipped`` and in the deck's header. A
  deck with skipped devices never reports a match: it prints "Netlists
  don't match (LVS incomplete: ...)", so nobody takes an unchecked
  transistor for a checked one.

One device per overlap polygon: KLayout gives every separate overlap its
own device, so an array of crossings gives one device per crossing (Magic
gives one per connected region of the first layer, which is why
``memristor_extract.py`` exists).

The deck runs in batch:

    klayout -b -r <pdk>.lvs -rd input=<gds> -rd topcell=<cell> \\
        -rd schematic=<netlist> -rd report=<lvsdb> -rd target_netlist=<spice>

It prints "Netlists match" or "Netlists don't match". The schematic
netlist may name each device with an ``X`` (subcircuit call) or ``N``
(OSDI/Verilog-A instance) line, whose model is the device's model name
or one of its ``schematic_names``; ``R``/``C``/``M``... lines are read
as usual. The extracted netlist writes each device as
``<prefix><n> <A> <B> <model>`` (prefix ``X`` unless ``prefixes`` says
otherwise), so it can be simulated with the PDK's models.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..models import Layer
from .magic_tech import MagicTechnology

GDS = tuple[int, int]


@dataclass(frozen=True)
class LvsDevice:
    """One two-terminal device of the deck."""

    model: str
    first: str
    """Magic type of terminal A (the device line's own type)."""
    second: str
    """Magic type of terminal B (the first terminal type after it)."""
    require: tuple[str, ...] = ()
    """More Magic types that must also be present where the device is
    (e.g. the dielectric between the two electrodes): PDK data, given by
    the caller, never guessed here."""


@dataclass
class LvsDeck:
    text: str
    devices: list[LvsDevice] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    """Device lines (and types) the deck does not handle, as readable notes."""
    notes: list[str] = field(default_factory=list)


def _split_types(raw: str) -> list[str]:
    return [t.strip().lstrip("*") for t in raw.replace("/", ",").split(",") if t.strip()]


def _resolve(tech: MagicTechnology, names: list[str], depth: int = 0) -> list[str]:
    """Magic type names, with aliases (and aliases of aliases) expanded."""
    aliases = {a.name: a.members_raw for a in tech.aliases}
    out: list[str] = []
    for n in names:
        if n in aliases and depth < 8:
            out += _resolve(tech, _split_types(aliases[n]), depth + 1)
        else:
            out.append(n)
    return list(dict.fromkeys(out))


def type_gds_map(tech: MagicTechnology) -> tuple[dict[str, GDS], list[str]]:
    """GDS (layer, datatype) of each Magic type that Magic writes to GDS on
    its own, from the cifoutput section. A type written to more than one
    GDS layer, or only through a geometry recipe, is left out (noted)."""
    found: dict[str, set[GDS]] = {}
    for m in tech.cif_layers:
        for t in m.recipe_types:
            found.setdefault(t, set()).add((m.gds_layer, m.gds_datatype))
    out: dict[str, GDS] = {}
    notes: list[str] = []
    for t, pairs in found.items():
        if len(pairs) == 1:
            out[t] = next(iter(pairs))
        else:
            notes.append(f"type {t} is written to several GDS layers {sorted(pairs)}: not used")
    return out, notes


def _ident(name: str) -> str:
    s = "".join(c if c.isalnum() else "_" for c in name.lower())
    return s if s and s[0].isalpha() else "l_" + s


def _ruby_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


_RUBY_CLASSES = r'''
# --- Two-terminal devices: one device per separate overlap polygon --------------

module OpcLvs
  def self.two_terminal_class(name)
    dc = RBA::DeviceClass::new
    dc.name = name
    dc.description = "two-terminal device (openPDKcreator)"
    dc.add_terminal(RBA::DeviceTerminalDefinition::new("A", "first layer"))
    dc.add_terminal(RBA::DeviceTerminalDefinition::new("B", "second layer"))
    dc
  end
end

class OpcTwoTerminalExtractor < RBA::GenericDeviceExtractor
  def initialize(name)
    self.name = name
    @class_name = name
  end
  def setup
    define_layer("D", "where the device is (overlap of its layers)")
    define_layer("A", "first layer (terminal A)")
    define_layer("B", "second layer (terminal B)")
    register_device_class(OpcLvs.two_terminal_class(@class_name))
  end
  def get_connectivity(layout, layers)
    conn = RBA::Connectivity::new
    conn.connect(layers[0], layers[0])
    conn
  end
  def extract_devices(layer_geometry)
    layer_geometry[0].each do |poly|
      dev = create_device
      define_terminal(dev, 0, 1, poly)
      define_terminal(dev, 1, 2, poly)
    end
  end
end

# --- Schematic: X (subcircuit call) or N (OSDI) lines of the devices -------------

class OpcSchematicReader < RBA::NetlistSpiceReaderDelegate
  def initialize(names)
    @names = names            # schematic model name (lower case) => device class
  end
  def wants_subcircuit(name)
    @names.has_key?(name.downcase)
  end
  def parse_element(s, element)
    return super(s, element) if element != "N"
    data = RBA::ParseElementData::new
    words = s.split
    params = {}
    plain = []
    words.each do |w|
      if w.include?("=")
        k, v = w.split("=", 2)
        params[k.upcase] = v.to_f
      else
        plain << w
      end
    end
    data.model_name = plain.pop.to_s
    data.net_names = plain
    data.parameters = params
    data
  end
  def element(circuit, el, name, model, value, nets, params)
    cls = @names[model.to_s.downcase]
    return super(circuit, el, name, model, value, nets, params) if !cls || !["N", "X"].include?(el)
    if nets.size != 2
      error("#{el}#{name}: device #{model} needs 2 nets, the line has #{nets.size}")
    end
    dc = circuit.netlist.device_class_by_name(cls)
    if !dc
      dc = OpcLvs.two_terminal_class(cls)
      circuit.netlist.add(dc)
    end
    dev = circuit.create_device(dc, name)
    dev.connect_terminal("A", nets[0])
    dev.connect_terminal("B", nets[1])
    true
  end
end

# --- Extracted netlist: <prefix><n> <A> <B> <model> for the devices --------------

class OpcNetlistWriter < RBA::NetlistSpiceWriterDelegate
  def initialize(prefixes, output_names)
    @prefixes = prefixes          # device class => element letter
    @output_names = output_names  # device class => model name to write out
  end
  def write_device(dev)
    cls = dev.device_class.name
    p = @prefixes[cls]
    return super(dev) if !p
    a = net_to_string(dev.net_for_terminal(0))
    b = net_to_string(dev.net_for_terminal(1))
    emit_line("#{p}#{dev.id} #{a} #{b} #{@output_names[cls] || cls}")
  end
end
'''


def render_lvs_deck(
    tech: MagicTechnology,
    layers: list[Layer] | None = None,
    *,
    require: dict[str, list[str]] | None = None,
    schematic_names: dict[str, list[str]] | None = None,
    prefixes: dict[str, str] | None = None,
    output_names: dict[str, str] | None = None,
) -> LvsDeck:
    """The deck's text, and what it does and does not handle.

    *require*, *schematic_names*, *prefixes* and *output_names* are the
    PDK's own data, keyed by device model: more Magic types the device
    needs, other names its schematic symbols give it, the element letter
    of the extracted netlist (default ``X``), and the model name the
    extracted netlist writes out for it (default: the model itself) --
    for a device whose real, simulatable model name differs from the
    tech file's own device-class name (e.g. a Verilog-A/OSDI model
    instantiated under its own name, while the tech file calls the Magic
    device class something else), so the extracted netlist is directly
    simulatable rather than naming a class that only this LVS deck
    knows."""
    require = require or {}
    schematic_names = schematic_names or {}
    prefixes = prefixes or {}
    output_names = output_names or {}
    gds, notes = type_gds_map(tech)
    skipped: list[str] = []
    lyp_names: dict[GDS, str] = {}
    for la in layers or []:
        if la.gds_layer is not None:
            lyp_names[(la.gds_layer, la.gds_datatype or 0)] = la.name
    for t, g in gds.items():
        if layers is not None and g not in lyp_names:
            notes.append(f"type {t} is written to GDS {g[0]}/{g[1]}, which the layer list (.lyp) does not have")

    used: dict[str, GDS] = {}

    def layer_of(t: str) -> str | None:
        if t not in gds:
            return None
        used[t] = gds[t]
        return _ident(t)

    # Devices.
    devices: list[LvsDevice] = []
    for d in tech.extract_devices:
        line = f"device {d.devclass} {d.model} {d.type_name} {' '.join(d.rest)}".strip()
        if d.devclass != "subcircuit":
            skipped.append(f"{line}: device class '{d.devclass}' is not translated")
            continue
        terms = [r for r in d.rest if "=" not in r]
        if not terms:
            skipped.append(f"{line}: no terminal type")
            continue
        firsts = _resolve(tech, _split_types(d.type_name))
        seconds = _resolve(tech, _split_types(terms[0]))
        if len(firsts) != 1 or len(seconds) != 1:
            skipped.append(f"{line}: only one type per terminal is handled")
            continue
        dev = LvsDevice(d.model, firsts[0], seconds[0], tuple(require.get(d.model, ())))
        missing = [t for t in (dev.first, dev.second, *dev.require) if t not in gds]
        if missing:
            skipped.append(f"{line}: no GDS layer for {', '.join(missing)}")
            continue
        if len(terms) > 1:
            notes.append(f"{line}: the substrate type {terms[1]} is ignored")
        devices.append(dev)

    # Connectivity.
    pairs: list[tuple[str, str]] = []
    cuts: list[str] = []
    for c in tech.contacts:
        for t in _resolve(tech, [c.layer1, c.layer2]):
            if c.contact_type in gds and t in gds:
                pairs.append((c.contact_type, t))
                cuts.append(c.contact_type)
            else:
                notes.append(f"contact {c.contact_type} {c.layer1} {c.layer2}: no GDS layer for {c.contact_type if c.contact_type not in gds else t}")
    for r in tech.connect:
        for a in _resolve(tech, _split_types(r.types_a)):
            for b in _resolve(tech, _split_types(r.types_b)):
                if a != b and a in gds and b in gds:
                    pairs.append((a, b))
    pairs = list(dict.fromkeys(tuple(sorted(p)) for p in pairs))

    conductors = list(dict.fromkeys([t for p in pairs for t in p] + [t for d in devices for t in (d.first, d.second)]))
    for t in conductors:
        layer_of(t)
    for d in devices:
        for t in d.require:
            layer_of(t)

    # The deck.
    out: list[str] = []
    w = out.append
    w(f"# KLayout LVS deck for {tech.name or 'this PDK'}, written by openPDKcreator")
    w("# (pdklib/klayout_lvs_writer.py) from its Magic technology file. Edit the PDK, not this file.")
    w("#")
    w("#   klayout -b -r <this deck> -rd input=<gds> -rd topcell=<cell> -rd schematic=<netlist>")
    w("#           -rd report=<lvsdb> [-rd target_netlist=<extracted spice>]")
    w("#")
    if devices:
        w("# Devices (one per separate overlap of their layers; terminal A = first layer):")
        for d in devices:
            extra = f" + {', '.join(d.require)}" if d.require else ""
            w(f"#   {d.model}: {d.first} (A) x {d.second} (B){extra}")
    else:
        w("# Devices: none that this deck can extract.")
    if skipped:
        w("# NOT checked by this deck (connectivity only):")
        for s in skipped:
            w(f"#   {s}")
    for n in notes:
        w(f"# Note: {n}")
    w(_RUBY_CLASSES)
    w("# --- Inputs -------------------------------------------------------------------")
    w("$input or raise \"give the layout: -rd input=<gds>\"")
    w("$schematic or raise \"give the schematic netlist: -rd schematic=<netlist>\"")
    w("$topcell ? source($input, $topcell) : source($input)")
    w("report_lvs($report || (source.cell_name + \".lvsdb\"))")
    w("deep")
    w("")
    w("# --- Layers (Magic type: GDS layer/datatype) ----------------------------------")
    for t, (l, dt) in used.items():
        name = lyp_names.get((l, dt))
        w(f"{_ident(t)} = polygons({l}, {dt})" + (f"   # {name}" if name else ""))
        if t not in cuts:
            w(f"{_ident(t)}_lbl = labels({l}, {dt})")
    w("")
    w("# --- Devices ------------------------------------------------------------------")
    for d in devices:
        region = " & ".join(_ident(t) for t in (d.first, d.second, *d.require))
        for c in dict.fromkeys(cuts):
            if c not in (d.first, d.second):
                region += f" - {_ident(c)}"
        w(f"extract_devices(OpcTwoTerminalExtractor::new({_ruby_str(d.model)}),")
        w(f"                {{ \"D\" => {region}, \"A\" => {_ident(d.first)}, \"B\" => {_ident(d.second)} }})")
    w("")
    w("# --- Connectivity -------------------------------------------------------------")
    for t in used:
        if t not in cuts:
            w(f"connect({_ident(t)}, {_ident(t)}_lbl)")
    for a, b in pairs:
        w(f"connect({_ident(a)}, {_ident(b)})")
    w("")
    w("# --- Netlists and comparison --------------------------------------------------")
    names: dict[str, str] = {}
    for d in devices:
        names[d.model.lower()] = d.model
        for n in schematic_names.get(d.model, []):
            names[n.lower()] = d.model
    w("opc_names = {" + ", ".join(f"{_ruby_str(k)} => {_ruby_str(v)}" for k, v in names.items()) + "}")
    w("opc_prefixes = {" + ", ".join(f"{_ruby_str(d.model)} => {_ruby_str(prefixes.get(d.model, 'X'))}" for d in devices) + "}")
    w("opc_output_names = {" + ", ".join(f"{_ruby_str(d.model)} => {_ruby_str(output_names.get(d.model, d.model))}" for d in devices) + "}")
    w("schematic($schematic, RBA::NetlistSpiceReader::new(OpcSchematicReader::new(opc_names)))")
    w("if $target_netlist")
    w("  opc_writer = RBA::NetlistSpiceWriter::new(OpcNetlistWriter::new(opc_prefixes, opc_output_names))")
    w("  opc_writer.use_net_names = true")
    w("  target_netlist($target_netlist, opc_writer,")
    w(f"                 {_ruby_str('Extracted by the openPDKcreator LVS deck of ' + (tech.name or 'this PDK'))})")
    w("end")
    w("netlist.make_top_level_pins")
    w("netlist.simplify")
    w("schematic.simplify")
    w("align")
    if skipped:
        classes = sorted({x.split()[1] for x in skipped if x.startswith("device ")} or {"some devices"})
        why = "this deck does not extract " + ", ".join(classes) + " devices"
        w("# Some devices are not extracted, so this deck never reports a match.")
        w("compare")
        w(f'puts("Netlists don\'t match (LVS incomplete: {why})")')
    else:
        w('puts(compare ? "Netlists match" : "Netlists don\'t match")')
    return LvsDeck("\n".join(out) + "\n", devices, skipped, notes)
