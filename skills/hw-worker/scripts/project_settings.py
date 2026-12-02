# Copyright 2026 Teklabs Digital (hw-skills)
# SPDX-License-Identifier: Apache-2.0
"""Write the whole KiCad project file (.kicad_pro) and rule file (.kicad_dru) from the project tables.

    python3 project_settings.py hardware/<name>.kicad_pro [--design design]

The build owns both files. Writing never reads the files on disk: the .kicad_pro starts from
kicad_pro_defaults.json (KiCad's editor defaults and everything else this project does not set), gets
the values below on top, and is written in the form KiCad itself saves (keys sorted, two-space
indent). The same tables and board give the same bytes, whether the build starts from the committed
file, from a file the KiCad editor saved, or from no file. Nothing else on disk is read, the board
included, so fab.py can write the files again from the tables alone and compare.

Iterating on a rule. The tables are the record. A rule may be changed in the tables, or in KiCad's
Board Setup and read back:

    python3 project_settings.py hardware/<name>.kicad_pro --compare

reads the .kicad_pro and .kicad_dru on disk, compares them with what the tables give and lists each
difference in table terms (a net class value against its constraints.csv row, nets KiCad adds to or
drops from a class, a rule in the rule file with no row, a board minimum against
fab-capabilities.csv), each with the row change that carries it in. It writes nothing, the tables
included: the row is changed under a decision (a DC- in its note), then the build writes both files
again. Exit 1 when there is a difference.

Where the values come from:
  design/fab-capabilities.csv  rule_value of the items in CAPABILITY_ITEMS: board minimums in the
                               .kicad_pro and the manufacturer rules in the .kicad_dru. An item with
                               no rule_value is left out and listed (the items in OPTIONAL_ITEMS are
                               left out without a note).
  design/constraints.csv       rows enforced by "dru:netclass <Name>": net classes (clearance,
                               width, via_diameter, via_drill; objects are net names or patterns);
                               a value a class does not set is the Default class's. Rows enforced by
                               "dru:<rule name>": a custom rule of that name (kinds in DRU_KINDS;
                               objects in OBJECT_KEYS form the rule's condition). Length: max_length,
                               min_length, length (limit "min-max", one KiCad length constraint)
                               and skew (the rule's nets matched within `limit` mm of the longest).
  design/floorplan.csv         optional: the nets of each channel get one ratsnest colour.
  the same tables              pre-defined track widths and via sizes for the editor: every net
                               class's figures and every track_width rule's. A width the board needs
                               that is in no table is a missing constraints.csv row.
  this file                   the raised ERC and DRC severities and the ERC pin map. Lowering one is
                               a decision: add it to SEVERITY_CHANGES with its DC- ID.

Rule order. KiCad applies the last rule in the file that matches, so a general rule comes before
its exceptions: the manufacturer floor, then the Default class, then the manufacturer rules for one
kind of item (SMD pad to pad, pad hole to pad hole, plated holes on inner layers), then the other
classes, then the design rules in the order of their rows in constraints.csv. Write an exception's
row after the row it excepts. A class clearance is written as a rule too, the Default class's
included: a rule at the floor would otherwise override every class clearance.

Plain Python, no pcbnew. Exit code 0 when both files are written, 2 when a table cannot be used.

"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hwcommon  # noqa: E402

DEFAULTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kicad_pro_defaults.json")

# fab-capabilities.csv item -> (key in board.design_settings.rules or None, rule-file text or None).
# {v} is the rule_value in mm.
CAPABILITY_ITEMS = {
    "min_track": ("min_track_width",
                  '(rule "fab: track width"\n\t(condition "A.Type == \'track\'")\n'
                  "\t(constraint track_width (min {v}mm)))"),
    "min_clearance": ("min_clearance", '(rule "fab: copper clearance"\n\t(constraint clearance (min {v}mm)))'),
    "min_via_diameter": ("min_via_diameter",
                         '(rule "fab: via diameter"\n\t(condition "A.Type == \'via\'")\n'
                         "\t(constraint via_diameter (min {v}mm)))"),
    "min_via_drill": ("min_through_hole_diameter",
                      '(rule "fab: via drill"\n\t(condition "A.Type == \'via\'")\n'
                      "\t(constraint hole_size (min {v}mm)))"),
    "via_annular": ("min_via_annular_width",
                    '(rule "fab: via annular ring"\n\t(condition "A.Type == \'via\'")\n'
                    "\t(constraint annular_width (min {v}mm)))"),
    "pth_annular": (None,
                    '(rule "fab: plated hole annular ring"\n'
                    "\t(condition \"A.Type == 'pad' && A.Pad_Type == 'Through-hole'\")\n"
                    "\t(constraint annular_width (min {v}mm)))"),
    "min_hole_to_hole": ("min_hole_to_hole", '(rule "fab: hole to hole"\n\t(constraint hole_to_hole (min {v}mm)))'),
    "via_hole_clearance": ("min_hole_clearance",
                           '(rule "fab: via hole to copper"\n\t(condition "A.Type == \'via\'")\n'
                           "\t(constraint hole_clearance (min {v}mm)))"),
    "pth_hole_clearance": (None,
                           '(rule "fab: plated hole to copper"\n'
                           "\t(condition \"A.Type == 'pad' && A.Pad_Type == 'Through-hole'\")\n"
                           "\t(constraint hole_clearance (min {v}mm)))"),
    "edge_clearance": ("min_copper_edge_clearance",
                       '(rule "fab: copper to board edge"\n\t(constraint edge_clearance (min {v}mm)))'),
    "silk_clearance": ("min_silk_clearance", None),
    "mask_to_copper": ("solder_mask_to_copper_clearance", None),
    "mask_web": (None, None),               # the board's minimum mask web; pcblib.GenBoard sets it
    "smd_pad_to_pad": (None,
                       '(rule "fab: SMD pad to pad"\n'
                       "\t(condition \"A.Type == 'pad' && A.Pad_Type == 'SMD' && B.Type == 'pad' && "
                       "B.Pad_Type == 'SMD'\")\n\t(constraint clearance (min {v}mm)))"),
    "pad_hole_to_hole": (None,
                         '(rule "fab: pad hole to pad hole"\n'
                         "\t(condition \"A.Type == 'pad' && B.Type == 'pad'\")\n"
                         "\t(constraint hole_to_hole (min {v}mm)))"),
    "pth_hole_clearance_inner": (None,
                                 '(rule "fab: plated hole to copper, inner layers"\n\t(layer inner)\n'
                                 "\t(condition \"A.Type == 'pad' && A.Pad_Type == 'Through-hole'\")\n"
                                 "\t(constraint hole_clearance (min {v}mm)))"),
    "silk_text_height": ("min_text_height",
                         '(rule "fab: silkscreen text height"\n\t(layer outer)\n\t(condition "A.Type == \'text\'")\n'
                         "\t(constraint text_height (min {v}mm)))"),
    "silk_text_thickness": ("min_text_thickness",
                            '(rule "fab: silkscreen text thickness"\n\t(layer outer)\n'
                            "\t(condition \"A.Type == 'text'\")\n\t(constraint text_thickness (min {v}mm)))"),
}

# Capability items that may be missing without a note: the maker states them for some services only.
OPTIONAL_ITEMS = ("mask_to_copper", "mask_web", "smd_pad_to_pad", "pad_hole_to_hole", "pth_hole_clearance_inner")
# The written order of the manufacturer rules: the floor, then (after the Default class) one kind of item.
KIND_ITEMS = ("smd_pad_to_pad", "pad_hole_to_hole", "pth_hole_clearance_inner")

# constraints.csv kind -> rule-file constraint, for rows enforced by "dru:<rule name>".
DRU_KINDS = {
    "clearance": "(constraint clearance (min {v}mm))",
    "width": "(constraint track_width (min {v}mm))",
    "max_length": "(constraint length (max {v}mm))",
    "min_length": "(constraint length (min {v}mm))",
    "length": "(constraint length (min {lo}mm) (max {hi}mm))",       # limit "min-max", e.g. 20-45
    "skew": "(constraint skew (max {v}mm))",           # matched length: the rule's nets within v of the longest
    "no_vias": "(constraint via_count (max 0))",
    "max_vias": "(constraint via_count (max {v}))",
    "creepage": "(constraint creepage (min {v}mm))",
    "physical_clearance": "(constraint physical_clearance (min {v}mm))",
    "hole_clearance": "(constraint hole_clearance (min {v}mm))",
    "hole_to_hole": "(constraint hole_to_hole (min {v}mm))",
    "edge_clearance": "(constraint edge_clearance (min {v}mm))",
    "silk_clearance": "(constraint silk_clearance (min {v}mm))",
    "connection_width": "(constraint connection_width (min {v}mm))",
    "annular_width": "(constraint annular_width (min {v}mm))",
    "hole_size": "(constraint hole_size (min {v}mm))",
    "via_diameter": "(constraint via_diameter (min {v}mm))",
    "disallow": "(constraint disallow {v})",
}
DISALLOW_ITEMS = ("track", "via", "through_via", "micro_via", "buried_via", "pad", "zone", "text", "graphic",
                  "hole", "footprint")
# Keyed objects of a dru:<rule name> row ("key:value"). A plain object is a net name. Objects of one key
# are joined by "or", keys by "and". A key starting with "other_" (or "other" for a net) names the second
# item of a two-item rule (B); such a rule is written for both orders of the two items.
OBJECT_KEYS = {
    "class": "{s}.hasNetclass('{v}')",
    "footprint": "{s}.memberOfFootprint('{v}')",
    "courtyard": "{s}.intersectsCourtyard('{v}')",
    "area": "{s}.intersectsArea('{v}')",
    "inside": "{s}.enclosedByArea('{v}')",
    "type": "{s}.Type == '{v}'",
    "padtype": "{s}.Pad_Type == '{v}'",
}
RULE_KEYS = ("layer", "severity")          # rule clauses, not conditions: (layer outer), (severity warning)
SEVERITIES = ("error", "warning", "ignore")

# Ratsnest colours of the net classes (Default first, then the others by name) and of the channels of
# design/floorplan.csv (in row order). A display setting only: no rule depends on them.
CLASS_COLOURS = ("rgba(64, 160, 255, 1.000)", "rgba(230, 60, 60, 1.000)", "rgba(255, 150, 0, 1.000)",
                 "rgba(170, 90, 230, 1.000)", "rgba(0, 190, 120, 1.000)", "rgba(240, 220, 0, 1.000)",
                 "rgba(255, 100, 200, 1.000)", "rgba(150, 110, 60, 1.000)")
CHANNEL_COLOURS = ("rgba(224, 0, 224, 1.000)", "rgba(0, 200, 200, 1.000)", "rgba(255, 255, 255, 1.000)",
                   "rgba(120, 255, 60, 1.000)", "rgba(255, 60, 120, 1.000)", "rgba(90, 90, 255, 1.000)")
# constraints.csv kind -> net-class key, for rows enforced by "dru:netclass <Name>".
NETCLASS_KINDS = {"clearance": "clearance", "width": "track_width",
                  "via_diameter": "via_diameter", "via_drill": "via_drill"}
# KiCad's own net-class defaults, used where no constraint sets a value.
KICAD_NETCLASS = {"clearance": 0.2, "track_width": 0.2, "via_diameter": 0.6, "via_drill": 0.3}

# ERC rule severities (KiCad 10 names, written out so that a KiCad upgrade cannot change them) and
# the pin conflict map (0 ok, 1 warning, 2 error; rows and columns: input, output, bidi,
# tri-state, passive, free, unspecified, power in, power out, open collector, open emitter,
# not connected).
ERC_SEVERITIES = {
    "error": ("bus_definition_conflict", "bus_entry_needed", "bus_to_bus_conflict",
              "bus_to_net_conflict", "different_unit_footprint", "different_unit_net",
              "duplicate_reference", "duplicate_sheet_names", "extra_units", "hier_label_mismatch",
              "label_dangling", "missing_power_pin", "pin_not_connected", "pin_not_driven",
              "power_pin_not_driven", "unannotated", "undefined_netclass", "unit_value_mismatch",
              "unresolved_variable", "wire_dangling"),
    "warning": ("endpoint_off_grid", "field_name_whitespace", "footprint_link_issues",
                "ground_pin_not_ground", "isolated_pin_label", "label_multiple_wires",
                "lib_symbol_issues", "lib_symbol_mismatch", "missing_bidi_pin", "missing_input_pin",
                "missing_unit", "multiple_net_names", "net_not_bus_member", "no_connect_connected",
                "no_connect_dangling", "pin_to_pin", "same_local_global_label",
                "same_local_global_power", "similar_label_and_power", "similar_labels",
                "similar_power", "stacked_pin_name", "unconnected_wire_endpoint"),
    "ignore": ("footprint_filter", "four_way_junction", "simulation_model_issue",
               "single_global_label"),
}
ERC_PIN_MAP = [
    [0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 2], [0, 2, 0, 1, 0, 0, 1, 0, 2, 2, 2, 2],
    [0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 1, 2], [0, 1, 0, 0, 0, 0, 1, 1, 2, 1, 1, 2],
    [0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 2], [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2],
    [1, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 2], [0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 2],
    [0, 2, 1, 2, 0, 0, 1, 0, 2, 2, 2, 2], [0, 2, 0, 1, 0, 0, 1, 0, 2, 0, 0, 2],
    [0, 2, 1, 1, 0, 0, 1, 0, 2, 0, 0, 2], [2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2],
]
# Board checks that are errors, not warnings: leftovers and weak copper.
BOARD_ERRORS = ("connection_width", "copper_sliver", "isolated_copper", "track_dangling",
                "via_dangling", "starved_thermal", "creepage", "items_not_allowed",
                "length_out_of_range", "skew_out_of_range", "too_many_vias")
# Lowered or changed severities, each with the decision that allows it:
#   {"<erc or board check name>": ("<error|warning|ignore>", "DC-nnn")}
SEVERITY_CHANGES = {}


class SettingsError(Exception):
    pass


def _mm(text, what):
    try:
        v = float(text)
    except (TypeError, ValueError):
        raise SettingsError("%s: %r is not a number in mm" % (what, text))
    if v < 0:
        raise SettingsError("%s: %r is negative" % (what, text))
    return v


def _fmt(v):
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return s or "0"


def _q(text):
    """Text for a quoted rule-file string (KiCad's rule language uses single quotes inside)."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def load_tables(design_dir):
    """(capabilities {item: mm}, netclasses {name: {...}}, custom rules [(name, lines)], notes)."""
    notes = []
    try:
        caps = hwcommon.read_table(os.path.join(design_dir, "fab-capabilities.csv"))
        cons = hwcommon.read_table(os.path.join(design_dir, "constraints.csv"))
    except hwcommon.TableError as e:
        raise SettingsError(str(e))
    capabilities = {}
    for row in caps:
        item = row["item"]
        if item not in CAPABILITY_ITEMS:
            continue
        if not row["rule_value"]:
            notes.append("fab-capabilities.csv: %s has no rule_value; left out" % item)
            continue
        capabilities[item] = _mm(row["rule_value"], "fab-capabilities.csv %s rule_value" % item)
    for item in sorted(CAPABILITY_ITEMS):
        if item in OPTIONAL_ITEMS:
            continue
        if item not in capabilities and not any(n.startswith("fab-capabilities.csv: %s " % item) for n in notes):
            notes.append("fab-capabilities.csv: no %s row; KiCad's default is kept" % item)

    netclasses = {}
    rules = {}
    for row in cons:
        enf = hwcommon.parse_enforcer(row["enforced_by"])
        if not enf or enf[0] != "dru":
            continue
        cid, kind, objects = row["id"], row["kind"], hwcommon.split_list(row["objects"])
        name = enf[1]
        if name.startswith("netclass "):
            cls = name[len("netclass "):].strip()
            if kind not in NETCLASS_KINDS:
                raise SettingsError("constraints.csv %s: kind %r cannot set a net class (allowed: %s)"
                                    % (cid, kind, ", ".join(sorted(NETCLASS_KINDS))))
            entry = netclasses.setdefault(cls, {"values": {}, "patterns": set(), "ids": []})
            entry["values"][NETCLASS_KINDS[kind]] = _mm(row["limit"], "constraints.csv %s limit" % cid)
            entry.setdefault("by_key", {})[NETCLASS_KINDS[kind]] = cid
            entry["patterns"].update(objects)
            entry["ids"].append(cid)
            continue
        if kind not in DRU_KINDS:
            raise SettingsError("constraints.csv %s: kind %r cannot be written as a rule (allowed: %s); "
                                "use a check: or review: enforcer" % (cid, kind, ", ".join(sorted(DRU_KINDS))))
        if not objects:
            raise SettingsError("constraints.csv %s: objects is empty; name the nets" % cid)
        parsed = parse_objects(objects, "constraints.csv %s" % cid)
        if kind == "no_vias":
            v = 0
        elif kind == "disallow":
            words = hwcommon.split_list(row["limit"].replace(",", ";").replace(" ", ";"))
            bad = [w for w in words if w not in DISALLOW_ITEMS]
            if not words or bad:
                raise SettingsError("constraints.csv %s: a disallow row's limit names the items, joined by ';' "
                                    "(from: %s); got %r" % (cid, ", ".join(DISALLOW_ITEMS), row["limit"]))
            v = " ".join(words)
        elif kind == "length":
            lo, sep, hi = row["limit"].replace(" ", "").partition("-")
            if not sep:
                raise SettingsError("constraints.csv %s: a length row's limit is \"min-max\" in mm, for example "
                                    "20-45; got %r" % (cid, row["limit"]))
            lo, hi = _mm(lo, "constraints.csv %s limit min" % cid), _mm(hi, "constraints.csv %s limit max" % cid)
            if lo > hi:
                raise SettingsError("constraints.csv %s: length limit %r has its minimum above its maximum"
                                    % (cid, row["limit"]))
            v = (lo, hi)
        else:
            v = _mm(row["limit"], "constraints.csv %s limit" % cid)
        if kind == "max_vias":
            v = int(v)
        rule = rules.setdefault(name, {"objects": objects, "lines": [], "ids": [], "parsed": parsed})
        if rule["objects"] != objects:
            raise SettingsError("constraints.csv %s: rule %r is used with different objects in %s"
                                % (cid, name, ", ".join(rule["ids"])))
        if kind == "length":
            rule["lines"].append(DRU_KINDS[kind].format(lo=_fmt(v[0]), hi=_fmt(v[1])))
        else:
            rule["lines"].append(DRU_KINDS[kind].format(v=_fmt(v) if isinstance(v, float) else v))
        rule["ids"].append(cid)
    return capabilities, netclasses, rules, notes


def parse_objects(objects, where):
    """{"A": {key: [values]}, "B": {...}, "layer": text or None, "severity": text or None} of the objects
    of a dru:<rule name> row. A plain object is a net name ("net"); "other:<net>" a net of the second item."""
    out = {"A": {}, "B": {}, "layer": None, "severity": None}
    for o in objects:
        key, sep, val = o.partition(":")
        if not sep or key.startswith("/") or key.startswith("Net-("):
            out["A"].setdefault("net", []).append(o)
            continue
        key, val = key.strip(), val.strip()
        if key in RULE_KEYS:
            if out[key] is not None:
                raise SettingsError("%s: %s: given twice" % (where, key))
            if key == "severity" and val not in SEVERITIES:
                raise SettingsError("%s: severity:%s; use one of %s" % (where, val, ", ".join(SEVERITIES)))
            out[key] = val
            continue
        side = "A"
        if key == "other":
            side, key = "B", "net"
        elif key.startswith("other_"):
            side, key = "B", key[len("other_"):]
        if key != "net" and key not in OBJECT_KEYS:
            raise SettingsError("%s: object %r: the key %r is none of %s, other, other_<key>, %s"
                                % (where, o, key, ", ".join(sorted(OBJECT_KEYS)), ", ".join(RULE_KEYS)))
        if not val:
            raise SettingsError("%s: object %r has no value after the colon" % (where, o))
        out[side].setdefault(key, []).append(val)
    if not out["A"] and out["B"]:
        raise SettingsError("%s: only other_ objects; name the first item too" % where)
    return out


def plain_nets(objects):
    """The net names among a row's objects (no key, no wildcard), for a check against the netlist."""
    return [o for o in objects if (":" not in o or o.startswith(("/", "Net-("))) and not any(c in o for c in "*?[")]


def _terms(side, groups):
    parts = []
    for key in sorted(groups, key=lambda k: (k != "net", k)):
        vals = groups[key]
        if key == "net":
            t = ["%s.NetName == '%s'" % (side, v.replace("'", "")) for v in vals]
        else:
            t = [OBJECT_KEYS[key].format(s=side, v=v.replace("'", "")) for v in vals]
        parts.append(t)
    return parts


def _condition(parsed):
    """The condition text of a rule. A plain list of nets keeps its old form (A.NetName == '...' || ...),
    which pcblib.read_dru reads for the router."""
    a = _terms("A", parsed["A"])
    if not parsed["B"] and len(a) == 1:
        return " || ".join(a[0])

    def both(x, y):
        return " && ".join(g[0] if len(g) == 1 else "(%s)" % " || ".join(g) for g in x + y)
    if not parsed["B"]:
        return both(a, [])
    b = _terms("B", parsed["B"])
    return "(%s) || (%s)" % (both(a, b), both(_terms("B", parsed["A"]), _terms("A", parsed["B"])))


def class_values(netclasses, name):
    """The full figures of a net class: its own, then the Default class's, then KiCad's defaults."""
    v = dict(KICAD_NETCLASS)
    v.update(netclasses.get("Default", {}).get("values", {}))
    if name != "Default":
        v.update(netclasses.get(name, {}).get("values", {}))
    return v


def _class_rules(cls, values, own):
    out = []
    if "clearance" in own:
        out.append('(rule "netclass %s clearance"\n\t(condition "A.hasNetclass(\'%s\')")\n'
                   "\t(constraint clearance (min %smm)))" % (_q(cls), _q(cls), _fmt(values["clearance"])))
    if "track_width" in own:
        out.append('(rule "netclass %s width"\n'
                   "\t(condition \"A.Type == 'track' && A.hasNetclass('%s')\")\n"
                   "\t(constraint track_width (min %smm)))" % (_q(cls), _q(cls), _fmt(values["track_width"])))
    return out


def rules_text(capabilities, netclasses, rules):
    out = ["(version 1)",
           "# Written by project_settings.py from design/fab-capabilities.csv and design/constraints.csv.",
           "# Do not edit: change the tables and rebuild. KiCad applies the last matching rule, so each",
           "# general rule comes before its exceptions.",
           ""]
    floor = [i for i in sorted(capabilities) if i not in KIND_ITEMS and CAPABILITY_ITEMS[i][1]]
    if floor:
        out.append("# ---- Manufacturer floor (rule_value in fab-capabilities.csv) ----")
        for item in floor:
            out.append(CAPABILITY_ITEMS[item][1].format(v=_fmt(capabilities[item])))
        out.append("")
    default = netclasses.get("Default", {})
    own = set(default.get("values", {}))
    if "min_clearance" in capabilities:
        own.add("clearance")            # the floor rule would otherwise override the Default clearance
    if own:
        out.append("# ---- Net class Default (after the floor, which would otherwise override it) ----")
        out.append("# %s" % (", ".join(default.get("ids", [])) or "the Default class's clearance in the project file"))
        out += _class_rules("Default", class_values(netclasses, "Default"), own)
        out.append("")
    kinds = [i for i in KIND_ITEMS if i in capabilities]
    if kinds:
        out.append("# ---- Manufacturer rules for one kind of item (after the Default class) ----")
        for item in kinds:
            out.append(CAPABILITY_ITEMS[item][1].format(v=_fmt(capabilities[item])))
        out.append("")
    others = sorted(c for c in netclasses if c != "Default")
    if others:
        out.append("# ---- Net classes (constraints.csv, dru:netclass <name>) ----")
        out.append("# Written as rules too: a zone's own clearance setting otherwise overrides the net class.")
        for cls in others:
            entry = netclasses[cls]
            out.append("# %s" % ", ".join(entry["ids"]))
            taken = [k for k in ("clearance", "track_width", "via_diameter", "via_drill") if k not in entry["values"]]
            if taken:
                out.append("# %s takes %s from the Default class" % (cls, ", ".join(taken)))
            out += _class_rules(cls, class_values(netclasses, cls), set(entry["values"]))
        out.append("")
    if rules:
        out.append("# ---- Design constraints (constraints.csv, dru:<rule name>, in row order) ----")
        for name, r in rules.items():
            parsed = r.get("parsed") or parse_objects(r["objects"], "rule %s" % name)
            clauses = []
            if parsed["layer"]:
                clauses.append("\t(layer %s)" % (parsed["layer"] if parsed["layer"] in ("outer", "inner")
                                                 else '"%s"' % _q(parsed["layer"])))
            if parsed["severity"]:
                clauses.append("\t(severity %s)" % parsed["severity"])
            out.append("# %s" % ", ".join(r["ids"]))
            out.append('(rule "%s"\n%s\t(condition "%s")\n%s)'
                       % (_q(name), "".join(c + "\n" for c in clauses), _q(_condition(parsed)),
                          "\n".join("\t" + l for l in r["lines"])))
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def severities():
    """ERC and board severities after SEVERITY_CHANGES, which must each name a decision."""
    erc = dict((k, sev) for sev, keys in ERC_SEVERITIES.items() for k in keys)
    board = dict((k, "error") for k in BOARD_ERRORS)
    for name, change in sorted(SEVERITY_CHANGES.items()):
        sev, dc = change
        if sev not in ("error", "warning", "ignore") or not hwcommon.DC_RE.fullmatch(dc or ""):
            raise SettingsError("SEVERITY_CHANGES %r needs (severity, DC-nnn), got %r" % (name, change))
        if name in erc:
            erc[name] = sev
        else:
            board[name] = sev
    return erc, board


def _mm4(v):
    return float("%.4f" % float(v))


def channel_colours(design_dir):
    """{net: colour} for the nets of each channel of design/floorplan.csv ({} with no file)."""
    path = os.path.join(design_dir, "floorplan.csv") if design_dir else ""
    if not path or not os.path.isfile(path):
        return {}
    try:
        rows = hwcommon.read_table(path)
    except hwcommon.TableError as e:
        raise SettingsError(str(e))
    out, k = {}, 0
    for row in rows:
        if row.get("kind", "").strip() != "channel":
            continue
        colour = CHANNEL_COLOURS[k % len(CHANNEL_COLOURS)]
        k += 1
        for net in hwcommon.split_list(row.get("nets", "")):
            out.setdefault(net, colour)
    return out


def project_text(name, capabilities, netclasses, design_dir=None, rules=None):
    with open(DEFAULTS, encoding="utf-8") as f:
        d = json.load(f)
    d["meta"] = {"filename": name + ".kicad_pro", "version": 3}
    d.setdefault("schematic", {})["top_level_sheets"] = [
        {"filename": name + ".kicad_sch", "name": name, "uuid": "00000000-0000-0000-0000-000000000000"}]
    erc, board = severities()
    d["erc"] = {"erc_exclusions": [], "meta": {"version": 0}, "pin_map": ERC_PIN_MAP,
                "rule_severities": dict(sorted(erc.items()))}
    ds = d.setdefault("board", {}).setdefault("design_settings", {})
    ds.setdefault("rules", {})["solder_mask_to_copper_clearance"] = 0.0
    for item, v in capabilities.items():
        key = CAPABILITY_ITEMS[item][0]
        if key:
            ds["rules"][key] = v
    ds.setdefault("rule_severities", {}).update(board)

    others = sorted(c for c in netclasses if c != "Default")
    colour = dict((c, CLASS_COLOURS[k % len(CLASS_COLOURS)]) for k, c in enumerate(["Default"] + others))

    def cls(cname, prio):
        v = class_values(netclasses, cname)
        return {"name": cname, "clearance": v["clearance"], "track_width": v["track_width"],
                "via_diameter": v["via_diameter"], "via_drill": v["via_drill"], "priority": prio,
                "bus_width": 12, "wire_width": 6, "line_style": 0, "pcb_color": colour[cname],
                "schematic_color": "rgba(0, 0, 0, 0.000)", "microvia_diameter": 0.3, "microvia_drill": 0.1,
                "diff_pair_gap": 0.25, "diff_pair_via_gap": 0.25, "diff_pair_width": 0.2, "tuning_profile": ""}
    classes = [cls("Default", 2147483647)]
    # KiCad's order: Default, then the others by name; a lower number is a higher priority.
    classes += [cls(c, i) for i, c in enumerate(others)]
    patterns = []
    for c in others:
        patterns += [{"netclass": c, "pattern": p} for p in sorted(netclasses[c]["patterns"])]
    d["net_settings"] = {"classes": classes, "meta": {"version": 5}, "net_colors": channel_colours(design_dir),
                         "netclass_assignments": {}, "netclass_patterns": patterns}
    # Pre-defined track widths and via sizes for the editor: every class's and every width rule's.
    # KiCad keeps them in the project file.
    widths, vias = set(), set()
    for c in ["Default"] + others:
        v = class_values(netclasses, c)
        widths.add(_mm4(v["track_width"]))
        vias.add((_mm4(v["via_diameter"]), _mm4(v["via_drill"])))
    for r in (rules or {}).values():
        for line in r["lines"]:
            m = re.match(r"\(constraint track_width \(min ([\d.]+)mm\)\)$", line)
            if m:
                widths.add(_mm4(m.group(1)))
    ds["track_widths"] = sorted(widths)
    ds["via_dimensions"] = [{"diameter": a, "drill": b} for a, b in sorted(vias)]
    return json.dumps(d, indent=2, sort_keys=True) + "\n"


# ---------------------------------------------------------------- read back: the files on disk in table terms

def _node_text(n):
    if isinstance(n, list):
        return "(" + " ".join(_node_text(x) for x in n) + ")"
    return ('"%s"' % n) if isinstance(n, hwcommon.Q) else str(n)


def read_rules(text):
    """{rule name: {"condition", "layer", "severity", "constraints": sorted texts}} of a rule file's text."""
    body = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
    root = hwcommon.parse_sexpr("(dru\n%s\n)" % body)
    out = {}
    for r in hwcommon.find(root, "rule"):
        name = str(r[1]) if len(r) > 1 else ""
        out[name] = {"condition": hwcommon.value(r, "condition") or "",
                     "layer": " ".join(str(x) for x in (hwcommon.first(r, "layer") or [])[1:]),
                     "severity": hwcommon.value(r, "severity") or "",
                     "constraints": sorted(_node_text(c) for c in hwcommon.find(r, "constraint"))}
    return out


KIND_OF_KEY = dict((v, k) for k, v in NETCLASS_KINDS.items())       # track_width -> width


def _rule_sources(capabilities, netclasses, rules):
    """{rule name: where in the tables it comes from} for every rule the tables write."""
    src = {}
    for item, (_, text) in CAPABILITY_ITEMS.items():
        if text:
            src[re.match(r'\(rule "([^"]+)"', text).group(1)] = "fab-capabilities.csv %s rule_value" % item
    for cls, entry in netclasses.items():
        for key, word in (("clearance", "clearance"), ("track_width", "width")):
            cid = entry.get("by_key", {}).get(key)
            src["netclass %s %s" % (cls, word)] = ("constraints.csv %s" % cid) if cid else \
                "the %s class's %s (taken from the Default class or KiCad's default)" % (cls, KIND_OF_KEY[key])
    for name, r in rules.items():
        src[name] = "constraints.csv %s" % ", ".join(r["ids"])
    return src


def row_of_constraint(text):
    """(kind, limit) of a constraints.csv row that writes this constraint text, or None."""
    t = re.sub(r"\s+", " ", text.strip())
    for kind, form in DRU_KINDS.items():
        pat = re.escape(form).replace(r"\{v\}", "(?P<v>[^()]+?)").replace(r"\{lo\}", "(?P<lo>[\\d.]+)") \
            .replace(r"\{hi\}", "(?P<hi>[\\d.]+)").replace(r"\ ", " ")
        m = re.fullmatch(pat, t)
        if m:
            g = m.groupdict()
            return kind, ("%s-%s" % (g["lo"], g["hi"]) if "lo" in g else g.get("v", "0"))
    return None


def _nets_of(condition):
    """The nets of a condition of plain net names ("A.NetName == 'x' || ..."), or None."""
    parts = [p.strip() for p in condition.split("||")]
    nets = [re.fullmatch(r"A\.NetName\s*==\s*'([^']*)'", p) for p in parts]
    return [m.group(1) for m in nets] if parts and all(nets) else None


def _row_text(texts):
    rows = [row_of_constraint(t) for t in texts]
    return ", ".join(("kind %s limit %s" % r) if r else "a constraint %s (no kind writes it; a check: row or a "
                     "decision)" % t for r, t in zip(rows, texts))


def compare_project(pro_path, design_dir):
    """The project and rule files on disk against what the tables give, in table terms: [(difference, how to
    carry it into the tables)]. Nothing is written: the coordinator changes the row under a decision, then the
    build writes both files again. A rule changed in KiCad's Board Setup is read back this way."""
    capabilities, netclasses, rules, _ = load_tables(design_dir)
    name = os.path.splitext(os.path.basename(pro_path))[0]
    want = json.loads(project_text(name, capabilities, netclasses, design_dir, rules))
    out = []
    dru_path = os.path.splitext(pro_path)[0] + ".kicad_dru"
    if not os.path.isfile(pro_path):
        return [("no project file %s on disk" % os.path.basename(pro_path), "build again to write it")]
    try:
        with open(pro_path, encoding="utf-8") as f:
            have = json.load(f)
    except ValueError as e:
        return [("the project file %s is not JSON: %s" % (os.path.basename(pro_path), e), "build again to write it")]
    # net classes
    hn, wn = have.get("net_settings", {}), want["net_settings"]
    hc = dict((c.get("name"), c) for c in hn.get("classes", []))
    wc = dict((c.get("name"), c) for c in wn.get("classes", []))
    for cls in sorted(set(hc) | set(wc)):
        if cls not in wc:
            vals = ", ".join("%s %s" % (KIND_OF_KEY[k], hc[cls].get(k)) for k in NETCLASS_KINDS.values())
            out.append(("net class %s: in KiCad (%s), no constraints.csv row" % (cls, vals),
                        "add a row per value, enforced by dru:netclass %s, objects the class's nets, with its from "
                        "and a DC- in note; or remove the class in KiCad" % cls))
            continue
        if cls not in hc:
            ids = ", ".join(netclasses.get(cls, {}).get("ids", [])) or "the Default class"
            out.append(("net class %s: constraints.csv %s sets it; KiCad's project file lacks it" % (cls, ids),
                        "build again to write it, or remove the rows under a decision"))
            continue
        for key, kind in sorted(KIND_OF_KEY.items()):
            a, b = hc[cls].get(key), wc[cls].get(key)
            if a is None or abs(float(a) - float(b)) <= 1e-6:
                continue
            cid = netclasses.get(cls, {}).get("by_key", {}).get(key)
            if cid:
                out.append(("net class %s %s: KiCad %s, constraints.csv %s says %s" % (cls, kind, _fmt(float(a)), cid,
                                                                                       _fmt(float(b))),
                            "change %s limit to %s under a decision (its DC- in note)" % (cid, _fmt(float(a)))))
            else:
                out.append(("net class %s %s: KiCad %s, the tables give %s (no row sets it)" % (
                    cls, kind, _fmt(float(a)), _fmt(float(b))),
                    "add a row: kind %s, objects the class's nets, limit %s, enforced_by dru:netclass %s, with its "
                    "from and a DC- in note" % (kind, _fmt(float(a)), cls)))

    def members(ns):
        m = {}
        for p in ns.get("netclass_patterns", []) or []:
            m.setdefault(p.get("netclass"), set()).add(p.get("pattern"))
        for net, c in (ns.get("netclass_assignments") or {}).items():
            for cl in (c if isinstance(c, list) else [c]):
                m.setdefault(cl, set()).add(net)
        return m
    hm, wm = members(hn), members(wn)
    for cls in sorted(set(hm) | set(wm), key=str):
        ids = ", ".join(netclasses.get(cls, {}).get("ids", [])) or "the class's rows"
        added, dropped = sorted(hm.get(cls, set()) - wm.get(cls, set())), sorted(wm.get(cls, set()) - hm.get(cls, set()))
        if added:
            out.append(("class %s nets: KiCad adds %s" % (cls, ", ".join(added)),
                        "add %s to the objects of %s under a decision" % (";".join(added), ids)))
        if dropped:
            out.append(("class %s nets: KiCad drops %s" % (cls, ", ".join(dropped)),
                        "take %s out of the objects of %s under a decision" % (";".join(dropped), ids)))
    # board minimums
    hr = have.get("board", {}).get("design_settings", {}).get("rules", {})
    for item, (key, _) in sorted(CAPABILITY_ITEMS.items()):
        if not key or item not in capabilities or key not in hr:
            continue
        if abs(float(hr[key]) - capabilities[item]) > 1e-6:
            out.append(("board minimum %s: KiCad %s, fab-capabilities.csv %s rule_value %s"
                        % (key, _fmt(float(hr[key])), item, _fmt(capabilities[item])),
                        "change the %s row's rule_value to %s under a decision, never finer than the board maker's "
                        "capability" % (item, _fmt(float(hr[key])))))
    # the rule file
    if not os.path.isfile(dru_path):
        out.append(("no rule file %s on disk" % os.path.basename(dru_path), "build again to write it"))
        return out
    with open(dru_path, encoding="utf-8") as f:
        hrules = read_rules(f.read())
    wrules = read_rules(rules_text(capabilities, netclasses, rules))
    src = _rule_sources(capabilities, netclasses, rules)
    for rname in sorted(set(hrules) | set(wrules)):
        a, b = hrules.get(rname), wrules.get(rname)
        if b is None:
            nets = _nets_of(a["condition"])
            objects = ";".join(nets) if nets else "the objects that give the condition %r" % a["condition"]
            out.append(("rule %s: in the rule file, no constraints.csv row (%s)" % (rname, "; ".join(a["constraints"])),
                        "add a row: %s, objects %s, enforced_by dru:%s, with its from and a DC- in note; or remove "
                        "the rule in KiCad" % (_row_text(a["constraints"]), objects, rname)))
        elif a is None:
            out.append(("rule %s: %s gives it; the rule file lacks it" % (rname, src.get(rname, "the tables")),
                        "build again to write it, or change the row under a decision"))
        elif a != b:
            parts = []
            if a["constraints"] != b["constraints"]:
                parts.append("KiCad %s, %s says %s" % ("; ".join(a["constraints"]), src.get(rname, "the tables"),
                                                        "; ".join(b["constraints"])))
            for k in ("condition", "layer", "severity"):
                if a[k] != b[k]:
                    parts.append("%s: KiCad %r, the tables %r" % (k, a[k], b[k]))
            where = src.get(rname, "its row")
            hows = []
            if a["constraints"] != b["constraints"]:
                if where.startswith("fab-capabilities.csv"):
                    hows.append("change %s to %s" % (where, "; ".join(a["constraints"])))
                else:
                    hows.append("change %s to %s" % (where, _row_text(a["constraints"])))
            if a["condition"] != b["condition"] or a["layer"] != b["layer"] or a["severity"] != b["severity"]:
                nets = _nets_of(a["condition"])
                hows.append("change the objects of %s to %s" % (
                    where, ";".join(nets) if nets else "give the condition %r" % a["condition"]))
            out.append(("rule %s: %s" % (rname, "; ".join(parts)), "; ".join(hows) + " under a decision"))
    return out


def write_project(pro_path, design_dir):
    """Write <name>.kicad_pro and <name>.kicad_dru beside each other. Returns the notes to print."""
    name = os.path.splitext(os.path.basename(pro_path))[0]
    capabilities, netclasses, rules, notes = load_tables(design_dir)
    hwcommon.write_text(pro_path, project_text(name, capabilities, netclasses, design_dir, rules))
    hwcommon.write_text(os.path.splitext(pro_path)[0] + ".kicad_dru", rules_text(capabilities, netclasses, rules))
    return notes


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("project", help="path of the .kicad_pro to write (the .kicad_dru goes beside it)")
    p.add_argument("--compare", action="store_true", help="read the .kicad_pro and .kicad_dru on disk back against "
                                                          "the tables and list each difference; write nothing")
    p.add_argument("--design", help="the design/ folder (default: the design/ of the nearest folder at or above "
                                    "the project's folder that has one, else design/ beside the project's folder)")
    a = p.parse_args(argv)
    pro = os.path.abspath(a.project)
    if not pro.endswith(".kicad_pro"):
        print("project_settings: the output must be a .kicad_pro file", file=sys.stderr)
        return 2
    design = a.design or hwcommon.design_dir_for(pro)
    if a.compare:
        try:
            diffs = compare_project(pro, design)
        except (SettingsError, hwcommon.TableError) as e:
            print("project_settings: %s" % e, file=sys.stderr)
            return 2
        for what, how in diffs:
            print("- " + what)
            print("    carry it in: " + how)
        print("%s and %s against the tables: %d difference%s%s" % (
            os.path.basename(pro), os.path.basename(os.path.splitext(pro)[0] + ".kicad_dru"), len(diffs),
            "" if len(diffs) == 1 else "s",
            ". Nothing written: change each row under a decision, then build again" if diffs else ""))
        return 1 if diffs else 0
    try:
        notes = write_project(pro, design)
    except SettingsError as e:
        print("project_settings: %s" % e, file=sys.stderr)
        return 2
    for n in notes:
        print("note: " + n)
    print("wrote %s and %s" % (os.path.basename(pro), os.path.basename(os.path.splitext(pro)[0] + ".kicad_dru")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
