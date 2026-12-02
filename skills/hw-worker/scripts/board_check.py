# Copyright 2026 Teklabs Digital (hw-skills)
# SPDX-License-Identifier: Apache-2.0
"""Board checks, driven by design/constraints.csv. Python 3 standard library only; no pcbnew.

    python3 board_check.py [--project DIR]                    every constraint enforced by check:
    python3 board_check.py [--project DIR] CN-031 CN-032      those constraints
    python3 board_check.py <check> [CN-...]                   the constraints that use one check
    python3 board_check.py <check> --objects "..." --limit L  one check, not from the table
    python3 board_check.py <aid> --objects "..."              an aid: numbers for the reviewer

The board file is read as text (S-expressions). By default the zones are poured again first, on a
copy, by `kicad-cli pcb drc --refill-zones --save-board` with the project's rule file beside it, so
the fills checked are KiCad's own with the custom rules; the design file is never written.
--no-repour reads the fills saved in the file. Without kicad-cli the fills in the file are used and
the output says so.

What the text gives: footprints and pads (position, rotation, size, shape, layers, net, drill,
zone connection), custom pad shapes (their primitives), footprint copper graphics, tracks and arcs
(arcs as two straight pieces), vias, zones with their outlines and filled polygons, keep-out areas,
board-edge lines and arcs, courtyards, board texts, the board thickness and the stack-up. What it
does not give: board-level copper text, oval pads (taken as rectangles), fill thermal-spoke detail
beyond the polygons, and via tenting or plugging (KiCad stores these in ways not read here).
Distances are in mm, between copper edges.

Checks (each prints PASS or FAIL per CN-; `objects` is read as below, items joined by ";"):
  distance         first item, then items that must sit within `limit` mm of it (edge to edge).
  same_island      pads that must share one copper island on one layer (layer:L, default F.Cu),
                   joined by copper on that layer only (tracks, fills, pads), not through vias.
  single_point     the island holding the first pad (layer:L) joins other layers only at vias or
                   plated holes that sit inside pad in:REF.PIN, or, without in:, within `limit` mm
                   of each other. An island with no join fails.
  plane_one_piece  zone:<name>, or net:<net> with layer:L: every fill is one piece. An unfilled zone
                   fails. neck:<mm>: the fill must stay one piece where it is at least that wide
                   (the fill is eroded by half the neck; crumbs under (neck/4)^2 mm2 are listed,
                   not counted). run:<mm>: no run of joined track on the plane's layers is longer
                   than that, so the track does not cut the plane.
  via_count        pads, within:<mm>: at least `limit` vias of the pad's net within that distance of
                   the pad's copper; each via's offset from the pad centre is printed. The plated
                   holes of a footprint count as vias.
  keepout          area:x1,y1,x2,y2 (board-file mm) or zone:<rule area name>; layer:L (default every
                   copper layer); allow:<net>: no other copper in the area. An item that only touches
                   the edge is not inside; the output says where each item is inside.
  net_length       nets: total track length of each at most `limit` mm (vias counted and printed).
                   A net with no track is "NO TRACK (not measured)", never a pass (ref_plane too).
  noisy_distance   sensitive items (nets, pads, parts), then noisy:<item> items: at least `limit` mm
                   apart on any one layer (the closest pair across layers is printed too).
  decouple_per_pin supply pins, as REF.PIN or REF.PIN=CAP: the named capacitor, or the nearest one
                   between the pin's net and ground, within `limit` mm of the pin. direct:yes: the
                   capacitor's pad must join the pin by track on one layer, with no via between.
  edge_distance    parts (REF), dielectric:<value> or role:<role> from design/parts.csv: at least
                   `limit` mm from the board edge (courtyard, else pads).
  ref_plane        signal nets, plane:<net> on <layer>: every track lies over a fill of a plane on
                   another layer; uncovered length at most `limit` mm (default 0). The plane's
                   clearance ring round the net's own vias is not counted as uncovered.
  via_in_pad       parts (REF), or "all": at most `limit` vias (default 0) overlapping their pads.
  artefacts        power nets for width steps (or none): empty board, unrouted connections,
                   dangling track ends, vias joined on fewer than two layers, width steps,
                   overlapping duplicate tracks, Z joins between aligned pads (a straight piece is
                   not a Z), turns sharper than 90 degrees. Starved thermal connections come from
                   KiCad's DRC (raised to errors).
  pad_snap         parts (REF), nets, or none for every pad: each track end on a pad sits on the pad's
                   anchor within `limit` mm (default 0.0005). accept:REF.PIN lets one pad's ends sit
                   off the anchor; an accepted pad whose ends are all on the anchor fails, so the
                   acceptance is taken out.
  contain          parts (REF) and one area (area:, zone: or plan:<floorplan row>): the courtyard,
                   pads and footprint copper lie inside the area by at least `limit` mm (default 0).
  stackup          design/stackup.csv against the board. The first row (kind board) gives the
                   ordered thickness, which must equal the board's, and its source, which must be a
                   file in the project. Copper, prepreg, core and mask rows follow from the top; rows
                   of one dielectric in a row are its sub-layers. Each is compared in order: name,
                   kind, thickness, material (the board's text starts with the table's) and dk.
                   It runs whenever design/stackup.csv exists, in a run of every check and in
                   `board_check.py stackup`, with or without a check:stackup row (then printed as
                   design/stackup.csv). build.py runs it after the board stage, and fab.py before
                   any order file.
  path_width       pads in path order, REF.PIN: the series path between them (the shortest by
                   track) is at least `limit` mm wide all along. allow:REF.PIN or allow:REF lets the
                   track narrow inside that part's courtyard. Branches off the path: match:REF names
                   a part a branch may go to; branch:<mm> and stub:<mm> cap the length of other
                   branches and of dead-end stubs.
  pad_join         pads, REF.PIN: at least `limit` % of the pad's outline is joined by a fill of its
                   net on its layer, by a solid connection (thermal spokes fail). near:<mm>: a via of
                   the pad's net within that distance of the pad. The outline under the footprint's
                   own copper or inside a no-fill keep-out is left out of the share.
  fill_area        zone:<name>, or net:<net> with layer:L: the zone's fill is at least `limit` mm2.
                   baseline:<board file> with drop:<%> (default 20): the fill has not shrunk by more
                   than that against the same zone on the baseline board.
  escape           one fine-pitch part (REF), track:<mm>, space:<mm>, via:<mm>; ring:<mm> (default
                   via plus two spaces); side:top,bottom,left,right (default every side): for each
                   side, the ring band in front of the pads is reduced by other parts' pads and by
                   vias not on the part's own nets, and must hold the exits the side needs (tracks
                   times track plus space, plane vias times via plus space) with `limit` exits spare.
                   A pin whose net is on a pad inside the ring needs no exit. A side walled off by
                   other parts' pads in front of its pins fails as boxed in.
  silk             the silkscreen as built: each part's designator once on the fab layer;
                   onsilk:<pattern>[,<pattern>] (shell patterns) are the designators the silkscreen
                   prints, the others are on the fab layer only; label:REF=<text> within near:<mm>
                   (default 3) of the part; centre:REF and row:A,B,C place labels; height:<mm> and
                   stroke:<mm> for every text (TrueType texts are listed apart: their stroke is the
                   font's); `limit` is the least silk clearance the project file must hold. KiCad's
                   DRC silkscreen items fail unless design/drc-accepted.csv names them; a row that
                   no longer matches an item fails.
  floorplan        design/floorplan.csv (kind zone, channel or keepout; area as "x y" points joined
                   by ";"): every part's centre in exactly one zone; the nets between each pair of
                   zones; the crossings among the airwires that leave a zone, at most `limit`; each
                   channel's nets on the board and the share of their track inside the channel; and
                   no pad, track or via inside a planned keep-out.
Aids (numbers only, never pass or fail; a constraint that relies on one is enforced by review:):
  copper_area      nets (layer:L): copper area per layer, fills plus tracks plus pads (an upper figure).
  loop_area        pads in loop order: area of the polygon through their centres.
  node_capacitance a net: parallel-plate estimate to the nearest layer, from the board's stack-up or
                   --er and --h.
  area_budget      the parts' courtyard boxes (grown by gap:<mm>) against the free board area: the
                   outline (or area:) less keep-outs that forbid parts, clear:<zone name> or
                   clear:x1,y1,x2,y2, the planned keep-outs and the fixed:REF,... parts' courtyards.
                   Overlaps count once and only the part on the board counts. skip:REF,... leaves
                   parts out of the sum; parts:fitted or parts:all takes the footprints of
                   design/parts.csv instead of the board; route:<%> adds a routing allowance. Prints
                   the fill, the room left, the share of not-fitted parts and, with
                   design/floorplan.csv, the fill per zone.

Accepted DRC items (design/drc-accepted.csv; the checks that read KiCad's DRC, and fab.py): one
board item is keyed by type, description and position "x y" to 0.01 mm; two items by
items "<description> at <x> <y>;<description> at <x> <y>", in either order; a via-count item by
type, rule (KiCad's description) and net. Each row names its DC- decision. A row whose item has
gone fails, so the file never holds a stale acceptance.

Compare (python3 board_check.py compare A.kicad_pcb B.kicad_pcb [--scope "..."] [--tol mm]): the
two boards in meaning. UUIDs, item order, zone fills and the fill state are ignored; numbers are
equal within --tol (default 0.001 mm). Every difference is printed with what it belongs to.
--scope lists what may differ, items joined by ";": REF, net:<net>, zone:<name>, board:<node>
(a header node such as setup, or a graphic kind such as gr_text). Differences outside the scope fail; with no scope, any
difference fails. --self-test A.kicad_pcb plants known changes in a copy and checks each is found
and nothing else is.

Nets against the schematic (python3 board_check.py compare --netlist NETLIST BOARD): every track,
arc or via with no net, and every net of a track, arc, via or copper zone (not a rule area or
keep-out) that the netlist exported from the schematic does not have. fab.py runs the same check on
a netlist it exports itself. Exit 1 when either is found.

Meaning hash (python3 board_check.py compare --hash BOARD): prints board:<first 16 hex characters> of
the sha256 of the board in the same canonical form (UUIDs, item order, zone fills and the fill state
left out, numbers on a 0.001 grid), without the header items generator and generator_version. A
re-pour or a new UUID leaves it as it was; a moved track changes it. After the user agrees the board
checkpoint, the coordinator records "board checkpoint board:<hash>" with the date and decision on the
'Checkpoints:' line of design/status.md; fab.py writes order files only while the board still has
that hash.

A failed check is a violation unless a decision covers it: --waive CN-nnn=DC-nnn (the DC- must be in
design/decisions.md) prints it as waived. A check with nothing to measure yet (NO TRACK) is listed,
not failed. Exit codes: 0 every check passed, waived or not measured; 1 a check failed; 2 missing or
unreadable input. The board is <name>.kicad_pcb in hardware/, or in the folder on the line
"KiCad folder: <folder>" of design/status.md.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hwcommon  # noqa: E402

CHECKS = hwcommon.BOARD_CHECKS
AIDS = hwcommon.BOARD_AIDS
EPS = 0.001
GROUND_RE = re.compile(r"^(?:[ADPS]?GND|GND[A-Z]|VSS|0V|EARTH|CHASSIS)\w*$", re.IGNORECASE)
CLASS2 = ("X5R", "X7R", "X7S", "X6S", "X7T", "X8R", "X8L", "Y5V", "Z5U", "X5S")
DESIGNATOR_RE = re.compile(r"^[A-Za-z]{1,4}\d+[A-Za-z]?$")
PAD_RE = re.compile(r"^([A-Za-z]{1,4}\d+[A-Za-z]?)\.(.+)$")


class InputError(Exception):
    pass


def is_ground(net):
    return bool(GROUND_RE.match(hwcommon.net_key(net).split("/")[-1]))


# ---------------------------------------------------------------- geometry

def rot(x, y, deg):
    """KiCad's rotation (board y points down; a positive angle turns anticlockwise on screen)."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return x * c + y * s, -x * s + y * c


def bbox(pts, r=0.0):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r


def boxes_near(a, b, gap):
    return not (a[2] + gap < b[0] or b[2] + gap < a[0] or a[3] + gap < b[1] or b[3] + gap < a[1])


def pt_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def seg_seg(a, b, c, d):
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4:
        return 0.0
    return min(pt_seg(a, c, d), pt_seg(b, c, d), pt_seg(c, a, b), pt_seg(d, a, b))


def inside(p, poly):
    """Even-odd ray test; KiCad's fractured fills (holes joined by zero-width cuts) work with it."""
    x, y = p
    n, hit = len(poly), False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


class Shape:
    """A copper or outline shape: a closed polygon, or a polyline (one point for a circle) with a radius."""

    def __init__(self, pts, closed=False, r=0.0):
        self.pts, self.closed, self.r = pts, closed, r
        self.box = bbox(pts, r)

    def edges(self):
        p = self.pts
        if len(p) == 1:
            return [(p[0], p[0])]
        out = list(zip(p, p[1:]))
        if self.closed:
            out.append((p[-1], p[0]))
        return out

    def contains(self, q):
        if self.closed and inside(q, self.pts):
            return True
        return any(pt_seg(q, a, b) <= self.r + EPS for a, b in self.edges())

    def area(self):
        if self.closed:
            p = self.pts
            return abs(sum(p[i][0] * p[i - 1][1] - p[i - 1][0] * p[i][1] for i in range(len(p)))) / 2.0
        if len(self.pts) == 1:
            return math.pi * self.r * self.r
        return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in self.edges()) * 2 * self.r

    def centre(self):
        b = self.box
        return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


class MultiShape:
    """Several shapes taken as one: every pad of a part that carries the same number (an exposed pad
    with its thermal-via pads, for example)."""

    def __init__(self, shapes):
        self.parts = list(shapes)
        boxes = [s.box for s in self.parts]
        self.box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                    max(b[3] for b in boxes))
        self.closed, self.r = True, 0.0

    def contains(self, q):
        return any(s.contains(q) for s in self.parts)

    def area(self):
        return sum(s.area() for s in self.parts)

    def centre(self):
        b = self.box
        return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def distance(s, t, cap=None):
    """Edge-to-edge distance between two shapes; 0 when they touch or overlap."""
    if cap is not None and not boxes_near(s.box, t.box, cap):
        return cap + 1.0
    if isinstance(s, MultiShape) or isinstance(t, MultiShape):
        return min(distance(a, c, cap) for a in getattr(s, "parts", [s]) for c in getattr(t, "parts", [t]))
    if (s.closed and any(inside(p, s.pts) for p in t.pts)) or (t.closed and any(inside(p, t.pts) for p in s.pts)):
        return 0.0
    best = min(seg_seg(a, b, c, d) for a, b in s.edges() for c, d in t.edges())
    return max(0.0, best - s.r - t.r)


def rect_pts(cx, cy, w, h, angle):
    pts = []
    for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        rx, ry = rot(dx, dy, angle)
        pts.append((cx + rx, cy + ry))
    return pts


# ---------------------------------------------------------------- the board, read as text

def xy_list(node):
    pts = []
    for item in hwcommon.first(node, "pts", []) or []:
        if isinstance(item, list) and item and item[0] == "xy":
            pts.append((hwcommon.num(item[1]), hwcommon.num(item[2])))
        elif isinstance(item, list) and item and item[0] == "arc":
            for k in ("start", "mid", "end"):
                n = hwcommon.first(item, k)
                if n:
                    pts.append((hwcommon.num(n[1]), hwcommon.num(n[2])))
    return pts


def pt(node, key):
    n = hwcommon.first(node, key)
    return (hwcommon.num(n[1]), hwcommon.num(n[2])) if n else (0.0, 0.0)


def custom_primitives(pad, centre, angle):
    """The shapes of a custom pad's primitives (polygons, lines, arcs, circles, rectangles), on the board."""
    tf = lambda q: (centre[0] + rot(q[0], q[1], angle)[0], centre[1] + rot(q[0], q[1], angle)[1])   # noqa: E731
    out = []
    for g in (hwcommon.first(pad, "primitives", []) or [])[1:]:
        if not isinstance(g, list) or not g:
            continue
        w = hwcommon.num(hwcommon.value(g, "width"), 0.0) or hwcommon.num(
            hwcommon.value(hwcommon.first(g, "stroke", []) or [], "width"), 0.0)
        if g[0] == "gr_poly":
            pts = [tf(q) for q in xy_list(g)]
            if len(pts) >= 3:
                out.append(Shape(pts, True))
                if w > 0:
                    out.append(Shape(pts + pts[:1], False, w / 2))
        elif g[0] in ("gr_line", "gr_arc"):
            keys = ("start", "mid", "end") if g[0] == "gr_arc" else ("start", "end")
            out.append(Shape([tf(pt(g, k)) for k in keys if hwcommon.first(g, k)], False, max(w, EPS) / 2))
        elif g[0] == "gr_circle":
            c, e = pt(g, "center"), pt(g, "end")
            out.append(Shape([tf(c)], False, math.hypot(e[0] - c[0], e[1] - c[1]) + w / 2))
        elif g[0] == "gr_rect":
            (x1, y1), (x2, y2) = pt(g, "start"), pt(g, "end")
            out.append(Shape([tf(q) for q in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))], True))
    return out


def is_hidden(node):
    """A text or field hidden: (hide yes) in KiCad 9 and 10, a bare hide atom in the effects before."""
    h = hwcommon.first(node, "hide")
    if h is not None:
        return len(h) < 2 or str(h[1]) != "no"
    eff = hwcommon.first(node, "effects", []) or []
    return any(x == "hide" for x in eff[1:] if not isinstance(x, list)) or any(x == "hide" for x in node[1:]
                                                                               if not isinstance(x, list))


def text_item(t):
    """A board text (gr_text) as a record. The size is (height, width) as KiCad writes them."""
    x, y, a = hwcommon._at(t)
    font = hwcommon.first(hwcommon.first(t, "effects", []) or [], "font", []) or []
    size = hwcommon.first(font, "size", ["size", 0, 0]) or ["size", 0, 0]
    return {"text": str(t[1]) if len(t) > 1 else "", "at": (x, y), "angle": a, "layer": hwcommon.value(t, "layer"),
            "height": hwcommon.num(size[1]), "width": hwcommon.num(size[2] if len(size) > 2 else size[1]),
            "thickness": hwcommon.num(hwcommon.value(font, "thickness"), None), "face": hwcommon.value(font, "face"),
            "visible": not is_hidden(t)}


class Board:
    def __init__(self, path):
        self.path = path
        root = hwcommon.read_sexpr(path)
        self.summary = hwcommon.board_summary(root)
        self.netnames = {}
        for n in hwcommon.find(root, "net"):
            if len(n) > 2:
                self.netnames[str(n[1])] = str(n[2])
        names = [str(l[1]) for l in (hwcommon.first(root, "layers", []) or [])[1:]
                 if isinstance(l, list) and len(l) > 1 and str(l[1]).endswith(".Cu")]
        inner = sorted([n for n in names if n.startswith("In")], key=lambda n: int(re.sub(r"\D", "", n) or 0))
        self.copper = [n for n in ("F.Cu",) if n in names] + inner + [n for n in ("B.Cu",) if n in names]
        self.pads, self.tracks, self.vias, self.zones, self.edges, self.courtyards = [], [], [], [], [], {}
        self.stackup = []
        self.root = root
        self.fps = []           # {ref, at, rot, side, attrs, refs: [(layer, visible)], pads: [indexes]}
        self.texts = []         # board texts: {text, at, angle, layer, height, width, thickness, face}
        self.thickness = hwcommon.num(hwcommon.value(hwcommon.first(root, "general", []) or [], "thickness"), None)
        for fp in hwcommon.find(root, "footprint"):
            self._footprint(fp)
        for s in hwcommon.find(root, "segment"):
            self._track(s, [pt(s, "start"), pt(s, "end")])
        for s in hwcommon.find(root, "arc"):
            self._track(s, [pt(s, "start"), pt(s, "mid"), pt(s, "end")])
        for v in hwcommon.find(root, "via"):
            ls = [str(x) for x in (hwcommon.first(v, "layers", []) or [])[1:]]
            span = self._span(ls[0], ls[-1]) if len(ls) >= 2 else list(self.copper)
            size = hwcommon.num(hwcommon.value(v, "size"))
            at = pt(v, "at")
            self.vias.append({"at": at, "size": size, "drill": hwcommon.num(hwcommon.value(v, "drill")),
                              "layers": span, "net": self._net(v), "shape": Shape([at], False, size / 2),
                              # any settings beyond the basic ones (tenting, filling, capping...), printed as they are
                              "text": " ".join(str(x[0]) for x in v if isinstance(x, list) and x and x[0] not in
                                               ("at", "size", "drill", "layers", "net", "uuid", "tstamp"))})
        for z in hwcommon.find(root, "zone"):
            self._zone(z)
        for kind in ("gr_line", "gr_arc", "gr_rect", "gr_circle", "gr_poly"):
            for g in hwcommon.find(root, kind):
                if hwcommon.value(g, "layer") == "Edge.Cuts":
                    self.edges += self._outline(g, kind, lambda p: p)
        setup = hwcommon.first(root, "setup", []) or []
        for layer in hwcommon.find(hwcommon.first(setup, "stackup", []) or [], "layer"):
            self.stackup.append({"name": str(layer[1]), "type": hwcommon.value(layer, "type"),
                                 "thickness": hwcommon.num(hwcommon.value(layer, "thickness"), 0.0),
                                 "er": hwcommon.num(hwcommon.value(layer, "epsilon_r"), 0.0),
                                 # every sub-layer of a dielectric (KiCad writes "addsublayer" between them)
                                 "thicknesses": [hwcommon.num(n[1], 0.0) for n in hwcommon.find(layer, "thickness")],
                                 "materials": [str(n[1]) for n in hwcommon.find(layer, "material") if len(n) > 1],
                                 "ers": [hwcommon.num(n[1], 0.0) for n in hwcommon.find(layer, "epsilon_r")]})
        for t in hwcommon.find(root, "gr_text"):
            self.texts.append(text_item(t))

    def _net(self, node):
        n = hwcommon.first(node, "net")
        if n:
            q = [x for x in n[1:] if isinstance(x, hwcommon.Q)]
            if q:
                return str(q[0])
            if len(n) > 1:
                return self.netnames.get(str(n[1]), "")
        return hwcommon.value(node, "net_name")

    def _span(self, a, b):
        if a not in self.copper or b not in self.copper:
            return list(self.copper)
        i, j = sorted((self.copper.index(a), self.copper.index(b)))
        return self.copper[i:j + 1]

    def _layers(self, names):
        out = []
        for n in names:
            if n in ("*.Cu", "F&B.Cu"):
                return list(self.copper) if n == "*.Cu" else [l for l in ("F.Cu", "B.Cu") if l in self.copper]
            if n in self.copper:
                out.append(n)
        return out

    def _track(self, s, pts):
        w = hwcommon.num(hwcommon.value(s, "width"))
        self.tracks.append({"pts": pts, "width": w, "layer": hwcommon.value(s, "layer"), "net": self._net(s),
                            "shape": Shape(pts, False, w / 2),
                            "length": sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))})

    def _footprint(self, fp):
        fx, fy, fa = hwcommon._at(fp)
        ref = ""
        refs = []
        for p in hwcommon.find(fp, "property"):
            if len(p) > 2 and str(p[1]) == "Reference":
                ref = str(p[2])
                refs.append((hwcommon.value(p, "layer"), not is_hidden(p)))
        for t in hwcommon.find(fp, "fp_text"):
            if len(t) > 2 and str(t[1]) in ("reference", "user") and str(t[2]) in ("${REFERENCE}", "%R") or \
                    (len(t) > 2 and str(t[1]) == "reference"):
                refs.append((hwcommon.value(t, "layer"), not is_hidden(t)))
        attr = hwcommon.first(fp, "attr", []) or []
        rec = {"ref": ref, "at": (fx, fy), "rot": fa, "side": "B" if hwcommon.value(fp, "layer").startswith("B.") else "F",
               "attrs": set(str(x) for x in attr[1:] if not isinstance(x, list)), "refs": refs, "pads": [],
               "zone_connect": hwcommon.num(hwcommon.value(fp, "zone_connect"), None)}
        self.fps.append(rec)
        tf = lambda p: (fx + rot(p[0], p[1], fa)[0], fy + rot(p[0], p[1], fa)[1])   # noqa: E731
        for pad in hwcommon.find(fp, "pad"):
            px, py, pa = hwcommon._at(pad)
            cx, cy = tf((px, py))
            size = hwcommon.first(pad, "size", ["size", 0, 0])
            w, h = hwcommon.num(size[1]), hwcommon.num(size[2] if len(size) > 2 else size[1])
            shape = str(pad[3]) if len(pad) > 3 else "rect"
            layers = self._layers([str(l) for l in (hwcommon.first(pad, "layers", []) or [])[1:]])
            drill = hwcommon.first(pad, "drill")
            dval = hwcommon.num(drill[1]) if drill and len(drill) > 1 and not isinstance(drill[1], list) else 0.0
            anchor = hwcommon.value(hwcommon.first(pad, "options", []) or [], "anchor") if shape == "custom" else shape
            if anchor == "circle":
                sh = Shape([(cx, cy)], False, w / 2)
            else:
                sh = Shape(rect_pts(cx, cy, w, h, pa), True)
            if shape == "custom":
                prims = custom_primitives(pad, (cx, cy), pa)
                if prims:
                    sh = MultiShape([sh] + prims)
            rec["pads"].append(len(self.pads))
            self.pads.append({"ref": ref, "num": str(pad[1]), "net": self._net(pad), "layers": layers,
                              "type": str(pad[2]), "drill": dval, "at": (cx, cy), "shape": sh,
                              "size": (w, h), "angle": pa,
                              "zone_connect": hwcommon.num(hwcommon.value(pad, "zone_connect"), None),
                              "fp_zone_connect": rec["zone_connect"],
                              "castellated": any(str(x) == "pad_prop_castellated" for n in hwcommon.find(pad, "property")
                                                 for x in n[1:])})
        court = []
        rec["copper"] = []          # copper graphics of the footprint (an antenna's legs): [(layer, shape)]
        for kind in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
            for g in hwcommon.find(fp, kind):
                layer = hwcommon.value(g, "layer")
                if layer in self.copper:
                    rec["copper"] += [(layer, sh) for sh in custom_primitives([None, ["primitives", [kind.replace("fp_", "gr_")] + g[1:]]],
                                                                          (fx, fy), fa)]
                if layer.endswith("CrtYd"):
                    court += [p for s in self._outline(g, kind.replace("fp_", "gr_"), tf) for p in s[:2]]
                elif layer == "Edge.Cuts":
                    self.edges += self._outline(g, kind.replace("fp_", "gr_"), tf)
        if court and ref:
            self.courtyards[ref] = court

    def _outline(self, g, kind, tf):
        """Edge or courtyard geometry as straight pieces [(a, b)]."""
        if kind in ("gr_line",):
            return [(tf(pt(g, "start")), tf(pt(g, "end")))]
        if kind == "gr_arc":
            a, m, b = tf(pt(g, "start")), tf(pt(g, "mid")), tf(pt(g, "end"))
            return [(a, m), (m, b)]
        if kind == "gr_rect":
            (x1, y1), (x2, y2) = pt(g, "start"), pt(g, "end")
            c = [tf(p) for p in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
            return list(zip(c, c[1:] + c[:1]))
        if kind == "gr_circle":
            (cx, cy), (ex, ey) = pt(g, "center"), pt(g, "end")
            r = math.hypot(ex - cx, ey - cy)
            c = [tf((cx + r * math.cos(k * math.pi / 18), cy + r * math.sin(k * math.pi / 18))) for k in range(36)]
            return list(zip(c, c[1:] + c[:1]))
        c = [tf(p) for p in xy_list(g)]
        return list(zip(c, c[1:] + c[:1])) if len(c) > 1 else []

    def _zone(self, z):
        layers = [hwcommon.value(z, "layer")] if hwcommon.first(z, "layer") else \
            [str(x) for x in (hwcommon.first(z, "layers", []) or [])[1:]]
        layers = self._layers(layers) or [l for l in layers if l]
        fills = {}
        for fpoly in hwcommon.find(z, "filled_polygon"):
            pts = xy_list(fpoly)
            if len(pts) >= 3:
                fills.setdefault(hwcommon.value(fpoly, "layer") or (layers[0] if layers else ""), []).append(
                    Shape(pts, True))
        outline = []
        for poly in hwcommon.find(z, "polygon"):
            outline += xy_list(poly)
        cp = hwcommon.first(z, "connect_pads", []) or []
        mode = next((str(x) for x in cp[1:] if not isinstance(x, list)), "thermal")
        self.zones.append({"name": hwcommon.value(z, "name"), "net": self._net(z), "layers": layers,
                           "keepout": hwcommon.first(z, "keepout") is not None,
                           "no_fill": hwcommon.value(hwcommon.first(z, "keepout", []) or [], "copperpour") == "not_allowed",
                           "no_parts": hwcommon.value(hwcommon.first(z, "keepout", []) or [], "footprints") == "not_allowed",
                           "outline": Shape(outline, True) if len(outline) >= 3 else None, "fills": fills,
                           "connect": {"yes": "solid", "no": "none"}.get(mode, mode),
                           "clearance": hwcommon.num(hwcommon.value(cp, "clearance"), 0.0)})

    # --- queries

    def pad_indices(self, ref, num):
        """Indexes of every pad of ref with this number (a footprint may hold several: an exposed pad
        and its thermal-via pads, for example)."""
        return [i for i, p in enumerate(self.pads) if p["ref"] == ref and p["num"] == num]

    def pad(self, ref, num):
        """The pad REF.NUM, with every pad of that number taken together: layers joined, the shape the
        union of their shapes, the centre that of the largest. None when there is no such pad."""
        found = [self.pads[i] for i in self.pad_indices(ref, num)]
        if len(found) < 2:
            return found[0] if found else None
        main = max(found, key=lambda p: p["shape"].area())
        layers = set(l for p in found for l in p["layers"])
        return {"ref": ref, "num": num, "net": next((p["net"] for p in found if p["net"]), ""),
                "layers": [l for l in self.copper if l in layers], "type": main["type"],
                "drill": max(p["drill"] for p in found), "at": main["at"],
                "shape": MultiShape([p["shape"] for p in found]), "count": len(found)}

    def ref_pads(self, ref):
        return [p for p in self.pads if p["ref"] == ref]

    def has_fills(self):
        return any(z["fills"] for z in self.zones if not z["keepout"])

    def items(self, net, layer):
        """Copper of one net on one layer: [(kind, key, shape)]."""
        out = []
        for i, p in enumerate(self.pads):
            if p["net"] == net and layer in p["layers"]:
                out.append(("pad", i, p["shape"]))
        for i, t in enumerate(self.tracks):
            if t["net"] == net and t["layer"] == layer:
                out.append(("track", i, t["shape"]))
        for i, v in enumerate(self.vias):
            if v["net"] == net and layer in v["layers"]:
                out.append(("via", i, v["shape"]))
        for i, z in enumerate(self.zones):
            if z["net"] == net and not z["keepout"]:
                for j, s in enumerate(z["fills"].get(layer, [])):
                    out.append(("fill", (i, j), s))
        return out

    def connectivity(self, net, layers=None, cross=True):
        """Union-find of a net's copper: {(kind, key, layer): root}. cross joins layers at vias and plated holes."""
        parent = {}

        def find_(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a

        def union(a, b):
            ra, rb = find_(a), find_(b)
            if ra != rb:
                parent[ra] = rb
        for layer in layers or self.copper:
            its = self.items(net, layer)
            for kind, key, _ in its:
                parent[(kind, key, layer)] = (kind, key, layer)
            for i in range(len(its)):
                for j in range(i + 1, len(its)):
                    a, b = its[i], its[j]
                    if boxes_near(a[2].box, b[2].box, EPS) and distance(a[2], b[2], EPS) <= EPS:
                        union((a[0], a[1], layer), (b[0], b[1], layer))
        if cross:
            for node in list(parent):
                kind, key, layer = node
                if kind in ("via", "pad"):
                    for other in parent:
                        if other[0] == kind and other[1] == key and other != node:
                            union(node, other)
        return dict((n, find_(n)) for n in parent)


# ---------------------------------------------------------------- objects

# key:value items of the newer checks: numbers (mm, or percent for drop) and words read as written.
NUMBER_KEYS = ("neck", "run", "branch", "stub", "height", "stroke", "drop", "track", "space", "via", "ring", "gap",
               "route", "near")
WORD_KEYS = ("accept", "match", "onsilk", "label", "row", "centre", "baseline", "side", "direct", "plan", "fixed",
             "parts", "solid", "clear", "skip")


def parse_objects(text, board):
    """Items of a constraint's objects field: [(key, value)]."""
    out = []
    for raw in hwcommon.split_list(text):
        key, sep, val = raw.partition(":")
        if sep and key in NUMBER_KEYS:
            v = hwcommon.num(val.replace("mm", "").replace("%", ""), None)
            if v is None:
                raise InputError("%s needs a number, got %r" % (key, val))
            out.append((key, v))
            continue
        if sep and key in WORD_KEYS:
            out.append((key, val.strip()))
            continue
        if sep and key in ("net", "zone", "layer", "area", "within", "noisy", "allow", "plane", "dielectric", "role",
                           "in", "ref", "pad"):
            if key == "noisy":
                inner = parse_objects(val, board)
                out += [("noisy", x) for x in inner]
                continue
            if key == "area":
                nums = [hwcommon.num(x, None) for x in val.split(",")]
                if len(nums) != 4 or None in nums:
                    raise InputError("area needs x1,y1,x2,y2 in mm, got %r" % val)
                out.append(("area", nums))
                continue
            if key == "plane":
                pnet, _, players = val.rpartition(" on ")
                if not pnet.strip() or not players.strip():
                    raise InputError("plane needs <net> on <layer>, got %r" % val)
                out.append(("plane", (pnet, players)))
                continue
            if key == "pad":
                m = PAD_RE.match(val)
                if not m:
                    raise InputError("pad needs REF.PIN, got %r" % val)
                out.append(("pad", (m.group(1), m.group(2))))
                continue
            if key in ("within",):
                v = hwcommon.num(val.replace("mm", ""), None)
                if v is None:
                    raise InputError("within needs a number in mm, got %r" % val)
                out.append((key, v))
                continue
            if key == "in":
                m = PAD_RE.match(val)
                if not m:
                    raise InputError("in needs REF.PIN, got %r" % val)
                out.append(("in", (m.group(1), m.group(2))))
                continue
            out.append((key, val))
            continue
        nets = set(p["net"] for p in board.pads) | set(t["net"] for t in board.tracks)
        m = PAD_RE.match(raw)
        if "=" in raw:
            left, _, right = raw.partition("=")
            m2 = PAD_RE.match(left)
            if not m2:
                raise InputError("cannot read %r; write REF.PIN=CAP" % raw)
            out.append(("pin_cap", ((m2.group(1), m2.group(2)), right.strip())))
        elif raw in nets or raw.startswith("/"):
            out.append(("net", raw))
        elif m and board.pad(m.group(1), m.group(2)):
            out.append(("pad", (m.group(1), m.group(2))))
        elif DESIGNATOR_RE.match(raw):
            out.append(("ref", raw))
        elif raw == "all":
            out.append(("all", True))
        else:
            raise InputError("cannot read %r: not a pad (REF.PIN), part, net or key:value" % raw)
    return out


def get(objs, key):
    return [v for k, v in objs if k == key]


def item_shapes(board, key, val):
    """Shapes for a pad, part or net item, with a label: [(label, layer, shape)]."""
    out = []
    if key == "pad":
        idx = board.pad_indices(*val)
        if not idx:
            raise InputError("no pad %s.%s on the board" % val)
        out += [("%s.%s" % val, l, board.pads[i]["shape"]) for i in idx for l in board.pads[i]["layers"]]
    elif key == "ref":
        pads = board.ref_pads(val)
        if not pads:
            raise InputError("no part %s on the board" % val)
        out += [("%s.%s" % (val, p["num"]), l, p["shape"]) for p in pads for l in p["layers"]]
    elif key == "net":
        for l in board.copper:
            out += [("%s (%s on %s)" % (val, k, l), l, s) for k, _, s in board.items(val, l) if k != "fill"]
        if not out:
            raise InputError("no copper of net %s on the board" % val)
    return out


def fmt(v):
    return "%.3f" % v


# ---------------------------------------------------------------- checks: each returns (ok, [lines])

def chk_distance(b, objs, limit, ctx):
    things = [(k, v) for k, v in objs if k in ("pad", "ref", "net")]
    if len(things) < 2 or limit is None:
        raise InputError("distance needs two or more pads or parts and a limit in mm")
    anchor = item_shapes(b, *things[0])
    ok, lines = True, []
    for k, v in things[1:]:
        best = None
        for la, layer_a, sa in anchor:
            for lb, layer_b, sb in item_shapes(b, k, v):
                d = distance(sa, sb)
                if best is None or d < best[0]:
                    best = (d, la, lb)
        good = best[0] <= limit + EPS
        ok &= good
        lines.append("%s to %s: %s mm (limit %s)%s" % (best[1], best[2], fmt(best[0]), limit, "" if good else "  TOO FAR"))
    return ok, lines


def island_of(b, net, layer, ref, num):
    """The island on `layer` holding pad REF.NUM: any pad of that number with copper on the layer."""
    conn = b.connectivity(net, [layer], cross=False)
    for idx in b.pad_indices(ref, num):
        if ("pad", idx, layer) in conn:
            return conn[("pad", idx, layer)], conn
    return None, conn


def chk_same_island(b, objs, limit, ctx):
    pads = get(objs, "pad")
    layer = (get(objs, "layer") or ["F.Cu"])[0]
    if len(pads) < 2:
        raise InputError("same_island needs two or more pads (REF.PIN)")
    nets = set()
    for ref, num in pads:
        p = b.pad(ref, num)
        if p is None:
            raise InputError("no pad %s.%s on the board" % (ref, num))
        nets.add(p["net"])
    if len(nets) != 1:
        return False, ["the pads are on different nets: %s" % ", ".join(sorted(nets))]
    net = nets.pop()
    conn = b.connectivity(net, [layer], cross=False)
    groups = {}
    for ref, num in pads:                   # every pad with this number, so a thermal pad's copies count
        roots = set(conn.get(("pad", i, layer)) for i in b.pad_indices(ref, num))
        if len(roots) > 1:
            roots.discard(None)             # copies with no copper on this layer (back-side via pads)
        for root in roots:
            groups.setdefault(root, []).append("%s.%s" % (ref, num))
    if len(groups) == 1 and None not in groups:
        return True, ["%d pads share one %s island on %s" % (len(pads), net, layer)]
    lines = ["%s pieces on %s:" % (len(groups), layer)] + ["  " + ", ".join(g) if r else "  not on %s: %s" % (layer, ", ".join(g))
                                                         for r, g in groups.items()]
    return False, lines


def chk_single_point(b, objs, limit, ctx):
    pads = get(objs, "pad")
    layer = (get(objs, "layer") or ["F.Cu"])[0]
    if not pads:
        raise InputError("single_point needs a pad of the island (REF.PIN)")
    ref, num = pads[0]
    p = b.pad(ref, num)
    if p is None:
        raise InputError("no pad %s.%s on the board" % (ref, num))
    root, conn = island_of(b, p["net"], layer, ref, num)
    if root is None:
        return False, ["%s.%s has no copper on %s" % (ref, num, layer)]
    joins = []
    for (kind, key, l), r in conn.items():
        if r != root:
            continue
        if kind == "via" and len(b.vias[key]["layers"]) > 1:
            joins.append(("via", b.vias[key]["at"]))
        elif kind == "pad" and len(b.pads[key]["layers"]) > 1 and b.pads[key]["drill"] > 0:
            joins.append(("plated hole %s.%s" % (b.pads[key]["ref"], b.pads[key]["num"]), b.pads[key]["at"]))
    if not joins:
        return False, ["the %s island holding %s.%s does not join any other layer" % (layer, ref, num)]
    where = get(objs, "in")
    lines = ["%d joins to other layers: %s" % (len(joins), ", ".join("%s at (%s, %s)" % (k, fmt(a[0]), fmt(a[1]))
                                                                  for k, a in joins))]
    if where:
        q = b.pad(*where[0])
        if q is None:
            raise InputError("no pad %s.%s on the board" % where[0])
        outside = [(k, a) for k, a in joins if not q["shape"].contains(a)]
        if outside:
            return False, lines + ["joins outside %s.%s: %s" % (where[0] + (", ".join("%s at (%s, %s)" % (k, fmt(a[0]), fmt(a[1]))
                                                                               for k, a in outside),))]
        return True, lines + ["every join is inside %s.%s" % where[0]]
    if limit is None:
        raise InputError("single_point needs in:REF.PIN or a limit (largest spread of the joins, mm)")
    spread = max(math.hypot(a[1][0] - c[1][0], a[1][1] - c[1][1]) for a in joins for c in joins)
    return spread <= limit + EPS, lines + ["spread of the joins %s mm (limit %s)" % (fmt(spread), limit)]


def chk_plane_one_piece(b, objs, limit, ctx):
    names, nets, layers = get(objs, "zone"), get(objs, "net"), get(objs, "layer")
    zones = [z for z in b.zones if not z["keepout"] and (z["name"] in names or z["net"] in nets)]
    if not zones:
        raise InputError("no zone named %s or on net %s" % (names or "-", nets or "-"))
    ok, lines = True, []
    for z in zones:
        for l in z["layers"]:
            if layers and l not in layers:
                continue
            k = len(z["fills"].get(l, []))
            good = k == 1
            ok &= good
            lines.append("zone %r (%s) on %s: %s" % (z["name"], z["net"], l, "one piece" if good else
                                                     ("not filled (pour it, or drop --no-repour)" if k == 0 else
                                                      "%d pieces" % k)))
            for neck in get(objs, "neck"):
                if k != 1:
                    continue
                found = neck_pieces(z["fills"][l], neck)
                crumb = (neck / 4.0) ** 2
                parts = [x for x in found if x[0] >= crumb]     # a crumb of core between holes carries nothing
                good = len(parts) <= 1
                ok &= good
                lines.append("    shrunk by half of neck:%s mm: %s%s" % (
                    neck, "one piece" if good else "%d pieces" % len(parts),
                    "; %d crumbs of under %s mm2 between holes not counted" % (len(found) - len(parts), fmt(crumb))
                    if len(found) > len(parts) else ""))
                for area, (x1, y1, x2, y2) in parts[1:6]:
                    lines.append("    a piece of about %.1f mm2 at (%s, %s)-(%s, %s) is joined only through a neck "
                                 "narrower than %s mm" % (area, fmt(x1), fmt(y1), fmt(x2), fmt(y2), neck))
            for cap in get(objs, "run"):
                for L, grp in track_runs(b, l):
                    if L > cap + EPS:
                        ok = False
                        t = b.tracks[grp[0]]
                        lines.append("    a %s track run on %s is %s mm long (limit %s), from (%s, %s)  TOO LONG" % (
                            t["net"], l, fmt(L), cap, fmt(t["pts"][0][0]), fmt(t["pts"][0][1])))
    return ok, lines


def chk_via_count(b, objs, limit, ctx):
    pads, within = get(objs, "pad"), get(objs, "within")
    if not pads or limit is None:
        raise InputError("via_count needs pads (REF.PIN) and a limit (the least number of vias)")
    if not within:
        raise InputError("via_count needs within:<mm>, the distance from the pad the datasheet allows")
    ok, lines = True, []
    for ref, num in pads:
        p = b.pad(ref, num)
        if p is None:
            raise InputError("no pad %s.%s on the board" % (ref, num))
        found = []
        holes = [q["at"] for q in b.pads if q["net"] == p["net"] and q["drill"] > 0 and len(q["layers"]) > 1
                 and not (q["ref"] == ref and q["num"] == num and not p.get("count"))]
        for at in [v["at"] for v in b.vias if v["net"] == p["net"]] + holes:
            d = distance(p["shape"], Shape([at], False, 0.0))
            if d <= within[0] + EPS:
                found.append((d, at[0] - p["at"][0], at[1] - p["at"][1]))
        good = len(found) >= limit
        ok &= good
        lines.append("%s.%s (%s): %d vias within %s mm (need %d)%s" % (ref, num, p["net"], len(found), within[0],
                                                                       int(limit), "" if good else "  TOO FEW"))
        for d, dx, dy in sorted(found, key=lambda f: (f[1], f[2])):
            lines.append("    via at offset (%s, %s) from the pad centre, %s mm from its copper" % (fmt(dx), fmt(dy), fmt(d)))
    return ok, lines


def chk_keepout(b, objs, limit, ctx):
    areas = []
    for a in get(objs, "area"):
        x1, y1, x2, y2 = a
        areas.append(("area %s" % ",".join(str(x) for x in a), Shape([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], True), None))
    for name in get(objs, "zone"):
        z = next((z for z in b.zones if z["name"] == name and z["outline"]), None)
        if z is None:
            raise InputError("no zone or rule area named %r" % name)
        areas.append(("zone %r" % name, z["outline"], z["layers"]))
    if not areas:
        raise InputError("keepout needs area:x1,y1,x2,y2 or zone:<name>")
    allow = set(get(objs, "allow"))
    ok, lines = True, []
    for label, area, zlayers in areas:
        layers = get(objs, "layer") or zlayers or b.copper
        hits = []
        for l in layers:
            for net in sorted(set(p["net"] for p in b.pads) | set(t["net"] for t in b.tracks) |
                              set(v["net"] for v in b.vias) | set(z["net"] for z in b.zones)):
                if net in allow:
                    continue
                for kind, key, s in b.items(net, l):
                    hit = boxes_near(s.box, area.box, 0) and distance(s, area, EPS) <= 0 and overlap_point(s, area)
                    if hit:
                        what = {"pad": lambda k: "pad %s.%s" % (b.pads[k]["ref"], b.pads[k]["num"]),
                                "track": lambda k: "track", "via": lambda k: "via",
                                "fill": lambda k: "fill of zone %r" % b.zones[k[0]]["name"]}[kind](key)
                        hits.append("%s of %s on %s inside at (%s, %s)" % (what, net or "no net", l,
                                                                          fmt(hit[0]), fmt(hit[1])))
        ok &= not hits
        lines.append("%s on %s: %s" % (label, ", ".join(layers), "clear" if not hits else "%d items inside" % len(hits)))
        lines += ["    " + h for h in hits[:20]] + (["    ... %d more" % (len(hits) - 20)] if len(hits) > 20 else [])
    return ok, lines


def overlap_point(s, area):
    """A point where shape s lies inside the area by more than EPS, or None: an item that only touches the
    area's edge is not inside it."""
    if isinstance(s, MultiShape):
        return next((q for q in (overlap_point(x, area) for x in flat(s)) if q), None)
    poly = area.pts
    if s.closed:
        for q in s.pts:
            if depth(q, poly) > EPS:
                return q
        for q in poly:
            if inside(q, s.pts) and min(pt_seg(q, a, c) for a, c in s.edges()) > EPS:
                return q
        for a, c in s.edges():
            for d, e in area.edges():
                if crosses(a, c, d, e):
                    return ((a[0] + c[0]) / 2, (a[1] + c[1]) / 2) if depth(((a[0] + c[0]) / 2, (a[1] + c[1]) / 2), poly) > 0 \
                        else a
        return None
    pts = []
    for a, c in (s.edges() if len(s.pts) > 1 else [(s.pts[0], s.pts[0])]):
        L = math.hypot(c[0] - a[0], c[1] - a[1])
        k = max(1, int(L / 0.05))
        pts += [(a[0] + (c[0] - a[0]) * i / k, a[1] + (c[1] - a[1]) * i / k) for i in range(k + 1)]
    for q in pts:
        if depth(q, poly) > -s.r + EPS:
            return q
    return None


def chk_net_length(b, objs, limit, ctx):
    nets = get(objs, "net")
    if not nets or limit is None:
        raise InputError("net_length needs nets and a limit in mm")
    ok, lines, unrouted = True, [], 0
    for n in nets:
        if not any(t["net"] == n for t in b.tracks):
            unrouted += 1
            lines.append("%s: no track (not routed yet): not measured" % n)
            continue
        length = sum(t["length"] for t in b.tracks if t["net"] == n)
        vias = sum(1 for v in b.vias if v["net"] == n)
        good = length <= limit + EPS
        ok &= good
        lines.append("%s: %s mm of track, %d vias (limit %s mm)%s" % (n, fmt(length), vias, limit, "" if good else "  TOO LONG"))
    return measured(ok, unrouted), lines


def measured(ok, unrouted):
    """A check's result when some of its nets have no track: a fail stays a fail; otherwise None, which
    is reported as "NO TRACK" (not measured), never as a pass."""
    return ok if not ok or not unrouted else None


def chk_noisy_distance(b, objs, limit, ctx):
    quiet = [(k, v) for k, v in objs if k in ("pad", "ref", "net")]
    noisy = [v for k, v in objs if k == "noisy"]
    if not quiet or not noisy or limit is None:
        raise InputError("noisy_distance needs sensitive items, noisy:<item> items and a limit in mm")
    qs = [s for k, v in quiet for s in item_shapes(b, k, v)]
    ns = [s for k, v in noisy for s in item_shapes(b, k, v)]
    same, cross = None, None
    for la, l1, s1 in qs:
        for lb, l2, s2 in ns:
            d = distance(s1, s2)
            if l1 == l2 and (same is None or d < same[0]):
                same = (d, la, lb, l1)
            if cross is None or d < cross[0]:
                cross = (d, la, lb, "%s/%s" % (l1, l2))
    lines = []
    ok = same is None or same[0] >= limit - EPS
    if same:
        lines.append("closest on one layer: %s to %s on %s: %s mm (limit at least %s)%s"
                     % (same[1], same[2], same[3], fmt(same[0]), limit, "" if ok else "  TOO CLOSE"))
    else:
        lines.append("no sensitive and noisy copper share a layer")
    if cross:
        lines.append("closest across layers (plan view): %s to %s (%s): %s mm" % (cross[1], cross[2], cross[3], fmt(cross[0])))
    return ok, lines


def chk_decouple_per_pin(b, objs, limit, ctx):
    pins = [(v, None) for v in get(objs, "pad")] + [(v[0], v[1]) for v in get(objs, "pin_cap")]
    if not pins or limit is None:
        raise InputError("decouple_per_pin needs supply pins (REF.PIN or REF.PIN=CAP) and a limit in mm")
    ok, lines, used = True, [], {}
    for (ref, num), cap in pins:
        p = b.pad(ref, num)
        if p is None:
            raise InputError("no pad %s.%s on the board" % (ref, num))
        cands = []
        for q in b.pads:
            if q["net"] != p["net"] or q["ref"] == ref or not re.match(r"^C\d", q["ref"]):
                continue
            if cap and q["ref"] != cap:
                continue
            others = [x for x in b.ref_pads(q["ref"]) if x is not q]
            if not any(is_ground(x["net"]) for x in others):
                continue
            cands.append((distance(p["shape"], q["shape"]), q["ref"]))
        if not cands:
            ok = False
            lines.append("%s.%s (%s): no capacitor %sbetween this net and ground" % (ref, num, p["net"],
                                                                                    "%s " % cap if cap else ""))
            continue
        d, c = min(cands)
        used.setdefault(c, []).append("%s.%s" % (ref, num))
        good = d <= limit + EPS
        how = ""
        if get(objs, "direct"):
            conn = b.connectivity(p["net"], cross=False)
            pins = set(conn.get(("pad", i, l)) for i in b.pad_indices(ref, num) for l in b.pads[i]["layers"])
            caps = set(conn.get(("pad", i, l)) for i, q in enumerate(b.pads) if q["ref"] == c and q["net"] == p["net"]
                       for l in q["layers"])
            direct = bool((pins & caps) - {None})
            how = "; joined on one layer" if direct else "; joined only through vias and planes  NOT DIRECT"
            good &= direct
        ok &= good
        lines.append("%s.%s (%s): %s at %s mm (limit %s)%s%s" % (ref, num, p["net"], c, fmt(d), limit, how,
                                                               "" if d <= limit + EPS else "  TOO FAR"))
    for c, served in sorted(used.items()):
        if len(served) > 1:
            lines.append("note: %s is the nearest capacitor for %s" % (c, ", ".join(served)))
    return ok, lines


def chk_edge_distance(b, objs, limit, ctx):
    if limit is None:
        raise InputError("edge_distance needs a limit in mm")
    if not b.edges:
        raise InputError("the board has no Edge.Cuts outline")
    refs = list(get(objs, "ref"))
    rows = ctx.get("parts", [])
    for want in get(objs, "dielectric"):
        wanted = CLASS2 if want.lower() in ("class2", "class 2") else (want.upper(),)
        refs += [r for row in rows if row["dielectric"].upper() in wanted for r in hwcommon.split_list(row["refs"])]
    for role in get(objs, "role"):
        refs += [r for row in rows if row["role"] == role for r in hwcommon.split_list(row["refs"])]
    if not refs:
        raise InputError("edge_distance found no parts (name them, or check design/parts.csv dielectric and role)")
    edge = [Shape([a, c]) for a, c in b.edges]
    ok, lines = True, []
    for ref in sorted(set(refs), key=hwcommon.ref_key):
        if ref in b.courtyards:
            pts, what = b.courtyards[ref], "courtyard"
            x1, y1, x2, y2 = bbox(pts)
            body = [Shape([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], True)]
        else:
            body, what = [p["shape"] for p in b.ref_pads(ref)], "pads"
        if not body:
            lines.append("%s: not on the board" % ref)
            ok = False
            continue
        d = min(distance(s, e) for s in body for e in edge)
        good = d >= limit - EPS
        ok &= good
        lines.append("%s (%s): %s mm from the edge (limit at least %s)%s" % (ref, what, fmt(d), limit, "" if good else "  TOO CLOSE"))
    return ok, lines


def chk_ref_plane(b, objs, limit, ctx, step=0.1):
    nets, planes = get(objs, "net"), get(objs, "plane")
    if not nets or not planes:
        raise InputError("ref_plane needs signal nets and plane:<net> on <layer>")
    fills = []
    for pnet, players in planes:
        for z in b.zones:
            if z["net"] == pnet and not z["keepout"]:
                fills += [(players, s) for s in z["fills"].get(players, [])]
        if not any(l == players for l, _ in fills):
            raise InputError("no fill of %s on %s (pour it, or drop --no-repour)" % (pnet, players))
    allowed = limit or 0.0
    ring = max([z["clearance"] for z in b.zones if not z["keepout"] and any(z["net"] == p for p, _ in planes)] or [0.0])
    ok, lines, unrouted = True, [], 0
    for n in nets:
        if not any(t["net"] == n for t in b.tracks):
            unrouted += 1
            lines.append("%s: no track (not routed yet): not measured" % n)
            continue
        bad, total = 0.0, 0.0
        where = []
        for t in b.tracks:
            if t["net"] != n:
                continue
            under = [s for l, s in fills if l != t["layer"]]
            own_pads = [p for p in b.pads if p["net"] == n]
            own_vias = [(v["at"], v["size"] / 2 + ring) for v in b.vias if v["net"] == n]
            for a, c in zip(t["pts"], t["pts"][1:]):
                L = math.hypot(c[0] - a[0], c[1] - a[1])
                k = max(1, int(L / step))
                total += L
                for i in range(k):
                    q = (a[0] + (c[0] - a[0]) * (i + 0.5) / k, a[1] + (c[1] - a[1]) * (i + 0.5) / k)
                    if any(p["net"] == n and p["shape"].contains(q) for p in own_pads):
                        continue                    # the part of the track inside its own pad
                    if any(math.hypot(q[0] - c[0], q[1] - c[1]) <= r + EPS for c, r in own_vias):
                        continue                    # the plane's clearance ring round the net's own via
                    if not any(s.box[0] <= q[0] <= s.box[2] and s.box[1] <= q[1] <= s.box[3] and inside(q, s.pts)
                               for s in under):
                        bad += L / k
                        if len(where) < 3:
                            where.append("(%s, %s) on %s" % (fmt(q[0]), fmt(q[1]), t["layer"]))
        vias = sum(1 for v in b.vias if v["net"] == n)
        good = bad <= allowed + EPS
        ok &= good
        lines.append("%s: %s of %s mm not over the plane%s; %d layer changes (vias)%s" % (
            n, fmt(bad), fmt(total), " (first at %s)" % "; ".join(where) if where else "", vias, "" if good else "  GAP"))
    return measured(ok, unrouted), lines


def chk_via_in_pad(b, objs, limit, ctx):
    refs = get(objs, "ref")
    every = bool(get(objs, "all"))
    if not refs and not every:
        raise InputError("via_in_pad needs parts (REF) or all")
    allowed = int(limit or 0)
    hits = []
    for p in b.pads:
        if not every and p["ref"] not in refs:
            continue
        for v in b.vias:
            if any(l in p["layers"] for l in v["layers"]) and distance(p["shape"], v["shape"]) <= 0:
                hits.append("via at (%s, %s) in pad %s.%s%s" % (fmt(v["at"][0]), fmt(v["at"][1]), p["ref"], p["num"],
                                                               " [%s]" % v["text"] if v["text"] else ""))
    return len(hits) <= allowed, ["%d vias in pads (allowed %d)" % (len(hits), allowed)] + ["    " + h for h in hits]


def endpoint_touches(b, t, q):
    """Does a track end at q touch other copper of its net on its layer?"""
    pin = Shape([q], False, 0.0)
    for kind, key, s in b.items(t["net"], t["layer"]):
        if kind == "track" and b.tracks[key] is t:
            continue
        if boxes_near(s.box, pin.box, t["width"] / 2 + EPS) and distance(s, pin) <= t["width"] / 2 + EPS:
            return True
    return False


def chk_artefacts(b, objs, limit, ctx):
    power = set(get(objs, "net"))
    problems, lines = [], []
    if not b.tracks and not b.has_fills():
        problems.append("the board has no tracks and no filled zones")
    # unrouted connections
    unrouted = 0
    for net in sorted(set(p["net"] for p in b.pads if p["net"])):
        pads = [i for i, p in enumerate(b.pads) if p["net"] == net]
        if len(pads) < 2:
            continue
        conn = b.connectivity(net)
        roots = set()
        for i in pads:
            rs = [conn.get(("pad", i, l)) for l in b.pads[i]["layers"]]
            roots.add(rs[0] if rs else ("pad", i))
        if len(roots) > 1:
            unrouted += len(roots) - 1
            if len(problems) < 40:
                problems.append("net %s: %d separate pieces" % (net, len(roots)))
    lines.append("unrouted connections (from the file): %d" % unrouted)
    if ctx.get("drc") is not None:
        lines.append("unconnected items (KiCad DRC after the re-pour): %d" % ctx["drc"])
    # dangling ends, width steps, duplicates, sharp turns
    ends = {}
    for t in b.tracks:
        for q in (t["pts"][0], t["pts"][-1]):
            ends.setdefault((t["net"], t["layer"], round(q[0], 3), round(q[1], 3)), []).append(t)
            if not endpoint_touches(b, t, q):
                problems.append("dangling track end of %s on %s at (%s, %s)" % (t["net"] or "no net", t["layer"],
                                                                             fmt(q[0]), fmt(q[1])))
    for (net, layer, x, y), ts in sorted(ends.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3])):
        on_pad = any(p["net"] == net and layer in p["layers"] and p["shape"].contains((x, y)) for p in b.pads)
        if len(ts) == 2 and not on_pad:
            t1, t2 = ts
            if net in power and abs(t1["width"] - t2["width"]) > EPS:
                problems.append("width step on %s at (%s, %s): %s to %s mm" % (net, fmt(x), fmt(y), t1["width"], t2["width"]))
            a = t1["pts"][1] if (round(t1["pts"][0][0], 3), round(t1["pts"][0][1], 3)) == (x, y) else t1["pts"][-2]
            c = t2["pts"][1] if (round(t2["pts"][0][0], 3), round(t2["pts"][0][1], 3)) == (x, y) else t2["pts"][-2]
            v1, v2 = (a[0] - x, a[1] - y), (c[0] - x, c[1] - y)
            n1, n2 = math.hypot(*v1), math.hypot(*v2)
            if n1 > EPS and n2 > EPS:
                angle = math.degrees(math.acos(max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))))
                if angle < 90 - 0.5:
                    problems.append("turn sharper than 90 degrees on %s at (%s, %s): %.0f degrees between the tracks"
                                    % (net, fmt(x), fmt(y), angle))
    for i, t in enumerate(b.tracks):
        for u in b.tracks[i + 1:]:
            if t["net"] == u["net"] and t["layer"] == u["layer"] and len(t["pts"]) == 2 == len(u["pts"]):
                a, c = t["pts"]
                if all(pt_seg(q, a, c) <= EPS for q in u["pts"]) or all(pt_seg(q, *u["pts"]) <= EPS for q in t["pts"]):
                    problems.append("duplicate track of %s on %s at (%s, %s)" % (t["net"], t["layer"], fmt(a[0]), fmt(a[1])))
    # vias joined on fewer than two layers
    for v in b.vias:
        layers = 0
        for l in v["layers"]:
            if any(not (k == "via" and b.vias[key] is v) and distance(s, v["shape"], EPS) <= EPS
                   for k, key, s in b.items(v["net"], l)):
                layers += 1
        if layers < 2:
            problems.append("via of %s at (%s, %s) joins copper on %d layer%s" % (
                v["net"] or "no net", fmt(v["at"][0]), fmt(v["at"][1]), layers, "" if layers == 1 else "s"))
    # Z joins between aligned pads of a two-pad net
    for net in sorted(set(p["net"] for p in b.pads if p["net"])):
        pads = [p for p in b.pads if p["net"] == net]
        tracks = [t for t in b.tracks if t["net"] == net]
        if len(pads) == 2 and len(tracks) > 1 and not any(v["net"] == net for v in b.vias):
            (x1, y1), (x2, y2) = pads[0]["at"], pads[1]["at"]
            straight = all(pt_seg(q, (x1, y1), (x2, y2)) <= EPS for t in tracks for q in t["pts"])
            if (abs(x1 - x2) < 0.01 or abs(y1 - y2) < 0.01) and len(set(t["layer"] for t in tracks)) == 1 \
                    and not straight:
                problems.append("Z join on %s: %d tracks between aligned pads %s.%s and %s.%s" % (
                    net, len(tracks), pads[0]["ref"], pads[0]["num"], pads[1]["ref"], pads[1]["num"]))
    lines.append("starved thermal connections: not read from the file; KiCad's DRC reports them (starved_thermal)")
    return not problems, lines + problems


# ---------------------------------------------------------------- checks of the board release

def pad_label(p):
    return "%s.%s" % (p["ref"], p["num"])


def footprint_of(b, ref):
    fp = next((f for f in b.fps if f["ref"] == ref), None)
    if fp is None:
        raise InputError("no part %s on the board" % ref)
    return fp


def depth(q, poly):
    """How far point q lies inside polygon poly (negative: outside), in mm."""
    d = min(pt_seg(q, a, c) for a, c in zip(poly, poly[1:] + poly[:1]))
    return d if inside(q, poly) else -d


def flat(s):
    """The plain shapes of a shape: itself, or every part of a MultiShape (a custom pad, pads of one number)."""
    return [x for part in s.parts for x in flat(part)] if isinstance(s, MultiShape) else [s]


def shape_points(s, n=16):
    """Points on a shape's outline: the corners of a polygon, points round a circle or a round-ended line."""
    if isinstance(s, MultiShape):
        return [q for part in flat(s) for q in shape_points(part, n)]
    if s.closed:
        return list(s.pts)
    out = []
    for c in s.pts:
        out += [(c[0] + s.r * math.cos(2 * math.pi * k / n), c[1] + s.r * math.sin(2 * math.pi * k / n)) for k in range(n)]
    return out


def xy_poly(text):
    """A polygon written "x y;x y;..." (design/floorplan.csv area), as points; None when it cannot be read."""
    pts = []
    for part in (text or "").split(";"):
        nums = part.replace(",", " ").split()
        if not nums:
            continue
        if len(nums) != 2 or hwcommon.num(nums[0], None) is None or hwcommon.num(nums[1], None) is None:
            return None
        pts.append((float(nums[0]), float(nums[1])))
    return pts if len(pts) >= 3 else None


def floorplan(ctx):
    """Rows of design/floorplan.csv with "_poly" (points) added. Rows that cannot be read raise InputError."""
    rows = hwcommon.read_table(os.path.join(ctx.get("design", ""), "floorplan.csv"))
    for r in rows:
        if r["kind"] not in hwcommon.FLOORPLAN_KINDS:
            raise InputError("design/floorplan.csv line %d: kind %r is not %s" % (r["_line"], r["kind"],
                                                                               ", ".join(hwcommon.FLOORPLAN_KINDS)))
        r["_poly"] = xy_poly(r["area"])
        if r["_poly"] is None:
            raise InputError("design/floorplan.csv line %d: area %r is not a polygon of three or more \"x y\" points"
                             " joined by ';'" % (r["_line"], r["area"]))
    return rows


def area_polys(b, objs, ctx):
    """[(label, points, layers or None)] of the areas named by area:, zone: (a rule area or zone of the board)
    and plan: (a row of design/floorplan.csv)."""
    out = []
    for a in get(objs, "area"):
        x1, y1, x2, y2 = a
        out.append(("area %s" % ",".join("%g" % x for x in a), [(x1, y1), (x2, y1), (x2, y2), (x1, y2)], None))
    for name in get(objs, "zone"):
        z = next((z for z in b.zones if z["name"] == name and z["outline"]), None)
        if z is None:
            raise InputError("no zone or rule area named %r" % name)
        out.append(("zone %r" % name, z["outline"].pts, z["layers"]))
    plan = get(objs, "plan")
    if plan:
        rows = floorplan(ctx)
        for name in plan:
            r = next((r for r in rows if r["name"] == name), None)
            if r is None:
                raise InputError("no row named %r in design/floorplan.csv" % name)
            out.append(("%s %r (floorplan.csv)" % (r["kind"], name), r["_poly"], None))
    return out


def chk_pad_snap(b, objs, limit, ctx):
    """Every run of track that ends inside a pad of its own net ends at the pad's anchor."""
    tol = limit if limit is not None else 0.0005
    refs, nets = set(get(objs, "ref")), set(get(objs, "net"))
    every = bool(get(objs, "all")) or not (refs or nets)
    accepted = set(get(objs, "accept"))
    key = lambda q: (round(q[0], 6), round(q[1], 6))            # noqa: E731
    found, checked = [], 0
    for p in b.pads:
        if not p["net"] or not (every or p["ref"] in refs or p["net"] in nets):
            continue
        for layer in p["layers"]:
            pcs = [i for i, t in enumerate(b.tracks) if t["net"] == p["net"] and t["layer"] == layer
                   and (p["shape"].contains(t["pts"][0]) or p["shape"].contains(t["pts"][-1]))]
            if not pcs:
                continue
            checked += 1
            ends = dict((i, {key(b.tracks[i]["pts"][0]), key(b.tracks[i]["pts"][-1])}) for i in pcs)
            seen = set()
            for i in pcs:
                if i in seen:
                    continue
                grp, todo = [], [i]
                seen.add(i)
                while todo:
                    k = todo.pop()
                    grp.append(k)
                    for j in pcs:
                        if j not in seen and ends[k] & ends[j]:
                            seen.add(j)
                            todo.append(j)
                inside_ = [q for k in grp for q in (b.tracks[k]["pts"][0], b.tracks[k]["pts"][-1]) if p["shape"].contains(q)]
                gap = lambda q: math.hypot(q[0] - p["at"][0], q[1] - p["at"][1])      # noqa: E731
                if not any(gap(q) <= tol for q in inside_):
                    q = min(inside_, key=gap)
                    found.append((pad_label(p), p["net"], layer, q, gap(q)))
    bad = [f for f in found if f[0] not in accepted]
    gone = sorted(accepted - set(f[0] for f in found))
    lines = ["%d pad layers with track ends checked; %d runs end off the anchor (%d accepted)" % (
        checked, len(found), len(found) - len(bad))]
    for lab, net, layer, q, g in found:
        lines.append("%s%s (%s) on %s: a run ends at (%s, %s), %s mm from the anchor" % (
            "accepted: " if lab in accepted else "", lab, net, layer, fmt(q[0]), fmt(q[1]), fmt(g)))
    lines += ["accept:%s is not needed any more (the runs reach the anchor): take it off the list" % g for g in gone]
    return not bad and not gone, lines


def chk_contain(b, objs, limit, ctx):
    """Parts wholly inside an area: courtyard and pads, at least `limit` mm inside its edge."""
    refs = get(objs, "ref")
    areas = area_polys(b, objs, ctx)
    if not refs or len(areas) != 1:
        raise InputError("contain needs parts (REF) and one area (area:, zone: or plan:)")
    label, poly, _ = areas[0]
    margin = limit or 0.0
    ok, lines = True, []
    for ref in refs:
        fp = footprint_of(b, ref)
        pts = [("courtyard", q) for q in b.courtyards.get(ref, [])]
        pts += [("pad %s" % b.pads[i]["num"], q) for i in fp["pads"] for q in shape_points(b.pads[i]["shape"])]
        pts += [("copper on %s" % l, q) for l, sh in fp["copper"] for q in shape_points(sh)]
        if not pts:
            raise InputError("%s has no courtyard and no pads" % ref)
        what, q = min(pts, key=lambda wq: depth(wq[1], poly))
        d = depth(q, poly)
        good = d >= margin - EPS
        ok &= good
        lines.append("%s in %s: the worst point (%s at %s, %s) is %s mm %s the edge (at least %s inside)%s" % (
            ref, label, what, fmt(q[0]), fmt(q[1]), fmt(abs(d)), "inside" if d >= 0 else "OUTSIDE", fmt(margin),
            "" if good else "  NOT CONTAINED"))
    return ok, lines


def stack_groups(rows):
    """The copper and dielectric rows of design/stackup.csv as board layers: consecutive dielectric rows of one
    kind under one layer name are the sub-layers of one dielectric."""
    out = []
    for r in rows:
        if r["kind"] in ("copper", "prepreg", "core"):
            if out and r["kind"] != "copper" and out[-1][0]["kind"] == r["kind"] and r["layer"] \
                    and out[-1][0]["layer"] == r["layer"]:
                out[-1].append(r)
            else:
                out.append([r])
    return out


def chk_stackup(b, objs, limit, ctx):
    """The board file's stack-up against design/stackup.csv, the record in force."""
    rows = hwcommon.read_table(os.path.join(ctx.get("design", ""), "stackup.csv"))
    if not rows:
        raise InputError("design/stackup.csv is missing or has no rows")
    tol = limit if limit is not None else 0.0001
    bad, lines = [], []
    for r in rows:
        if r["kind"] not in hwcommon.STACKUP_KINDS:
            bad.append("design/stackup.csv line %d: kind %r is not %s" % (r["_line"], r["kind"],
                                                                         ", ".join(hwcommon.STACKUP_KINDS)))
    head = rows[0]
    if head["kind"] != "board":
        bad.append("design/stackup.csv: the first row must be kind board (the ordered thickness and stack-up code)")
    else:
        want = hwcommon.num(head["thickness_mm"], None)
        lines.append("stack-up %s, ordered thickness %s mm, record %s" % (head["material"] or "(no code)",
                                                                          head["thickness_mm"], head["source"] or "none"))
        if want is None:
            bad.append("design/stackup.csv board row: thickness_mm %r is not a number" % head["thickness_mm"])
        elif b.thickness is None or abs(b.thickness - want) > tol:
            bad.append("board thickness %s mm in the board file, the record says %s mm" % (b.thickness, want))
        src = head["source"].strip()
        if not src:
            bad.append("design/stackup.csv board row: no source (the dated record file)")
        elif not os.path.isfile(os.path.join(ctx.get("root", ""), src)):
            bad.append("design/stackup.csv board row: source %s is not in the project" % src)
    groups = stack_groups(rows)
    have = [s for s in b.stackup if s["type"] in ("copper", "prepreg", "core")]
    if not b.stackup:
        bad.append("the board file has no stack-up")
    elif len(groups) != len(have):
        bad.append("the record has %d copper and dielectric layers, the board %d (%s)" % (
            len(groups), len(have), ", ".join(s["name"] for s in have)))
    for g, s in zip(groups, have):
        r = g[0]
        name = s["name"]
        if r["layer"] and r["layer"] != name:
            bad.append("%s: the record names this layer %s" % (name, r["layer"]))
        if r["kind"] != s["type"]:
            bad.append("%s is %s in the board, %s in the record" % (name, s["type"], r["kind"]))
        want_t = [hwcommon.num(x["thickness_mm"], None) for x in g]
        got_t = s["thicknesses"] or [s["thickness"]]
        if len(want_t) != len(got_t):
            bad.append("%s has %d sub-layers in the board, %d in the record" % (name, len(got_t), len(want_t)))
        for k, (w, t) in enumerate(zip(want_t, got_t)):
            if w is None or abs(w - t) > tol:
                bad.append("%s%s thickness %s mm, the record says %s" % (name, " sub-layer %d" % (k + 1) if len(g) > 1 else "",
                                                                         t, g[k]["thickness_mm"]))
        for k, x in enumerate(g):
            if x["material"] and r["kind"] != "copper":
                got = s["materials"][k] if k < len(s["materials"]) else ""
                if not got.replace(" ", "").lower().startswith(x["material"].replace(" ", "").lower()):
                    bad.append("%s material %r, the record says %r" % (name, got, x["material"]))
            if x["dk"]:
                want = hwcommon.num(x["dk"], None)
                got = s["ers"][k] if k < len(s["ers"]) else None
                if want is None or got is None or abs(want - got) > 0.005:
                    bad.append("%s dielectric constant %s, the record says %s" % (name, got, x["dk"]))
    masks = [s for s in b.stackup if "mask" in s["type"].lower()]
    for r, s in zip([r for r in rows if r["kind"] == "mask"], masks):
        if r["thickness_mm"] and abs(hwcommon.num(r["thickness_mm"], -1) - s["thickness"]) > tol:
            bad.append("%s thickness %s mm, the record says %s" % (s["name"], s["thickness"], r["thickness_mm"]))
        if r["dk"] and abs(hwcommon.num(r["dk"], -1) - s["er"]) > 0.005:
            bad.append("%s dielectric constant %s, the record says %s" % (s["name"], s["er"], r["dk"]))
    lines.append("%d copper and dielectric layers compared, %d masks; total %s mm of copper and dielectric" % (
        min(len(groups), len(have)), len(masks), fmt(sum(sum(s["thicknesses"] or [s["thickness"]]) for s in have))))
    return not bad, lines + bad


def track_graph(b, net):
    """Track pieces of a net as a graph: {node: [(other node, track index, length)]}, nodes the rounded ends."""
    key = lambda q: (round(q[0], 4), round(q[1], 4))             # noqa: E731
    g = {}
    for i, t in enumerate(b.tracks):
        if t["net"] != net:
            continue
        a, c = key(t["pts"][0]), key(t["pts"][-1])
        g.setdefault(a, []).append((c, i, t["length"]))
        g.setdefault(c, []).append((a, i, t["length"]))
    return g


def nodes_in(b, g, pad):
    return [n for n in g if pad["shape"].contains(n)]


def shortest(g, starts, goals):
    """Track indexes of the shortest path from any start node to any goal node, or None."""
    import heapq
    dist, prev, heap = {}, {}, []
    for s in starts:
        dist[s] = 0.0
        heap.append((0.0, s))
    heapq.heapify(heap)
    goals = set(goals)
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist.get(n, 1e18):
            continue
        if n in goals:
            path = []
            while n in prev:
                n, i = prev[n]
                path.append(i)
            return path
        for m, i, L in g.get(n, []):
            if d + L < dist.get(m, 1e18):
                dist[m] = d + L
                prev[m] = (n, i)
                heapq.heappush(heap, (d + L, m))
    return None


def chk_path_width(b, objs, limit, ctx):
    """A controlled line as a series path between named pads, at its full width, with its branches classed."""
    pads = get(objs, "pad")
    if len(pads) < 2 or limit is None:
        raise InputError("path_width needs the pads along the line in order (REF.PIN) and a limit (the least width)")
    allow, match = get(objs, "allow"), set(get(objs, "match"))
    branch_cap, stub_cap = (get(objs, "branch") or [None])[0], (get(objs, "stub") or [None])[0]
    holders = []
    for a in allow:
        m = PAD_RE.match(a)
        if m and b.pad(m.group(1), m.group(2)):
            holders.append(("pad " + a, b.pad(m.group(1), m.group(2))["shape"]))
        elif a in b.courtyards:
            x1, y1, x2, y2 = bbox(b.courtyards[a])
            holders.append(("courtyard of " + a, Shape([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], True)))
        else:
            raise InputError("allow:%s is neither a pad nor a part with a courtyard" % a)
    ok, lines, unrouted = True, [], 0
    ps = []
    for ref, num in pads:
        p = b.pad(ref, num)
        if p is None:
            raise InputError("no pad %s.%s on the board" % (ref, num))
        ps.append(p)
    for pa, pb in zip(ps, ps[1:]):
        if pa["net"] != pb["net"]:
            continue                                    # a part between them, not copper
        net = pa["net"]
        g = track_graph(b, net)
        if not g:
            unrouted += 1
            lines.append("%s to %s (%s): no track (not routed yet): not measured" % (pad_label(pa), pad_label(pb), net))
            continue
        path = shortest(g, nodes_in(b, g, pa), nodes_in(b, g, pb))
        if path is None:
            ok = False
            lines.append("%s to %s (%s): no track path joins them" % (pad_label(pa), pad_label(pb), net))
            continue
        series = set(path)
        thin, necks = [], []
        for i in sorted(series):
            t = b.tracks[i]
            if t["width"] >= limit - EPS:
                continue
            h = next((name for name, s in holders if all(s.contains(q) for q in (t["pts"][0], t["pts"][-1]))), None)
            (necks if h else thin).append((t, h))
        length = sum(b.tracks[i]["length"] for i in series)
        lines.append("%s to %s (%s): series path %s mm in %d pieces, widths %s mm (limit %s)%s" % (
            pad_label(pa), pad_label(pb), net, fmt(length), len(series),
            ", ".join(sorted(set("%g" % b.tracks[i]["width"] for i in series))), limit,
            "" if not thin else "  THIN"))
        for t, h in necks:
            lines.append("    neck %s mm at (%s, %s), inside the %s (allowed)" % (t["width"], fmt(t["pts"][0][0]),
                                                                              fmt(t["pts"][0][1]), h))
        for t, _ in thin:
            ok = False
            lines.append("    piece %s mm wide from (%s, %s) to (%s, %s) on %s  UNDER %s" % (
                t["width"], fmt(t["pts"][0][0]), fmt(t["pts"][0][1]), fmt(t["pts"][-1][0]), fmt(t["pts"][-1][1]),
                t["layer"], limit))
        # branches: the net's other track pieces that hang off the series path
        on_path = set(n for n in g for _, i, _ in g[n] if i in series)
        rest = set(i for n in g for _, i, _ in g[n]) - series
        seen = set()
        for i in sorted(rest):
            if i in seen:
                continue
            comp, todo = [], [i]
            seen.add(i)
            while todo:
                k = todo.pop()
                comp.append(k)
                t = b.tracks[k]
                for q in (t["pts"][0], t["pts"][-1]):
                    for _, j, _ in g.get((round(q[0], 4), round(q[1], 4)), []):
                        if j in rest and j not in seen:
                            seen.add(j)
                            todo.append(j)
            ends = set((round(q[0], 4), round(q[1], 4)) for k in comp for q in (b.tracks[k]["pts"][0], b.tracks[k]["pts"][-1]))
            if not ends & on_path:
                continue
            L = sum(b.tracks[k]["length"] for k in comp)
            w = min(b.tracks[k]["width"] for k in comp)
            reach = sorted(set(pad_label(q) for q in b.pads if q["net"] == net and q is not pa and q is not pb
                               and pad_label(q) not in (pad_label(pa), pad_label(pb))
                               and any(q["shape"].contains(e) for e in ends)))
            if any(r.split(".")[0] in match for r in reach):
                lines.append("    match branch to %s: %s mm, least width %s mm" % (", ".join(reach), fmt(L), w))
            elif reach:
                over = branch_cap is not None and L > branch_cap + EPS
                ok &= not over
                lines.append("    branch to %s (not a match part): %s mm, least width %s mm%s" % (
                    ", ".join(reach), fmt(L), w, "  LONGER THAN %s" % branch_cap if over else ""))
            else:
                lines.append("    open branch (a tuning stub as drawn?): %s mm, least width %s mm%s" % (
                    fmt(L), w, "  (over %s mm)" % stub_cap if stub_cap is not None and L > stub_cap + EPS else ""))
    return measured(ok, unrouted), lines


def pad_connection(b, p):
    """How a pad joins a fill: (mode, where the setting comes from). Pad setting, else footprint, else zone."""
    names = {0: "none", 1: "thermal", 2: "solid", 3: "thru_hole_only"}
    if p.get("zone_connect") is not None:
        return names.get(int(p["zone_connect"]), "?"), "the pad"
    if p.get("fp_zone_connect") is not None:
        return names.get(int(p["fp_zone_connect"]), "?"), "the footprint"
    modes = sorted(set(z["connect"] for z in b.zones if z["net"] == p["net"] and not z["keepout"]
                       and set(z["layers"]) & set(p["layers"])))
    return ("/".join(modes) or "no zone"), "the zone"


def outline_samples(s, step=0.05, out=0.02):
    """Points just outside a pad's edge, every `step` mm."""
    if not s.closed:
        n = max(12, int(2 * math.pi * s.r / step))
        pts = [(c[0] + (s.r + out) * math.cos(2 * math.pi * k / n), c[1] + (s.r + out) * math.sin(2 * math.pi * k / n))
               for c in ([s.pts[0]] if len(s.pts) == 1 else [s.pts[0], s.pts[-1]]) for k in range(n)]
        for a, c in zip(s.pts, s.pts[1:]):
            L = math.hypot(c[0] - a[0], c[1] - a[1])
            if L < EPS:
                continue
            nx, ny = (c[1] - a[1]) / L, -(c[0] - a[0]) / L
            k = max(1, int(L / step))
            for i in range(k):
                q = (a[0] + (c[0] - a[0]) * (i + 0.5) / k, a[1] + (c[1] - a[1]) * (i + 0.5) / k)
                pts += [(q[0] + nx * (s.r + out), q[1] + ny * (s.r + out)), (q[0] - nx * (s.r + out), q[1] - ny * (s.r + out))]
        return [q for q in pts if not s.contains(q)]
    cx, cy = s.centre()
    pts = []
    for a, c in s.edges():
        L = math.hypot(c[0] - a[0], c[1] - a[1])
        if L < EPS:
            continue
        nx, ny = (c[1] - a[1]) / L, -(c[0] - a[0]) / L
        mx, my = (a[0] + c[0]) / 2, (a[1] + c[1]) / 2
        if nx * (mx - cx) + ny * (my - cy) < 0:
            nx, ny = -nx, -ny
        k = max(1, int(L / step))
        pts += [(a[0] + (c[0] - a[0]) * (i + 0.5) / k + nx * out, a[1] + (c[1] - a[1]) * (i + 0.5) / k + ny * out)
                for i in range(k)]
    return pts


def chk_pad_join(b, objs, limit, ctx):
    """A pad joined solid to its fill: share of its edge that meets the fill, the connection setting, a via near."""
    pads = get(objs, "pad")
    if not pads or limit is None:
        raise InputError("pad_join needs pads (REF.PIN) and a limit (the least share of the pad's edge on the fill, %)")
    near = (get(objs, "near") or [None])[0]
    ok, lines = True, []
    for ref, num in pads:
        p = b.pad(ref, num)
        if p is None:
            raise InputError("no pad %s.%s on the board" % (ref, num))
        shapes = flat(p["shape"])
        fills = [s for z in b.zones if z["net"] == p["net"] and not z["keepout"] for l in p["layers"]
                 for s in z["fills"].get(l, [])]
        own = [sh for f in b.fps if f["ref"] == ref for l, sh in f["copper"] if l in p["layers"]]
        no_fill = [z for z in b.zones if z["keepout"] and z["no_fill"] and z["outline"] and set(z["layers"]) & set(p["layers"])]
        samples = [q for k, sh in enumerate(shapes) for q in outline_samples(sh)
                   if not any(o.contains(q) for j, o in enumerate(shapes) if j != k)     # the outline of the union
                   and not any(o.contains(q) for o in own)          # less where the part's own copper meets it
                   and not any(inside(q, z["outline"].pts) for z in no_fill)]      # and where no fill may go
        left = sum(len(outline_samples(sh)) for sh in shapes) - len(samples)
        on = sum(1 for q in samples if any(s.box[0] <= q[0] <= s.box[2] and s.box[1] <= q[1] <= s.box[3]
                                           and inside(q, s.pts) for s in fills))
        share = 100.0 * on / len(samples) if samples else 0.0
        mode, src = pad_connection(b, p)
        good = share >= limit - EPS and mode == "solid"
        line = "%s.%s (%s): %.0f %% of its edge meets the fill (limit %s %%%s); connection %s (set by %s)" % (
            ref, num, p["net"], share, limit, "; the edge under the part's own copper or in a keep-out with no fill"
            " left out" if left else "", mode, src)
        if not fills:
            line += "; no fill of %s on its layers (pour it, or drop --no-repour)" % p["net"]
        if near is not None:
            vs = [distance(p["shape"], Shape([v["at"]], False, v["size"] / 2)) for v in b.vias if v["net"] == p["net"]]
            d = min(vs) if vs else None
            good &= d is not None and d <= near + EPS
            line += "; nearest %s via %s mm from the pad (limit %s)" % (p["net"], fmt(d) if d is not None else "none", near)
        ok &= good
        lines.append(line + ("" if good else "  NOT JOINED SOLID"))
    return ok, lines


def zones_named(b, objs):
    names, nets, layers = get(objs, "zone"), get(objs, "net"), get(objs, "layer")
    zones = [z for z in b.zones if not z["keepout"] and (z["name"] in names or z["net"] in nets)]
    if not zones:
        raise InputError("no zone named %s or on net %s" % (names or "-", nets or "-"))
    return [(z, l) for z in zones for l in z["layers"] if not layers or l in layers]


def chk_fill_area(b, objs, limit, ctx):
    """Each zone's poured area: at least `limit` mm2, and (baseline:<board file>) no drop of more than drop:% against
    the same zone on another board, the last build."""
    picked = zones_named(b, objs)
    base = get(objs, "baseline")
    if limit is None and not base:
        raise InputError("fill_area needs a limit (the least poured area, mm2) or baseline:<board file>")
    drop = (get(objs, "drop") or [20.0])[0]
    old = {}
    if base:
        path = base[0] if os.path.isabs(base[0]) or os.path.isfile(base[0]) else os.path.join(ctx.get("root", ""), base[0])
        if not os.path.isfile(path):
            raise InputError("baseline board %s not found" % base[0])
        for z in Board(path).zones:
            for l, fs in z["fills"].items():
                old[(z["name"], z["net"], l)] = sum(s.area() for s in fs)
    ok, lines = True, []
    for z, l in picked:
        area = sum(s.area() for s in z["fills"].get(l, []))
        good = limit is None or area >= limit - EPS
        line = "zone %r (%s) on %s: %.2f mm2 poured in %d pieces" % (z["name"], z["net"], l, area, len(z["fills"].get(l, [])))
        if limit is not None:
            line += " (limit at least %s)" % limit
        if base:
            was = old.get((z["name"], z["net"], l))
            if was is None:
                line += "; not in the baseline"
            else:
                fell = was > 0 and area < was * (1 - drop / 100.0) - EPS
                good &= not fell
                line += "; baseline %.2f mm2 (%+.0f %%, a drop of more than %g %% fails)" % (
                    was, (area - was) / was * 100 if was else 0.0, drop)
        ok &= good
        lines.append(line + ("" if good else "  TOO SMALL"))
    return ok, lines


def raster(polys, box, step):
    """Rows of cells (Python ints as bit rows) whose centres lie inside the polygons (even-odd)."""
    x0, y0, x1, y1 = box
    edges = [(a, c) for poly in polys for a, c in zip(poly, poly[1:] + poly[:1]) if a[1] != c[1]]
    rows = []
    for r in range(int((y1 - y0) / step) + 1):
        y = y0 + (r + 0.5) * step
        xs = sorted(a[0] + (y - a[1]) * (c[0] - a[0]) / (c[1] - a[1]) for a, c in edges if (a[1] > y) != (c[1] > y))
        m = 0
        for i in range(0, len(xs) - 1, 2):
            c0 = int(math.ceil((xs[i] - x0) / step - 0.5))
            c1 = int(math.floor((xs[i + 1] - x0) / step - 0.5))
            if c1 >= c0 >= 0:
                m |= ((1 << (c1 - c0 + 1)) - 1) << c0
        rows.append(m)
    return rows


def erode(rows, k):
    """The cells whose whole disc of radius k cells lies inside."""
    cache = {}

    def h(i, w):
        if (i, w) not in cache:
            m = out = rows[i]
            for s in range(1, w + 1):
                out &= (m << s) & (m >> s)
            cache[(i, w)] = out
        return cache[(i, w)]
    res = []
    for r in range(len(rows)):
        acc = None
        for dy in range(-k, k + 1):
            rr = r + dy
            if rr < 0 or rr >= len(rows):
                acc = 0
                break
            v = h(rr, int(math.sqrt(k * k - dy * dy)))
            acc = v if acc is None else acc & v
            if not acc:
                break
        res.append(acc or 0)
    return res


def runs_of(m):
    out, i = [], 0
    while m:
        tz = (m & -m).bit_length() - 1
        m >>= tz
        i += tz
        ones = (~m & (m + 1)).bit_length() - 1
        out.append((i, i + ones - 1))
        m >>= ones
        i += ones
    return out


def pieces(rows):
    """Connected pieces of a bit-row raster: [(cells, (r0, c0, r1, c1))], largest first."""
    parent, info, prev = {}, {}, []

    def find_(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for r, m in enumerate(rows):
        cur = []
        for (a, c) in runs_of(m):
            k = (r, a)
            parent[k] = k
            info[k] = (c - a + 1, (r, a, r, c))
            for (pa, pc) in prev:
                if pa <= c and a <= pc:
                    ra, rb = find_((r - 1, pa)), find_(k)
                    if ra != rb:
                        parent[rb] = ra
            cur.append((a, c))
        prev = cur
    comp = {}
    for k, (n, box) in info.items():
        root = find_(k)
        cn, cb = comp.get(root, (0, None))
        cb = box if cb is None else (min(cb[0], box[0]), min(cb[1], box[1]), max(cb[2], box[2]), max(cb[3], box[3]))
        comp[root] = (cn + n, cb)
    return sorted(comp.values(), key=lambda x: -x[0])


def neck_pieces(fills, neck):
    """Pieces of a fill shrunk by half the neck width: one piece means no neck narrower than `neck` joins it."""
    polys = [s.pts for s in fills]
    box = bbox([q for p in polys for q in p])
    step = max(0.01, min(0.05, neck / 8.0))
    k = max(1, int(round(neck / 2.0 / step)))
    core = erode(raster(polys, box, step), k)
    out = []
    for n, (r0, c0, r1, c1) in pieces(core):
        out.append((n * step * step, (box[0] + c0 * step, box[1] + r0 * step, box[0] + (c1 + 1) * step,
                                      box[1] + (r1 + 1) * step)))
    return out


def track_runs(b, layer):
    """Tracks on one layer joined end to end: [(length, [track indexes])]."""
    key = lambda q: (round(q[0], 4), round(q[1], 4))             # noqa: E731
    idx = [i for i, t in enumerate(b.tracks) if t["layer"] == layer]
    ends = dict((i, {key(b.tracks[i]["pts"][0]), key(b.tracks[i]["pts"][-1])}) for i in idx)
    seen, out = set(), []
    for i in idx:
        if i in seen:
            continue
        grp, todo = [], [i]
        seen.add(i)
        while todo:
            k = todo.pop()
            grp.append(k)
            for j in idx:
                if j not in seen and ends[k] & ends[j] and b.tracks[j]["net"] == b.tracks[k]["net"]:
                    seen.add(j)
                    todo.append(j)
        out.append((sum(b.tracks[k]["length"] for k in grp), grp))
    return out


def chk_escape(b, objs, limit, ctx):
    """Exits from each side of a fine-pitch part through the ring the placement leaves (see the file header)."""
    refs = get(objs, "ref")
    track, space = (get(objs, "track") or [None])[0], (get(objs, "space") or [None])[0]
    if len(refs) != 1 or track is None or space is None:
        raise InputError("escape needs one part (REF), track:<mm> and space:<mm>; ring:<mm> or via:<mm> sets the ring")
    via = (get(objs, "via") or [None])[0]
    ring = (get(objs, "ring") or [None])[0] or (via if via is not None else 2 * track) + 2 * space
    sides_wanted = set(x.strip().lower() for s in get(objs, "side") for x in s.split(","))
    spare = int(limit or 0)
    ref = refs[0]
    fp = footprint_of(b, ref)
    fx, fy = fp["at"]
    loc = lambda q: rot(q[0] - fx, q[1] - fy, -fp["rot"])             # noqa: E731
    own = [b.pads[i] for i in fp["pads"]]
    areas = sorted(p["shape"].area() for p in own)
    big = areas[-1] if len(own) > 2 and areas[-1] >= 4 * areas[len(areas) // 2] else None
    pins = [p for p in own if p["net"] and p["shape"].area() != big]
    if not pins:
        raise InputError("%s has no pads with a net" % ref)
    elsewhere = {}
    for p in b.pads:
        if p["ref"] != ref and p["net"]:
            elsewhere[p["net"]] = True
    pl = [(p, loc(p["at"]), [loc(q) for q in shape_points(p["shape"])]) for p in pins]
    xs, ys = [c[0] for _, c, _ in pl], [c[1] for _, c, _ in pl]
    sides = {"right": (0, max(xs), 1), "left": (0, min(xs), -1), "bottom": (1, max(ys), 1), "top": (1, min(ys), -1)}
    others = [(p, [loc(q) for q in shape_points(p["shape"])]) for p in b.pads if p["ref"] != ref]
    mine = set(p["net"] for p in own if p["net"])
    inner = [l for l in b.copper if l not in ("F.Cu", "B.Cu")]
    planes = set(z["net"] for z in b.zones if not z["keepout"] and z["net"] and set(z["layers"]) & set(inner))
    others += [(None, [loc(q) for q in shape_points(v["shape"])]) for v in b.vias if v["net"] not in mine]
    ok, lines = True, ["ring %s mm from the pad tips; a track %s mm with %s mm space (KiCad's board frame turned to %s's"
                       " own)" % (fmt(ring), track, space, ref)]
    for name, (ax, edge, sign) in sides.items():
        if sides_wanted and name not in sides_wanted:
            continue
        row = [(p, c, pts) for p, c, pts in pl if abs(c[ax] - edge) <= 0.05]
        if len(row) < 2:
            continue
        other = 1 - ax
        tip = max(q[ax] * sign for _, _, pts in row for q in pts)        # outer edge of the pads, along the normal
        along = [c[other] for _, c, _ in row]
        pitch = min(abs(a - c) for a, c in zip(sorted(along), sorted(along)[1:])) if len(along) > 1 else 0.5
        lo, hi = min(along) - pitch, max(along) + pitch
        half = track / 2 + space
        blocks, blockers = [], set()
        for p, pts in others:
            n0 = min(q[ax] * sign for q in pts)
            n1 = max(q[ax] * sign for q in pts)
            a0 = min(q[other] for q in pts)
            a1 = max(q[other] for q in pts)
            if n1 < tip or n0 > tip + ring or a1 < lo - half or a0 > hi + half:
                continue
            blocks.append((a0 - half, a1 + half, n0 - tip, pad_label(p) if p else "a via", p["net"] if p else ""))
            blockers.add(pad_label(p) if p else "a via")
        # pins boxed in: the pins in front of a wall of obstacles leave sideways, between the pad tips and the wall
        walls = []
        for a0, a1, g, who, net in sorted(blocks):
            if walls and a0 <= walls[-1][1]:
                w = walls[-1]
                walls[-1] = (w[0], max(w[1], a1), min(w[2], g), w[3] + [who], w[4] | {net})
            else:
                walls.append((a0, a1, g, [who], {net}))
        boxed = []
        for a0, a1, g, who, wall_nets in walls:
            # a pin whose net goes to the wall itself (a series part, its capacitor) does not need to pass it
            front = set(p["net"] for p, c, _ in row if a0 < c[other] < a1 and elsewhere.get(p["net"])) - wall_nets
            lanes = max(0, int((g - space) / (track + space) + EPS))
            if len(front) > 2 * lanes:
                boxed.append("%d nets in front of %s leave sideways through a %s mm gap: room for %d track%s each way"
                             % (len(front), ", ".join(sorted(set(who), key=hwcommon.ref_key)), fmt(max(g, 0.0)), lanes,
                                "" if lanes == 1 else "s"))
        joined_blocks = list(blocks)
        blocks = [(a0, a1) for a0, a1, _, _, _ in blocks]
        free, cur = [], lo
        for a0, a1 in sorted(blocks):
            if a0 > cur:
                free.append((cur, min(a0, hi)))
            cur = max(cur, a1)
            if cur >= hi:
                break
        if cur < hi:
            free.append((cur, hi))
        channels = sum(int((c - a) / (track + space) + EPS) + 1 for a, c in free if c - a >= -EPS)
        # a pin on a plane net leaves by a via in the ring (pins of one net side by side share it); the
        # other pins by a track. Both take length along the side: a track track+space, a via via+space.
        # a pin whose net is on a pad in the ring joins that pad there (its capacitor, a series part) and
        # needs no exit of its own
        joined = set(x[4] for x in joined_blocks if x[4])
        ordered = sorted(row, key=lambda r: r[1][other])
        drops, last = 0, None
        for p, _, _ in ordered:
            if p["net"] in planes and p["net"] not in joined:
                drops += p["net"] != last
            last = p["net"]
        nets = sorted(set(p["net"] for p, _, _ in row if elsewhere.get(p["net"]) and p["net"] not in planes
                          and p["net"] not in joined))
        free_len = sum(max(0.0, c - a) + track for a, c in free)          # a free interval holds one track at a point
        need_len = len(nets) * (track + space) + drops * ((via or 2 * track) + space)
        enough = free_len - need_len >= spare * (track + space) - EPS
        good = enough and not boxed
        ok &= good
        lines.append("%s side: %d pins: %d nets leave by track, %d plane vias; they need %s mm along the side, the ring"
                     " leaves %s mm free%s%s" % (
                         name, len(row), len(nets), drops, fmt(need_len), fmt(free_len),
                         "; blocked by %s" % ", ".join(sorted(blockers, key=hwcommon.ref_key)) if blockers else "",
                         "" if enough else "  TOO FEW EXITS"))
        lines += ["    %s  BOXED IN" % x for x in boxed]
    if len(lines) == 1:
        raise InputError("%s has no side with two or more pads in a row" % ref)
    return ok, lines


def board_drc(b, ctx):
    """KiCad's DRC report of the board checked (the re-poured copy when there is one); run once."""
    if ctx.get("drc_report") is None:
        cli = None
        try:
            import kicad_env
            cli = kicad_env.find_kicad_cli()
        except ImportError:
            pass
        if not cli:
            raise InputError("this check reads KiCad's DRC: kicad-cli not found (set KICAD_CLI)")
        keep = {}
        _, _, tmp = repour(b.path, cli, keep=keep, refill=False)
        shutil.rmtree(tmp, ignore_errors=True)
        ctx["drc_report"] = keep["report"]
    return ctx["drc_report"]


SILK_TYPES = ("silk_overlap", "silk_over_copper", "silk_edge_clearance", "silk_clearance", "text_height",
              "text_thickness")


def chk_silk(b, objs, limit, ctx):
    """The silkscreen plan as built (see the file header)."""
    lines, bad = [], []
    on_silk = [x.strip() for v in get(objs, "onsilk") for x in v.split(",") if x.strip()]
    parts = [f for f in b.fps if f["ref"] and not f["ref"].startswith("#") and "board_only" not in f["attrs"]]
    import fnmatch
    for f in sorted(parts, key=lambda f: hwcommon.ref_key(f["ref"])):
        fab = [l for l, vis in f["refs"] if vis and l.endswith(".Fab")]
        silk = [l for l, vis in f["refs"] if vis and l.endswith(".SilkS")]
        if len(fab) != 1:
            bad.append("%s: designator on the fab layer %d times (once for the assembly drawing)" % (f["ref"], len(fab)))
        if get(objs, "onsilk"):
            want = any(fnmatch.fnmatch(f["ref"], pat) for pat in on_silk)
            if want and not silk:
                bad.append("%s: designator not on the silkscreen; the plan prints it" % f["ref"])
            if silk and not want:
                bad.append("%s: designator on the silkscreen; the plan keeps it on the fab layer only" % f["ref"])
    silk_texts = [t for t in b.texts if t["layer"].endswith(".SilkS") and t["visible"]]
    labels = {}
    for item in get(objs, "label"):
        ref, sep, text = item.partition("=")
        if not sep:
            raise InputError("label needs REF=<text>, got %r" % item)
        f = footprint_of(b, ref.strip())
        found = [t for t in silk_texts if t["text"] == text]
        if len(found) != 1:
            bad.append("label %r for %s: %d texts on the silkscreen (one wanted)" % (text, ref, len(found)))
            continue
        t = found[0]
        labels[ref.strip()] = t
        box = bbox(b.courtyards.get(ref.strip()) or [b.pads[i]["at"] for i in f["pads"]] or [f["at"]])
        reach = (get(objs, "near") or [3.0])[0]
        d = max(box[0] - t["at"][0], t["at"][0] - box[2], box[1] - t["at"][1], t["at"][1] - box[3], 0.0)
        if d > reach + EPS:
            bad.append("label %r is %s mm from %s (at most %s)" % (text, fmt(d), ref, reach))
    for ref in get(objs, "centre"):
        t = labels.get(ref)
        if t is None:
            raise InputError("centre:%s needs label:%s=<text>" % (ref, ref))
        box = bbox(b.courtyards.get(ref) or [b.pads[i]["at"] for i in footprint_of(b, ref)["pads"]])
        off = t["at"][0] - (box[0] + box[2]) / 2
        if abs(off) > 0.01:
            bad.append("label %r is %s mm off the centre of %s" % (t["text"], fmt(off), ref))
    for row in get(objs, "row"):
        refs = [x.strip() for x in row.split(",") if x.strip()]
        ys = [labels[r]["at"][1] for r in refs if r in labels]
        if len(ys) != len(refs):
            raise InputError("row:%s needs a label: item for each part" % row)
        if max(ys) - min(ys) > 0.01:
            bad.append("labels of %s are not on one line (y from %s to %s)" % (", ".join(refs), fmt(min(ys)), fmt(max(ys))))
    h_min, s_min = (get(objs, "height") or [None])[0], (get(objs, "stroke") or [None])[0]
    truetype = []
    for t in silk_texts:
        if h_min is not None and t["height"] < h_min - EPS:
            bad.append("text %r on %s: height %s mm (at least %s)" % (t["text"][:30], t["layer"], t["height"], h_min))
        if t["face"]:
            truetype.append(t["text"][:30])
        elif s_min is not None and (t["thickness"] or 0) < s_min - EPS:
            bad.append("text %r on %s: stroke %s mm (at least %s)" % (t["text"][:30], t["layer"], t["thickness"], s_min))
    if truetype:
        lines.append("TrueType texts (stroke set by the font, not the thickness field; KiCad's DRC text_thickness"
                     " tests each glyph): %s" % "; ".join(repr(x) for x in truetype))
    if limit is not None:
        pro = os.path.splitext(ctx.get("board_path") or b.path)[0] + ".kicad_pro"
        try:
            with open(pro, encoding="utf-8") as f:
                got = json.load(f)["board"]["design_settings"]["rules"].get("min_silk_clearance")
        except (OSError, ValueError, KeyError, TypeError):
            got = None
        if got is None or got < limit - EPS:
            bad.append("the project file's silkscreen clearance is %s mm, the plan needs %s mm" % (got, limit))
    rep = board_drc(b, ctx)
    items = [v for v in rep.get("violations", []) if v.get("type") in SILK_TYPES]
    rows, problems = hwcommon.drc_accepted(ctx.get("design", ""))
    rows = [r for r in rows if r["type"] in SILK_TYPES]
    acc, other, gone = hwcommon.split_accepted(items, rows)
    bad += problems
    lines.append("KiCad's DRC: %d silkscreen items, %d accepted by design/drc-accepted.csv" % (len(items), len(acc)))
    for v, r in acc:
        lines.append("    accepted (%s): %s" % (r["decision"], hwcommon.describe_row(r)))
    for v in other:
        where = "; ".join("%s at %s %s" % (i.get("description", "")[:60], *hwcommon._pos(i)) for i in v.get("items", []))
        bad.append("DRC %s: %s (%s)" % (v.get("type"), v.get("description", ""), where))
    bad += ["accepted item gone (take it off design/drc-accepted.csv line %d): %s" % (r["_line"], hwcommon.describe_row(r))
            for r in gone]
    return not bad, lines + bad


def airwires(pts):
    """The edges of a minimum spanning tree over points (Prim), as index pairs."""
    if len(pts) < 2:
        return []
    inside_, edges = {0}, []
    best = dict((i, (math.hypot(pts[i][0] - pts[0][0], pts[i][1] - pts[0][1]), 0)) for i in range(1, len(pts)))
    while best:
        i = min(best, key=lambda k: best[k][0])
        edges.append((best.pop(i)[1], i))
        inside_.add(i)
        for k in best:
            d = math.hypot(pts[k][0] - pts[i][0], pts[k][1] - pts[i][1])
            if d < best[k][0]:
                best[k] = (d, i)
    return edges


def crosses(a, b, c, d):
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4


def chk_floorplan(b, objs, limit, ctx):
    """Parts against the zones of design/floorplan.csv, the airwires that leave a zone and where they cross,
    the channels' nets, and the planned keep-outs."""
    rows = floorplan(ctx)
    zones = [r for r in rows if r["kind"] == "zone"]
    if not zones:
        raise InputError("design/floorplan.csv has no zone rows")
    bad, lines = [], []
    where = {}
    for f in b.fps:
        if not f["ref"] or f["ref"].startswith("#") or "board_only" in f["attrs"]:
            continue
        inz = [z["name"] for z in zones if inside(f["at"], z["_poly"])]
        where[f["ref"]] = inz[0] if len(inz) == 1 else None
        if not inz:
            bad.append("%s at (%s, %s) is in no zone" % (f["ref"], fmt(f["at"][0]), fmt(f["at"][1])))
        elif len(inz) > 1:
            bad.append("%s is in more than one zone: %s" % (f["ref"], ", ".join(inz)))
    count = {}
    for r, z in where.items():
        count[z] = count.get(z, 0) + 1
    lines.append("parts per zone: " + ", ".join("%s %d" % (z["name"], count.get(z["name"], 0)) for z in zones))
    pairs, leaving = {}, []
    for net in sorted(set(p["net"] for p in b.pads if p["net"])):
        ps = [p for p in b.pads if p["net"] == net and where.get(p["ref"])]
        zs = set(where[p["ref"]] for p in ps)
        if len(zs) < 2:
            continue
        for e in airwires([p["at"] for p in ps]):
            za, zb = where[ps[e[0]]["ref"]], where[ps[e[1]]["ref"]]
            if za != zb:
                leaving.append((net, ps[e[0]]["at"], ps[e[1]]["at"]))
                k = tuple(sorted((za, zb)))
                pairs.setdefault(k, set()).add(net)
    lines.append("nets between zones: " + ("; ".join("%s - %s: %d" % (k[0], k[1], len(v)) for k, v in sorted(pairs.items()))
                                           or "none"))
    cross = []
    for i, (n1, a, c) in enumerate(leaving):
        for n2, d, e in leaving[i + 1:]:
            if n1 != n2 and crosses(a, c, d, e):
                cross.append((n1, n2))
    lines.append("crossings among the airwires that leave a zone: %d%s" % (
        len(cross), " (limit %d)" % int(limit) if limit is not None else ""))
    for n1, n2 in cross[:20]:
        lines.append("    %s crosses %s" % (n1, n2))
    if limit is not None and len(cross) > limit:
        bad.append("%d crossings among the airwires that leave a zone (limit %d)" % (len(cross), int(limit)))
    nets = set(p["net"] for p in b.pads)
    for r in rows:
        if r["kind"] == "channel":
            for n in hwcommon.split_list(r["nets"]):
                if n not in nets and "/" + n not in nets:
                    bad.append("channel %s: net %s is not on the board" % (r["name"], n))
                    continue
                n = n if n in nets else "/" + n
                ts = [t for t in b.tracks if t["net"] == n and (not r["layer"] or t["layer"] == r["layer"])]
                total = sum(t["length"] for t in ts)
                if total:
                    inner = 0.0
                    for t in ts:
                        for a, c in zip(t["pts"], t["pts"][1:]):
                            L = math.hypot(c[0] - a[0], c[1] - a[1])
                            k = max(1, int(L / 0.1))
                            inner += sum(L / k for i in range(k) if inside(
                                (a[0] + (c[0] - a[0]) * (i + 0.5) / k, a[1] + (c[1] - a[1]) * (i + 0.5) / k), r["_poly"]))
                    lines.append("channel %s: %s %s mm of track, %.0f %% inside the channel" % (
                        r["name"], n, fmt(total), 100 * inner / total))
        elif r["kind"] == "keepout":
            layers = [r["layer"]] if r["layer"] and r["layer"] in b.copper else b.copper
            hits = 0
            for l in layers:
                for p in b.pads:
                    if l in p["layers"] and inside(p["at"], r["_poly"]):
                        hits += 1
                        bad.append("keep-out %s: pad %s on %s" % (r["name"], pad_label(p), l))
                for t in b.tracks:
                    if t["layer"] == l and any(inside(q, r["_poly"]) for q in t["pts"]):
                        hits += 1
                for v in b.vias:
                    if l in v["layers"] and inside(v["at"], r["_poly"]):
                        hits += 1
            if hits:
                bad.append("keep-out %s: %d items inside" % (r["name"], hits))
            else:
                lines.append("keep-out %s: clear" % r["name"])
    return not bad, lines + bad


# ---------------------------------------------------------------- area budget (an aid)

def outline_loops(edges):
    """The board outline's pieces chained into closed loops of points."""
    segs = [(a, c) for a, c in edges if math.hypot(c[0] - a[0], c[1] - a[1]) > EPS]
    key = lambda q: (round(q[0], 3), round(q[1], 3))              # noqa: E731
    loops = []
    while segs:
        a, c = segs.pop(0)
        loop = [a, c]
        grew = True
        while grew and key(loop[-1]) != key(loop[0]):
            grew = False
            for i, (p, q) in enumerate(segs):
                if key(p) == key(loop[-1]):
                    loop.append(q)
                elif key(q) == key(loop[-1]):
                    loop.append(p)
                else:
                    continue
                segs.pop(i)
                grew = True
                break
        loops.append(loop[:-1] if key(loop[-1]) == key(loop[0]) else loop)
    return [l for l in loops if len(l) >= 3]


def poly_area(pts):
    return abs(sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))) / 2.0


def module_courtyard(path):
    """(width, height) of a .kicad_mod's courtyard box (pads when it has none)."""
    root = hwcommon.read_sexpr(path)
    pts = []
    for kind in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
        for g in hwcommon.find(root, kind):
            if hwcommon.value(g, "layer").endswith("CrtYd"):
                for k in ("start", "end", "mid", "center"):
                    if hwcommon.first(g, k):
                        pts.append(pt(g, k))
                pts += xy_list(g)
    if not pts:
        for p in hwcommon.find(root, "pad"):
            x, y, _ = hwcommon._at(p)
            size = hwcommon.first(p, "size", ["size", 0, 0])
            w, h = hwcommon.num(size[1]), hwcommon.num(size[2] if len(size) > 2 else size[1])
            pts += [(x - w / 2, y - h / 2), (x + w / 2, y + h / 2)]
    if not pts:
        return None
    x1, y1, x2, y2 = bbox(pts)
    return x2 - x1, y2 - y1


def spans_at(poly, y):
    """The x spans where the horizontal line at y is inside poly (even-odd rule)."""
    xs = []
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i - 1], poly[i]
        if (y1 <= y < y2) or (y2 <= y < y1):
            xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    xs.sort()
    return [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]


def merge_spans(spans):
    out = []
    for a, c in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], c))
        else:
            out.append((a, c))
    return out


def span_len(spans):
    return sum(c - a for a, c in spans)


def cut_spans(base, cut):
    """base less cut; both merged and sorted."""
    out = []
    for a, c in base:
        x = a
        for p, q in cut:
            if q <= x or p >= c:
                continue
            if p > x:
                out.append((x, p))
            x = max(x, q)
        if x < c:
            out.append((x, c))
    return out


def free_area(outline, holes, cleared, step=0.02):
    """(board area, cleared area on the board) by horizontal scan lines step mm apart: the cleared
    shapes are joined first, so an overlap counts once, and only their part on the board counts."""
    ys = [p[1] for p in outline]
    y, top = min(ys) + step / 2, max(ys)
    board = gone = 0.0
    while y < top:
        base = merge_spans(spans_at(outline, y))
        if holes:
            base = cut_spans(base, merge_spans([s for h in holes for s in spans_at(h, y)]))
        cut = merge_spans([s for c in cleared for s in spans_at(c, y)])
        left = cut_spans(base, cut)
        board += span_len(base) * step
        gone += (span_len(base) - span_len(left)) * step
        y += step
    return board, gone


def rect(x1, y1, x2, y2):
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]


def aid_area_budget(b, objs, a, ctx=None):
    ctx = ctx or {}
    gap = (get(objs, "gap") or [0.0])[0]
    route = (get(objs, "route") or [0.0])[0]
    fixed = set(x.strip() for v in get(objs, "fixed") for x in v.split(",") if x.strip())
    skip = set(x.strip() for v in get(objs, "skip") for x in v.split(",") if x.strip())
    loops = outline_loops(b.edges)
    areas = get(objs, "area")
    if areas:
        outline, holes = rect(*areas[0]), []
    elif loops:
        loops.sort(key=poly_area, reverse=True)
        outline, holes = loops[0], loops[1:]
    else:
        raise InputError("area_budget needs a board outline (Edge.Cuts) or area:x1,y1,x2,y2")
    cleared = []                                           # (what, polygon)
    zones = {z["name"]: z for z in b.zones if z["name"] and z["outline"]}
    for z in b.zones:
        if z["keepout"] and z["no_parts"] and z["outline"]:
            cleared.append(("keep-out %r (no parts)" % (z["name"] or "(no name)"), z["outline"].pts))
    for item in get(objs, "clear"):
        nums = [hwcommon.num(x, None) for x in item.split(",")]
        if len(nums) == 4 and None not in nums:
            cleared.append(("rectangle %s" % item, rect(*nums)))
        elif item in zones:
            cleared.append(("zone %r" % item, zones[item]["outline"].pts))
        else:
            raise InputError("clear:%s is neither a zone name on the board nor x1,y1,x2,y2" % item)
    try:
        plan = floorplan(ctx) if ctx.get("design") else []
    except InputError:
        plan = []
    cleared += [("floorplan keep-out %r" % r["name"], r["_poly"]) for r in plan if r["kind"] == "keepout"]
    demand = []                                           # (ref, centre, area)
    dnp = []                                              # areas of the not-fitted parts among them
    source = get(objs, "parts")
    missing = []
    if source:
        rows = hwcommon.read_table(os.path.join(ctx.get("design", ""), "parts.csv"))
        hw = os.path.dirname(ctx.get("board_path") or b.path)
        for r in rows:
            if hwcommon.superseded(r) or (source[0] != "all" and r["variant"].strip().lower() == "not fitted"):
                continue
            refs = [x for x in hwcommon.split_list(r["refs"]) if x not in fixed and x not in skip]
            if not refs:
                continue
            path, _ = hwcommon.resolve_footprint(r["footprint"], hw)
            wh = module_courtyard(path) if path else None
            if wh is None:
                missing.append(r["footprint"] or r["refs"])
                continue
            for ref in refs:
                demand.append((ref, None, (wh[0] + gap) * (wh[1] + gap)))
        what = "design/parts.csv footprints (%s)" % ("every row" if source[0] == "all" else "fitted rows")
    else:
        what = "the courtyards on the board"
    for f in b.fps:
        if not f["ref"] or "board_only" in f["attrs"] or f["ref"] in skip:
            continue
        pts = b.courtyards.get(f["ref"]) or [q for i in f["pads"] for q in shape_points(b.pads[i]["shape"])]
        if not pts:
            continue
        x1, y1, x2, y2 = bbox(pts)
        if f["ref"] in fixed:
            cleared.append(("fixed %s" % f["ref"], rect(x1, y1, x2, y2)))
        elif not source:
            demand.append((f["ref"], f["at"], (x2 - x1 + gap) * (y2 - y1 + gap)))
            if "dnp" in f["attrs"]:
                dnp.append(demand[-1][2])
    board_area, gone = free_area(outline, holes, [p for _, p in cleared])
    free = board_area - gone
    need = sum(d for _, _, d in demand)
    out = ["board: outline %.1f mm2; cleared %.1f mm2 (%d shapes joined, only their part on the board): free %.1f mm2"
           % (board_area, gone, len(cleared), free)]
    for what_c, _ in cleared:
        out.append("    cleared: %s" % what_c)
    out += ["parts: %d, from %s, each box grown by the gap %s mm: %.1f mm2%s" % (
                len(demand), what, gap, need, "; left out: %s" % ", ".join(sorted(skip, key=hwcommon.ref_key)) if skip else ""),
            "fill: %.0f %% of the free area%s" % (100 * need / free if free > 0 else float("inf"),
                                                 "; with the routing allowance of %g %%: %.0f %%" % (
                                                     route, 100 * need * (1 + route / 100.0) / free) if route and free > 0
                                                 else ""),
            "room left for routing: %.1f mm2" % (free - need)]
    if dnp and free > 0:
        out.append("of these, %d not fitted (do not populate): %.1f mm2; without them the fill is %.0f %%"
                   % (len(dnp), sum(dnp), 100 * (need - sum(dnp)) / free))
    if missing:
        out.append("footprints not found (left out of the figure): %s" % ", ".join(missing))
    for z in [r for r in plan if r["kind"] == "zone"]:
        za, zg = free_area(z["_poly"], [], [p for _, p in cleared])
        zn = sum(d for _, c, d in demand if c is not None and inside(c, z["_poly"]))
        out.append("zone %s: free %.1f mm2, parts %.1f mm2: %.0f %%" % (z["name"], za - zg, zn,
                                                                     100 * zn / (za - zg) if za - zg > 0 else float("inf")))
    return out


def bbox_centre(pts):
    x1, y1, x2, y2 = bbox(pts)
    return (x1 + x2) / 2, (y1 + y2) / 2


# ---------------------------------------------------------------- compare two boards in meaning

COMPARE_DROP = ("uuid", "tstamp", "filled_polygon", "fill_segments", "filled_areas_thickness")
COMPARE_HEADER = ("version", "generator", "generator_version", "general", "paper", "title_block", "layers",
                  "setup", "embedded_fonts")
SORTED_NODES = ("footprint", "segment", "arc", "via", "zone", "pad", "setup", "general", "title_block", "stackup")


def is_number(x):
    return not isinstance(x, (list, hwcommon.Q)) and hwcommon.num(x, None) is not None


def canon(n, tol, sort=False):
    """A node as text with UUIDs and fills left out and numbers on a grid of `tol`."""
    if not isinstance(n, list):
        if is_number(n):
            v = round(float(n) / tol) * tol
            return repr(round(v, 9) + 0.0)
        return ('"%s"' % n) if isinstance(n, hwcommon.Q) else str(n)
    kids = [c for c in n if not (isinstance(c, list) and c and c[0] in COMPARE_DROP)]
    head = kids[:1]
    parts = [canon(c, tol, isinstance(c, list) and c and c[0] in SORTED_NODES) for c in kids[1:]]
    if sort:
        atoms = [p for p in parts if not p.startswith("(")]
        parts = atoms + sorted(p for p in parts if p.startswith("("))
    return "(" + " ".join([canon(h, tol) for h in head] + parts) + ")"


def same(a, b, tol):
    """Two nodes equal within tol on every number (children of a sorted node in any order)."""
    if not isinstance(a, list) or not isinstance(b, list):
        if is_number(a) and is_number(b):
            return abs(float(a) - float(b)) <= tol + 1e-12
        return str(a) == str(b) and isinstance(a, hwcommon.Q) == isinstance(b, hwcommon.Q)
    ka = [c for c in a if not (isinstance(c, list) and c and c[0] in COMPARE_DROP)]
    kb = [c for c in b if not (isinstance(c, list) and c and c[0] in COMPARE_DROP)]
    if len(ka) != len(kb):
        return False
    if ka and ka[0] in SORTED_NODES:
        rest = list(kb[1:])
        if not same(ka[0], kb[0], tol):
            return False
        for c in ka[1:]:
            j = next((j for j, d in enumerate(rest) if same(c, d, tol)), None)
            if j is None:
                return False
            rest.pop(j)
        return True
    return all(same(x, y, tol) for x, y in zip(ka, kb))


def multiset_diff(xs, ys, tol):
    """(only in xs, only in ys) of two node lists, equal within tol cancelled out."""
    ca, cb = {}, {}
    for x in xs:
        ca.setdefault(canon(x, tol, True), []).append(x)
    for y in ys:
        cb.setdefault(canon(y, tol, True), []).append(y)
    left_a, left_b = [], []
    for k in set(ca) | set(cb):
        a, c = ca.get(k, []), cb.get(k, [])
        left_a += a[len(c):]
        left_b += c[len(a):]
    if len(left_a) * len(left_b) <= 250000:     # pairs that differ only across a grid line
        rest = list(left_b)
        keep = []
        for x in left_a:
            j = next((j for j, y in enumerate(rest) if same(x, y, tol)), None)
            if j is None:
                keep.append(x)
            else:
                rest.pop(j)
        left_a, left_b = keep, rest
    return left_a, left_b


def short(text, n=160):
    return text if len(text) <= n else text[:n] + " ..."


def node_net(n, netnames):
    m = hwcommon.first(n, "net")
    if m:
        q = [x for x in m[1:] if isinstance(x, hwcommon.Q)]
        if q:
            return str(q[0])
        if len(m) > 1:
            return netnames.get(str(m[1]), "")
    return hwcommon.value(n, "net_name")


def board_items(root):
    netnames = dict((str(n[1]), str(n[2])) for n in hwcommon.find(root, "net") if len(n) > 2)
    out = {"header": {}, "fp": {}, "items": []}
    for item in root[1:]:
        if not isinstance(item, list) or not item:
            out["items"].append(("other", "board", item))
            continue
        h = item[0]
        if h in COMPARE_HEADER:
            out["header"][h] = item
        elif h == "footprint":
            ref = next((str(p[2]) for p in hwcommon.find(item, "property") if len(p) > 2 and str(p[1]) == "Reference"), "?")
            k = ref
            while k in out["fp"]:
                k += "#"
            out["fp"][k] = item
        elif h in ("segment", "arc", "via", "zone"):
            out["items"].append((h, node_net(item, netnames), item))
        elif h == "net":
            continue                    # net numbers are given again in each item by name
        else:
            out["items"].append(("graphic" if h.startswith("gr_") else "other", "board", item))
    return out


def unfilled(root):
    """A copy of a board tree with each zone's fill state left out: "(fill yes ...)" says only that the zone
    was poured when saved, and an editor saves zones unfilled. The fill settings are kept."""
    import copy
    t = copy.deepcopy(root)
    for z in t:
        if isinstance(z, list) and z and z[0] == "zone":
            for f in hwcommon.find(z, "fill"):
                f[1:] = [x for x in f[1:] if isinstance(x, list) or str(x) != "yes"]
    return t


def compare_boards(ra, rb, tol=0.001):
    """Every difference in meaning between two parsed boards: [(owner kind, owner, text)]. owner kind is
    "footprint" (owner the reference), "net" (copper and zones, owner the net) or "board"."""
    A, B = board_items(unfilled(ra)), board_items(unfilled(rb))
    out = []
    for h in COMPARE_HEADER:
        na, nb = A["header"].get(h), B["header"].get(h)
        if (na is None) != (nb is None):
            out.append(("board", h, "header %s: in %s only" % (h, "A" if na is not None else "B")))
        elif na is not None and not same(na, nb, tol):
            xa, xb = multiset_diff([c for c in na[1:] if isinstance(c, list)], [c for c in nb[1:] if isinstance(c, list)], tol)
            out += [("board", h, "header %s: only in A: %s" % (h, short(canon(x, tol, True)))) for x in xa]
            out += [("board", h, "header %s: only in B: %s" % (h, short(canon(x, tol, True)))) for x in xb]
            if not xa and not xb:
                out.append(("board", h, "header %s differs: %s against %s" % (h, short(canon(na, tol)), short(canon(nb, tol)))))
    for ref in sorted(set(A["fp"]) | set(B["fp"]), key=hwcommon.ref_key):
        fa, fb = A["fp"].get(ref), B["fp"].get(ref)
        if fa is None or fb is None:
            out.append(("footprint", ref.rstrip("#"), "footprint %s: in %s only" % (ref, "A" if fa is not None else "B")))
        elif not same(fa, fb, tol):
            xa, xb = multiset_diff(fa[1:], fb[1:], tol)
            out += [("footprint", ref.rstrip("#"), "footprint %s: only in A: %s" % (ref, short(canon(x, tol, True)))) for x in xa]
            out += [("footprint", ref.rstrip("#"), "footprint %s: only in B: %s" % (ref, short(canon(x, tol, True)))) for x in xb]
    groups = {}
    for side, items in (("A", A["items"]), ("B", B["items"])):
        for kind, owner, node in items:
            groups.setdefault((kind, owner), ([], []))[0 if side == "A" else 1].append(node)
    for (kind, owner), (xs, ys) in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        xa, xb = multiset_diff(xs, ys, tol)
        for side, items in (("A", xa), ("B", xb)):
            for x in items:
                if kind == "zone":
                    name = hwcommon.value(x, "name")
                    who = ("net", owner) if owner else ("zone", name)
                    label = "zone %r (%s)" % (name, owner or "no net")
                else:
                    who = ("net", owner) if kind in ("segment", "arc", "via") else ("board", x[0] if isinstance(x, list) and x else kind)
                    label = kind if kind != "other" else "item"
                out.append((who[0], who[1], "%s only in %s: %s" % (label, side, short(canon(x, tol, True)))))
    return out


# ---------------------------------------------------------------- the board's meaning hash (board checkpoint)

HASH_DROP = ("generator", "generator_version")
HASH_TOL = 0.001            # compare's default: numbers on a 0.001 grid


def meaning_hash(board):
    """The sha256 (hex) of a board's meaning: compare's canonical form, sorted, with UUIDs, item order, zone
    fills and the fill state left out, numbers on a 0.001 grid, and without the header items generator and
    generator_version. `board` is a board file or its parsed tree. fab.py and build.py use it to tie the
    board checkpoint to the board the user agreed."""
    root = hwcommon.read_sexpr(board) if isinstance(board, str) else board
    t = [c for c in unfilled(root) if not (isinstance(c, list) and c and c[0] in HASH_DROP)]
    return hashlib.sha256(canon(t, HASH_TOL, True).encode("utf-8")).hexdigest()


def board_checkpoint_problem(board_path, design):
    """None when the 'Checkpoints:' line of design/status.md records the board checkpoint for this board:
    the item in force reads "board checkpoint board:<hash>" and <hash> is the start of the board's meaning
    hash. Else (kind, text): kind is "none" (no board checkpoint item), "no hash" (an item with no
    board:<hash>) or "other board" (the hash differs: the board changed since); the text says which and
    gives the board's current hash to record."""
    full = meaning_hash(board_path)
    now = full[:hwcommon.BOARD_HASH_LEN]
    rec = hwcommon.board_checkpoint_hash(design)
    if not hwcommon.board_checkpoint_recorded(design):
        kind, why = "none", ("the board checkpoint is not recorded: the 'Checkpoints:' line of design/status.md has "
                             "no \"board checkpoint\" item")
    elif rec is None:
        kind, why = "no hash", ("the board checkpoint is recorded with no board hash: its item on the 'Checkpoints:' "
                                "line of design/status.md has no board:<hash>, so it is not tied to a board")
    elif full.startswith(rec):
        return None
    else:
        kind, why = "other board", ("the board changed since the board checkpoint: the checkpoint records board:%s, "
                                    "this board is board:%s" % (rec, now))
    return kind, ("%s. This board's meaning hash is board:%s (board_check.py compare --hash BOARD). After the user "
                  "agrees the board checkpoint on this board, record \"board checkpoint board:%s\" with the date and "
                  "decision" % (why, now, now))


# ---------------------------------------------------------------- the board's nets against the schematic's netlist

def _xy_text(n):
    for key in ("start", "at"):
        p = hwcommon.first(n, key)
        if p and len(p) > 2:
            return "%s %s" % (p[1], p[2])
    return "?"


def net_agreement(root, nets):
    """The board's copper nets against the schematic's. root: a parsed board; nets: the net names of a
    netlist exported from the schematic, or None (then only the first list is made).
    Returns (netless, unknown): netless lists each track, arc or via with no net (a hand track belongs on a
    net the schematic has); unknown lists each track, arc, via or copper zone on a net the netlist does not
    have. A rule area or keep-out is not copper and is left out, and so is a zone with no net."""
    netnames = dict((str(n[1]), str(n[2])) for n in hwcommon.find(root, "net") if len(n) > 2)
    netless, unknown, counted = [], [], {}
    for item in root[1:]:
        if not isinstance(item, list) or not item or item[0] not in ("segment", "arc", "via", "zone"):
            continue
        kind = {"segment": "track"}.get(item[0], item[0])
        if kind == "zone" and hwcommon.first(item, "keepout") is not None:
            continue
        net = node_net(item, netnames)
        if not net:
            if kind != "zone":
                layers = hwcommon.value(item, "layer") or "/".join(str(x) for x in (hwcommon.first(item, "layers") or [])[1:])
                netless.append("%s at %s on %s with no net" % (kind, _xy_text(item), layers))
            continue
        if nets is not None and net not in nets:
            label = "zone %r" % hwcommon.value(item, "name") if kind == "zone" else kind
            counted.setdefault(net, []).append(label)
    for net in sorted(counted):
        items = counted[net]
        kinds = sorted(set(items))
        unknown.append("net %s is on the board (%s) and not in the schematic's netlist" % (
            net, ", ".join("%d %s" % (items.count(k), k) if not k.startswith("zone") else k for k in kinds)))
    return netless, unknown


def cmd_netlist(args, netlist):
    if len(args) != 1:
        raise InputError("compare --netlist NETLIST needs one board file: compare --netlist NETLIST BOARD")
    for p in (args[0], netlist):
        if not os.path.isfile(p):
            raise InputError("no file at %s" % p)
    _, nets = hwcommon.read_netlist(netlist)
    netless, unknown = net_agreement(hwcommon.read_sexpr(args[0]), set(nets))
    for line in netless:
        print("NO NET: " + line)
    for line in unknown:
        print("NOT IN THE SCHEMATIC: " + line)
    print("tracks, arcs and vias with no net: %d; board nets not in the netlist: %d" % (len(netless), len(unknown)))
    return 1 if netless or unknown else 0


def cmd_hash(args):
    if len(args) != 1:
        raise InputError("compare --hash needs one board file: compare --hash BOARD")
    if not os.path.isfile(args[0]):
        raise InputError("no board file at %s" % args[0])
    full = meaning_hash(args[0])
    print("board:%s" % full[:hwcommon.BOARD_HASH_LEN])
    print("the meaning hash of %s (sha256, UUIDs, item order, zone fills and the generator name ignored): %s"
          % (os.path.basename(args[0]), full))
    print("record with the board checkpoint, once the user agrees it: board checkpoint board:%s <date> <DC-nnn>"
          % full[:hwcommon.BOARD_HASH_LEN])
    return 0


def counts_line(root):
    c = {}
    for item in root[1:]:
        if isinstance(item, list) and item:
            c[item[0]] = c.get(item[0], 0) + 1
    return "%d footprints, %d tracks, %d arcs, %d vias, %d zones, %d board graphics" % (
        c.get("footprint", 0), c.get("segment", 0), c.get("arc", 0), c.get("via", 0), c.get("zone", 0),
        sum(v for k, v in c.items() if k.startswith("gr_")))


def in_scope(d, scope):
    kind, owner, _ = d
    if kind == "footprint":
        return owner in scope["refs"]
    if kind == "net":
        return owner in scope["nets"] or hwcommon.net_key(owner) in scope["nets"]
    if kind == "zone":
        return owner in scope["zones"]
    return owner in scope["board"]


def read_scope(text):
    scope = {"refs": set(), "nets": set(), "board": set(), "zones": set()}
    for item in hwcommon.split_list(text):
        key, sep, val = item.partition(":")
        if sep and key == "net":
            scope["nets"] |= {val, hwcommon.net_key(val)}
        elif sep and key == "zone":
            scope["zones"].add(val)            # a zone or rule area with no net, by its name
        elif sep and key == "board":
            scope["board"].add(val)        # a header item (setup) or a graphic kind (gr_text)
        elif DESIGNATOR_RE.match(item):
            scope["refs"].add(item)
        else:
            raise InputError("--scope item %r: write REF, net:<net>, zone:<name> or board:<item>" % item)
    return scope


def plant_faults(root, tol):
    """The self-test's planted changes: (name, changed tree, should differ)."""
    import copy

    def first_of(tree, head):
        for i, n in enumerate(tree):
            if isinstance(n, list) and n and n[0] == head:
                return i
        return None
    out = []

    def changed(name, should, fn):
        t = copy.deepcopy(root)
        if fn(t):
            out.append((name, t, should))
        else:
            out.append((name, None, should))
    def move_fp(t, by):
        i = first_of(t, "footprint")
        if i is None:
            return False
        at = hwcommon.first(t[i], "at")
        at[1] = repr(float(at[1]) + by)
        return True
    changed("a part moved by %g mm" % (10 * tol), True, lambda t: move_fp(t, 10 * tol))
    changed("a part moved by %g mm (inside the tolerance: no difference)" % (tol / 2), False, lambda t: move_fp(t, tol / 2))

    def drop(t, head):
        i = first_of(t, head)
        if i is None:
            return False
        t.pop(i)
        return True
    changed("a via removed", True, lambda t: drop(t, "via"))

    def width(t):
        i = first_of(t, "segment")
        if i is None:
            return False
        w = hwcommon.first(t[i], "width")
        w[1] = repr(float(w[1]) + 2 * tol)
        return True
    changed("a track width changed", True, width)

    def zone_clear(t):
        for n in t:
            if isinstance(n, list) and n and n[0] == "zone":
                cp = hwcommon.first(n, "connect_pads")
                c = hwcommon.first(cp or [], "clearance")
                if c:
                    c[1] = repr(float(c[1]) + 10 * tol)
                    return True
        return False
    changed("a zone clearance changed", True, zone_clear)

    def fill(t):
        for n in t:
            if isinstance(n, list) and n and n[0] == "zone":
                fp = hwcommon.first(n, "filled_polygon")
                if fp:
                    xy = hwcommon.first(hwcommon.first(fp, "pts"), "xy")
                    xy[1] = repr(float(xy[1]) + 0.5)
                    return True
        return False
    changed("a fill point moved (no difference: fills are left out)", False, fill)

    def uuids(t):
        hit = [False]

        def walk(n):
            for c in n:
                if isinstance(c, list):
                    if c and c[0] == "uuid" and len(c) > 1:
                        c[1] = hwcommon.Q("00000000-0000-0000-0000-%012d" % (id(c) % 10 ** 12))
                        hit[0] = True
                    else:
                        walk(c)
        walk(t)
        return hit[0]
    changed("every UUID changed (no difference)", False, uuids)

    def order(t):
        body = t[1:]
        body.reverse()
        t[1:] = body
        return True
    changed("the items in another order (no difference)", False, order)
    return out


def cmd_compare(args, tol, scope_text, self_test):
    if self_test:
        if len(args) != 1:
            raise InputError("compare --self-test needs one board file")
        root = hwcommon.read_sexpr(args[0])
        ok = not compare_boards(root, root, tol)
        print("the board against itself: %s" % ("0 differences" if ok else "DIFFERENCES"))
        for name, t, should in plant_faults(root, tol):
            if t is None:
                print("  %s: not planted (the board has no such item)" % name)
                continue
            n = len(compare_boards(root, t, tol))
            good = (n > 0) == should
            ok &= good
            print("  %s: %d difference(s): %s" % (name, n, "pass" if good else "FAIL"))
        print("compare self-test: %s" % ("every planted change found, no false difference" if ok else "FAILED"))
        return 0 if ok else 1
    if len(args) != 2:
        raise InputError("compare needs two board files: compare A.kicad_pcb B.kicad_pcb [--scope ...]")
    for p in args:
        if not os.path.isfile(p):
            raise InputError("no board file at %s" % p)
    ra, rb = hwcommon.read_sexpr(args[0]), hwcommon.read_sexpr(args[1])
    print("A: %s: %s" % (os.path.basename(args[0]), counts_line(ra)))
    print("B: %s: %s" % (os.path.basename(args[1]), counts_line(rb)))
    print("ignored: UUIDs, item order, zone fills; numbers equal within %g" % tol)
    diffs = compare_boards(ra, rb, tol)
    scope = read_scope(scope_text) if scope_text else None
    outside = [d for d in diffs if scope is None or not in_scope(d, scope)]
    for d in diffs:
        tag = "" if scope is None else ("in scope: " if in_scope(d, scope) else "OUT OF SCOPE: ")
        print(tag + d[2])
    if scope is None:
        print("differences: %d" % len(diffs))
    else:
        print("differences: %d in scope, %d out of scope (scope: %s)" % (len(diffs) - len(outside), len(outside), scope_text))
    return 1 if outside else 0


CHECK_FUNCS = {"distance": chk_distance, "same_island": chk_same_island, "single_point": chk_single_point,
               "plane_one_piece": chk_plane_one_piece, "via_count": chk_via_count, "keepout": chk_keepout,
               "net_length": chk_net_length, "noisy_distance": chk_noisy_distance,
               "decouple_per_pin": chk_decouple_per_pin, "edge_distance": chk_edge_distance,
               "ref_plane": chk_ref_plane, "via_in_pad": chk_via_in_pad, "artefacts": chk_artefacts,
               "escape": chk_escape, "pad_snap": chk_pad_snap, "contain": chk_contain, "stackup": chk_stackup,
               "path_width": chk_path_width, "pad_join": chk_pad_join, "silk": chk_silk, "fill_area": chk_fill_area,
               "floorplan": chk_floorplan}
assert set(CHECK_FUNCS) == set(CHECKS), "board_check.py and hwcommon.BOARD_CHECKS must name the same checks"


# ---------------------------------------------------------------- aids

def aid_copper_area(b, objs, a):
    nets, layers = get(objs, "net"), get(objs, "layer") or b.copper
    if not nets:
        raise InputError("copper_area needs nets")
    out = []
    for n in nets:
        for l in layers:
            parts = {"fill": 0.0, "track": 0.0, "pad": 0.0, "via": 0.0}
            for kind, _, s in b.items(n, l):
                parts[kind] += s.area()
            tot = sum(parts.values())
            if tot:
                out.append("%s on %s: %.2f mm2 (fills %.2f, tracks %.2f, pads %.2f, vias %.2f; overlaps counted twice)"
                           % (n, l, tot, parts["fill"], parts["track"], parts["pad"], parts["via"]))
    return out or ["no copper of %s on %s" % (", ".join(nets), ", ".join(layers))]


def aid_loop_area(b, objs, a):
    pads = get(objs, "pad")
    if len(pads) < 3:
        raise InputError("loop_area needs three or more pads (REF.PIN) in loop order")
    pts = []
    for ref, num in pads:
        p = b.pad(ref, num)
        if p is None:
            raise InputError("no pad %s.%s on the board" % (ref, num))
        pts.append(p["at"])
    return ["loop through %s: %.2f mm2 (polygon through the pad centres; the real loop also runs through the"
            " parts and the return copper)" % (" > ".join("%s.%s" % x for x in pads), Shape(pts, True).area())]


def aid_node_capacitance(b, objs, a):
    nets = get(objs, "net")
    if not nets:
        raise InputError("node_capacitance needs a net")
    out = []
    for n in nets:
        total = 0.0
        for l in b.copper:
            area = sum(s.area() for kind, _, s in b.items(n, l) if kind != "via")
            if not area:
                continue
            er, h, src = a.er, a.h, "--er and --h"
            if er is None or h is None:
                er, h, src = stack_dielectric(b, l)
            if not er or not h:
                out.append("%s on %s: %.2f mm2; no stack-up in the board file, pass --er and --h" % (n, l, area))
                continue
            c = 8.854e-3 * er * area / h          # pF, with area in mm2 and h in mm
            total += c
            out.append("%s on %s: %.2f mm2 over %.3f mm, er %.2f (%s): %.3f pF" % (n, l, area, h, er, src, c))
        out.append("%s: about %.3f pF in total (parallel plate, no fringing)" % (n, total))
    return out


def stack_dielectric(b, layer):
    names = [s["name"] for s in b.stackup]
    if layer not in names:
        return None, None, "no stack-up"
    i = names.index(layer)
    near = []
    for step in (1, -1):
        j = i + step
        while 0 <= j < len(b.stackup) and b.stackup[j]["type"] in ("core", "prepreg", "dielectric"):
            near.append(b.stackup[j])
            break
    near = [s for s in near if s["thickness"] and s["er"]]
    if not near:
        return None, None, "no dielectric next to %s in the stack-up" % layer
    s = min(near, key=lambda s: s["thickness"])
    return s["er"], s["thickness"], "stack-up %s" % s["name"]


AID_FUNCS = {"copper_area": aid_copper_area, "loop_area": aid_loop_area, "node_capacitance": aid_node_capacitance,
             "area_budget": aid_area_budget}
assert set(AID_FUNCS) == set(AIDS)


# ---------------------------------------------------------------- running

def repour(board_path, cli, keep=None, refill=True):
    """Pour the zones again on a copy, with the project and rule files beside it. (copy path, DRC unconnected, temp dir).
    keep, a dict, gets the whole DRC report under "report". refill=False runs the DRC on the copy without pouring."""
    tmp = hwcommon.scratch_dir(board_path, "board_check-")
    base = os.path.splitext(os.path.basename(board_path))[0]
    src_dir = os.path.dirname(os.path.abspath(board_path))
    for ext in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):
        src = os.path.join(src_dir, base + ext)
        if os.path.isfile(src):
            shutil.copy(src, os.path.join(tmp, base + ext))
    copy = os.path.join(tmp, base + ".kicad_pcb")
    report = os.path.join(tmp, "drc.json")
    res = subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-all"]
                         + (["--refill-zones", "--save-board"] if refill else []) + ["-o", report, copy],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if not os.path.isfile(report):
        shutil.rmtree(tmp, ignore_errors=True)
        raise InputError("kicad-cli pcb drc wrote no report:\n" + (res.stdout + res.stderr)[-800:])
    with open(report, encoding="utf-8") as f:
        drc = json.load(f)
    if keep is not None:
        keep["report"] = drc
    return copy, len(drc.get("unconnected_items", [])), tmp


def constraint_jobs(design, ids=(), sub=None):
    """The check: rows of design/constraints.csv as jobs (id, check, objects, limit, error), the stack-up record
    in force added when it exists. ids and sub narrow the rows to those IDs and that check."""
    jobs = []
    for r in hwcommon.read_table(os.path.join(design, "constraints.csv")):
        enf = hwcommon.parse_enforcer(r["enforced_by"])
        if not enf or enf[0] != "check":
            continue
        if (ids and r["id"] not in ids) or (sub and enf[1] != sub):
            continue
        if enf[2] != r["id"]:
            jobs.append((r["id"], enf[1], None, None, "enforced_by names %s, the row is %s" % (enf[2], r["id"])))
            continue
        jobs.append((r["id"], enf[1], r["objects"], r["limit"], ""))
    # The stack-up record in force is checked whenever it exists, with or without a check:stackup row.
    if not ids and sub in (None, "stackup") and not any(j[1] == "stackup" for j in jobs) \
            and os.path.isfile(os.path.join(design, "stackup.csv")):
        jobs.append(("design/stackup.csv", "stackup", "", "", ""))
    return jobs


def run_jobs(b, jobs, ctx):
    """Run each job on the board: [(id, check, ok, lines)], ok True, False, or None (nothing to measure yet:
    no track). A job that cannot run is False with the reason. fab.py runs the same jobs."""
    out = []
    for cid, check, objects, limit, err in jobs:
        try:
            if err:
                raise InputError(err)
            ok, lines = CHECK_FUNCS[check](b, parse_objects(objects, b), limit_of(limit), ctx)
        except InputError as e:
            ok, lines = False, ["cannot run: %s" % e]
        out.append((cid, check, ok, lines))
    return out


def board_constraints(board_path, design, cli=None):
    """Every check: row of design/constraints.csv on the board, as board_check.py BOARD runs them with no
    sub-command: zones poured again on a copy when cli is given and the board has zones. Returns
    (results [(id, check, ok, lines)], note on the fills)."""
    jobs = constraint_jobs(design)
    if not jobs:
        return [], "no check: rows"
    root = hwcommon.project_root_of(board_path) or os.path.dirname(os.path.abspath(design))
    ctx = {"parts": hwcommon.read_table(os.path.join(design, "parts.csv")), "drc": None, "design": design,
           "board_path": board_path, "root": root}
    b, tmp, note = Board(board_path), None, "fills as saved in the file"
    try:
        if cli and b.zones:
            keep = {}
            copy, ctx["drc"], tmp = repour(board_path, cli, keep=keep)
            ctx["drc_report"] = keep["report"]
            b = Board(copy)
            note = "zones poured again on a copy"
        return run_jobs(b, jobs, ctx), note
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def limit_of(text):
    t = (text or "").strip().replace("mm", "").strip()
    if t in ("", "-"):
        return None
    v = hwcommon.num(t, None)
    if v is None:
        raise InputError("limit %r is not a number" % text)
    return v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("args", nargs="*", help="a check or aid name, and/or CN- IDs")
    ap.add_argument("--project", default=".")
    ap.add_argument("--name")
    ap.add_argument("--board", help="board file (default <name>.kicad_pcb in the KiCad folder)")
    ap.add_argument("--objects", help="objects for one check or aid, not from the table")
    ap.add_argument("--limit", help="limit for --objects")
    ap.add_argument("--no-repour", action="store_true", help="read the fills saved in the file")
    ap.add_argument("--waive", action="append", default=[], metavar="CN-nnn=DC-nnn")
    ap.add_argument("--er", type=float, help="node_capacitance: dielectric constant")
    ap.add_argument("--h", type=float, help="node_capacitance: dielectric thickness, mm")
    ap.add_argument("--scope", help="compare: the parts (REF), nets (net:<net>) and board items (board:<item>) "
                                    "allowed to differ, joined by ';'")
    ap.add_argument("--tol", type=float, default=0.001, help="compare: numbers equal within this (default 0.001)")
    ap.add_argument("--self-test", action="store_true", help="compare: plant changes in one board and find each")
    ap.add_argument("--hash", action="store_true", help="compare: print one board's meaning hash (board checkpoint)")
    ap.add_argument("--netlist", help="compare: the board's copper nets against this netlist from the schematic")
    a = ap.parse_intermixed_args(argv)
    if a.args and a.args[0] == "compare":
        try:
            if a.hash:
                return cmd_hash(a.args[1:])
            if a.netlist:
                return cmd_netlist(a.args[1:], a.netlist)
            return cmd_compare(a.args[1:], a.tol, a.scope, a.self_test)
        except (InputError, ValueError, OSError) as e:
            print("board_check: %s" % e, file=sys.stderr)
            return 2
    sub = a.args[0] if a.args and not hwcommon.CN_RE.fullmatch(a.args[0]) else None
    ids = [x for x in a.args if hwcommon.CN_RE.fullmatch(x)]
    tmp = None
    try:
        if sub and sub not in CHECKS and sub not in AIDS:
            raise InputError("unknown check %r; checks: %s; aids: %s" % (sub, ", ".join(CHECKS), ", ".join(AIDS)))
        paths = hwcommon.find_project(a.project, a.name) if not a.board else None
        board_path = a.board or paths["pcb"]
        if not board_path or not os.path.isfile(board_path):
            raise InputError("no board file at %s (pass --board)" % (
                board_path or os.path.join(paths["hardware"], "<name>.kicad_pcb")))
        design = paths["design"] if paths else hwcommon.design_dir_for(board_path)
        waivers = {}
        for w in a.waive:
            cn, _, dc = w.partition("=")
            waivers[cn] = dc
        problems = hwcommon.check_waivers(list(waivers.values()), design)
        if problems or any(not hwcommon.CN_RE.fullmatch(c) for c in waivers):
            raise InputError("; ".join(problems) or "write each waiver as CN-nnn=DC-nnn")
        ctx = {"parts": hwcommon.read_table(os.path.join(design, "parts.csv")), "drc": None, "design": design,
               "board_path": board_path, "root": paths["root"] if paths else os.path.dirname(design)}
        b = Board(board_path)
        note = "fills as saved in the file"
        if not a.no_repour and b.zones:
            cli = None
            try:
                import kicad_env
                cli = kicad_env.find_kicad_cli()
            except ImportError:
                pass
            if cli:
                keep = {}
                copy, ctx["drc"], tmp = repour(board_path, cli, keep=keep)
                ctx["drc_report"] = keep["report"]
                b = Board(copy)
                note = "zones poured again on a copy by kicad-cli (the board file is not changed)"
            else:
                note = "kicad-cli not found: fills as saved in the file, which may be stale"
        print("board: %s; %s" % (os.path.basename(board_path), note))
        if sub in AIDS:
            if not a.objects and sub != "area_budget":
                raise InputError("%s needs --objects" % sub)
            objs = parse_objects(a.objects, b)
            for line in (aid_area_budget(b, objs, a, ctx) if sub == "area_budget" else AID_FUNCS[sub](b, objs, a)):
                print(line)
            print("(an aid: numbers for the reviewer to compare with the datasheet, not a pass or fail)")
            return 0
        jobs = []
        if a.objects is not None:
            if not sub:
                raise InputError("--objects needs a check name")
            jobs.append(("ad hoc", sub, a.objects, a.limit, ""))
        else:
            jobs = constraint_jobs(design, ids, sub)
            missing = [i for i in ids if i not in [j[0] for j in jobs]]
            if missing:
                raise InputError("not found as check: constraints in design/constraints.csv: %s" % ", ".join(missing))
            if not jobs:
                print("no constraint enforced by check:%s in design/constraints.csv" % (sub or ""))
                return 0
        passed = failed = waived = untracked = 0
        for cid, check, ok, lines in run_jobs(b, jobs, ctx):
            if ok is None:
                untracked += 1
                verdict = "NO TRACK (not measured)"
            elif ok:
                passed += 1
                verdict = "PASS"
            elif cid in waivers:
                waived += 1
                verdict = "WAIVED by %s" % waivers[cid]
            else:
                failed += 1
                verdict = "FAIL"
            print("%s %s %s" % (verdict, cid, check))
            for line in lines:
                print("    " + line)
        print("board_check: %d passed, %d failed, %d waived%s" % (
            passed, failed, waived, ", %d not measured (no track)" % untracked if untracked else ""))
        return 1 if failed else 0
    except (InputError, hwcommon.ProjectError, hwcommon.TableError, ValueError, OSError) as e:
        print("board_check: %s" % e, file=sys.stderr)
        return 2
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
