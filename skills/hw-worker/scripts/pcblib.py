# Copyright 2026 Teklabs Digital (hw-skills)
# SPDX-License-Identifier: Apache-2.0
"""Board library: build a board from the netlist, route it with the grid router, prune, place the
silkscreen labels, and run KiCad's DRC with the zones poured again. Also routes a board someone
placed by hand, into a copy.

Needs KiCad's own Python (it imports pcbnew; KiCad's Python has no numpy, so this file uses the
standard library only). The router is the separate grid router library. It is looked for in
--router, else GRIDROUTER_PATH, else the folder router/ at the project root. A relative path is read
against the project root. No folder above the project root is searched, and the folder loaded is
printed. A path given that holds no router is an error.

Command line (python3 is KiCad's Python here; kicad_env.py prints where it is):

    python3 pcblib.py route BOARD OUT_DIR [--router DIR] [--budget SECONDS] [--no-refine] [--trace]
                                          [--design DIR] [--waive DC-nnn] [--order NET,NET]
                                          [--record TRACE] [--via-fallback NET=DC-nnn] [--rippable FILE]
        Copies the folder holding BOARD (board, schematic, project and rule files, libraries) into
        OUT_DIR, routes the unrouted connections of the copy on the two outer layers with existing
        tracks, vias and zones kept as they are, saves the copy, and runs DRC with re-pour on it.
        BOARD is never written; its hash is checked afterwards. The route order is the Driver's (see
        its text): design/floorplan.csv gives the channels, their order and the zones; --order NET,NET
        puts the named nets ahead of all others (it is an input, not a printout). The run prints a
        one-line "route order:" summary.
        --record writes the run as a trace for the router's viewer. A no-via net takes vias when no
        single-layer path exists only when its constraint's note allows a fallback under a decision
        ("vias as a fallback: DC-nnn"), or --via-fallback names it; else it is left unrouted.
        --rippable names a read-back file: the board's items in its routed rows stay rippable.
    python3 pcblib.py route BOARD --plan [--router DIR] [--design DIR] [--order NET,NET]
        Prints the queue the run above would route, group by group (named, critical, channel,
        cross-board, block-local) and net by net, without routing: nothing is copied or written. The
        routing plan quotes it.
    python3 pcblib.py readback BOARD OUT_JSON [--given GIVEN] [--tables OLD_JSON] [--check REBUILT]
        Reads a hand-edited board (never written) into OUT_JSON for GenBoard.apply_readback: parts,
        zones, silkscreen texts, and copper in KiCad board coordinates to the nanometre. Copper on the
        board the engineer was given (GIVEN), unchanged, not locked (GenBoard locks its fixed copper)
        and not fixed in the earlier read-back OLD_JSON, is router copper: rippable. Every other item
        is fixed: the engineer's, or fixed before. With no GIVEN, all copper
        is fixed (said). Prints each change from GIVEN for the engineer to confirm. --check compares the
        board with the rebuilt one (board_check.py compare) and exits 1 when they differ.
    python3 pcblib.py drc BOARD [--design DIR] [--copy DIR] [--waive DC-nnn]
        DRC with zones poured again (kicad-cli pcb drc --refill-zones --save-board). In place only when
        design/ownership.csv records the board, and the .kicad_pro and .kicad_dru beside it, as written
        by a skill generator (with the hash on disk): the tables are read first, and the project and rule
        files are written again from them afterwards (KiCad rewrites them on save). On any other board
        (hand-owned, or written by the project's own build), on a copy: in --copy DIR when given, else a
        folder in .hwtmp/ at the project root (removed afterwards; a system temporary folder only when the
        KiCad files sit in the project root itself, as the copy must lie outside them); the project's own
        files are never written. Unreadable tables: exit 2.
        Clean means 0 violations, 0 unconnected items, and no schematic parity item other than those
        under "Expected DRC notes" in design/status.md.

Exit codes: 0 clean; 1 violations, unrouted connections or a DRC problem (a waiver given with
--waive is printed and the exit code is 0); 2 bad input; 3 a tool is missing or failed.

For a project's own board generator (scripts/gen_pcb.py), use GenBoard (see its docstring), imported
from the project's copy in hwskills/ as schlib.py shows. GenBoard reads
the netlist, writes the project and rule files through project_settings.py, places from one table with
a 3D-model check, adds outline, zones and keep-outs, routes through the same driver, prunes, places the
labels, saves, patches the stack-up and runs DRC in place. KiCad's ID generator is seeded so that two
builds give the same bytes.

"""
import argparse
import collections
import ctypes
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
while HERE in sys.path:
    sys.path.remove(HERE)
sys.path.insert(0, HERE)
for _name in ("hwcommon", "kicad_env", "project_settings"):    # the skill's own siblings, never a project's
    _mod = sys.modules.get(_name)                               # module of the same name imported earlier
    if _mod is not None and os.path.dirname(os.path.abspath(getattr(_mod, "__file__", None) or "")) != HERE:
        del sys.modules[_name]
import hwcommon  # noqa: E402
import kicad_env  # noqa: E402
import project_settings  # noqa: E402

try:
    import pcbnew
except ImportError:                     # say where KiCad's Python is, then stop
    kicad_env.require_pcbnew("pcblib.py")
    raise

def MM(v):
    """mm to KiCad's nanometres, rounded. pcbnew.FromMM truncates (133.73 mm gives 133729999 nm), so a
    table position would land 1 nm off the board it was read from."""
    return int(round(float(v) * 1e6))


TO = pcbnew.ToMM


def _fmt_mm(v):
    """A number as KiCad writes it: no trailing zeros, at most six decimals (nanometres)."""
    s = ("%.6f" % float(v)).rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s

G = 0.1                     # router grid, mm
WRONG_WAY = 2.0             # a step against a layer's direction costs this much more (F.Cu across, B.Cu along)
DIAGONAL = 1.5              # a 45-degree step costs this times its length; times 1.414 it must stay above WRONG_WAY
VIA_COST = 400
MAX_RIPS = 600
SILK = (0.7, 0.8, 0.15)     # label character width, height, stroke (mm); GenBoard takes it from the tables
LABEL_GAPS = (0.2, 0.5, 0.8)
LABEL_FAR = 0.1
SKIP_COPY = ("~*.lck", "*.lck", "_autosave-*", "*-backups", "fp-info-cache", ".DS_Store")
READBACK_VERSION = 1        # the form of the file pcblib.py readback writes and GenBoard.apply_readback reads


class PcbError(Exception):
    pass


# ---------------------------------------------------------------- the router library

ROUTER_FOLDER = "router"    # the one place searched: this folder at the project root


def find_router(hint=None, start=None):
    """Folder holding the gridrouter package: hint (--router), else GRIDROUTER_PATH, else router/ at the
    root of the project that start (a KiCad file or folder) belongs to. A relative path is read against
    that project root. Nothing above the project root is searched. A path given that holds no router is
    an error, never a reason to look elsewhere. None when no path is given and router/ holds none."""
    root = hwcommon.project_root_of(start or os.getcwd())
    for given, name in ((hint, "--router"), (os.environ.get("GRIDROUTER_PATH"), "GRIDROUTER_PATH")):
        if given:
            path = os.path.abspath(os.path.join(root or os.getcwd(), given))
            if not os.path.isfile(os.path.join(path, "gridrouter", "__init__.py")):
                raise PcbError("grid router: %s (%s) holds no gridrouter/ package" % (path, name))
            return path
    if root and os.path.isfile(os.path.join(root, ROUTER_FOLDER, "gridrouter", "__init__.py")):
        return os.path.join(root, ROUTER_FOLDER)
    return None


def load_router(hint=None, start=None):
    """Import gridrouter without writing byte code into the router's folder. Prints the folder loaded."""
    path = find_router(hint, start)
    if not path:
        raise PcbError("grid router not found: clone it into %s/ at the project root (git-ignored), or pass "
                       "--router or set GRIDROUTER_PATH (the folder that holds gridrouter/), at a pinned commit "
                       "or tag (references/tooling.md). Folders above the project root are not searched."
                       % ROUTER_FOLDER)
    print("router: %s" % path, flush=True)
    if path not in sys.path:
        sys.path.insert(0, path)
    old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        import gridrouter
        import gridrouter.kicad  # noqa: F401
    finally:
        sys.dont_write_bytecode = old
    return gridrouter


# ---------------------------------------------------------------- netlist and rule file

def read_netlist(path):
    """(components, nets, paths). components and nets as hwcommon.read_netlist; paths: ref -> the
    footprint path KiCad gives a footprint updated from the schematic (sheet path + symbol UUID)."""
    comps, nets = hwcommon.read_netlist(path)
    paths = {}
    root = hwcommon.read_sexpr(path)
    for c in hwcommon.find(hwcommon.first(root, "components", []), "comp"):
        sp = hwcommon.first(c, "sheetpath")
        stamps = hwcommon.value(sp, "tstamps", "/") if sp else "/"
        if not stamps.endswith("/"):
            stamps += "/"
        paths[hwcommon.value(c, "ref")] = stamps + hwcommon.value(c, "tstamps")
    return comps, nets, paths


def read_dru(path):
    """What the router must know from a .kicad_dru: {"no_via": set of net names, "clearance": {net: mm},
    "width": {net: mm}, "max_length": {net: mm}, "min_clearance": mm or 0, "ignored": [rule names]}.
    Only rules whose condition is a list of A.NetName == '...' terms (as project_settings.py writes
    them) name nets; the names of the others are listed in "ignored": the router does not see them, and
    DRC checks them."""
    out = {"no_via": set(), "clearance": {}, "width": {}, "max_length": {}, "min_clearance": 0.0, "ignored": []}
    if not path or not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8") as f:
        text = "\n".join(l for l in f.read().splitlines() if not l.lstrip().startswith("#"))
    root = hwcommon.parse_sexpr("(dru\n" + text + "\n)")
    for rule in hwcommon.find(root, "rule"):
        cond = hwcommon.value(rule, "condition", "")
        nets = re.findall(r"A\.NetName\s*==\s*'([^']*)'", cond)
        if cond and (not nets or re.sub(r"A\.NetName\s*==\s*'[^']*'|\|\||\s", "", cond)):
            nets = None                     # some other condition: not a plain list of nets
        name = str(rule[1]) if len(rule) > 1 else "?"
        if cond and nets is None and not name.startswith(("fab: ", "netclass ")):
            out["ignored"].append(name)     # the floor and the classes reach the router from the board settings
        for c in hwcommon.find(rule, "constraint"):
            kind = str(c[1]) if len(c) > 1 else ""
            lim = {str(x[0]): str(x[1]) for x in c[2:] if isinstance(x, list) and len(x) > 1}
            if kind == "via_count" and lim.get("max") == "0" and nets:
                out["no_via"].update(nets)
            elif kind == "length" and "max" in lim and nets:
                v = hwcommon.num(lim["max"].replace("mm", ""))
                for n in nets:
                    out["max_length"][n] = min(out["max_length"].get(n, v), v)
            elif kind in ("clearance", "track_width") and "min" in lim:
                v = hwcommon.num(lim["min"].replace("mm", ""))
                if not cond and kind == "clearance":
                    out["min_clearance"] = max(out["min_clearance"], v)
                for n in nets or ():
                    d = out["clearance" if kind == "clearance" else "width"]
                    d[n] = max(d.get(n, 0.0), v)
    return out


def _rc(d):
    """Router disc radius in cells for a centre-to-centre distance d mm (cells closer than d are claimed;
    the router claims a cell when its distance is below r + 0.5)."""
    return max(0, int(math.ceil(round(d / G - 0.5, 6))))


class Rules:
    """Widths and clearances the router works to, from the board's net classes and the rule file."""

    def __init__(self, board, dru_path=None):
        ds = board.GetDesignSettings()
        ns = ds.m_NetSettings
        dru = read_dru(dru_path)
        self.no_via = dru["no_via"]
        self.max_length = dru["max_length"]
        self.ignored = dru["ignored"]
        d = ns.GetDefaultNetclass()
        self.track = TO(d.GetTrackWidth())
        self.clear = max(TO(d.GetClearance()), TO(ds.m_MinClearance), dru["min_clearance"])
        self.via_dia, self.via_drill = TO(d.GetViaDiameter()), TO(d.GetViaDrill())
        self.edge = TO(ds.m_CopperEdgeClearance)
        self.hole_to_hole = TO(ds.m_HoleToHoleMin)
        self.net = {}
        names = sorted(str(n) for n in board.GetNetsByName().keys() if str(n))
        for name in names:
            nc = ns.GetEffectiveNetClass(name)
            w = max(TO(nc.GetTrackWidth()), dru["width"].get(name, 0.0))
            c = max(TO(nc.GetClearance()), dru["clearance"].get(name, 0.0), self.clear)
            self.net[name] = (w, c)
            self.via_dia = max(self.via_dia, TO(nc.GetViaDiameter()))
            self.via_drill = max(self.via_drill, TO(nc.GetViaDrill()))
        widest = max([w for w, _ in self.net.values()] + [self.track])
        self.track_wide = max(widest, min(0.5, self.via_dia))

    def wide(self, name):
        return self.net.get(name, (self.track, 0))[0] > self.track + 1e-6

    def extra(self, name):
        """Extra clearance cells for a net whose class asks for more than the router's base clearance."""
        c = self.net.get(name, (0, self.clear))[1]
        return int(math.ceil(round((c - self.clear) / G, 6))) if c > self.clear + 1e-6 else 0

    def radii(self, width, clear=None):
        c = self.clear if clear is None else clear
        big = max(self.track_wide, self.via_dia)
        return _rc(width / 2 + c + self.track / 2), _rc(width / 2 + c + big / 2)

    def router(self, gr, nx, ny, cls=None):
        c, big = self.clear, max(self.track_wide, self.via_dia)
        return (cls or gr.Router)(
            nx, ny, G, strict=False, wrong_way=WRONG_WAY, diagonal=DIAGONAL,
            via_cost=VIA_COST, rip_cost=150, max_rips=MAX_RIPS, bend_45=12, bend_90=40,
            track=self.track, track_wide=self.track_wide,
            r_track=self.radii(self.track), r_wide=self.radii(self.track_wide), r_via=self.radii(self.via_dia),
            r_via_space=_rc(max(self.via_dia + c, self.via_drill + self.hole_to_hole)),
            pad_clear=(c + self.track / 2 + G / 2, c + big / 2 + G / 2), pad_novia=self.via_dia / 2 + 0.1,
            edge_margin=(self.edge + self.track / 2 + 0.05, self.edge + big / 2 + 0.05))

    def text(self):
        return ("track %.2f mm (wide %.2f), clearance %.2f mm, via %.2f/%.2f mm, edge %.2f mm; %d nets with more "
                "clearance, %d wide, %d without vias"
                % (self.track, self.track_wide, self.clear, self.via_dia, self.via_drill, self.edge,
                   sum(1 for n in self.net if self.extra(n)), sum(1 for n in self.net if self.wide(n)),
                   len(self.no_via)))


# ---------------------------------------------------------------- the routing driver

def _is_via(t):
    return t.Type() == pcbnew.PCB_VIA_T


def _seg_points(a, b, step):
    """Points from a to b (mm tuples) no more than step apart, ends included."""
    n = max(1, int(math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / step)))
    return [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]


def _track_points(t):
    s, e = t.GetStart(), t.GetEnd()
    pts = [(TO(s.x), TO(s.y))]
    if t.Type() == pcbnew.PCB_ARC_T:            # an arc as two straight pieces through its middle
        m = t.GetMid()
        pts.append((TO(m.x), TO(m.y)))
    pts.append((TO(e.x), TO(e.y)))
    return pts


def _seg_dist(px, py, a, b):
    """Distance from a point to a segment (mm)."""
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    n2 = dx * dx + dy * dy
    u = 0.0 if n2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / n2))
    return math.hypot(ax + u * dx - px, ay + u * dy - py)


def _nearest_on(pts, px, py):
    """The point of a polyline nearest to (px, py)."""
    best = None
    for a, b in zip(pts, pts[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n2 = dx * dx + dy * dy
        u = 0.0 if n2 == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / n2))
        q = (a[0] + u * dx, a[1] + u * dy)
        d = math.hypot(q[0] - px, q[1] - py)
        if best is None or d < best[0]:
            best = (d, q)
    return best[1] if best else (px, py)


def _inside(x, y, pts):
    """Point in polygon (even-odd rule); pts [(x, y)]."""
    n, c = len(pts), False
    for k in range(n):
        (x1, y1), (x2, y2) = pts[k], pts[(k + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


FONT_DIRS = ("/System/Library/Fonts", "/Library/Fonts", "~/Library/Fonts", "/usr/share/fonts", "/usr/local/share/fonts",
             "~/.fonts", "~/.local/share/fonts", "C:/Windows/Fonts")


def _font_found(name):
    """Whether a font file named after the font (spaces and case ignored) is in a usual font folder."""
    want = re.sub(r"[\s_-]", "", name).lower()
    for top in FONT_DIRS:
        top = os.path.expanduser(top)
        for folder, _, files in os.walk(top) if os.path.isdir(top) else ():
            for n in files:
                stem, ext = os.path.splitext(n)
                if ext.lower() in (".ttf", ".otf", ".ttc") and re.sub(r"[\s_-]", "", stem).lower() == want:
                    return True
    return False


def via_fallbacks(design_dir):
    """({net: DC-nnn}, problems): the no-via constraints of design/constraints.csv whose note allows vias
    as a fallback ("fallback" and the decision, for example "vias as a fallback: DC-012"). The decision
    must be in design/decisions.md; a note that says fallback with no decision is a problem."""
    path = os.path.join(design_dir, "constraints.csv") if design_dir else ""
    out, problems = {}, []
    if not path or not os.path.isfile(path):
        return out, problems
    for row in hwcommon.read_table(path):
        if row.get("kind", "").strip() != "no_vias" or "fallback" not in row.get("note", "").lower():
            continue
        m = re.search(r"\bDC-\d+\b", row["note"])
        bad = hwcommon.check_waivers([m.group(0)], design_dir) if m else ["no DC- decision named"]
        if bad:
            problems.append("constraints.csv %s: its note allows a via fallback, but %s" % (row.get("id", "?"),
                                                                                          "; ".join(bad)))
            continue
        for net in project_settings.plain_nets(hwcommon.split_list(row.get("objects", ""))):
            out[net] = m.group(0)
    return out, problems


def read_floorplan(design_dir):
    """{"zones": [(name, [(x, y)])], "channels": [(order, [net])], "keepouts": [...], "rows": [row]} from
    design/floorplan.csv; empty lists with no file. Areas are polygons in KiCad board coordinates (mm),
    points "x y" joined by ";"."""
    out = {"zones": [], "channels": [], "keepouts": [], "rows": []}
    path = os.path.join(design_dir, "floorplan.csv") if design_dir else ""
    if not path or not os.path.isfile(path):
        return out
    for row in hwcommon.read_table(path):
        where = "design/floorplan.csv line %s" % row.get("_line", "?")
        kind = row.get("kind", "").strip()
        pts = []
        for p in hwcommon.split_list(row.get("area", "")):
            xy = p.replace(",", " ").split()
            if len(xy) != 2 or hwcommon.num(xy[0], None) is None or hwcommon.num(xy[1], None) is None:
                raise PcbError("%s: area point %r; write points as \"x y\" joined by ';'" % (where, p))
            pts.append((float(xy[0]), float(xy[1])))
        if kind not in ("zone", "channel", "keepout"):
            raise PcbError("%s: kind %r is none of zone, channel, keepout" % (where, kind))
        if kind != "channel" and len(pts) < 3:
            raise PcbError("%s: a %s needs a polygon of three points or more" % (where, kind))
        if kind == "channel" and len(pts) < 2:
            raise PcbError("%s: a channel needs a line of two points or more" % where)
        row = dict(row, points=pts)
        out["rows"].append(row)
        if kind == "zone":
            out["zones"].append((row.get("name", ""), pts))
        elif kind == "keepout":
            out["keepouts"].append((row.get("name", ""), pts))
        else:
            order = hwcommon.num(row.get("order", ""), None)
            out["channels"].append((order if order is not None else 1e9, hwcommon.split_list(row.get("nets", ""))))
    return out


class Driver:
    """Routes the unrouted connections of a board on F.Cu and B.Cu with the grid router.

    Reads the board as it is: outline, pads (any net, or none), existing tracks, vias and arcs (kept,
    as fixed copper of their net), copper zones (a net with a zone is a plane net: its pads that do
    not touch the zone get a short stub and a via), rule areas (keep-outs), net classes and the rule
    file (wider clearance, wider track, no vias). Connections already made by existing copper are not
    routed again. Only the items the router adds are pruned; nothing that was there is changed.

    Existing copper is fixed unless its UUID is in rippable: rippable copper (router copper the user did
    not touch, read back) is taken off the board and laid again in the router after its snapshot, as
    routed but rippable: it stays where it lies unless a net must pass through it, and then that net is
    routed again. Fixed copper keeps its cells (the copper itself belongs to its net, whatever clearance
    ring of another net claimed the cell first), and a path may end anywhere on it; a fixed piece that
    joins no pad is a piece of its net to join. A net whose rippable copper is not on the router's grid
    is kept fixed, with a note.

    Route order (decision 3 of the board release): the nets named in order first; then critical nets
    (no vias, or a length limit); then the nets of each floor-plan channel, in the channels' order;
    then the other cross-board nets (pads in more than one floor-plan zone, or every net with no floor
    plan), power tracks included, longest first; then block-local nets, longest first. Fine-pitch
    escapes and datasheet-drawn lines are laid before routing as fixed copper (GenBoard.fixed_copper)."""

    def __init__(self, board, gr, dru_path=None, blocks=(), log=print, trace=False, rippable=(), order=(),
                 floorplan=None, via_fallback=None, recorder=None):
        self.board, self.gr, self.log, self.trace = board, gr, log, trace
        self.rules = Rules(board, dru_path)
        self.rippable_ids = set(rippable)
        self.order_first = list(order or ())
        self.floorplan = floorplan or {"zones": [], "channels": []}
        self.via_fallback = dict(via_fallback or {})
        self.recorder = recorder
        poly = pcbnew.SHAPE_POLY_SET()
        if not board.GetBoardPolygonOutlines(poly, False) or poly.OutlineCount() == 0:
            raise PcbError("the board has no closed outline on Edge.Cuts")
        bb = poly.BBox()
        self.ox, self.oy = TO(bb.GetLeft()), TO(bb.GetTop())
        self.bw, self.bh = TO(bb.GetWidth()), TO(bb.GetHeight())
        self.nx, self.ny = int(round(self.bw / G)) + 1, int(round(self.bh / G)) + 1
        self.nc = self.nx * self.ny
        cls = None
        if recorder is not None:
            import gridrouter.recorder
            cls = gridrouter.recorder.TracedRouter
        self.r = r = self.rules.router(gr, self.nx, self.ny, cls)
        r.skip_joined_stubs = True
        self.outline = poly
        names = set()
        for fp in board.GetFootprints():
            names.update(p.GetNetname() for p in fp.Pads())
        names.update(t.GetNetname() for t in board.GetTracks())
        names.discard("")
        self.codes = dict((n, k + 1) for k, n in enumerate(sorted(names)))
        self.names = dict((v, k) for k, v in self.codes.items())
        self.free = len(self.codes) + 1
        self.netinfo = dict((n, board.FindNet(n)) for n in self.codes)
        self.notes = []
        if recorder is not None:
            recorder.attach(r, origin=(self.ox, self.oy), via_dia=self.rules.via_dia, via_drill=self.rules.via_drill,
                            nets=dict((v, k) for k, v in self.codes.items()))
            recorder.phase("board")
        self._outside(poly)
        self.planes = self._zones()
        for x0, y0, x1, y1 in blocks:
            r.block_rect(x0 - self.ox, y0 - self.oy, x1 - self.ox, y1 - self.oy)
        self.pads_of, self.clusters = {}, {}
        self.anchor = {}                # (layer, idx) of fixed copper -> the point on its centre line (mm)
        self.loadable, self.loaded = {}, set()
        self.rip_spots = []             # (x, y) mm of each route that ripped other nets
        self._pads()
        self._existing()
        if self.loadable:
            full = self._clusters()
            gone = set()
            for name in self.loadable:
                for t in self.loadable[name]["items"]:
                    gone.add(id(t))
                    self.board.Remove(t)
            self.existing = [t for t in self.existing if id(t) not in gone]
            self.clusters_bare = self._clusters()
            self.clusters = full
        else:
            self.clusters = self._clusters()
            self.clusters_bare = self.clusters

    # -- reading the board
    def cell(self, x, y):
        """Grid (i, j) of a board position in mm."""
        return int(round((x - self.ox) / G)), int(round((y - self.oy) / G))

    def _outside(self, poly):
        """Cells outside a non-rectangular outline are blocked (the router's own frame covers the box)."""
        if abs(poly.Area() / 1e12 - self.bw * self.bh) < 0.01 * self.bw * self.bh:
            return
        r, nx = self.r, self.nx
        m = [_rc(self.rules.edge + self.rules.track / 2), _rc(self.rules.edge + max(self.rules.track_wide,
                                                                                    self.rules.via_dia) / 2)]
        out = []
        for j in range(self.ny):
            row = [not poly.Contains(pcbnew.VECTOR2I(MM(self.ox + i * G), MM(self.oy + j * G)))
                   for i in range(nx)]
            out.append(row)
            i = 0
            while i < nx:
                if row[i]:
                    k = i
                    while k + 1 < nx and row[k + 1]:
                        k += 1
                    for layer in (0, 1):
                        r.block_cells(layer, i, j, k, j)
                    i = k + 1
                else:
                    i += 1
        for j in range(self.ny):
            for i in range(nx):
                if out[j][i] and any(0 <= j + dj < self.ny and 0 <= i + di < nx and not out[j + dj][i + di]
                                     for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    for layer in (0, 1):
                        r.claim_disc(self.gr.BLOCK, layer, i, j, m[0], m[1])
                    r.novia[j * nx + i] = 1

    def _zones(self):
        """Copper zones by net (plane nets), and rule-area keep-outs blocked in the grid."""
        planes = {}
        r = self.r
        for z in self.board.Zones():
            layers = list(z.GetLayerSet().CuStack())
            if z.GetIsRuleArea():
                # A centre line is kept off the area by half the widest track (half a via for vias): KiCad
                # reports any copper that touches the area, not only a centre inside it.
                rules = self.rules
                t_m, v_m = max(rules.track, rules.track_wide) / 2, rules.via_dia / 2
                bb = z.GetBoundingBox()
                i0, j0 = self.cell(TO(bb.GetLeft()) - v_m - t_m, TO(bb.GetTop()) - v_m - t_m)
                i1, j1 = self.cell(TO(bb.GetRight()) + v_m + t_m, TO(bb.GetBottom()) + v_m + t_m)
                ol = z.Outline()
                for j in range(max(0, j0), min(self.ny - 1, j1) + 1):
                    for i in range(max(0, i0), min(self.nx - 1, i1) + 1):
                        p = pcbnew.VECTOR2I(MM(self.ox + i * G), MM(self.oy + j * G))
                        if z.GetDoNotAllowTracks() and ol.Collide(p, MM(t_m)):
                            for k, l in enumerate((pcbnew.F_Cu, pcbnew.B_Cu)):
                                if l in layers:
                                    r.block_cells(k, i, j, i, j)
                        if z.GetDoNotAllowVias() and ol.Collide(p, MM(v_m)):
                            r.novia[j * self.nx + i] = 1
                continue
            name = z.GetNetname()
            if name in self.codes:
                planes.setdefault(name, []).append(z)
        return planes

    def _on_plane(self, name, layer_ids, pos):
        """True when copper on these layers at pos (VECTOR2I) lies inside a zone of the net."""
        return any(l in z.GetLayerSet().CuStack() and z.Outline().Contains(pos)
                   for z in self.planes.get(name, ()) for l in layer_ids)

    def _pads(self):
        r, rules = self.r, self.rules
        self.pad_info = []          # (name, code, layers, cx, cy, bbox, label, pad)
        for fp in self.board.GetFootprints():
            ref = fp.GetReference()
            for pad in fp.Pads():
                name = pad.GetNetname()
                layers = tuple(k for k, l in enumerate((pcbnew.F_Cu, pcbnew.B_Cu)) if pad.IsOnLayer(l))
                b = pad.GetBoundingBox()
                x0, y0 = TO(b.GetLeft()) - self.ox, TO(b.GetTop()) - self.oy
                x1, y1 = TO(b.GetRight()) - self.ox, TO(b.GetBottom()) - self.oy
                c = pad.GetPosition()
                cx, cy = TO(c.x) - self.ox, TO(c.y) - self.oy
                if not layers:
                    if pad.GetDrillSize().x > 0:            # a bare hole: no via or track over it
                        d = rules.clear
                        r.block_rect(x0 - d, y0 - d, x1 + d, y1 + d)
                    continue
                code = self.codes.get(name) if name else None
                if code is None:
                    code, self.free = self.free, self.free + 1
                r.add_pad(code, layers, cx, cy, x0, y0, x1, y1, rules.extra(name) if name else 0)
                self.pad_info.append((name, code, layers, cx, cy, (x0, y0, x1, y1),
                                      "%s.%s" % (ref, pad.GetNumber()), pad))

    def _on_grid(self, x, y):
        """Cell (i, j) of a board position in mm when it lies on the grid (to 0.1 um), else None."""
        u, v = (x - self.ox) / G, (y - self.oy) / G
        i, j = int(round(u)), int(round(v))
        return (i, j) if abs(u - i) < 1e-3 and abs(v - j) < 1e-3 and 0 <= i < self.nx and 0 <= j < self.ny else None

    def _in_own_pad(self, name, x, y):
        x, y = x - self.ox, y - self.oy
        return any(pi[0] == name and pi[5][0] - 1e-6 <= x <= pi[5][2] + 1e-6 and pi[5][1] - 1e-6 <= y <= pi[5][3] + 1e-6
                   for pi in self.pad_info)

    def _as_paths(self, t, name):
        """Router paths [(path, wide)] of one rippable item, [] for an off-grid piece that ends in a pad of
        its net (a stub, laid again by the router), None when it cannot be laid on the grid."""
        nx = self.nx
        if _is_via(t):
            p = t.GetPosition()
            c = self._on_grid(TO(p.x), TO(p.y))
            return None if c is None else [([(0, c[1] * nx + c[0]), (1, c[1] * nx + c[0])], False)]
        layer = {pcbnew.F_Cu: 0, pcbnew.B_Cu: 1}.get(t.GetLayer())
        if layer is None or t.Type() == pcbnew.PCB_ARC_T:
            return None
        (x0, y0), (x1, y1) = _track_points(t)
        a, b = self._on_grid(x0, y0), self._on_grid(x1, y1)
        if a is None or b is None:
            return [] if self._in_own_pad(name, x0, y0) or self._in_own_pad(name, x1, y1) else None
        di, dj = b[0] - a[0], b[1] - a[1]
        n = max(abs(di), abs(dj))
        if n == 0 or not (di == 0 or dj == 0 or abs(di) == abs(dj)):
            return None
        si, sj = (di > 0) - (di < 0), (dj > 0) - (dj < 0)
        path = [(layer, (a[1] + k * sj) * nx + a[0] + k * si) for k in range(n + 1)]
        return [(path, TO(t.GetWidth()) > self.rules.track + 1e-6)]

    def _existing(self):
        """Existing tracks and vias. Fixed copper is claimed for its net; rippable copper of a net whose
        every piece fits the grid is kept aside (self.loadable) to be laid in the router after its
        snapshot. Every item's cells join its clusters."""
        r, rules, nx = self.r, self.rules, self.nx
        self.track_cells = collections.defaultdict(set)     # id(item) -> {(layer, idx)}
        self.existing = []
        tracks = list(self.board.GetTracks())
        by_net = collections.defaultdict(list)
        for t in tracks:
            if t.m_Uuid.AsString() in self.rippable_ids:
                by_net[t.GetNetname()].append(t)
        for name, items in sorted(by_net.items()):
            if name not in self.codes or name in self.planes:
                self.notes.append("rippable copper of %s kept fixed (%s)" % (
                    name or "no net", "a plane net" if name in self.planes else "no net"))
                continue
            paths = []
            for t in items:
                got = self._as_paths(t, name)
                if got is None:
                    paths = None
                    break
                paths += got
            if paths is None:
                self.notes.append("rippable copper of %s kept fixed: a piece is not on the router's grid" % name)
                continue
            self.loadable[name] = {"items": items, "paths": paths, "ids": set(id(t) for t in items)}
        loose = set(id(t) for v in self.loadable.values() for t in v["items"])
        cores = []
        for t in tracks:
            name = t.GetNetname()
            code = self.codes.get(name)
            if code is None:
                code, self.free = self.free, self.free + 1
            w, c = rules.net.get(name, (rules.track, rules.clear))
            c = max(c, rules.clear)
            self.existing.append(t)
            fixed = id(t) not in loose
            if _is_via(t):
                p = t.GetPosition()
                i, j = self.cell(TO(p.x), TO(p.y))
                dia = TO(t.GetWidth(pcbnew.F_Cu))
                for layer in (0, 1):
                    self.track_cells[id(t)].add((layer, j * nx + i))
                    if fixed:
                        r.claim_disc(code, layer, i, j, *rules.radii(dia, c))
                        self.anchor[(layer, j * nx + i)] = (TO(p.x) - self.ox, TO(p.y) - self.oy)
                if not fixed:
                    continue
                cores.append((code, (0, 1), dia / 2, [((TO(p.x) - self.ox, TO(p.y) - self.oy),) * 2]))
                rs = r.r_via_space
                for dj in range(-rs, rs + 1):
                    for di in range(-rs, rs + 1):
                        if di * di + dj * dj < (rs + 0.5) ** 2 and 0 <= i + di < nx and 0 <= j + dj < self.ny:
                            r.novia[(j + dj) * nx + i + di] = 1
                continue
            layer = {pcbnew.F_Cu: 0, pcbnew.B_Cu: 1}.get(t.GetLayer())
            pts = _track_points(t)
            tw = TO(t.GetWidth())
            if layer is None:       # inner-layer track: no via of another net through it
                rv = _rc(tw / 2 + c + rules.via_dia / 2)
                for a, b in zip(pts, pts[1:]):
                    for x, y in _seg_points(a, b, G / 2):
                        i, j = self.cell(x, y)
                        for dj in range(-rv, rv + 1):
                            for di in range(-rv, rv + 1):
                                if di * di + dj * dj < (rv + 0.5) ** 2 and 0 <= i + di < nx and 0 <= j + dj < self.ny:
                                    r.novia[(j + dj) * nx + i + di] = 1
                continue
            rt, rw = rules.radii(tw, c)
            rel = [(x - self.ox, y - self.oy) for x, y in pts]
            for a, b in zip(pts, pts[1:]):
                for x, y in _seg_points(a, b, G / 2):
                    i, j = self.cell(x, y)
                    if 0 <= i < nx and 0 <= j < self.ny:
                        self.track_cells[id(t)].add((layer, j * nx + i))
                        if fixed:
                            r.claim_disc(code, layer, i, j, rt, rw)
                            self.anchor[(layer, j * nx + i)] = _nearest_on(rel, i * G, j * G)
            if fixed:
                cores.append((code, (layer,), tw / 2, list(zip(rel, rel[1:]))))
        # The cells under fixed copper belong to its net, whatever clearance ring of another net claimed
        # them first (else the router could lay that net across the fixed copper).
        block = self.gr.BLOCK
        for code, layers, half, pieces in cores:
            for a, b in pieces:
                i0, i1 = int((min(a[0], b[0]) - half) / G) - 1, int((max(a[0], b[0]) + half) / G) + 2
                j0, j1 = int((min(a[1], b[1]) - half) / G) - 1, int((max(a[1], b[1]) + half) / G) + 2
                for j in range(max(0, j0), min(self.ny, j1)):
                    for i in range(max(0, i0), min(nx, i1)):
                        if _seg_dist(i * G, j * G, a, b) <= half + 1e-9:
                            for layer in layers:
                                for grid in (r.T[layer], r.W[layer]):
                                    if grid[j * nx + i] != block:
                                        grid[j * nx + i] = code

    def _clusters(self):
        """{net: [(pad indexes, copper cells, island)]}. Pads of a net already joined by existing copper
        form one cluster (KiCad's connectivity). A piece of existing copper that joins no pad is a
        cluster of its own (island: (x, y, layers, label, bbox)), so the router joins it to the net."""
        clusters = {}
        self.board.BuildConnectivity()
        conn = self.board.GetConnectivity()
        uuid_of = dict((pi[7].m_Uuid.AsString(), k) for k, pi in enumerate(self.pad_info))
        parent = list(range(len(self.pad_info)))

        def root(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k
        cells_of = collections.defaultdict(set)
        tracks_by_uuid = dict((t.m_Uuid.AsString(), t) for t in self.existing)
        reached = set()
        for k, pi in enumerate(self.pad_info):
            if not pi[0] or pi[0] not in self.codes:
                continue
            for item in conn.GetConnectedItems(pi[7]):
                cls = type(item).__name__
                if cls == "PAD":
                    k2 = uuid_of.get(item.m_Uuid.AsString())
                    if k2 is not None:
                        parent[root(k2)] = root(k)
                elif cls in ("PCB_TRACK", "PCB_VIA", "PCB_ARC"):
                    u = item.m_Uuid.AsString()
                    t = tracks_by_uuid.get(u)
                    if t is not None:
                        reached.add(u)
                        cells_of[k] |= self.track_cells[id(t)]
        groups = collections.OrderedDict()
        for k, pi in enumerate(self.pad_info):
            if pi[0] and pi[0] in self.codes:
                groups.setdefault(root(k), []).append(k)
        for g, members in groups.items():
            name = self.pad_info[members[0]][0]
            cells = set()
            for k in members:
                cells |= cells_of.get(k, set())
            clusters.setdefault(name, []).append((members, cells, None))
        # islands: existing outer copper of a routed net that reaches no pad
        left = [t for t in self.existing if t.m_Uuid.AsString() not in reached and self.track_cells[id(t)]
                and t.GetNetname() in clusters and t.GetNetname() not in self.planes]
        seen = set()
        for t in left:
            if id(t) in seen:
                continue
            group, todo = [], [t]
            seen.add(id(t))
            while todo:
                cur = todo.pop()
                group.append(cur)
                for item in conn.GetConnectedItems(cur):
                    o = tracks_by_uuid.get(item.m_Uuid.AsString()) \
                        if type(item).__name__ in ("PCB_TRACK", "PCB_VIA", "PCB_ARC") else None
                    if o is not None and id(o) not in seen and o.m_Uuid.AsString() not in reached:
                        seen.add(id(o))
                        todo.append(o)
            cells = set()
            for o in group:
                cells |= self.track_cells[id(o)]
            xs = [(idx % self.nx) * G for _, idx in cells]
            ys = [(idx // self.nx) * G for _, idx in cells]
            x, y = sorted(cells)[0][1] % self.nx * G, sorted(cells)[0][1] // self.nx * G
            label = "%s copper at %.2f %.2f" % (t.GetNetname(), x + self.ox, y + self.oy)
            island = (x, y, tuple(sorted(set(l for l, _ in cells))), label, (min(xs), min(ys), max(xs), max(ys)))
            clusters[t.GetNetname()].append(([], cells, island))
        return clusters

    def _pad_cells(self, pi):
        """Usable cells of a pad: inside it and not in a neighbour's clearance; the centre when usable."""
        r, nx = self.r, self.nx
        code, layers, cx, cy, (x0, y0, x1, y1) = pi[1], pi[2], pi[3], pi[4], pi[5]
        cells = []
        for j in range(int(y0 / G) + 1, int(y1 / G) + 1):
            for i in range(int(x0 / G) + 1, int(x1 / G) + 1):
                if x0 < i * G < x1 and y0 < j * G < y1:
                    for layer in layers:
                        if r.T[layer][j * nx + i] in (0, code):
                            cells.append((layer, j * nx + i))
        mid = [c for c in cells if abs((c[1] % nx) * G - cx) < G * 0.75 and abs((c[1] // nx) * G - cy) < G * 0.75]
        return mid or cells

    # -- routing
    def _entries(self, name, groups):
        """Router entries [x, y, layers, cells, label, bbox, pad indexes] of a net's clusters."""
        r, code = self.r, self.codes[name]
        entries = []
        for members, tcells, island in groups:
            cells = set(tcells)
            for k in members:
                cells.update(self._pad_cells(self.pad_info[k]))
            for c in tcells:            # fixed copper is an anchor: a path may end on it, its stub on the centre line
                if c in self.anchor:
                    r.padcell.setdefault(code, {})[c] = self.anchor[c]
            if island:
                x, y, layers, label, bbox = island
                entries.append([x, y, layers, sorted(cells), label, bbox, []])
                continue
            p0 = self.pad_info[members[0]]
            boxes = [self.pad_info[k][5] for k in members]
            bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                    max(b[2] for b in boxes), max(b[3] for b in boxes))
            layers = tuple(sorted(set(l for k in members for l in self.pad_info[k][2])))
            entries.append([p0[3], p0[4], layers, sorted(cells), p0[6], bbox, members])
        return entries

    def _zone_of(self, x, y):
        """Index of the floor-plan zone holding a point given in mm from the grid origin, else None."""
        for k, (_, pts) in enumerate(self.floorplan.get("zones", ())):
            if _inside(x + self.ox, y + self.oy, pts):
                return k
        return None

    def order(self, pads_of):
        """The routing queue (decision 3 of the board release; see the class text) and a summary line."""
        rules = self.rules

        def span(name):
            ps = pads_of[name]
            return max(p[0] for p in ps) - min(p[0] for p in ps) + max(p[1] for p in ps) - min(p[1] for p in ps)
        self.span = span
        left = set(pads_of)
        groups = []
        named = [n for n in self.order_first if n in left]
        left -= set(named)
        critical = sorted((n for n in left if n in rules.no_via or n in rules.max_length), key=lambda n: (-span(n), n))
        left -= set(critical)
        channel = []
        for _, nets in sorted(self.floorplan.get("channels", ()), key=lambda c: c[0]):
            here = sorted((n for n in nets if n in left), key=lambda n: (-span(n), n))
            channel += here
            left -= set(here)
        zones = self.floorplan.get("zones", ())

        def local(n):
            ks = set(self._zone_of(p[0], p[1]) for p in pads_of[n])
            return bool(zones) and len(ks) == 1 and None not in ks
        cross = sorted((n for n in left if not local(n)), key=lambda n: (-span(n), n))
        block = sorted((n for n in left if local(n)), key=lambda n: (-span(n), n))
        groups = (("named", named), ("critical", critical), ("channel", channel), ("cross-board", cross),
                  ("block-local", block))
        self.order_groups = groups
        queue = [n for _, g in groups for n in g]
        text = "route order: " + ", ".join("%d %s" % (len(g), what) for what, g in groups) + \
            ("; first: %s" % ", ".join(queue[:6]) if queue else "")
        return queue, text

    def _load_rippable(self):
        """Lay the rippable copper in the router after its snapshot: routed, owned by its net, rippable."""
        r, rules = self.r, self.rules
        for name, item in sorted(self.loadable.items()):
            code = self.codes[name]
            power = rules.extra(name)
            log = []
            for path, wide in item["paths"]:
                r.commit(code, path, wide, power)
                log.append((code, path, wide, power))
            r.log[name] = log
            self.loaded.add(name)

    def plan(self):
        """The routing queue this board would get, without routing: [(group, [nets])]. Plane nets (dropped
        to their zone, not routed) and nets already joined are left out, as in run()."""
        pads_of = {}
        for name in sorted(self.clusters):
            if name in self.planes:
                continue
            entries = self._entries(name, self.clusters[name])
            if len(entries) > 1:
                pads_of[name] = entries
        self.order(pads_of)
        return [(what, list(g)) for what, g in self.order_groups]

    def run(self, budget=None, refine=True, polish=3):
        t0 = time.time()
        r, rules = self.r, self.rules
        pads_of = self.pads_of
        drops = []
        self.pads_bare = {}
        for name in sorted(self.clusters):
            entries = self._entries(name, self.clusters[name])
            if name in self.planes:
                for e in entries:
                    on = any(self._on_plane(name, list(self.pad_info[k][7].GetLayerSet().CuStack()),
                                            self.pad_info[k][7].GetPosition()) for k in e[6])
                    on = on or any(_is_via(t) and t.GetNetname() == name and
                                   self._on_plane(name, list(self.board.GetEnabledLayers().CuStack()),
                                                  t.GetPosition())
                                   for t in self.existing if self.track_cells[id(t)] & set(e[3]))
                    if not on and e[6]:
                        drops.append((name, e))
                continue
            if len(entries) > 1:
                pads_of[name] = entries
            if name in self.loadable:
                bare = self._entries(name, self.clusters_bare.get(name, []))
                self.pads_bare[name] = bare if len(bare) > 1 else []
        # 1. plane nets: a stub and a via from each piece that does not touch its zone. The pieces of one
        # net share their vias: a drop may end on a via an earlier drop of the net laid, or on an
        # existing via of the net.
        if self.recorder is not None:
            self.recorder.phase("plane drops")
        joined_of = {}
        for t in self.existing:
            if _is_via(t) and t.GetNetname() in self.planes:
                joined_of.setdefault(t.GetNetname(), set()).update(self.track_cells[id(t)])
        for name, e in sorted(drops, key=lambda d: (d[0], d[1][0], d[1][1])):
            joined = joined_of.setdefault(name, set())
            mask = self._plane_mask(name)
            saved = bytes(r.novia) if mask else None
            if mask:
                for idx in mask:
                    r.novia[idx] = 1
            if not r.drop_to_plane(self.codes[name], name, e, joined):
                r.failed.pop()
                r.drop_to_plane(self.codes[name], name, e, joined, max_cost=4000)
            if saved is not None:
                ctypes.memmove(r.novia, saved, self.nc)
        r.snapshot()
        drop_fail = [(n, "%s (no via into its plane)" % w) for n, w in r.failed]
        r.failed = []
        self._load_rippable()
        self.feud, self.via_allowed = {}, set()
        queue, text = self.order(pads_of)
        span = self.span
        self.log("routing: %d nets to route, %d plane pieces to drop to their zone, %d nets of router copper kept "
                 "rippable; %s" % (len(queue), len(drops), len(self.loaded), rules.text()))
        self.log(text)
        if rules.ignored:
            self.log("rules the router does not see (DRC checks them): %s" % ", ".join(rules.ignored))
        if self.recorder is not None:
            self.recorder.phase("route")
        stopped = False
        while queue:
            name = queue.pop(0)
            if budget and time.time() - t0 > budget:
                r.failed.append(("time budget", name))
                stopped = True
                break
            if self.trace:
                print("  %5.0f s  rips %3d  queue %3d  %s" % (time.time() - t0, r.rips, len(queue), name),
                      file=sys.stderr, flush=True)
            for v in self.route(name):
                if v not in queue:
                    queue.append(v)
        if not stopped:
            self.settle()
            for _ in range(polish):
                if r.failed:
                    break
                for name in sorted((n for n in r.log if n in pads_of and n not in self.loaded),
                                   key=lambda n: (-span(n), n)):
                    saved, r.rips = r.rips, r.MAX_RIPS
                    r.rip(self.codes[name])
                    r.log.pop(name, None)
                    self.route(name)
                    r.rips = saved
                self.settle()
            if refine and not r.failed:
                if self.recorder is not None:
                    self.recorder.phase("second look")
                self.refine()
            self.limit_lengths()
        self.congestion = self._congestion(stopped)
        r.failed = drop_fail + r.failed
        return time.time() - t0

    def _congestion(self, stopped):
        """Where rip-ups and failed pads gather, by 5 mm square, and whether the rip-up budget ran out."""
        r = self.r
        where = dict((pi[6], (pi[3], pi[4])) for pi in self.pad_info)
        fails = [where[f[1]] for f in r.failed if f[1] in where]
        out = {"rips": r.rips, "budget": r.MAX_RIPS, "spent": r.rips >= r.MAX_RIPS, "areas": []}

        def squares(points):
            c = collections.Counter((int(x // 5), int(y // 5)) for x, y in points)
            return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        for what, pts in (("rip-ups", self.rip_spots), ("failed pads", fails)):
            for (i, j), n in squares(pts):
                out["areas"].append("%d %s in x %.0f..%.0f, y %.0f..%.0f" % (
                    n, what, self.ox + 5 * i, self.ox + 5 * i + 5, self.oy + 5 * j, self.oy + 5 * j + 5))
        if out["spent"]:
            self.log("WARNING: the rip-up budget is spent (%d of %d): later nets could not rip their way through. "
                     "A run that keeps ripping over one area is reporting a placement fault." % (r.rips, r.MAX_RIPS))
        if out["areas"]:
            self.log("congestion: " + "; ".join(out["areas"]))
        return out

    def _plane_mask(self, name):
        """Cells where a via of this plane net would miss every zone of the net (only for zones that do
        not cover the whole board)."""
        zs = self.planes.get(name, [])
        area = self.bw * self.bh
        if any(z.Outline().Area() / 1e12 >= 0.98 * area for z in zs):
            return []
        out = []
        for j in range(self.ny):
            for i in range(self.nx):
                p = pcbnew.VECTOR2I(MM(self.ox + i * G), MM(self.oy + j * G))
                if not any(z.Outline().Contains(p) for z in zs):
                    out.append(j * self.nx + i)
        return out

    def widen(self, name):
        """Copper of other nets already near this net's area grows by the net's extra clearance while it
        is laid (the router's extra clearance only keeps later nets away). Returns cells to free again."""
        r, nx, ny, px = self.r, self.nx, self.ny, self.rules.extra(name)
        net = self.codes[name]
        ps = self.pads_of[name]
        m = int(6 / G)
        i0, i1 = max(0, int(min(q[0] for q in ps) / G) - m), min(nx - 1, int(max(q[0] for q in ps) / G) + m)
        j0, j1 = max(0, int(min(q[1] for q in ps) / G) - m), min(ny - 1, int(max(q[1] for q in ps) / G) + m)
        w, h = i1 - i0 + 1, j1 - j0 + 1
        own = [tuple(int(round(v / G)) for v in q[5]) for q in ps]
        on_pad = lambda i, j: any(a <= i <= c and b <= j <= d for a, b, c, d in own)
        changed = []
        block = self.gr.BLOCK
        for grid in (r.T[0], r.T[1], r.W[0], r.W[1]):
            rows = [grid[j * nx + i0:j * nx + i1 + 1] for j in range(j0, j1 + 1)]
            near = []
            for row in rows:
                f = [v != 0 and v != net for v in row]
                near.append([any(f[max(0, i - px):i + px + 1]) for i in range(w)] if any(f) else None)
            for j in range(h):
                band = [n for n in near[max(0, j - px):j + px + 1] if n is not None]
                if not band:
                    continue
                row, base = rows[j], (j0 + j) * nx + i0
                for i in range(w):
                    if (row[i] == 0 or row[i] == net) and any(n[i] for n in band) \
                            and not (row[i] == net and on_pad(i0 + i, j0 + j)):
                        grid[base + i] = block
                        changed.append((grid, base + i, row[i]))
        return changed

    def protect(self, victims):
        r, marked = self.r, []
        for v in victims:
            code = self.codes[v]
            for lev, hard in ((r.T, r.hardT), (r.W, r.hardW)):
                for layer in (0, 1):
                    cur, hd = lev[layer], hard[layer]
                    for idx, val in enumerate(list(cur)):
                        if val == code and hd[idx] == 0:
                            hd[idx] = code
                            marked.append((hd, idx))
        return marked

    def route(self, name, novia=None):
        r, rules = self.r, self.rules
        if name in self.loaded and name not in r.log:
            # its rippable copper was ripped: route it from its pads and fixed copper only
            self.loaded.discard(name)
            if self.pads_bare.get(name):
                self.pads_of[name] = self.pads_bare[name]
            else:
                self.pads_of.pop(name, None)
        if name not in self.pads_of:
            return []
        extra = rules.extra(name)
        grown = self.widen(name) if extra else []
        marked = self.protect([v for (n, v), k in self.feud.items() if n == name and k >= 2])
        top_only = (name in rules.no_via and name not in self.via_allowed) if novia is None else novia
        wide = rules.wide(name)
        if top_only:
            saved = bytes(r.novia)
            ctypes.memset(r.novia, 2, self.nc)
            ripped = r.route_net(self.codes[name], name, self.pads_of[name], wide, extra)
            live = bytes(r.novia)
            ctypes.memmove(r.novia, bytes(o if v == 2 else v for v, o in zip(live, saved)), self.nc)
            if novia is None and any(f[0] == name for f in r.failed) and name not in self.via_allowed:
                if name in self.via_fallback:
                    self.log("  %s: no route without vias; vias allowed by %s (the rule file will report them)"
                             % (name, self.via_fallback[name]))
                    self.via_allowed.add(name)
                else:
                    self.log("  %s: no route without vias; left unrouted: its no-via rule allows no fallback "
                             "(a decision can allow one: via_fallback)" % name)
        else:
            ripped = r.route_net(self.codes[name], name, self.pads_of[name], wide, extra)
        for hd, idx in marked:
            hd[idx] = 0
        for grid, idx, was in grown:
            if grid[idx] == self.gr.BLOCK:
                grid[idx] = was
        for v in ripped:
            self.feud[(name, v)] = self.feud.get((name, v), 0) + 1
        if ripped:
            ps = self.pads_of.get(name) or [[0, 0]]
            self.rip_spots.append((sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps)))
        return ripped

    def settle(self):
        r = self.r
        for _ in range(3):
            again = sorted(set(f[0] for f in r.failed if f[0] in self.pads_of))
            if not again:
                break
            queue = list(again)
            for key in [k for k in self.feud if k[0] in again]:
                del self.feud[key]
            while queue:
                name = queue.pop(0)
                r.rip(self.codes[name])
                r.log.pop(name, None)
                for v in self.route(name):
                    if v not in queue:
                        queue.append(v)

    def measure(self, name):
        """(vias in use, track length mm) of a net as it lies in the router now."""
        r, nx = self.r, self.nx
        code = self.codes[name]
        edges = r.edges.get(code, {0: set(), 1: set()})
        ends = [set(c for e in edges[layer] for c in e) for layer in (0, 1)]
        cells = r.padcell.get(code, {})
        used = sum(all((i, j) in ends[layer] or (layer, j * nx + i) in cells for layer in (0, 1))
                   for i, j in r.vias.get(code, ()))
        length = sum(G * math.hypot(a[0] - b[0], a[1] - b[1]) for layer in (0, 1) for a, b in edges[layer])
        return used, round(length, 6)

    def refine(self):
        """Second look: each net in turn is lifted and laid again in several ways (one layer, vias allowed,
        from another pad) with the others left in place; kept only with fewer vias, or the same vias and
        less track. Then group moves: a net with vias takes a one-layer path through up to three others,
        which are laid again round it; kept only if the group as a whole is better."""
        r, pads_of, rules = self.r, self.pads_of, self.rules

        def better(new, old):
            return (new[0] < old[0] and new[1] <= old[1] + 8.0 * (old[0] - new[0])) \
                or (new[0] == old[0] and new[1] < old[1] - 0.3)
        nets = [n for n in sorted(r.log) if n in pads_of and n not in self.loaded]   # rippable copper stays put
        before = [sum(self.measure(n)[k] for n in nets) for k in (0, 1)]
        improved, groups = {}, 0
        for _ in range(3):
            changed = False
            for name in sorted(nets, key=lambda n: (self.measure(n), n), reverse=True):
                code, start = self.codes[name], self.measure(name)
                best = (start, list(r.log[name]), list(pads_of[name]))
                pads = list(pads_of[name])
                fixed = name in rules.no_via and name not in self.via_allowed
                saved, r.rips = r.rips, r.MAX_RIPS
                for k in range(min(len(pads), 4)):
                    for top_only in ((True,) if fixed else (True, False)):
                        r.rip(code)
                        r.log.pop(name, None)
                        pads_of[name] = pads[k:] + pads[:k]
                        self.route(name, novia=top_only)
                        if any(f[0] == name for f in r.failed):
                            r.failed = [f for f in r.failed if f[0] != name]
                            continue
                        got = self.measure(name)
                        if better(got, best[0]):
                            best = (got, list(r.log[name]), list(pads_of[name]))
                r.rip(code)
                for item in best[1]:
                    r.commit(*item)
                r.log[name] = best[1]
                pads_of[name] = best[2]
                r.rips = saved
                if best[0] != start:
                    improved[name] = (improved.get(name, (start,))[0], best[0])
                    changed = True
            if not changed:
                break
        for _ in range(2):
            changed = False
            for name in sorted((n for n in nets if self.measure(n)[0] > 0), key=lambda n: (self.measure(n), n),
                               reverse=True):
                old_log = dict((n, list(items)) for n, items in r.log.items())
                old_pads = dict((n, list(ps)) for n, ps in pads_of.items())
                old_feud, old_rips = dict(self.feud), r.rips
                old_m = dict((n, self.measure(n)) for n in nets)
                self.feud.clear()
                r.rips = 0
                r.rip(self.codes[name])
                r.log.pop(name, None)
                victims = list(collections.OrderedDict.fromkeys(self.route(name, novia=True)))
                group = [name] + victims
                ok = not any(f[0] == name for f in r.failed) and 0 < len(victims) <= 3 \
                    and all(v in nets and v not in rules.no_via for v in victims)
                r.rips = r.MAX_RIPS
                for v in victims if ok else ():
                    self.route(v)
                    ok = ok and not any(f[0] == v for f in r.failed)
                r.failed = [f for f in r.failed if f[0] not in group]
                was = (sum(old_m[n][0] for n in group), sum(old_m[n][1] for n in group))
                now = (sum(self.measure(n)[0] for n in group), sum(self.measure(n)[1] for n in group)) if ok else None
                if ok and better(now, was):
                    groups += 1
                    changed = True
                    for n in group:
                        improved[n] = (improved.get(n, (old_m[n],))[0], self.measure(n))
                else:
                    for n in group:
                        r.rip(self.codes[n])
                    for n in group:
                        for item in old_log.get(n, []):
                            r.commit(*item)
                        if n in old_log:
                            r.log[n] = old_log[n]
                        pads_of[n] = old_pads[n]
                self.feud.clear()
                self.feud.update(old_feud)
                r.rips = old_rips
            if not changed:
                break
        after = [sum(self.measure(n)[k] for n in nets) for k in (0, 1)]
        self.log("second look: %d nets improved (%d group moves), vias in use %d -> %d, track %.0f -> %.0f mm"
                 % (len(improved), groups, before[0], after[0], before[1], after[1]))

    def length(self, name):
        """Track length of a net as it lies in the router now, pad stubs included (mm)."""
        code = self.codes[name]
        stubs = sum(math.hypot(s[3] - s[1], s[4] - s[2]) for s in self.r.stubs.get(code, ()))
        return self.measure(name)[1] + stubs

    def limit_lengths(self):
        """Nets over a maximum-length rule: laid again from each of their first four pads, on one layer and
        with vias, keeping the shortest; one still over its limit is reported as not routed."""
        r, rules = self.r, self.rules
        for name, cap in sorted(rules.max_length.items()):
            if name not in self.pads_of or name not in r.log or self.length(name) <= cap + 1e-6:
                continue
            code, pads = self.codes[name], list(self.pads_of[name])
            best = (self.length(name), list(r.log[name]), pads)
            fixed = name in rules.no_via and name not in self.via_allowed
            saved, r.rips = r.rips, r.MAX_RIPS
            for k in range(min(len(pads), 4)):
                for top_only in ((True,) if fixed else (True, False)):
                    r.rip(code)
                    r.log.pop(name, None)
                    self.pads_of[name] = pads[k:] + pads[:k]
                    self.route(name, novia=top_only)
                    if any(f[0] == name for f in r.failed):
                        r.failed = [f for f in r.failed if f[0] != name]
                        continue
                    if self.length(name) < best[0] - 1e-6:
                        best = (self.length(name), list(r.log[name]), list(self.pads_of[name]))
            r.rip(code)
            for item in best[1]:
                r.commit(*item)
            r.log[name], self.pads_of[name] = best[1], best[2]
            r.rips = saved
            if best[0] > cap + 1e-6:
                r.failed.append((name, "length %.2f mm, over its rule's %.2f mm" % (best[0], cap)))
            self.log("  %s: length %.2f mm against its %.2f mm rule" % (name, best[0], cap))

    # -- writing the result
    def emit(self):
        """Add the router's tracks and vias to the board. Returns the new items."""
        old = set(t.m_Uuid.AsString() for t in self.board.GetTracks())
        n_seg, n_via = self.gr.kicad.emit(self.board, self.r, self.netinfo, self.names, pcbnew,
                                          origin=(self.ox, self.oy), via_dia=self.rules.via_dia,
                                          via_drill=self.rules.via_drill)
        new = [t for t in self.board.GetTracks() if t.m_Uuid.AsString() not in old]
        self.log("routed: %d segments, %d vias, %d rip-ups" % (n_seg, n_via, self.r.rips))
        return new


def prune(board, new_items, plane_nets, log=print):
    """Remove what the router added and nothing uses: vias with copper on fewer than two layers (a
    plane net's via is kept: it joins the zone; a zone of the net, or an inner-layer track, counts as
    copper on its layer), dead-end track pieces (cut back to the last join). Items that were on the
    board before routing (fixed copper among them) are never touched. Returns (vias removed, tracks
    removed, cut back)."""
    new = set(t.m_Uuid.AsString() for t in new_items)
    copper = list(board.GetEnabledLayers().CuStack())
    zones = {}
    for z in board.Zones():
        if not z.GetIsRuleArea() and z.GetNetname():
            zones.setdefault(z.GetNetname(), []).append(z)

    def on_segment(t, q, slack=2000):
        a, b = t.GetStart(), t.GetEnd()
        dx, dy = b.x - a.x, b.y - a.y
        n2 = dx * dx + dy * dy
        u = 0.0 if n2 == 0 else max(0.0, min(1.0, ((q.x - a.x) * dx + (q.y - a.y) * dy) / n2))
        ex, ey = a.x + u * dx - q.x, a.y + u * dy - q.y
        return ex * ex + ey * ey <= slack * slack
    pads = {}
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            pads.setdefault(pad.GetNetname(), []).append(pad)
    n_via = n_trk = n_cut = 0
    while True:
        tracks, vias, changed = {}, {}, False
        for t in board.GetTracks():
            (vias if _is_via(t) else tracks).setdefault(t.GetNetname(), []).append(t)
        dead = []
        for name, vs in vias.items():
            for v in vs:
                if v.m_Uuid.AsString() not in new or name in plane_nets:
                    continue
                q = v.GetPosition()
                sides = [any(t.GetLayer() == layer and on_segment(t, q) for t in tracks.get(name, []))
                         or any(pd.IsOnLayer(layer) and pd.HitTest(q) for pd in pads.get(name, []))
                         or any(z.IsOnLayer(layer) and z.Outline().Contains(q) for z in zones.get(name, []))
                         for layer in copper]
                if sum(sides) < 2:
                    dead.append(v)
        gone = set((v.GetNetname(), v.GetPosition().x, v.GetPosition().y) for v in dead)
        for name, ts in tracks.items():
            for t in ts:
                if t.m_Uuid.AsString() not in new:
                    continue
                for q in (t.GetStart(), t.GetEnd()):
                    if name in plane_nets and (name, q.x, q.y) not in gone and \
                            any(on_segment(t, v.GetPosition()) for v in vias.get(name, []) if v not in dead):
                        continue
                    held = any(pd.IsOnLayer(t.GetLayer()) and pd.HitTest(q) for pd in pads.get(name, [])) \
                        or any(v not in dead and (v.GetPosition().x - q.x) ** 2 + (v.GetPosition().y - q.y) ** 2 < 4e6
                               for v in vias.get(name, [])) \
                        or any(o is not t and o.GetLayer() == t.GetLayer() and on_segment(o, q) for o in ts)
                    if held:
                        continue
                    joins = [oq for o in ts if o is not t and o.GetLayer() == t.GetLayer()
                             for oq in (o.GetStart(), o.GetEnd())]
                    joins += [v.GetPosition() for v in vias.get(name, []) if v not in dead]
                    joins += [pd.GetPosition() for pd in pads.get(name, []) if pd.IsOnLayer(t.GetLayer())]
                    joins = [j for j in joins if on_segment(t, j) and (j.x - q.x) ** 2 + (j.y - q.y) ** 2 > 4e6]
                    far = t.GetEnd() if q == t.GetStart() else t.GetStart()
                    j = min(joins, key=lambda j: (j.x - q.x) ** 2 + (j.y - q.y) ** 2) if joins else far
                    if (j.x - far.x) ** 2 + (j.y - far.y) ** 2 > 4e6:
                        if q == t.GetStart():
                            t.SetStart(pcbnew.VECTOR2I(j.x, j.y))
                        else:
                            t.SetEnd(pcbnew.VECTOR2I(j.x, j.y))
                        n_cut += 1
                        changed = True
                    else:
                        dead.append(t)
                    break
        if not dead and not changed:
            break
        for item in dead:
            n_via += _is_via(item)
            n_trk += not _is_via(item)
            board.Remove(item)
    log("pruned: %d unused vias, %d dead-end track pieces, %d tracks cut back" % (n_via, n_trk, n_cut))
    return n_via, n_trk, n_cut


def route_board(board, gr, dru_path=None, budget=None, refine=True, polish=3, blocks=(), log=print, trace=False,
                rippable=(), order=(), floorplan=None, via_fallback=None, record=None):
    """Route a board in memory with the grid router, then prune. Returns a dict of results:
    failed (list of (net, where)), segments, vias, seconds, existing (tracks and vias kept as fixed
    copper), rippable (nets whose router copper was kept rippable), congestion, order.
    record: a path; the run is written there as a trace for the router's viewer (the board before and
    after routing included), through the router's own recorder."""
    rec = None
    if record:
        import gridrouter.recorder
        import gridrouter.kicad_trace
        rec = gridrouter.recorder.Recorder(record, producer="pcblib.py")
    try:
        d = Driver(board, gr, dru_path, blocks, log, trace, rippable, order, floorplan, via_fallback, rec)
        if rec is not None:
            gridrouter.kicad_trace.dump_board(rec, board, pcbnew, "placed", origin=(d.ox, d.oy))
        for n in d.notes:
            log("note: " + n)
        seconds = d.run(budget, refine, polish)
        if rec is not None:
            rec.routes()
        new = d.emit()
        pruned = prune(board, new, set(d.planes), log)
        if rec is not None:
            gridrouter.kicad_trace.dump_board(rec, board, pcbnew, "final", origin=(d.ox, d.oy))
    finally:
        if rec is not None:
            rec.close()
    segs = sum(1 for t in board.GetTracks() if not _is_via(t))
    vias = sum(1 for t in board.GetTracks() if _is_via(t))
    length = sum(TO(t.GetLength()) for t in board.GetTracks() if not _is_via(t))
    res = {"failed": list(d.r.failed), "segments": segs, "vias": vias, "length": length,
           "seconds": seconds, "existing": len(d.existing), "pruned": pruned, "nets": len(d.pads_of),
           "rippable": sorted(d.loadable), "kept": sorted(n for n in d.loadable if n in d.loaded),
           "congestion": d.congestion, "notes": list(d.notes)}
    log("board copper: %d track pieces (%.0f mm), %d vias, %d kept from before routing as fixed copper, router "
        "copper of %d nets kept rippable (%d not ripped); %.1f s"
        % (segs, length, vias, len(d.existing), len(res["rippable"]), len(res["kept"]), seconds))
    if record:
        log("trace written: %s (%d bytes)" % (record, os.path.getsize(record)))
    if d.r.failed:
        log("NOT ROUTED: " + "; ".join("%s at %s" % (f[0], f[1]) for f in d.r.failed))
    return res


# ---------------------------------------------------------------- silkscreen labels

def place_labels(board, refs=None, silk=SILK, silk_clearance=0.15, edge=0.4, log=print):
    """Reference designators on F.SilkS at the given size, each at the best free spot beside its part:
    touching it, clearly nearer to it than to any neighbour, off pads, other silk and other labels.
    A part with no such spot keeps its designator on F.Fab only. Only for generated boards: a
    hand-placed board's labels are the engineer's. Returns (placed refs, refs on F.Fab only)."""
    cw, chh, ct = silk
    poly = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(poly, False)
    ob = poly.BBox()
    BX0, BY0, BX1, BY1 = TO(ob.GetLeft()), TO(ob.GetTop()), TO(ob.GetRight()), TO(ob.GetBottom())
    every = dict((f.GetReference(), f) for f in board.GetFootprints())     # all parts are obstacles
    fps = dict((r, f) for r, f in every.items() if refs is None or r in refs)

    def bb(item, d=0.0):
        b = item.GetBoundingBox()
        return (TO(b.GetLeft()) - d, TO(b.GetTop()) - d, TO(b.GetRight()) + d, TO(b.GetBottom()) + d)

    def hit(a, b):
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    def gap(a, b):
        return math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))

    def on_board(box):
        """Every corner and edge middle of the box, grown by the edge clearance, inside the outline (a
        notch in the outline is off the board)."""
        x0, y0, x1, y1 = box[0] - edge, box[1] - edge, box[2] + edge, box[3] + edge
        pts = ((x0, y0), (x1, y0), (x0, y1), (x1, y1), ((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1),
               (x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2))
        return all(poly.Contains(pcbnew.VECTOR2I(MM(x), MM(y))) for x, y in pts)
    pads, silkb, body, size = [], [], {}, {}
    for ref, fp in sorted(every.items()):
        own = []
        for pad in fp.Pads():
            if pad.IsOnLayer(pcbnew.F_Cu):
                pads.append(bb(pad, silk_clearance + 0.05))
                own.append(bb(pad))
        for g in fp.GraphicalItems():
            if g.GetLayer() == pcbnew.F_SilkS:
                silkb.append(bb(g, 0.25))
            elif g.GetLayer() == pcbnew.F_Fab and g.Type() == pcbnew.PCB_SHAPE_T:
                own.append(bb(g))
        if not own:
            own = [bb(fp)]
        body[ref] = (min(b[0] for b in own), min(b[1] for b in own), max(b[2] for b in own), max(b[3] for b in own))
        if ref not in fps:
            if fp.Reference().IsVisible() and fp.Reference().GetLayer() == pcbnew.F_SilkS:
                silkb.append(bb(fp.Reference(), 0.25))          # a label already there, not placed here
            continue
        fp.Value().SetVisible(False)
        t = fp.Reference()
        t.SetLayer(pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(MM(cw), MM(chh)))
        t.SetTextThickness(MM(ct))
        t.SetKeepUpright(True)
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
        t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
        t.SetTextAngleDegrees(0)
        size[ref] = (len(ref) * cw * 0.95 + ct, chh + ct + 0.05)
    vias = [bb(t, silk_clearance) for t in board.GetTracks() if _is_via(t)]     # never under a label
    for item in board.GetDrawings():                    # board texts, logos and other silkscreen
        if item.GetLayer() == pcbnew.F_SilkS:
            silkb.append(bb(item, 0.25))
    for z in board.Zones():                             # rule areas (keep-outs) on the top side
        if z.GetIsRuleArea() and z.IsOnLayer(pcbnew.F_Cu):
            silkb.append(bb(z))
    area = lambda r: (body[r][2] - body[r][0]) * (body[r][3] - body[r][1])

    def attempt(order):
        placed, chosen, hidden = [], {}, []
        for ref in order:
            x0, y0, x1, y1 = body[ref]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            w, h = size[ref]
            cand = []
            slides = [k * 0.2 for k in range(-8, 9)]
            for g_ in LABEL_GAPS:
                for rot, tw, th in ((0, w, h), (90, h, w)):
                    base = 0.3 * (rot != 0) + 2.5 * (g_ - LABEL_GAPS[0])
                    for s_ in slides:
                        if abs(s_) <= max(0.0, (x1 - x0) / 2 + tw / 2 - 0.4):
                            cand += [(cx + s_, y0 - g_ - th / 2, rot, abs(s_) + base, g_),
                                     (cx + s_, y1 + g_ + th / 2, rot, abs(s_) + base + 0.05, g_)]
                        if abs(s_) <= max(0.0, (y1 - y0) / 2 + th / 2 - 0.4):
                            cand += [(x0 - g_ - tw / 2, cy + s_, rot, abs(s_) + base + 0.1, g_),
                                     (x1 + g_ + tw / 2, cy + s_, rot, abs(s_) + base + 0.15, g_)]
            if area(ref) > 30:
                for dx, dy in ((0, 0), (0, -1.5), (0, 1.5), (-3, 0), (3, 0)):
                    cand += [(cx + dx, cy + dy, 0, 9.0 + abs(dx) / 10, 0), (cx + dx, cy + dy, 90, 9.3 + abs(dx) / 10, 0)]
            best = None
            for tx, ty, rot, pref, g_ in cand:
                tw, th = (w, h) if rot == 0 else (h, w)
                box = (tx - tw / 2, ty - th / 2, tx + tw / 2, ty + th / 2)
                inside = pref >= 9.0
                if box[0] < BX0 + edge or box[1] < BY0 + edge or box[2] > BX1 - edge or box[3] > BY1 - edge:
                    continue
                if inside and not (x0 < box[0] and box[2] < x1 and y0 < box[1] and box[3] < y1):
                    continue
                if any(hit(box, o) for o in pads + silkb + placed + vias) or not on_board(box):
                    continue
                others = [gap(box, b) for r2, b in body.items() if r2 != ref] or [9.9]
                if not inside and min(others) < g_ + LABEL_FAR:
                    continue
                if inside and any(hit(box, b) for r2, b in body.items() if r2 != ref):
                    continue
                n_via = sum(hit(box, v) for v in vias)
                cost = pref + 1.5 * n_via - 0.1 * min(min(others), 1.5)
                if best is None or cost < best[0]:
                    best = (cost, tx, ty, rot, box)
            if best is None:
                hidden.append(ref)
            else:
                box = best[4]
                placed.append((box[0] - 0.35, box[1] - 0.2, box[2] + 0.35, box[3] + 0.2) if best[3] == 0 else
                              (box[0] - 0.2, box[1] - 0.35, box[2] + 0.2, box[3] + 0.35))
                chosen[ref] = best[1:]
        return chosen, hidden
    small = sorted(fps, key=lambda r: (area(r), hwcommon.ref_key(r)))
    key_parts = [r for r in small if r[0] in "UJ" or r.startswith("SW")]
    orders = [small, small[::-1], key_parts + [r for r in small if r not in key_parts]]
    for seed in (1, 2, 3):
        mixed = list(small)
        random.Random(seed).shuffle(mixed)
        orders.append(key_parts + [r for r in mixed if r not in key_parts])
    score = lambda res: len(res[0]) + sum(r in res[0] for r in key_parts)
    picked, hidden = max((attempt(o) for o in orders), key=score)
    for ref, fp in fps.items():
        t = fp.Reference()
        t.SetVisible(True)
        if ref not in picked:
            t.SetLayer(pcbnew.F_Fab)
            continue
        tx, ty, rot, box = picked[ref]
        t.SetTextAngleDegrees(rot)
        t.SetPosition(pcbnew.VECTOR2I(MM(tx), MM(ty)))
    log("silk labels: %.2f mm high, %d of %d placed; on F.Fab only: %s"
        % (chh, len(picked), len(fps), ", ".join(sorted(hidden, key=hwcommon.ref_key)) or "none"))
    return sorted(picked), sorted(hidden)


# ---------------------------------------------------------------- DRC

def run_drc(board_path, save=False, cli=None):
    """kicad-cli DRC as JSON with zones poured again; save=True writes the poured board back."""
    cli = cli or kicad_env.find_kicad_cli()
    if not cli:
        raise PcbError("kicad-cli not found; set KICAD_CLI (python3 kicad_env.py shows the search)")
    tmp = hwcommon.scratch_dir(board_path, "pcblib_drc-")
    try:
        report = os.path.join(tmp, "drc.json")
        cmd = [cli, "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "--refill-zones"]
        if save:
            cmd.append("--save-board")
        res = subprocess.run(cmd + ["-o", report, board_path], capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        if not os.path.isfile(report):
            raise PcbError("kicad-cli pcb drc wrote no report:\n" + res.stdout + res.stderr)
        with open(report, encoding="utf-8") as f:
            return json.load(f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def drc_problems(report, expected, accepted=()):
    """(problems, expected notes found). The clean-report test: every violation not accepted one by one
    in design/drc-accepted.csv (accepted: its rows, from hwcommon.drc_accepted; the one key function in
    hwcommon), every unconnected item, every schematic parity item not matched by an expected note
    (text, item, DC-), every accepted row that matches nothing any more, and every expected note that is
    no longer reported."""
    found, other, hits = [], [], []
    for v in report.get("schematic_parity", []):
        items = [i.get("description", "") for i in v.get("items", [])]
        hit = [e for e in expected if e[0] in v.get("description", "") and e[1] in items]
        hits += hit
        (found if hit else other).append(v)
    violations = report.get("violations", [])
    gone = []
    if accepted:
        _, violations, gone = hwcommon.split_accepted(violations, list(accepted))
    extra = [{"severity": "error", "type": "accepted_item_gone",
              "description": "design/drc-accepted.csv: no longer found: %s (%s); remove its row"
                             % (hwcommon.describe_row(r), r.get("decision", ""))} for r in gone]
    extra += [{"severity": "error", "type": "expected_note_gone",
               "description": 'expected DRC note "%s" on %s (%s) is no longer reported; remove its line' % e}
              for e in hwcommon.expected_missing(expected, hits)]
    return violations + report.get("unconnected_items", []) + other + extra, found


def accepted_items(design):
    """Rows of design/drc-accepted.csv (none with no file); a row that cannot be used stops here."""
    if not design or not os.path.isdir(design):
        return []
    rows, problems = hwcommon.drc_accepted(design)
    if problems:
        raise PcbError("; ".join(problems))
    return rows


def describe(v):
    where = "; ".join(i.get("description", "")[:60] for i in v.get("items", []))
    return "%s %s: %s%s" % (v.get("severity", ""), v.get("type", ""), v.get("description", ""),
                            " (%s)" % where if where else "")


def board_owner(board_path, design_dir=None):
    """("script", writer) when design/ownership.csv records the file (the board, or any design file) as
    script-owned with the hash on disk; else ("hand", reason). A file with no record is hand-owned."""
    design = design_dir or hwcommon.design_dir_for(board_path)
    path = os.path.join(design, "ownership.csv")
    if not os.path.isfile(path):
        return "hand", "no design/ownership.csv"
    rel = os.path.relpath(os.path.abspath(board_path), os.path.dirname(os.path.abspath(design))).replace(os.sep, "/")
    for r in hwcommon.read_table(path):
        if r["path"] == rel:
            if r["owner"] != "script":
                return "hand", "recorded as hand-owned"
            if r["hash"] != hwcommon.sha256_file(board_path):
                return "hand", "changed since the last script write"
            return "script", r["writer"]
    return "hand", "no ownership record"


OWN_BUILD = "(own build)"       # the writer build.py --adopt --reproduce records for a project's own build


def in_place_refusal(board_path, design_dir=None):
    """None when DRC may save this board in place and write its project and rule files again from the
    tables; else the reason it runs on a copy. In place needs the board, and the .kicad_pro and .kicad_dru
    beside it, all recorded as written by a skill generator, never by the project's own build or by hand."""
    stem = os.path.splitext(board_path)[0]
    for path in (board_path, stem + ".kicad_pro", stem + ".kicad_dru"):
        if path != board_path and not os.path.isfile(path):
            continue
        owner, why = board_owner(path, design_dir)
        name = os.path.basename(path)
        if owner != "script":
            return "%s: %s" % (name, why)
        if why.endswith(OWN_BUILD):
            return "%s: written by the project's own build (%s), not by a skill generator" % (name, why)
    return None


def _ignore(folder, names):
    import fnmatch
    return [n for n in names if any(fnmatch.fnmatch(n, p) for p in SKIP_COPY)]


def copy_project(board_path, dest):
    """Copy the folder holding the board (and its sub-folders: sheets, libraries) into dest, which must
    not exist yet or be empty. Lock files, backups and autosaves are left out. When the board sits in
    the project root, the skills' own folders (design/, scripts/, datasheets/, docs/, firmware/) and
    hidden folders are left out too. Returns the copied board."""
    src = os.path.dirname(os.path.abspath(board_path))
    dest = os.path.abspath(dest)
    if dest == src or dest.startswith(src + os.sep):
        raise PcbError("the copy must go outside the project folder %s" % src)
    if os.path.isdir(dest) and os.listdir(dest):
        raise PcbError("%s is not empty; give a new or empty folder" % dest)
    if os.path.isdir(dest):
        os.rmdir(dest)
    is_root = os.path.isdir(os.path.join(src, "design"))

    def ignore(folder, names):
        out = _ignore(folder, names)
        if is_root and os.path.abspath(folder) == src:
            out += [n for n in names if (n in hwcommon.LAYOUT_FOLDERS or n.startswith("."))
                    and os.path.isdir(os.path.join(folder, n))]
        return out
    shutil.copytree(src, dest, ignore=ignore)
    return os.path.join(dest, os.path.basename(board_path))


def project_tables(board_path, design_dir=None):
    """The design/ folder of a project laid out as references/repository.md says, when it holds the
    tables project_settings.py reads; else None."""
    design = design_dir or hwcommon.design_dir_for(board_path)
    if os.path.isfile(os.path.join(design, "fab-capabilities.csv")) and \
            os.path.isfile(os.path.join(design, "constraints.csv")):
        return design
    return None


def rewrite_project(board_path, design_dir):
    """KiCad rewrites the project file when it saves a board: write it (and the rule file) again."""
    return project_settings.write_project(os.path.splitext(board_path)[0] + ".kicad_pro", design_dir)


def drc(board_path, design_dir=None, copy_dir=None, log=print):
    """DRC with re-pour: in place on a script-owned board (then the project files are written again),
    on a copy otherwise. Returns (problems, expected found, report, path checked, where)."""
    owner, why = board_owner(board_path, design_dir)
    refusal = in_place_refusal(board_path, design_dir)
    design = design_dir or hwcommon.design_dir_for(board_path)
    expected, errors = hwcommon.expected_drc_notes(design) if os.path.isdir(design) else ([], [])
    if errors:
        raise PcbError("; ".join(errors))
    accepted = accepted_items(design)
    if refusal is None:
        tables = project_tables(board_path, design_dir)
        if tables:
            project_settings.load_tables(tables)    # unreadable tables stop here, before anything is written
        report = run_drc(board_path, save=True)
        if tables:
            rewrite_project(board_path, tables)
        where = "in place (script-owned, writer %s); zones poured again and saved" % why
        checked = board_path
    else:
        before = hwcommon.sha256_file(board_path)
        tmp = None
        if copy_dir is None:
            # in .hwtmp/ at the project root; a board kept in the project root itself must be copied outside
            # the project, so only then a system temporary folder
            tmp = hwcommon.scratch_dir(board_path, "pcblib_copy-")
            if os.path.abspath(tmp).startswith(os.path.dirname(os.path.abspath(board_path)) + os.sep):
                shutil.rmtree(tmp, ignore_errors=True)
                tmp = tempfile.mkdtemp()
            copy_dir = os.path.join(tmp, "copy")
        try:
            checked = copy_project(board_path, copy_dir)
            report = run_drc(checked, save=True)
        finally:
            if tmp:
                shutil.rmtree(tmp, ignore_errors=True)
                checked = None
        if hwcommon.sha256_file(board_path) != before:
            raise PcbError("the board changed during DRC on a copy; it must not. Stop and report this.")
        where = "on a copy (%s); zones poured again in the copy%s" % (
            refusal, "" if checked is None else ", kept in " + copy_dir)
    problems, found = drc_problems(report, expected, accepted)
    log("DRC %s: %d violations, %d unconnected, %d parity items (%d expected)"
        % (where, len(report.get("violations", [])), len(report.get("unconnected_items", [])),
           len(report.get("schematic_parity", [])), len(found)))
    for v in problems:
        log("    " + describe(v))
    return problems, found, report, checked, where


# ---------------------------------------------------------------- a generated board

def stackup_from_table(design_dir):
    """(layers, mask, board thickness) for patch_stackup from design/stackup.csv, or None with no file.
    Rows top to bottom: kind board (the ordered thickness), copper, prepreg, core, mask. Dielectric rows
    in a row with the same layer name are the sub-layers of one dielectric (two plies of one prepreg).
    The mask rows give (thickness, dk) for both sides."""
    path = os.path.join(design_dir, "stackup.csv") if design_dir else ""
    if not path or not os.path.isfile(path):
        return None
    layers, mask, thick = [], None, None
    for row in hwcommon.read_table(path):
        where = "design/stackup.csv line %s" % row.get("_line", "?")
        kind = row["kind"].strip()
        t = hwcommon.num(row["thickness_mm"], None)
        if t is None:
            raise PcbError("%s: thickness_mm %r is not a number" % (where, row["thickness_mm"]))
        dk = hwcommon.num(row.get("dk", ""), None)
        if kind == "board":
            thick = t
        elif kind == "copper":
            layers.append((row["layer"].strip(), t))
        elif kind == "mask":
            mask = (t, dk if dk is not None else 3.3)
        elif kind in ("prepreg", "core"):
            if dk is None:
                raise PcbError("%s: a %s row needs its dk" % (where, kind))
            sub = (row.get("material", "").strip() or "FR4", t, dk, 0.02)
            if layers and isinstance(layers[-1], tuple) and len(layers[-1]) == 3 and layers[-1][2] == row["layer"].strip():
                layers[-1][1].append(sub)
            else:
                layers.append((kind, [sub], row["layer"].strip()))
        else:
            raise PcbError("%s: kind %r is none of board, copper, prepreg, core, mask" % (where, kind))
    return layers, mask, thick


def patch_stackup(path, layers, finish="HAL lead-free", mask=(0.01, 3.3)):
    """Write a stack-up into a saved board file. layers, top to bottom: ("F.Cu", thickness) for copper;
    ("prepreg"|"core", thickness, epsilon_r) for a dielectric of FR4; or ("prepreg"|"core", [(material,
    thickness, epsilon_r, loss_tangent), ...][, name]) for a dielectric with its material and sub-layers
    (stackup_from_table gives this form). mask: (thickness, epsilon_r) of both mask layers."""
    with open(path, encoding="utf-8") as f:
        s = f.read()
    m_text = '\t\t\t\t(thickness %s)\n\t\t\t\t(epsilon_r %s)\n\t\t\t)' % (_fmt_mm(mask[0]), _fmt_mm(mask[1]))
    lay = ['\t\t(stackup',
           '\t\t\t(layer "F.SilkS"\n\t\t\t\t(type "Top Silk Screen")\n\t\t\t)',
           '\t\t\t(layer "F.Paste"\n\t\t\t\t(type "Top Solder Paste")\n\t\t\t)',
           '\t\t\t(layer "F.Mask"\n\t\t\t\t(type "Top Solder Mask")\n' + m_text]
    d = 0
    for item in layers:
        if len(item) == 2 and not isinstance(item[1], list):
            lay.append('\t\t\t(layer "%s"\n\t\t\t\t(type "copper")\n\t\t\t\t(thickness %s)\n\t\t\t)'
                       % (item[0], _fmt_mm(item[1])))
            continue
        d += 1
        subs = item[1] if isinstance(item[1], list) else [("FR4", item[1], item[2], 0.02)]
        body = "\t\t\t\taddsublayer\n".join(
            '\t\t\t\t(thickness %s)\n\t\t\t\t(material "%s")\n\t\t\t\t(epsilon_r %s)\n\t\t\t\t(loss_tangent %s)\n'
            % (_fmt_mm(t), m, _fmt_mm(er), _fmt_mm(lt)) for m, t, er, lt in subs)
        lay.append('\t\t\t(layer "dielectric %d"\n\t\t\t\t(type "%s")\n%s\t\t\t)'
                   % (d, "core" if item[0] == "core" else "prepreg", body))
    lay += ['\t\t\t(layer "B.Mask"\n\t\t\t\t(type "Bottom Solder Mask")\n' + m_text,
            '\t\t\t(layer "B.Paste"\n\t\t\t\t(type "Bottom Solder Paste")\n\t\t\t)',
            '\t\t\t(layer "B.SilkS"\n\t\t\t\t(type "Bottom Silk Screen")\n\t\t\t)',
            '\t\t\t(copper_finish "%s")\n\t\t\t(dielectric_constraints no)\n\t\t)' % finish]
    block = "\n".join(lay) + "\n"
    if "(stackup" in s:
        a = s.index("(stackup")
        depth, i = 0, a
        while True:
            depth += s[i] == "("
            depth -= s[i] == ")"
            i += 1
            if depth == 0:
                break
        a = s.rfind("\n", 0, a) + 1
        s = s[:a] + block + s[i:].lstrip("\n")
    else:
        m = re.search(r"\n\t\(setup\n", s)
        if not m:
            raise PcbError("no (setup ...) in the board file")
        s = s[:m.end()] + block + s[m.end():]
    hwcommon.write_text(path, s)


class GenBoard:
    """A board built by a project's gen_pcb.py. Typical use:

        b = pcblib.GenBoard(sys.argv[2], sys.argv[1], seed=1)       # netlist, board
        b.outline(0, 0, 40, 30)
        b.place_table({"U1": (10, 10, 0), "C1": (14, 10, 90), ...})  # every part, by block
        b.zone("GND", "B.Cu", [(0.5, 0.5), (39.5, 0.5), (39.5, 29.5), (0.5, 29.5)])
        b.route()
        sys.exit(b.finish())        # labels, save, stack-up, DRC in place; exit code as pcblib's

    Positions are mm from the outline's top-left corner (the origin given), rounded to the nanometre.
    The project and rule files come from design/ through project_settings.py (before placement, after
    saving and after DRC). Missing 3D models and unrouted connections are violations; --waive DC-nnn
    on the command line lets the board be written anyway, and the waiver is printed.

    More, each a method:
        outline_poly(points)            a polygon outline (notches, cut corners), checked closed, its area said
        rule_area(name, points, ...)    a named keep-out of any polygon, with separate switches, drawn on a
                                        drawing layer too (keepout() is the rectangle form)
        zone(..., islands, connection, solid_pads, holes)   pour settings; holes cut by boolean subtraction
        place_by_edge(ref, edge, distance, along)   a part placed by its body edge from the outline
        park(blocks)                    every part not placed, in rows below the board by block, for hand placement
        review_layers()                 the floor plan (design/floorplan.csv) on User.1 "Zones" and User.2 "Channels"
        fixed_copper(rows)              copper laid from a table before routing: kept as it is, never pruned
        routed_copper(rows)             router copper read back: laid before routing, rippable
        apply_readback(path)            a hand-edited board carried in (pcblib.py readback writes the file)
        silk_text(...), silk_logo(...)  board texts (font checked, bold before thickness, back mirrored), a logo
                                        from a library footprint's silkscreen
    model_standins: {footprint name: (model path, reason)}, a stock model of the same outline for a
    footprint whose own model file is missing (named in the report)."""

    def __init__(self, board_path, netlist, design_dir=None, seed=1, copper_layers=2, origin=(100.0, 100.0),
                 title=None, revision=None, date=None, log=print, model_standins=None):
        self.log = log
        self.path = os.path.abspath(board_path)
        self.hw = os.path.dirname(self.path)
        self.design = design_dir or hwcommon.design_dir_for(self.path)
        self.ox, self.oy = origin
        self.problems, self.notes = [], []
        self.ps = project_settings
        caps, self.netclasses, self.dru_rules, _ = project_settings.load_tables(self.design)
        self.caps = caps
        self.model_standins = dict(model_standins or {})
        self.floorplan = read_floorplan(self.design)
        self.stackup = stackup_from_table(self.design)
        self.fixed, self.rippable = set(), set()        # UUIDs of fixed and of rippable copper
        self.routed = False
        self.fonts, self.label_refs_kept = set(), set()
        self.notes += rewrite_project(self.path, self.design)
        pcbnew.KIID.SeedGenerator(seed)         # same input, same UUIDs, same bytes
        if os.path.exists(self.path):
            os.remove(self.path)
        self.board = b = pcbnew.NewBoard(self.path)
        b.SetCopperLayerCount(copper_layers)
        tb = b.GetTitleBlock()
        for setter, v in ((tb.SetTitle, title), (tb.SetRevision, revision), (tb.SetDate, date)):
            if v:
                setter(v)
        self._rules()
        self.comps, self.nets, self.paths = read_netlist(netlist)
        self.netinfo = {}
        for name in sorted(self.nets):
            ni = pcbnew.NETINFO_ITEM(b, name)
            b.Add(ni)
            self.netinfo[name] = ni
        self.padnet = dict(((ref, pin), name) for name, nodes in self.nets.items() for ref, pin, _, _ in nodes)
        self.fps = {}
        self.blocks = []
        self._check_names()

    def _check_names(self):
        """Every net a dru: row of constraints.csv names (with no wildcard) is in the netlist: a rule with
        a name that matches nothing is never applied (a labelled net starts with "/")."""
        rows = [(", ".join(r["ids"]), r["objects"]) for r in self.dru_rules.values()]
        rows += [(", ".join(c["ids"]), sorted(c["patterns"])) for n, c in self.netclasses.items()]
        for ids, objects in rows:
            for net in project_settings.plain_nets(objects):
                if net not in self.nets:
                    hint = " (the netlist has /%s)" % net if "/" + net in self.nets else ""
                    self.problems.append("constraints.csv %s: net %s is not in the netlist%s; its rule would "
                                         "match nothing" % (ids, net, hint))

    def _rules(self):
        """Board minimums and net classes in memory, the same values project_settings.py writes."""
        ds = self.board.GetDesignSettings()
        c = self.caps
        for item, attr in (("min_clearance", "m_MinClearance"), ("min_track", "m_TrackMinWidth"),
                           ("min_via_diameter", "m_ViasMinSize"), ("via_annular", "m_ViasMinAnnularWidth"),
                           ("min_via_drill", "m_MinThroughDrill"), ("min_hole_to_hole", "m_HoleToHoleMin"),
                           ("via_hole_clearance", "m_HoleClearance"), ("edge_clearance", "m_CopperEdgeClearance")):
            if item in c:
                setattr(ds, attr, MM(c[item]))
        for item, attr in (("mask_web", "m_SolderMaskMinWidth"), ("mask_to_copper", "m_SolderMaskToCopperClearance")):
            if item in c and hasattr(ds, attr):
                setattr(ds, attr, MM(c[item]))
        if self.stackup and self.stackup[2]:
            ds.SetBoardThickness(MM(self.stackup[2]))       # the ordered thickness, design/stackup.csv
        ns = ds.m_NetSettings

        def fill(nc, name):
            v = self.ps.class_values(self.netclasses, name)
            nc.SetClearance(MM(v["clearance"]))
            nc.SetTrackWidth(MM(v["track_width"]))
            nc.SetViaDiameter(MM(v["via_diameter"]))
            nc.SetViaDrill(MM(v["via_drill"]))
        fill(ns.GetDefaultNetclass(), "Default")
        for name in sorted(c for c in self.netclasses if c != "Default"):
            nc = pcbnew.NETCLASS(name)
            fill(nc, name)
            ns.SetNetclass(name, nc)
            for p in sorted(self.netclasses[name]["patterns"]):
                ns.SetNetclassPatternAssignment(p, name)

    def pt(self, x, y):
        return pcbnew.VECTOR2I(MM(self.ox + x), MM(self.oy + y))

    def outline(self, x, y, w, h):
        s = pcbnew.PCB_SHAPE(self.board)
        s.SetShape(pcbnew.SHAPE_T_RECT)
        s.SetStart(self.pt(x, y))
        s.SetEnd(self.pt(x + w, y + h))
        s.SetLayer(pcbnew.Edge_Cuts)
        s.SetWidth(MM(0.1))
        self.board.Add(s)

    def xy(self, x, y, frame="origin"):
        """A point in mm: from the origin given (frame "origin"), or KiCad board coordinates ("board")."""
        return pcbnew.VECTOR2I(MM(x), MM(y)) if frame == "board" else self.pt(x, y)

    def place(self, ref, x, y, rot=0, back=False, frame="origin"):
        """Place one part from the netlist, with its fields and its not-fitted and BOM marks; checks its 3D
        model (a violation if missing)."""
        c = self.comps.get(ref)
        if c is None:
            raise PcbError("%s is not in the netlist" % ref)
        if ref in self.fps:
            raise PcbError("%s is placed twice" % ref)
        path, where = hwcommon.resolve_footprint(c["footprint"], self.hw)
        if not path:
            raise PcbError("%s: footprint %s not found (%s)" % (ref, c["footprint"], where))
        lib, name = c["footprint"].split(":", 1)
        fp = pcbnew.FootprintLoad(os.path.dirname(path), name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        for k, v in sorted(c["fields"].items()):
            if k in ("Footprint", "Reference", "Value"):
                continue
            fp.SetField(k, v)
            fp.GetField(k).SetVisible(False)
        if c.get("datasheet"):
            fp.SetField("Datasheet", c["datasheet"])
        props = c.get("properties", {})         # the schematic's marks, carried to the board
        fp.SetDNP("dnp" in props)
        fp.SetExcludedFromBOM("exclude_from_bom" in props)
        if "exclude_from_pos_files" in props:
            fp.SetExcludedFromPosFiles(True)
        fp.SetPath(pcbnew.KIID_PATH(self.paths[ref]))
        self.board.Add(fp)
        if back and frame == "board":           # a read-back part: flipped first, then its own position and angle
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
            fp.SetPosition(self.xy(x, y, frame))
            fp.SetOrientationDegrees(rot)
        else:
            fp.SetPosition(self.xy(x, y, frame))
            fp.SetOrientationDegrees(rot)
            if back:
                fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
        for pad in fp.Pads():
            n = self.padnet.get((ref, pad.GetNumber()))
            if n:
                pad.SetNet(self.netinfo[n])
        self.check_models(fp)
        self.fps[ref] = fp
        return fp

    def check_models(self, fp):
        """Every 3D model file of the footprint exists. A missing one is replaced by its stand-in from
        model_standins (a stock model of the same outline, named in the notes), else it is a violation."""
        ref = fp.GetReference()
        name = str(fp.GetFPID().GetLibItemName())
        models = list(fp.Models())
        if not models:
            self.problems.append("%s: footprint has no 3D model (BD-23)" % ref)

        def found(filename):
            p, ok = hwcommon.resolve_model(filename, self.hw)
            return ok or any(os.path.isfile(os.path.splitext(p)[0] + e) for e in (".step", ".stp", ".wrl"))
        for m in models:
            if found(m.m_Filename):
                continue
            stand = self.model_standins.get(name)
            if stand and found(stand[0]):
                self.notes.append("%s: 3D model %s missing; stand-in %s (%s)" % (ref, m.m_Filename, stand[0], stand[1]))
                m.m_Filename = stand[0]
                continue
            self.problems.append("%s: 3D model file missing: %s (BD-23)%s" % (
                ref, m.m_Filename, "; its stand-in %s is missing too" % stand[0] if stand else ""))

    def place_table(self, table):
        """{ref: (x, y, rotation) or (x, y, rotation, "back")}; every part in the netlist must be in it."""
        missing = sorted(set(self.comps) - set(table), key=hwcommon.ref_key)
        extra = sorted(set(table) - set(self.comps), key=hwcommon.ref_key)
        if missing or extra:
            raise PcbError("placement table: no position for %s; not in the netlist: %s"
                           % (", ".join(missing) or "none", ", ".join(extra) or "none"))
        for ref in sorted(table, key=hwcommon.ref_key):
            v = table[ref]
            self.place(ref, v[0], v[1], v[2] if len(v) > 2 else 0, len(v) > 3 and v[3] == "back")

    def _poly(self, pts, frame="origin"):
        s = pcbnew.SHAPE_POLY_SET()
        s.NewOutline()
        for x, y in pts:
            p = self.xy(x, y, frame)
            s.Append(p.x, p.y)
        return s

    def outline_poly(self, pts, frame="origin", width=0.1):
        """A closed polygon outline on Edge.Cuts (notches, cut-away corners). Checked: KiCad reads one
        closed outline of the same area; else a violation."""
        for a, b in zip(pts, list(pts[1:]) + [pts[0]]):
            s = pcbnew.PCB_SHAPE(self.board)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(self.xy(a[0], a[1], frame))
            s.SetEnd(self.xy(b[0], b[1], frame))
            s.SetLayer(pcbnew.Edge_Cuts)
            s.SetWidth(MM(width))
            self.board.Add(s)
        want = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, list(pts[1:]) + [pts[0]]))) / 2
        poly = pcbnew.SHAPE_POLY_SET()
        ok = self.board.GetBoardPolygonOutlines(poly, False)
        got = poly.Area() / 1e12 if ok else 0.0
        if not ok or poly.OutlineCount() != 1 or abs(got - want) > 1e-3 * max(want, 1.0):
            self.problems.append("outline: KiCad reads %d closed outlines of %.3f mm2; the points give one of %.3f mm2"
                                 % (poly.OutlineCount() if ok else 0, got, want))
        else:
            self.log("outline: one closed polygon of %d corners, %.3f mm2" % (len(pts), got))

    def rule_area(self, name, pts, layers=("F.Cu", "B.Cu"), tracks=True, vias=True, pads=False, fills=True,
                  footprints=False, frame="origin", drawing="Dwgs.User"):
        """A named rule area (keep-out) of any polygon, with a switch for each kind of item. Its outline
        is drawn on the drawing layer too (None: not drawn), so it shows in plots and reviews; the name is
        what board_check.py's zone:<name> finds."""
        z = pcbnew.ZONE(self.board)
        z.SetIsRuleArea(True)
        ls = pcbnew.LSET()
        for l in layers:
            ls.AddLayer(self.board.GetLayerID(l))
        z.SetLayerSet(ls)
        z.SetDoNotAllowTracks(tracks)
        z.SetDoNotAllowVias(vias)
        z.SetDoNotAllowPads(pads)
        z.SetDoNotAllowFootprints(footprints)
        z.SetDoNotAllowZoneFills(fills)
        if name:
            z.SetZoneName(name)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in pts:
            p = self.xy(x, y, frame)
            ol.Append(p.x, p.y)
        self.board.Add(z)
        if drawing:
            self._lines(self.board.GetLayerID(drawing), list(pts) + [pts[0]], 0.1, frame)
            if name:
                x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
                self._text(self.board.GetLayerID(drawing), name, x0 + 0.2, y0 + 0.5, 0.6, frame)
        return z

    def keepout(self, x0, y0, x1, y1, layers=("F.Cu", "B.Cu"), tracks=True, vias=True, pads=False, fills=True,
                name="", drawing=None):
        """A rectangular rule area (see rule_area)."""
        return self.rule_area(name, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), layers, tracks, vias, pads, fills,
                              drawing=drawing)

    ISLANDS = {"always": "ISLAND_REMOVAL_MODE_ALWAYS", "never": "ISLAND_REMOVAL_MODE_NEVER",
               "area": "ISLAND_REMOVAL_MODE_AREA"}
    CONNECTIONS = {"thermal": "ZONE_CONNECTION_THERMAL", "solid": "ZONE_CONNECTION_FULL",
                   "none": "ZONE_CONNECTION_NONE"}

    def zone(self, net, layer, pts, clearance=None, min_width=0.25, priority=0, name="", islands=None,
             island_area=None, connection=None, solid_pads=(), holes=(), thermal_gap=None, spoke_width=None,
             frame="origin"):
        """A copper zone. islands: "always", "never" or "area" (with island_area in mm2); connection of pads:
        "thermal", "solid" or "none"; solid_pads: pads ("U1.9") joined solid where a datasheet asks for full
        contact (the parts must be placed first); holes: polygons cut out by boolean subtraction (a hole
        drawn as part of the outline can cross it and pour almost nothing). Overlapping zones on one layer
        with the same priority are a violation."""
        z = pcbnew.ZONE(self.board)
        lid = self.board.GetLayerID(layer)
        z.SetLayer(lid)
        z.SetNet(self.netinfo[net])
        poly = z.Outline()          # the zone's own polygon (SetOutline would keep a pointer Python frees)
        poly.NewOutline()
        for x, y in pts:
            p = self.xy(x, y, frame)
            poly.Append(p.x, p.y)
        for h in holes:
            poly.BooleanSubtract(self._poly(h, frame))
        z.SetMinThickness(MM(min_width))
        if clearance is not None:
            z.SetLocalClearance(MM(clearance))
        z.SetAssignedPriority(priority)
        if islands:
            z.SetIslandRemovalMode(getattr(pcbnew, self.ISLANDS[islands]))
            if island_area is not None:
                z.SetMinIslandArea(int(round(island_area * 1e12)))
        if connection:
            z.SetPadConnection(getattr(pcbnew, self.CONNECTIONS[connection]))
        if thermal_gap is not None:
            z.SetThermalReliefGap(MM(thermal_gap))
        if spoke_width is not None:
            z.SetThermalReliefSpokeWidth(MM(spoke_width))
        if name:
            z.SetZoneName(name)
        for label in solid_pads:
            ref, _, num = label.partition(".")
            pads = [p for p in self.fps[ref].Pads() if p.GetNumber() == num] if ref in self.fps else []
            if not pads:
                raise PcbError("zone %s: pad %s is not on the board (place the part first)" % (name or net, label))
            for p in pads:
                p.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
        for other in self.board.Zones():
            if not other.GetIsRuleArea() and other.IsOnLayer(lid) and other.GetAssignedPriority() == priority \
                    and other.GetNetname() != net and other.Outline().Collide(poly.Outline(0)):
                self.problems.append("zones %s and %s overlap on %s with the same priority %d; give them distinct "
                                     "priorities" % (other.GetZoneName() or other.GetNetname(), name or net, layer,
                                                     priority))
        self.board.Add(z)
        return z

    # -- drawing helpers
    def _lines(self, layer, pts, width, frame="origin"):
        for a, b in zip(pts, pts[1:]):
            s = pcbnew.PCB_SHAPE(self.board)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(self.xy(a[0], a[1], frame))
            s.SetEnd(self.xy(b[0], b[1], frame))
            s.SetLayer(layer)
            s.SetWidth(MM(width))
            self.board.Add(s)

    def _text(self, layer, text, x, y, h, frame="origin"):
        t = pcbnew.PCB_TEXT(self.board)
        t.SetText(text)
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(MM(h), MM(h)))
        t.SetTextThickness(MM(h * 0.12))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        t.SetPosition(self.xy(x, y, frame))
        self.board.Add(t)
        return t

    def review_layers(self):
        """The floor plan of design/floorplan.csv drawn for the engineer's review: zones and keep-outs
        (outline and name) on User.1, named "Zones"; channels (a 0.3 mm line and "name (layer, order n)")
        on User.2, named "Channels". A picture of the plan, not rules. Board coordinates, as the table."""
        fp = self.floorplan
        if not fp["rows"]:
            self.log("review layers: no design/floorplan.csv; nothing drawn")
            return 0
        b = self.board
        b.SetLayerName(pcbnew.User_1, "Zones")
        b.SetLayerName(pcbnew.User_2, "Channels")
        ls = b.GetEnabledLayers()
        ls.AddLayer(pcbnew.User_1)
        ls.AddLayer(pcbnew.User_2)
        b.SetEnabledLayers(ls)
        vis = b.GetVisibleLayers()
        vis.AddLayer(pcbnew.User_1)
        vis.AddLayer(pcbnew.User_2)
        b.SetVisibleLayers(vis)
        for row in fp["rows"]:
            pts, kind, name = row["points"], row.get("kind", ""), row.get("name", "")
            if kind == "channel":
                order = row.get("order", "").strip()
                what = ", ".join(x for x in (row.get("layer", "").strip(), "order %s" % order if order else "") if x)
                self._lines(pcbnew.User_2, pts, 0.3, "board")
                self._text(pcbnew.User_2, "%s (%s)" % (name, what) if what else name, pts[0][0], pts[0][1] - 0.4,
                           0.4, "board")
            else:
                self._lines(pcbnew.User_1, list(pts) + [pts[0]], 0.1, "board")
                x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
                self._text(pcbnew.User_1, name + (" (keep-out)" if kind == "keepout" else ""), x0 + 0.3, y0 + 0.6,
                           0.6, "board")
        self.log("review layers: %d zones, %d keep-outs on User.1 (Zones), %d channels on User.2 (Channels)"
                 % (len(fp["zones"]), len(fp["keepouts"]), len(fp["channels"])))
        return len(fp["rows"])

    # -- placement helpers
    def _body_box(self, fp):
        """The part's body box (x0, y0, x1, y1) in board mm: its fabrication drawing, else its courtyard,
        else its bounding box. Returns (box, what)."""
        side = fp.IsFlipped()
        for layer, what in ((pcbnew.B_Fab if side else pcbnew.F_Fab, "fabrication drawing"),
                            (pcbnew.B_CrtYd if side else pcbnew.F_CrtYd, "courtyard")):
            items = [g for g in fp.GraphicalItems() if g.GetLayer() == layer and g.GetClass() == "PCB_SHAPE"]
            if items:
                bb = items[0].GetBoundingBox()
                for g in items[1:]:
                    bb.Merge(g.GetBoundingBox())
                w = max(g.GetWidth() for g in items) / 2.0      # the drawing's line centre, not its edge
                return (TO(bb.GetLeft() + w), TO(bb.GetTop() + w), TO(bb.GetRight() - w), TO(bb.GetBottom() - w)), what
        bb = fp.GetBoundingBox(False)
        return (TO(bb.GetLeft()), TO(bb.GetTop()), TO(bb.GetRight()), TO(bb.GetBottom())), "bounding box"

    def _edges(self, what):
        """The box (x0, y0, x1, y1) in board mm of the drawing on Edge.Cuts."""
        bb = None
        for d in self.board.GetDrawings():
            if d.GetLayer() == pcbnew.Edge_Cuts:
                if bb is None:
                    bb = d.GetBoundingBox()
                else:
                    bb.Merge(d.GetBoundingBox())
        if bb is None:
            raise PcbError("%s: draw the outline first" % what)
        w = MM(0.05)        # the outline's line centre, not its edge
        return TO(bb.GetLeft() + w), TO(bb.GetTop() + w), TO(bb.GetRight() - w), TO(bb.GetBottom() - w)

    def place_by_edge(self, ref, edge, distance, along, rot=0, back=False, align="centre"):
        """Place a part by its body: the body edge facing the board edge ("left", "right", "top" or
        "bottom" of the outline) at distance mm inside it (negative: overhanging), and along the edge at
        `along` mm from the origin given (align "centre", "start" or "end" of the body). The body is the
        fabrication drawing, else the courtyard, else the bounding box; the log says which."""
        ex0, ey0, ex1, ey1 = self._edges("place_by_edge %s" % ref)
        fp = self.place(ref, 0, 0, rot, back)
        (x0, y0, x1, y1), what = self._body_box(fp)
        px, py = TO(fp.GetPosition().x), TO(fp.GetPosition().y)
        if edge in ("left", "right"):
            dx = ex0 + distance - x0 if edge == "left" else ex1 - distance - x1
            a = self.oy + along
            dy = {"centre": a - (y0 + y1) / 2, "start": a - y0, "end": a - y1}[align]
        elif edge in ("top", "bottom"):
            dy = ey0 + distance - y0 if edge == "top" else ey1 - distance - y1
            a = self.ox + along
            dx = {"centre": a - (x0 + x1) / 2, "start": a - x0, "end": a - x1}[align]
        else:
            raise PcbError("place_by_edge %s: edge %r is none of left, right, top, bottom" % (ref, edge))
        fp.SetPosition(pcbnew.VECTOR2I(MM(round(px + dx, 6)), MM(round(py + dy, 6))))
        self.log("%s placed by its %s: %.3f mm from the %s edge, at %.4f %.4f"
                 % (ref, what, distance, edge, px + dx - self.ox, py + dy - self.oy))
        return fp

    def _module_blocks(self):
        """{module: (first, last)} from the ref_block column of design/modules.csv; {} with no table."""
        path = os.path.join(self.design, "modules.csv")
        out = {}
        if not os.path.isfile(path):
            return out
        for row in hwcommon.read_table(path):
            m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", row.get("ref_block", ""))
            if m:
                out[row.get("module", "")] = (int(m.group(1)), int(m.group(2)))
        return out

    def park(self, blocks=None, gap=1.0):
        """Every part from the netlist not placed yet, laid in rows below the board, one row per block,
        for the engineer's hand placement. blocks: {name: (first, last)} designator numbers; by default
        the ref_block column of design/modules.csv; with neither, one row. A part in no block, or in two,
        is a violation. Returns {block: [refs]}."""
        blocks = self._module_blocks() if blocks is None else dict(blocks)
        left = sorted((r for r in self.comps if r not in self.fps), key=hwcommon.ref_key)
        rows = collections.OrderedDict((name, []) for name in sorted(blocks, key=lambda n: blocks[n]))
        for ref in left:
            num = hwcommon.num(re.sub(r"^\D+", "", ref), None)
            hit = [n for n, (a, b) in blocks.items() if num is not None and a <= num <= b] if blocks else [""]
            if len(hit) != 1:
                self.problems.append("park: %s is in %s" % (ref, "no block" if not hit else "blocks " + ", ".join(hit)))
                hit = hit[:1] or ["(no block)"]
            rows.setdefault(hit[0], []).append(ref)
        x_left, _, _, bottom = self._edges("park")
        y = bottom + 3.0
        for name, refs in rows.items():
            if not refs:
                continue
            x, tallest = x_left, 0.0
            for ref in refs:
                fp = self.place(ref, 0, 0)
                bb = fp.GetBoundingBox(False)
                bx0, by0 = TO(bb.GetLeft()), TO(bb.GetTop())
                w, h = TO(bb.GetWidth()), TO(bb.GetHeight())
                p = fp.GetPosition()
                fp.SetPosition(pcbnew.VECTOR2I(MM(round(TO(p.x) + x - bx0, 4)), MM(round(TO(p.y) + y - by0, 4))))
                x += w + gap
                tallest = max(tallest, h)
            self.log("parked %s: %s" % (name or "all", " ".join(refs)))
            y += tallest + gap * 2
        return dict((k, v) for k, v in rows.items() if v)

    # -- copper laid before routing
    def _part_xy(self, ref, lx, ly):
        """A point given in the footprint's own frame (as the footprint editor and the datasheet draw it)
        on the placed part, in board mm. Checked against KiCad with the pads' positions."""
        fp = self.fps.get(ref)
        if fp is None:
            raise PcbError("%s is not placed; place it before drawing copper on it" % ref)
        if fp.IsFlipped():
            ly = -ly
        a = math.radians(fp.GetOrientation().AsDegrees())
        p = fp.GetPosition()
        return (TO(p.x) + lx * math.cos(a) + ly * math.sin(a), TO(p.y) - lx * math.sin(a) + ly * math.cos(a))

    def _copper(self, rows, frame, into, what):
        if self.routed:
            raise PcbError("%s(): lay copper before route(); the router reads the board as it is then" % what)
        added = []
        for k, row in enumerate(rows):
            net = row.get("net", "")
            if net not in self.netinfo:
                raise PcbError("%s row %d: net %r is not in the netlist" % (what, k + 1, net))
            part = row.get("part")

            def at(p):
                x, y = self._part_xy(part, p[0], p[1]) if part else (p[0], p[1])
                return pcbnew.VECTOR2I(MM(round(x, 6)), MM(round(y, 6))) if part else self.xy(x, y, frame)
            if "via" in row:
                v = pcbnew.PCB_VIA(self.board)
                v.SetPosition(at(row["via"]))
                v.SetWidth(MM(row.get("size", self.ps.class_values(self.netclasses, "Default")["via_diameter"])))
                v.SetDrill(MM(row.get("drill", self.ps.class_values(self.netclasses, "Default")["via_drill"])))
                v.SetNet(self.netinfo[net])
                self.board.Add(v)
                added.append(v)
                continue
            layer = self.board.GetLayerID(row.get("layer", "F.Cu"))
            if layer < 0:
                raise PcbError("%s row %d: layer %r is not on this board" % (what, k + 1, row.get("layer")))
            width = MM(row.get("width") or self.ps.class_values(self.netclasses, "Default")["track_width"])
            if "arc" in row:
                p0, pm, p1 = row["arc"]
                t = pcbnew.PCB_ARC(self.board)
                t.SetStart(at(p0))
                t.SetMid(at(pm))
                t.SetEnd(at(p1))
                pieces = [t]
            else:
                pts = row["points"]
                if len(pts) < 2:
                    raise PcbError("%s row %d: a track needs two points or more" % (what, k + 1))
                pieces = []
                for a, b in zip(pts, pts[1:]):
                    t = pcbnew.PCB_TRACK(self.board)
                    t.SetStart(at(a))
                    t.SetEnd(at(b))
                    pieces.append(t)
            for t in pieces:
                t.SetWidth(width)
                t.SetLayer(layer)
                t.SetNet(self.netinfo[net])
                self.board.Add(t)
                added.append(t)
        for t in added:
            into.add(t.m_Uuid.AsString())
            t.SetLocked(into is self.fixed)     # fixed copper is locked: the read-back keeps it fixed
        return added

    def fixed_copper(self, rows, frame="origin"):
        """Copper laid before routing and kept exactly as it is: fine-pitch escapes, datasheet-drawn lines,
        the engineer's own tracks read back. Rows: {"net", "layer", "width", "points": [(x, y), ...]}, or
        {"net", "layer", "width", "arc": [start, mid, end]}, or {"net", "via": (x, y), "size", "drill"};
        "part": REF gives the points in that placed part's own footprint frame. The router routes to it and
        never through it; prune never removes it."""
        added = self._copper(rows, frame, self.fixed, "fixed_copper")
        self.log("fixed copper: %d items laid before routing" % len(added))
        return added

    def routed_copper(self, rows, frame="board"):
        """Router copper read back from an earlier build (same rows as fixed_copper, board coordinates by
        default): laid again before routing as routed but rippable, so the router keeps it unless a net
        must pass, and routes that net again."""
        added = self._copper(rows, frame, self.rippable, "routed_copper")
        self.log("routed copper read back: %d items, rippable" % len(added))
        return added

    def apply_readback(self, path, parts=True, copper=True, silk=True):
        """Carry a hand-edited board in, from the file pcblib.py readback writes: the parts where the
        engineer put them (side, angle, fields, reference text), the engineer's copper as fixed copper,
        the router copper the engineer did not touch as rippable copper, the board-level silkscreen texts.
        Call it after the outline and before route(); parts placed by it are not placed again."""
        with open(path) as f:
            data = json.load(f)
        if data.get("version") != READBACK_VERSION:
            raise PcbError("%s: readback version %r; this pcblib.py reads version %d"
                           % (path, data.get("version"), READBACK_VERSION))
        n = 0
        if parts:
            for ref in sorted(data.get("parts", {}), key=hwcommon.ref_key):
                if ref not in self.comps:
                    self.notes.append("readback: %s is on the hand-edited board and not in the netlist; left out" % ref)
                    continue
                p = data["parts"][ref]
                fp = self.place(ref, p["x"], p["y"], p.get("rot", 0), p.get("side") == "B", frame="board")
                for k, v in sorted(p.get("fields", {}).items()):
                    if k not in ("Reference", "Value", "Footprint"):
                        fp.SetField(k, v)
                rt = p.get("ref_text")
                if rt:
                    t = fp.Reference()
                    t.SetLayer(self.board.GetLayerID(rt["layer"]))
                    t.SetPosition(self.xy(rt["x"], rt["y"], "board"))
                    t.SetTextAngleDegrees(rt.get("angle", 0))
                    t.SetVisible(rt.get("visible", True))
                    self.label_refs_kept.add(ref)
                n += 1
        fixed = routed = []
        if copper:
            fixed = self.fixed_copper(data.get("fixed", []), frame="board")
            routed = self.routed_copper(data.get("routed", []), frame="board")
        texts = 0
        if silk:
            for t in data.get("texts", []):
                self.silk_text(t["text"], t["x"], t["y"], side="B" if t["layer"].startswith("B.") else "F",
                               height=t["height"], width=t["width"], thickness=t["thickness"], font=t.get("font"),
                               bold=t.get("bold", False), italic=t.get("italic", False),
                               justify=t.get("justify", "centre"), angle=t.get("angle", 0), frame="board")
                texts += 1
        self.log("readback %s: %d parts, %d fixed copper items, %d rippable items, %d silkscreen texts"
                 % (os.path.basename(path), n, len(fixed), len(routed), texts))
        return data

    # -- silkscreen
    JUSTIFY = {"centre": "GR_TEXT_H_ALIGN_CENTER", "left": "GR_TEXT_H_ALIGN_LEFT", "right": "GR_TEXT_H_ALIGN_RIGHT"}

    def silk_text(self, text, x, y, side="F", height=None, width=None, thickness=None, font=None, bold=False,
                  italic=False, justify="centre", angle=0, frame="origin"):
        """A board-level silkscreen text. Size from the tables (silk_text_height, silk_text_thickness)
        unless given. A font named must be on this machine: it is checked, and the fonts used are printed
        at the end of the build (the build machine needs them). Bold is set before the thickness (bold
        sets a thickness of its own). Text on the back is mirrored."""
        h = height or self.caps.get("silk_text_height", SILK[1])
        w = width or h
        th = thickness or self.caps.get("silk_text_thickness", SILK[2])
        t = pcbnew.PCB_TEXT(self.board)
        t.SetText(text)
        t.SetLayer(pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(MM(w), MM(h)))
        t.SetBold(bold)
        t.SetItalic(italic)
        t.SetTextThickness(MM(th))
        if font:
            t.SetFontProp(font)     # KiCad keeps any name here, found or not, so the font files are looked for
            if not _font_found(font):
                self.problems.append("silk text %r: font %s is not on this machine (no font file of that name in %s)"
                                     % (text, font, ", ".join(FONT_DIRS)))
            self.fonts.add(font)
        t.SetHorizJustify(getattr(pcbnew, self.JUSTIFY[justify]))
        t.SetMirrored(side == "B")
        t.SetTextAngleDegrees(angle)
        t.SetPosition(self.xy(x, y, frame))
        self.board.Add(t)
        return t

    def silk_logo(self, lib, name, x, y, side="B", largest_only=False):
        """A logo from a library footprint's front silkscreen, as filled board shapes with its top-left
        corner at (x, y); mirrored on the back. largest_only keeps the outline of largest area (a logo's
        picture without its words). lib is a .pretty folder, or a library name the project resolves."""
        folder = lib if lib.endswith(".pretty") and os.path.isdir(lib) else None
        if folder is None:
            path, where = hwcommon.resolve_footprint("%s:%s" % (lib, name), self.hw)
            if not path:
                raise PcbError("silk_logo: footprint %s:%s not found (%s)" % (lib, name, where))
            folder = os.path.dirname(path)
        fp = pcbnew.FootprintLoad(folder, name)
        if fp is None:
            raise PcbError("silk_logo: footprint %s not in %s" % (name, folder))
        poly = pcbnew.SHAPE_POLY_SET()
        for g in fp.GraphicalItems():
            if g.GetLayer() == pcbnew.F_SilkS and g.GetClass() == "PCB_SHAPE":
                g.TransformShapeToPolygon(poly, pcbnew.F_SilkS, 0, MM(0.005), pcbnew.ERROR_INSIDE)
        poly.Simplify()
        if poly.OutlineCount() == 0:
            raise PcbError("silk_logo: %s has no silkscreen shapes" % name)
        if largest_only:
            k = max(range(poly.OutlineCount()), key=lambda i: poly.Outline(i).Area())
            one = pcbnew.SHAPE_POLY_SET()
            one.AddOutline(poly.Outline(k))
            for h in range(poly.HoleCount(k)):
                one.AddHole(poly.Hole(k, h))
            poly = one
        if side == "B":
            poly.Mirror(pcbnew.VECTOR2I(0, 0), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        bb = poly.BBox()
        p = self.pt(x, y)
        poly.Move(pcbnew.VECTOR2I(p.x - bb.GetLeft(), p.y - bb.GetTop()))
        poly.Fracture()
        layer = pcbnew.B_SilkS if side == "B" else pcbnew.F_SilkS
        for k in range(poly.OutlineCount()):
            s = pcbnew.PCB_SHAPE(self.board)
            s.SetShape(pcbnew.SHAPE_T_POLY)
            s.SetLayer(layer)
            s.SetFilled(True)
            s.SetWidth(0)
            one = pcbnew.SHAPE_POLY_SET()
            one.AddOutline(poly.Outline(k))
            s.SetPolyShape(one)
            self.board.Add(s)
        self.log("silk logo %s: %.2f x %.2f mm on %s.SilkS" % (name, TO(bb.GetWidth()), TO(bb.GetHeight()), side))

    def route(self, router=None, budget=None, refine=True, trace=False, order=(), via_fallback=None, record=None):
        """Route through the same driver as pcblib.py route. order: nets routed first; via_fallback:
        {net: DC-nnn}, the nets allowed a via when no single-layer path exists (else they are left
        unrouted), added to those the no-via constraints allow in their note; record: a trace file for
        the router's viewer."""
        gr = load_router(router, self.hw)
        fallback, bad = via_fallbacks(self.design)
        self.problems += bad
        fallback.update(via_fallback or {})
        via_fallback = fallback
        dru = os.path.splitext(self.path)[0] + ".kicad_dru"
        self.log("generator state before routing: %d fixed copper items, %d rippable items, %d parts placed"
                 % (len(self.fixed), len(self.rippable), len(self.fps)))
        self.routed = True
        res = route_board(self.board, gr, dru, budget, refine, blocks=self.blocks, log=self.log, trace=trace,
                          rippable=self.rippable, order=order, floorplan=self.floorplan, via_fallback=via_fallback,
                          record=record)
        for f in res["failed"]:
            self.problems.append("not routed: %s at %s" % (f[0], f[1]))
        self.notes += res.get("notes", [])
        return res

    def labels(self):
        h = self.caps.get("silk_text_height", SILK[1])
        t = self.caps.get("silk_text_thickness", SILK[2])
        refs = [r for r in self.fps if r not in self.label_refs_kept]
        return place_labels(self.board, refs=refs, silk=(h * 0.875, h, t),
                            silk_clearance=self.caps.get("silk_clearance", 0.15), log=self.log)

    def save(self, stackup=None):
        """Save, write the project and rule files again, patch the stack-up: the one given, else the one
        in design/stackup.csv (with its mask), else none."""
        pcbnew.SaveBoard(self.path, self.board)
        rewrite_project(self.path, self.design)
        if stackup:
            patch_stackup(self.path, stackup)
        elif self.stackup and self.stackup[0]:
            patch_stackup(self.path, self.stackup[0], mask=self.stackup[1] or (0.01, 3.3))

    def finish(self, argv=None, stackup=None, labels=True, drc_check=True):
        """Labels, save, stack-up, DRC in place. Prints the violations; returns the exit code."""
        a = argparse.ArgumentParser()
        a.add_argument("--waive", action="append", default=[])
        a.add_argument("rest", nargs="*")
        args = a.parse_args(sys.argv[1:] if argv is None else argv)
        bad = hwcommon.check_waivers(args.waive, self.design)
        if bad:
            for b in bad:
                self.log("gen_pcb: " + b)
            return 2
        if labels:
            self.labels()
        self.save(stackup)
        for n in self.notes:
            self.log("note: " + n)
        if self.fonts:
            self.log("fonts the build needs on this machine: %s" % ", ".join(sorted(self.fonts)))
        problems = list(self.problems)
        if drc_check:
            report = run_drc(self.path, save=True)
            rewrite_project(self.path, self.design)
            expected, _ = hwcommon.expected_drc_notes(self.design)
            dp, found = drc_problems(report, expected, accepted_items(self.design))
            self.log("DRC in place, zones poured again and saved: %d violations, %d unconnected, %d parity items "
                     "(%d expected)" % (len(report.get("violations", [])), len(report.get("unconnected_items", [])),
                                        len(report.get("schematic_parity", [])), len(found)))
            problems += ["DRC " + describe(v) for v in dp]
        self.log("wrote %s" % os.path.basename(self.path))
        if problems:
            self.log("Violation: %d problems:" % len(problems))
            for p in problems:
                self.log("    " + p)
            if not args.waive:
                return 1
            self.log("WAIVED by %s" % ", ".join(args.waive))
        return 0


# ---------------------------------------------------------------- read-back of a hand-edited board

def _r6(v):
    return round(TO(v), 6)


def _copper_row(t):
    """A board copper item as a table row (board mm, to the nanometre)."""
    net = t.GetNetname()
    if _is_via(t):
        p = t.GetPosition()
        return {"net": net, "via": [_r6(p.x), _r6(p.y)], "size": _r6(t.GetWidth(pcbnew.F_Cu)),
                "drill": _r6(t.GetDrillValue())}
    row = {"net": net, "layer": t.GetLayerName(), "width": _r6(t.GetWidth())}
    if t.Type() == pcbnew.PCB_ARC_T:
        row["arc"] = [[_r6(p.x), _r6(p.y)] for p in (t.GetStart(), t.GetMid(), t.GetEnd())]
    else:
        row["points"] = [[_r6(t.GetStart().x), _r6(t.GetStart().y)], [_r6(t.GetEnd().x), _r6(t.GetEnd().y)]]
    return row


def _row_key(row):
    """One key for a copper row: the same item gives the same key whichever way a track is drawn."""
    if "via" in row:
        return ("via", row["net"], tuple(row["via"]), row["size"], row["drill"])
    pts = row.get("arc") or row["points"]
    pts = [tuple(p) for p in pts]
    if pts[-1] < pts[0]:
        pts = pts[::-1]
    return ("arc" if "arc" in row else "track", row["net"], row["layer"], row["width"], tuple(pts))


def _parts_of(board):
    parts = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        p = fp.GetPosition()
        fields = {}
        for f in fp.GetFields():
            if f.GetName() not in ("Reference", "Value", "Footprint"):
                fields[f.GetName()] = f.GetText()
        r = fp.Reference()
        rp = r.GetPosition()
        parts[ref] = {"x": _r6(p.x), "y": _r6(p.y), "rot": round(fp.GetOrientation().AsDegrees(), 6),
                      "side": "B" if fp.IsFlipped() else "F", "footprint": "%s:%s" % (fp.GetFPID().GetLibNickname(), fp.GetFPID().GetLibItemName()),
                      "fields": fields,
                      "ref_text": {"layer": r.GetLayerName(), "x": _r6(rp.x), "y": _r6(rp.y),
                                   "angle": round(r.GetTextAngle().AsDegrees(), 6), "visible": bool(r.IsVisible())}}
    return parts


def _texts_of(board):
    out = []
    for d in board.GetDrawings():
        if d.GetClass() != "PCB_TEXT" or d.GetLayer() not in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            continue
        p = d.GetPosition()
        just = {pcbnew.GR_TEXT_H_ALIGN_LEFT: "left", pcbnew.GR_TEXT_H_ALIGN_RIGHT: "right"}.get(d.GetHorizJustify(),
                                                                                              "centre")
        font = d.GetFontName()
        out.append({"text": d.GetText(), "layer": d.GetLayerName(), "x": _r6(p.x), "y": _r6(p.y),
                    "height": _r6(d.GetTextHeight()), "width": _r6(d.GetTextWidth()),
                    "thickness": _r6(d.GetTextThickness()), "font": font if font and "KiCad" not in font else None,
                    "bold": bool(d.IsBold()), "italic": bool(d.IsItalic()), "justify": just,
                    "angle": round(d.GetTextAngle().AsDegrees(), 6)})
    return sorted(out, key=lambda t: (t["layer"], t["text"], t["x"], t["y"]))


def _zones_of(board):
    out = []
    for z in board.Zones():
        ol = z.Outline()
        pts = [[_r6(ol.CVertex(k).x), _r6(ol.CVertex(k).y)] for k in range(ol.TotalVertices())]
        out.append({"net": z.GetNetname(), "name": z.GetZoneName(), "rule_area": bool(z.GetIsRuleArea()),
                    "layers": sorted(board.GetLayerName(l) for l in z.GetLayerSet().Seq()),
                    "priority": z.GetAssignedPriority(), "points": pts})
    return sorted(out, key=lambda z: (z["name"], z["net"], z["layers"], z["points"]))


def read_back(user_path, given_path=None, old_path=None):
    """The read-back of a hand-edited board (decision 9 of the board release). Returns (data, changes).

    data, in KiCad board coordinates to the nanometre: parts (position, angle, side, fields, reference
    text), fixed copper (the engineer's: every item not on the given board, or fixed before), routed
    copper (router copper the engineer did not touch: on the given board unchanged, and not fixed in the
    earlier read-back old_path), zones and silkscreen texts. With no given board every item is fixed and
    a change says so. changes: one line per difference from the given board, for the engineer to confirm."""
    user = pcbnew.LoadBoard(user_path)
    tracks = [t for t in user.GetTracks()]
    given_keys, given = set(), None
    changes = []
    if given_path:
        given = pcbnew.LoadBoard(given_path)
        given_keys = set(_row_key(_copper_row(t)) for t in given.GetTracks())
    old_fixed = set()
    if old_path:
        with open(old_path) as f:
            old = json.load(f)
        old_fixed = set(_row_key(r) for r in old.get("fixed", []))
    fixed, routed = [], []
    for t in tracks:        # locked: fixed copper the generator laid, or copper the engineer locked
        row = _copper_row(t)
        k = _row_key(row)
        (routed if given_path and k in given_keys and k not in old_fixed and not t.IsLocked() else fixed).append(row)
    data = {"version": READBACK_VERSION, "board": os.path.basename(user_path),
            "given": os.path.basename(given_path) if given_path else None,
            "parts": _parts_of(user), "fixed": fixed, "routed": routed,
            "zones": _zones_of(user), "texts": _texts_of(user)}
    if not given_path:
        changes.append("no given board: all %d copper items read back as fixed copper; the router will not move "
                       "any of them" % len(fixed))
        return data, changes
    gp = _parts_of(given)
    for ref in sorted(set(gp) | set(data["parts"]), key=hwcommon.ref_key):
        a, b = gp.get(ref), data["parts"].get(ref)
        if a is None or b is None:
            changes.append("%s: %s" % (ref, "added by hand" if a is None else "removed by hand"))
            continue
        for what in ("x", "y", "rot", "side", "footprint"):
            if a[what] != b[what]:
                changes.append("%s: %s %s -> %s" % (ref, what, a[what], b[what]))
        for f in sorted(set(a["fields"]) | set(b["fields"])):
            if a["fields"].get(f) != b["fields"].get(f):
                changes.append("%s: field %s %r -> %r" % (ref, f, a["fields"].get(f), b["fields"].get(f)))
        if a["ref_text"] != b["ref_text"]:
            changes.append("%s: reference text moved or changed" % ref)
    user_keys = set(_row_key(r) for r in fixed + routed)
    added = [r for r in fixed if _row_key(r) not in given_keys]
    removed = [k for k in given_keys if k not in user_keys]
    nets = collections.Counter(r["net"] for r in added)
    gone = collections.Counter(k[1] for k in removed)
    for net in sorted(set(nets) | set(gone)):
        changes.append("copper of %s: %d items added or moved by hand, %d removed" % (net or "no net", nets[net],
                                                                                    gone[net]))
    if _zones_of(given) != data["zones"]:
        changes.append("zones or rule areas changed")
    if _texts_of(given) != data["texts"]:
        changes.append("silkscreen texts changed")
    return data, changes


def cmd_readback(a):
    for p in [a.board] + ([a.given] if a.given else []):
        if not os.path.isfile(p) or not p.endswith(".kicad_pcb"):
            print("pcblib readback: %s is not a .kicad_pcb file" % p, file=sys.stderr)
            return 2
    before = hwcommon.sha256_file(a.board)
    data, changes = read_back(a.board, a.given, a.tables)
    hwcommon.write_text(a.out, json.dumps(data, indent=1, sort_keys=True) + "\n")
    print("read back %s: %d parts, %d fixed copper items, %d rippable router items, %d zones, %d silkscreen texts"
          % (os.path.basename(a.board), len(data["parts"]), len(data["fixed"]), len(data["routed"]),
             len(data["zones"]), len(data["texts"])))
    print("written: %s (GenBoard.apply_readback reads it)" % a.out)
    print("changes from the given board (each one for the engineer to confirm):" if changes else
          "no change from the given board")
    for c in changes:
        print("    " + c)
    if hwcommon.sha256_file(a.board) != before:
        print("pcblib readback: the hand-edited board changed; it must not. Stop and report this.", file=sys.stderr)
        return 3
    if a.check:
        cmd = [sys.executable, os.path.join(HERE, "board_check.py"), "compare", a.board, a.check]
        p = subprocess.run(cmd, capture_output=True, text=True)
        print(p.stdout.rstrip())
        if p.returncode not in (0, 1):
            print("pcblib readback: the compare did not run (exit %d): %s" % (p.returncode, p.stderr.strip()[-300:]),
                  file=sys.stderr)
            return 3
        print("rebuilt board %s the hand-edited board in meaning" % ("equals" if p.returncode == 0 else "DIFFERS from"))
        return p.returncode
    return 0


# ---------------------------------------------------------------- footprint helpers

def footprint_load(lib_dir, name):
    """A library footprint to adapt (the nearest stock one is the usual start)."""
    fp = pcbnew.FootprintLoad(lib_dir, name)
    if fp is None:
        raise PcbError("footprint %s not in %s" % (name, lib_dir))
    return fp


def footprint_pads(fp):
    """[(number, x, y, width, height, drill)] in the footprint's own frame, mm, in pad order."""
    out = []
    for p in fp.Pads():
        q, s = p.GetFPRelativePosition(), p.GetSize(pcbnew.F_Cu) if hasattr(p, "GetSize") else p.GetSize()
        out.append((p.GetNumber(), _r6(q.x), _r6(q.y), _r6(s.x), _r6(s.y), _r6(p.GetDrillSize().x)))
    return out


def footprint_edit(fp, remove=(), move=None, size=None):
    """Remove pads by number; move {number: (x, y)} and size {number: (w, h)} in the footprint's frame (mm).
    Returns the lines that say each change."""
    lines = []
    for p in list(fp.Pads()):
        n = p.GetNumber()
        if n in remove:
            fp.Remove(p)
            lines.append("pad %s removed" % n)
            continue
        if move and n in move:
            p.SetFPRelativePosition(pcbnew.VECTOR2I(MM(move[n][0]), MM(move[n][1])))
            lines.append("pad %s moved to %s %s" % (n, _fmt_mm(move[n][0]), _fmt_mm(move[n][1])))
        if size and n in size:
            p.SetSize(pcbnew.F_Cu, pcbnew.VECTOR2I(MM(size[n][0]), MM(size[n][1])))
            lines.append("pad %s size %s x %s" % (n, _fmt_mm(size[n][0]), _fmt_mm(size[n][1])))
    return lines


def footprint_compare(fp, drawing, tol=0.01):
    """The footprint's pads against the maker's land pattern, pad for pad. drawing: {number: (x, y,
    width, height)} in mm, the drawing's figures in the footprint's frame (pad 1 side as the footprint).
    Returns (lines, problems): every dimension beside the drawing's, and each difference over tol mm or a
    pad on one side only. Several pads of one number (a split exposed pad) are compared in pad order with
    a list of drawing tuples."""
    have = collections.defaultdict(list)
    for n, x, y, w, h, _ in footprint_pads(fp):
        have[n].append((x, y, w, h))
    lines, problems = ["pad   footprint x, y, w, h            drawing x, y, w, h"], []
    for n in sorted(set(have) | set(drawing), key=lambda s: (len(s), s)):
        want = drawing.get(n)
        want = [] if want is None else (list(want) if isinstance(want[0], (tuple, list)) else [want])
        got = have.get(n, [])
        if len(got) != len(want):
            problems.append("pad %s: %d in the footprint, %d in the drawing" % (n, len(got), len(want)))
        for g, d in zip(got, want):
            lines.append("%-5s %-30s %s" % (n, " ".join(_fmt_mm(v) for v in g), " ".join(_fmt_mm(v) for v in d)))
            off = [what for what, a, b in zip(("x", "y", "width", "height"), g, d) if abs(a - b) > tol]
            if off:
                problems.append("pad %s: %s differ from the drawing by more than %s mm" % (n, ", ".join(off),
                                                                                          _fmt_mm(tol)))
    return lines, problems


def footprint_save(fp, lib_dir, name):
    """Write the footprint into a .pretty folder under its new name (made if missing), and read it back."""
    if not lib_dir.endswith(".pretty"):
        raise PcbError("%s is not a .pretty footprint folder" % lib_dir)
    os.makedirs(lib_dir, exist_ok=True)
    fp.SetFPID(pcbnew.LIB_ID(os.path.splitext(os.path.basename(lib_dir))[0], name))
    pcbnew.PCB_IO_KICAD_SEXPR().FootprintSave(lib_dir, fp)     # pcbnew.FootprintSave finds no plug-in here
    back = pcbnew.FootprintLoad(lib_dir, name)
    if back is None or len(list(back.Pads())) != len(list(fp.Pads())):
        raise PcbError("footprint %s: written to %s but not read back the same" % (name, lib_dir))
    return os.path.join(lib_dir, name + ".kicad_mod")


# ---------------------------------------------------------------- command line

def _net_map(items, what):
    """["NET=DC-nnn", ...] as {net: DC-nnn}."""
    out = {}
    for s in items or ():
        net, _, dc = s.partition("=")
        if not net or not re.match(r"^DC-\d+$", dc.strip()):
            raise PcbError("%s %r: give NET=DC-nnn, the decision that allows it" % (what, s))
        out[net.strip()] = dc.strip()
    return out


def route_plan(board, gr, dru_path=None, order=(), floorplan=None, via_fallback=None, log=print):
    """The routing queue of a board, without routing it: [(group, [nets])], groups in the Driver's order
    (named, critical, channel, cross-board, block-local). The board is read, never changed or saved."""
    d = Driver(board, gr, dru_path, (), lambda *x: None, False, (), order, floorplan, via_fallback)
    return d.plan()


def cmd_route(a):
    src = os.path.abspath(a.board)
    if not os.path.isfile(src) or not src.endswith(".kicad_pcb"):
        print("pcblib route: %s is not a .kicad_pcb file" % a.board, file=sys.stderr)
        return 2
    if not a.plan and not a.out_dir:
        print("pcblib route: give OUT_DIR, the folder for the routed copy (or --plan to print the order only)",
              file=sys.stderr)
        return 2
    before = hwcommon.sha256_file(src)
    try:
        gr = load_router(a.router, os.path.dirname(src))
        out = src if a.plan else copy_project(src, a.out_dir)
    except PcbError as e:
        print("pcblib route: %s" % e, file=sys.stderr)
        return 2 if "copy" in str(e) or "empty" in str(e) else 3
    if not a.plan:
        print("routing a copy: %s (the board given is not written)" % out)
        print("note: review the routed copy before using it")
    board = pcbnew.LoadBoard(out)
    dru = os.path.splitext(out)[0] + ".kicad_dru"
    design = a.design or hwcommon.design_dir_for(src)
    try:
        fallback, bad = via_fallbacks(design) if os.path.isdir(design) else ({}, [])
        if bad:
            raise PcbError("; ".join(bad))
        fallback.update(_net_map(a.via_fallback, "--via-fallback"))
        floorplan = read_floorplan(design) if os.path.isdir(design) else None
        rippable = set()
        if a.rippable:              # a read-back file: its routed rows are the rippable items of this board
            with open(a.rippable) as f:
                keys = set(_row_key(r) for r in json.load(f).get("routed", []))
            rippable = set(t.m_Uuid.AsString() for t in board.GetTracks() if _row_key(_copper_row(t)) in keys)
            print("rippable: %d of the board's copper items are untouched router copper from %s"
                  % (len(rippable), os.path.basename(a.rippable)))
    except (PcbError, OSError, ValueError) as e:
        print("pcblib route: %s" % e, file=sys.stderr)
        return 2
    order = [n for n in (a.order or "").split(",") if n.strip()]
    if a.plan:
        try:
            groups = route_plan(board, gr, dru, order, floorplan, fallback)
        except PcbError as e:
            print("pcblib route: %s" % e, file=sys.stderr)
            return 2
        print("route plan for %s (not routed; the board is not written): %d nets to route%s" % (
            os.path.basename(src), sum(len(g) for _, g in groups),
            "; floor-plan channels from design/floorplan.csv" if floorplan and floorplan.get("channels") else
            "; no floor-plan channels"))
        k = 0
        for what, g in groups:
            print("  %s: %d" % (what, len(g)))
            for n in g:
                k += 1
                print("    %d %s" % (k, n))
        if hwcommon.sha256_file(src) != before:
            print("pcblib route: the input board changed; it must not. Stop and report this.", file=sys.stderr)
            return 3
        return 0
    res = route_board(board, gr, dru, a.budget, not a.no_refine, trace=a.trace, rippable=rippable, order=order,
                      floorplan=floorplan, via_fallback=fallback, record=a.record)
    pcbnew.SaveBoard(out, board)
    try:
        report = run_drc(out, save=True)        # the copy: poured again and saved
        expected, errors = hwcommon.expected_drc_notes(design) if os.path.isdir(design) else ([], [])
        if errors:
            raise PcbError("; ".join(errors))
        problems, found = drc_problems(report, expected, accepted_items(design))
    except PcbError as e:
        print("pcblib route: %s" % e, file=sys.stderr)
        return 3
    print("DRC on the routed copy, zones poured again and saved: %d violations, %d unconnected, %d parity items"
          % (len(report.get("violations", [])), len(report.get("unconnected_items", [])),
             len(report.get("schematic_parity", []))))
    for v in problems:
        print("    " + describe(v))
    if hwcommon.sha256_file(src) != before:
        print("pcblib route: the input board changed; it must not. Stop and report this.", file=sys.stderr)
        return 3
    print("input board unchanged (sha256 %s)" % before[:12])
    bad = bool(res["failed"] or problems)
    if bad and a.waive:
        print("WAIVED by %s" % ", ".join(a.waive))
        return 0
    return 1 if bad else 0


def cmd_drc(a):
    path = os.path.abspath(a.board)
    if not os.path.isfile(path):
        print("pcblib drc: %s does not exist" % a.board, file=sys.stderr)
        return 2
    try:
        problems, _, _, _, _ = drc(path, a.design, a.copy)
    except (hwcommon.TableError, project_settings.SettingsError) as e:     # unreadable tables: bad input
        print("pcblib drc: %s. Nothing was written." % e, file=sys.stderr)
        return 2
    except PcbError as e:
        print("pcblib drc: %s" % e, file=sys.stderr)
        return 3
    if problems:
        if a.waive:
            print("WAIVED by %s" % ", ".join(a.waive))
            return 0
        print("Violation: %d DRC problems." % len(problems))
        return 1
    print("DRC clean")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("route")
    r.add_argument("board")
    r.add_argument("out_dir", nargs="?")
    r.add_argument("--plan", action="store_true")
    r.add_argument("--router")
    r.add_argument("--budget", type=float)
    r.add_argument("--no-refine", action="store_true")
    r.add_argument("--trace", action="store_true")
    r.add_argument("--design")
    r.add_argument("--waive", action="append", default=[])
    r.add_argument("--order")
    r.add_argument("--record")
    r.add_argument("--via-fallback", action="append", default=[])
    r.add_argument("--rippable")
    d = sub.add_parser("drc")
    d.add_argument("board")
    d.add_argument("--design")
    d.add_argument("--copy")
    d.add_argument("--waive", action="append", default=[])
    b = sub.add_parser("readback")
    b.add_argument("board")
    b.add_argument("out")
    b.add_argument("--given")
    b.add_argument("--tables")
    b.add_argument("--check")
    a = p.parse_args(argv)
    if a.cmd is None:
        p.print_help()
        return 2
    if a.cmd == "readback":
        return cmd_readback(a)
    design = a.design or None
    if a.waive:
        bad = hwcommon.check_waivers(a.waive, design or hwcommon.design_dir_for(a.board))
        if bad:
            for b in bad:
                print("pcblib: " + b, file=sys.stderr)
            return 2
    return cmd_route(a) if a.cmd == "route" else cmd_drc(a)


if __name__ == "__main__":
    sys.exit(main())
