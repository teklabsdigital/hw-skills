# Copyright 2026 Teklabs Digital (hw-skills)
# SPDX-License-Identifier: Apache-2.0
"""Order files from a finished board: Gerber zip, BOM and placement files, not-fitted list, assembly
drawing and order notes.

    python3 fab.py hardware/<name>.kicad_pcb hardware/<manufacturer> [options]

The board may sit in any KiCad folder (hardware/, the project root, or the folder named on the line
"KiCad folder: <folder>" of design/status.md).

    --design DIR          the design/ folder (default: the design/ of the nearest folder at or above
                          the board's folder that has one, else design/ beside the board's folder)
    --assembler SUPPLIER  also write the assembler set: parts whose parts.csv supplier is SUPPLIER
                          are fitted by the assembler, in the format proven on an earlier order
                          (BOM: Comment, Designator, Footprint, <SUPPLIER> Part #; placement:
                          Designator, Mid X, Mid Y, Layer, Rotation)
    --variant NAME        fit the parts whose parts.csv variant names NAME
    --hand                also write a hand-assembly list
    --boards N            boards to build: bom.csv gets a column Buy, Qty times N plus the spares
    --spares S            spares per BOM line, as a count ("2") or a share of the line ("10%", rounded
                          up); bom.csv gets the column Buy
    --tolerance MM        how far a routed width, gap or spacing may differ from design/impedance.csv
                          and still count as matching it in the order notes (default 0.005)
    --date YYYY-MM-DD     the date stamped into the Gerber, drill, PDF and zip files (default
                          1980-01-01), so an unchanged board gives byte-identical files
    --waive DC-nnn        go ahead despite the problems that are WAIVABLE WITH --waive (below),
                          under this recorded decision of the user's
    --out-of-sync DC-nnn  go ahead although the board is OUT OF SYNC WITH THE SCHEMATIC (below),
                          under this recorded decision of the user's: always the user's own choice

The schematic is the source of truth and the board its projection: a part or a connection changes in
the schematic first and is updated into the board, and hand tracks go only on nets the schematic has.
fab.py proves the two agree before it writes anything. It runs KiCad's ERC on <name>.kicad_sch beside
the board and exports a fresh netlist from it (both into the scratch folder, never beside the board);
the fresh netlist, not <name>.net beside the board, is the one every check below uses. When the .net
beside the board differs from it in parts or nets, a note says that export is stale.

What it checks first. Each problem is in one of three classes, named so in the output:

NEVER OVERRIDDEN: fix the cause. Neither --waive nor --out-of-sync passes these.
  - no schematic beside the board: ERC cannot run and agreement cannot be proved.
  - ERC: every violation (all severities) is matched against "Expected ERC items" in
    design/status.md, as build.py's ERC stage matches them. A new item, or an expected item no longer
    found, is a problem.
  - KiCad's DRC with zones poured again (the board file is not saved). A violation or an unconnected
    item is accepted only by a row of design/drc-accepted.csv that names it (type, item and position;
    both items in either order; rule text and net for a via-count item), with its decision. A new
    item, or an accepted item at a new place, is a problem; for each one the output prints the
    drc-accepted.csv line that would accept it. A row no longer reported is a problem too, until the
    list is brought up to date.
  - a track, arc or via with no net (board_check.py compare --netlist runs the same check).
  - every constraints.csv rule: dru: by DRC, check: by board_check, review: by a verdict in the
    latest board review. Each check: row runs through board_check's own runner (board_check.py BOARD,
    zones poured again on a copy); a FAIL, a row that cannot run and NO TRACK (a net with a rule and
    no track yet) are each a problem. board_check.py's --waive passes nothing here. Each review: row
    needs a verdict in section 6 of the latest board review on the 'Review baselines:' line of
    design/status.md; no verdict, or not met or cannot tell with no DC- decision covering it, is a
    problem. One summary line each, beside the DRC line.
  - the project and rule files beside the board against what project_settings.py writes from the
    tables (KiCad rewrites the project file when the board is opened, which can loosen rules and
    severities), so DRC runs on the project's rules. The problem lists the differences in table terms
    and points at `project_settings.py <name>.kicad_pro --compare`, which reads a change made in
    KiCad's Board Setup back into the rows to change. Not compared when design/ownership.csv records
    the project file as hand-owned, or when design/ has neither fab-capabilities.csv nor
    constraints.csv; the output says so.
  - the stack-up: when design/stackup.csv exists, board_check.py's stackup check compares the board
    file's stack-up with it (the record in force); any difference is a problem.
  - a hand edit not yet carried in: design/ownership.csv records the board as script-owned and the
    board file's hash is not the one recorded; or it records the board as hand-owned with a writer,
    so a generator wrote it before and the user kept a hand edit with no read-back. Read the board
    back, carry the edit into the generator and rebuild. A board hand-owned from the start (no
    writer: an adopted project), or one with no row, goes on.

OUT OF SYNC WITH THE SCHEMATIC: stops with a loud banner, in capitals and framed, that lists every
difference. Only --out-of-sync DC-nnn overrides it; --waive never does. When overridden, the banner is
printed again and written at the top of ORDER_NOTES.md with the decision and the full list.
  - KiCad's schematic parity items (from the DRC run) not listed under "Expected DRC notes" in
    design/status.md, and an expected note no longer reported.
  - parts.csv, the board and the fresh netlist: designators on one and not another, values and
    footprints that differ between the board and the schematic, sourcing fields that differ,
    not-fitted marks that differ, duplicate designators.
  - a track, arc, via or copper zone on a net the fresh netlist does not have (a rule area or
    keep-out is not copper).
  - a board-only footprint (placed on the board directly, with no symbol) whose pads join a net: a part
    joined to a net comes from the schematic. A bare mounting hole or a logo joins no net.

WAIVABLE WITH --waive:
  - the board checkpoint not in force for this board. Order files come only after the user has agreed
    the board checkpoint (ST11) on this board. The 'Checkpoints:' line of design/status.md must hold
    the item "board checkpoint board:<hash>" (any free text after it), and <hash> must be the start of
    the board's meaning hash (board_check.py compare --hash BOARD: UUIDs, item order and zone fills
    ignored). No item, an item with no board:<hash>, and a hash that differs (the board changed since)
    are each reported as such, with the board's current hash.
  - the assembly drawing: every part's designator on its fab layer exactly once (the Reference
    field, or a ${REFERENCE} text), so the drawing shows each part once. It is a drawing for people,
    not a file the factory uses.

With any problem it writes nothing and exits 1, unless every problem is in a class the options given
pass, and every decision given is in design/decisions.md (else exit 2).

The output folder belongs to fab.py. ORDER_NOTES.md lists what it wrote (its "Files" section is the
manifest). A file in the folder that fab.py did not make stops the run before anything is done, with
the list. Everything is written to a temporary folder beside it first; only when the whole run has
succeeded are the earlier outputs removed and the new ones moved in.

Always written: <name>_gerbers.zip (no loose Gerber files), bom.csv and placement.csv (neutral set),
not_fitted.csv, <name>_assembly.pdf (the fab layers and the outline, black and white, title block,
pads sketched, not-fitted parts crossed out; one page per side that holds parts) and ORDER_NOTES.md.
A part is not fitted when the board marks it DNP, when the netlist marks it DNP, when parts.csv
variant is "not fitted", or when it names a variant not selected: by these marks only, never by a
supplier number or a pad type. A footprint marked board-only or excluded from both BOM and position
files (a logo, a mounting hole) is not a part. A part is SMD or through-hole by its footprint
attribute only; a footprint with neither is not sent to an assembler. Missing sourcing fields are
listed, never guessed. A supplier part number with a space or a question mark in it, or no digit at
all, is taken as a placeholder: a warning lists it, and it is left out of the assembler BOM (listed in
assembler_not_fitted.csv). After writing, the files are read back and compared with the board (FB-01).

ORDER_NOTES.md is written from the board and the tables, never typed: size from the outline, copper
layers, the ordered thickness, stack-up code and record from design/stackup.csv, the smallest plated
hole and its pad, castellated holes and the nearest outline corner, the parts not fitted and why,
the accepted DRC items with their decisions, and, from design/impedance.csv, each controlled line as
specified and as built (widths, gap to other copper on its layer sampled along the line with the
fills poured again, length with no reference fill under it, pair spacing), asking for impedance
control only on lines that match. What the script cannot check is listed under "Not verified".

Needs kicad-cli (found by kicad_env.py), not pcbnew. Rotations are KiCad's; an assembler's
reel orientation can differ: compare them in the assembler's placement preview.
Exit codes: 0 written; 1 violations, nothing written; 2 bad input (a file in the output folder that
fab.py did not make included); 3 kicad-cli missing or failed; 4 the read-back consistency check
failed: nothing replaced.

"""
import argparse
import csv
import fnmatch
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hwcommon  # noqa: E402
import kicad_env  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
TECH_LAYERS = ("F.Paste", "B.Paste", "F.SilkS", "B.SilkS", "F.Mask", "B.Mask", "Edge.Cuts")
SOURCING = ("manufacturer", "mpn", "supplier", "supplier_pn")
BOARD_FIELDS = {"manufacturer": "Manufacturer", "mpn": "MPN", "supplier": "Supplier", "supplier_pn": "Supplier PN"}
NOTES = "ORDER_NOTES.md"
# Every file name fab.py writes; {n} is the board name. With the files the last ORDER_NOTES.md lists,
# these are its own outputs; anything else in the output folder stops the run.
OUTPUT_NAMES = ("{n}_gerbers.zip", "bom.csv", "placement.csv", "not_fitted.csv", "assembler_bom.csv",
                "assembler_cpl.csv", "assembler_not_fitted.csv", "hand_assembly.csv", "{n}_assembly.pdf", NOTES)
IGNORED = (".DS_Store",)        # made by the operating system, not by anyone
SAMPLE = 0.05                   # mm between the points sampled along a controlled line
# Gerber and drill settings (gerber_zip). They are fab.py's defaults, not read from a board maker's
# guide. A row "export_guide" in design/fab-capabilities.csv cites the guide they were checked
# against; until there is one, the order notes list them as not verified.
EXPORT_SETTINGS = ("Gerber: no X2 attributes, no netlist attributes, mask subtracted from silkscreen, zones checked",
                   "drill: Excellon in mm, plated and non-plated holes in separate files (castellated pads are "
                   "plated holes, so they are in the plated file), oval holes in the alternate form")


class Stop(Exception):
    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code


# ---------------------------------------------------------------- DRC

def run_drc(cli, board_path):
    """KiCad's DRC as JSON, zones poured again in memory (the board file is not saved)."""
    tmp = hwcommon.scratch_dir(board_path, "fab_drc-")
    try:
        report = os.path.join(tmp, "drc.json")
        res = subprocess.run([cli, "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity",
                              "--refill-zones", "-o", report, board_path],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not os.path.isfile(report):
            raise RuntimeError("kicad-cli pcb drc wrote no report:\n" + res.stdout + res.stderr)
        with open(report, encoding="utf-8") as f:
            return json.load(f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def drc_review(report, expected, accepted_rows=()):
    """Sort a DRC report against the expected parity notes and the accepted items.

    Returns {"problems": [violation-like dicts], "found": expected notes found, "accepted": [(v, row)],
    "new": violations no row accepts}. Problems are the new violations, unconnected items, parity items
    not expected, expected notes no longer reported and accepted rows no longer reported. "drc" holds the
    violations and unconnected items (never overridden) and "parity" the schematic parity items (out of sync
    with the schematic)."""
    found, other = [], []
    for v in report.get("schematic_parity", []):
        items = [i.get("description", "") for i in v.get("items", [])]
        hit = [e for e in expected if e[0] in v.get("description", "") and e[1] in items]
        if hit:
            found += [e for e in hit if e not in found]
        else:
            other.append(v)
    unconnected = [dict(v, type=v.get("type") or "unconnected_items") for v in report.get("unconnected_items", [])]
    accepted, new, gone = hwcommon.split_accepted(report.get("violations", []) + unconnected, list(accepted_rows))
    missing = [{"type": "expected_note_gone", "severity": "error",
                "description": "expected DRC note \"%s\" on %s (%s) is not reported any more: take it out of "
                               "\"Expected DRC notes\" in design/status.md, or find what changed" % e,
                "items": []} for e in hwcommon.expected_missing(expected, found)]
    stale = [{"type": "accepted_item_gone", "severity": "error",
              "description": "design/drc-accepted.csv line %s (%s): %s is not reported any more: bring the "
                             "list up to date" % (r.get("_line", "?"), r.get("decision", ""), hwcommon.describe_row(r)),
              "items": []} for r in gone]
    problems = new + other + missing + stale
    return {"problems": problems, "found": found, "accepted": accepted, "new": new,
            "drc": new + stale, "parity": other + missing}


def drc_problems(report, expected, accepted_rows=()):
    """(problems, expected notes found). expected: (text, item, DC-) tuples from status.md."""
    r = drc_review(report, expected, accepted_rows)
    return r["problems"], r["found"]


def describe(v):
    where = "; ".join(i.get("description", "")[:60] for i in v.get("items", []))
    return "%s %s: %s%s" % (v.get("severity", ""), v.get("type", ""), v.get("description", ""),
                            " (%s)" % where if where else "")


def accept_lines(new):
    """The design/drc-accepted.csv lines that would accept each new violation, one by one."""
    rows = [hwcommon.accepted_row_text(v) for v in new]
    rows = [r for r in rows if r]
    if not rows:
        return []
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for r in rows:
        r["decision"] = "DC-nnn"
        w.writerow([r[c] for c in hwcommon.TABLES["drc-accepted.csv"]])
    return buf.getvalue().splitlines()


# ---------------------------------------------------------------- the schematic: ERC and a fresh netlist

def run_erc(cli, sch, board_path):
    """KiCad's ERC on the schematic as JSON, every severity; the report goes to the scratch folder, never
    beside the board."""
    tmp = hwcommon.scratch_dir(board_path, "fab_erc-")
    try:
        report = os.path.join(tmp, "erc.json")
        res = subprocess.run([cli, "sch", "erc", "--format", "json", "--severity-all", "-o", report, sch],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not os.path.isfile(report):
            raise RuntimeError("kicad-cli sch erc wrote no report:\n" + res.stdout + res.stderr)
        with open(report, encoding="utf-8") as f:
            return json.load(f)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def erc_problems(report, expected):
    """ERC against the expected ERC items of design/status.md, matched as build.py's ERC stage matches
    them (hwcommon.erc_review): a new item, or an expected item no longer found, is a problem. Never
    overridden. Returns (problems, count line)."""
    bad, new, gone = hwcommon.erc_review(report, expected)
    problems = ["ERC new: " + hwcommon.erc_text(v) for v in new]
    problems += ['ERC expected item no longer found: "%s" on %s, %s: take it out of "Expected ERC items" in '
                 'design/status.md, or find what changed' % e for e in gone]
    return problems, "ERC: %d violations, %d of them expected (design/status.md), %d new; %d expected items gone" % (
        len(bad), len(bad) - len(new), len(new), len(gone))


def export_netlist(cli, sch, board_path):
    """(components, nets) of a netlist exported from the schematic now, through the scratch folder."""
    tmp = hwcommon.scratch_dir(board_path, "fab_net-")
    try:
        path = os.path.join(tmp, "fresh.net")
        res = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", path, sch],
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not os.path.isfile(path):
            raise RuntimeError("kicad-cli sch export netlist wrote no file:\n" + res.stdout + res.stderr)
        return hwcommon.read_netlist(path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def netlist_differences(old, fresh):
    """How an older netlist differs from a fresh one, in parts (designator, value, footprint) and nets
    (name and pins): a list of short lines, empty when they agree. old and fresh: (components, nets)."""
    (oc, on), (fc, fn) = old, fresh
    out = []
    for ref in sorted(set(oc) | set(fc), key=hwcommon.ref_key):
        a, b = oc.get(ref), fc.get(ref)
        if a is None or b is None:
            out.append("part %s only in the %s one" % (ref, "older" if b is None else "fresh"))
        elif (a["value"], a["footprint"]) != (b["value"], b["footprint"]):
            out.append("part %s: %s %s, now %s %s" % (ref, a["value"], a["footprint"], b["value"], b["footprint"]))
    for net in sorted(set(on) | set(fn)):
        a, b = on.get(net), fn.get(net)
        if a is None or b is None:
            out.append("net %s only in the %s one" % (net, "older" if b is None else "fresh"))
        elif sorted(x[:2] for x in a) != sorted(x[:2] for x in b):
            out.append("net %s joins other pins" % net)
    return out


# ---------------------------------------------------------------- the net rules (design/constraints.csv)

def constraint_problems(board_check, board_path, design, cli):
    """Every rule of design/constraints.csv not shown met on this board: a check: row that fails, cannot run or
    has nothing to measure (NO TRACK: every net with a rule is routed by the order files), run by board_check's
    own runner (board_check.py BOARD with no sub-command; its --waive passes nothing here); a review: row with
    no verdict in the latest board review, or a verdict of not met or cannot tell that no decision covers. dru:
    rows reach KiCad's DRC through the rule file. Never overridden. Returns (problems, summary lines)."""
    problems, lines = [], []
    try:
        results, note = board_check.board_constraints(board_path, design, cli)
    except (board_check.InputError, hwcommon.TableError, ValueError, OSError) as e:
        results, note = [], ""
        problems.append("the check: rows of design/constraints.csv cannot run: %s" % e)
    passed = sum(1 for r in results if r[2])
    for cid, check, ok, out in results:
        if ok:
            continue
        what = "FAIL" if ok is False else "NO TRACK (not measured; every net with a rule is routed by the order files)"
        problems.append("constraint %s (check:%s): %s%s" % (cid, check, what, ": " + "; ".join(out[:4]) if out else ""))
    lines.append("Constraint checks (check: rows of design/constraints.csv, %s): %d row%s, %d passed, %d failed, "
                 "%d not measured" % (note or "none", len(results), "" if len(results) == 1 else "s", passed,
                                      sum(1 for r in results if r[2] is False), sum(1 for r in results if r[2] is None)))
    try:
        rows = hwcommon.read_table(os.path.join(design, "constraints.csv"))
        comp = dict((r["id"], r) for r in hwcommon.read_table(os.path.join(design, "compliance.csv")))
        br, verdicts = hwcommon.board_review_verdicts(design)
    except (hwcommon.TableError, hwcommon.ReviewError) as e:
        problems.append("review: rows of design/constraints.csv cannot be checked: %s" % e)
        return problems, lines
    dcs = hwcommon.decision_ids(design)
    reviewed = unmet = 0
    for r in rows:
        state, _ = hwcommon.review_verdict_state(r, br, verdicts, comp, dcs)
        enf = hwcommon.parse_enforcer(r["enforced_by"])
        if enf and enf[0] == "review":
            reviewed += 1
        text = {"no review": "no board review is recorded on the 'Review baselines:' line of design/status.md, so "
                             "it has no verdict",
                "missing": "no verdict in section 6 of board review %s" % br,
                "not met": "board review %s says not met, and no DC- decision covers it" % br,
                "cannot tell": "board review %s says cannot tell, and no DC- decision covers it" % br}.get(state)
        if text:
            unmet += 1
            problems.append("constraint %s (%s): %s" % (r["id"], r["enforced_by"], text))
    lines.append("Review verdicts (review: rows of design/constraints.csv, board review %s): %d row%s, %d without a "
                 "verdict that passes" % (br or "none recorded", reviewed, "" if reviewed == 1 else "s", unmet))
    return problems, lines


# ---------------------------------------------------------------- hand edits not yet carried in

def ownership_problems(board_path, design):
    """A problem when the board holds a hand edit that no read-back has carried into the generator:
    design/ownership.csv records the board as script-owned and the board file is not what the generator
    wrote, or records it as hand-owned with a writer (a generator wrote it, and the user kept a hand
    edit with build.py --keep-hand). A board hand-owned from the start (no writer: an adopted project),
    or one with no row, goes on. Never overridden: neither --waive nor --out-of-sync passes it."""
    root = os.path.dirname(os.path.abspath(design))
    rel = os.path.relpath(board_path, root).replace(os.sep, "/")
    for r in hwcommon.read_table(os.path.join(design, "ownership.csv")):
        if r.get("path", "").strip() != rel:
            continue
        owner, writer = r.get("owner", "").strip(), r.get("writer", "").strip()
        if owner == "script" and r.get("hash", "").strip() != hwcommon.sha256_file(board_path):
            return ["the board was edited by hand since the generator wrote it (design/ownership.csv); read it "
                    "back (`pcblib.py readback BOARD OUT.json --given GIVEN`), carry it into the generator and "
                    "rebuild. Never overridden: no order files from it before the read-back"]
        if owner == "hand" and writer:
            return ["the board is hand-owned, but %s wrote it before (design/ownership.csv): a hand edit was kept "
                    "with no read-back. Read it back (`pcblib.py readback BOARD OUT.json --given GIVEN`), carry it "
                    "into the generator and rebuild. Never overridden: no order files from it before that" % writer]
    return []


def checkpoint_problems(board_path, design):
    """A problem when the board checkpoint (ST11) is not in force for this board: no "board checkpoint" item
    on the 'Checkpoints:' line of design/status.md, an item with no board:<hash>, or a hash that is not this
    board's meaning hash (board_check.board_checkpoint_problem). The one problem --waive passes."""
    try:
        import board_check
    except ImportError:
        raise Stop(2, "the board checkpoint is compared with the board's meaning hash, which needs board_check.py "
                      "beside fab.py (copy the skill scripts again)")
    try:
        got = board_check.board_checkpoint_problem(board_path, design)
    except (board_check.InputError, ValueError, OSError) as e:
        raise Stop(2, "the board's meaning hash cannot be made: %s" % e)
    if got is None:
        return []
    return ["%s. Order files come after the user agrees the board checkpoint (ST11) on this board; before it, "
            "only under the user's decision (--waive DC-nnn)" % got[1]]


def stackup_problems(board_path, design):
    """board_check.py's stackup check when design/stackup.csv exists: every difference between the board
    file's stack-up and the record in force is a problem. No file, no check."""
    if not os.path.isfile(os.path.join(design, "stackup.csv")):
        return []
    try:
        import board_check
    except ImportError:
        return ["design/stackup.csv exists, and the stack-up check needs board_check.py beside fab.py"]
    root = hwcommon.project_root_of(board_path) or os.path.dirname(os.path.abspath(design))
    try:
        ok, lines = board_check.chk_stackup(board_check.Board(board_path), {}, None, {"design": design, "root": root})
    except (board_check.InputError, hwcommon.TableError) as e:
        return ["stack-up check against design/stackup.csv cannot run: %s" % e]
    if ok:
        return []
    return ["stack-up differs from design/stackup.csv, the record in force: %s. Never overridden: bring the board "
            "and the record together, then run fab.py again" % "; ".join(lines)]


# ---------------------------------------------------------------- project and rule files (from the tables)

def settings_check(board_path, design):
    """(problems, note): the .kicad_pro and .kicad_dru beside the board against what project_settings.py
    writes from the tables. KiCad rewrites the project file when the board is opened."""
    base = os.path.splitext(board_path)[0]
    pro = base + ".kicad_pro"
    script = os.path.join(HERE, "project_settings.py")
    if not os.path.isfile(script):
        return [], "project and rule files not compared: project_settings.py is not beside fab.py"
    if not any(os.path.isfile(os.path.join(design, t)) for t in ("fab-capabilities.csv", "constraints.csv")):
        return [], "project and rule files not compared: design/ has no fab-capabilities.csv or constraints.csv"
    root = hwcommon.project_root_of(board_path)
    if root:
        rel = os.path.relpath(pro, root).replace(os.sep, "/")
        own = [r for r in hwcommon.read_table(os.path.join(design, "ownership.csv")) if r["path"] == rel]
        if own and own[0]["owner"] == "hand":
            return [], "project and rule files not compared: design/ownership.csv records %s as hand-owned" % rel
    tmp = hwcommon.scratch_dir(board_path, "fab_settings-")
    try:
        want = os.path.join(tmp, os.path.basename(pro))
        res = subprocess.run([sys.executable, script, want, "--design", design], capture_output=True, text=True,
                             encoding="utf-8", errors="replace")
        if res.returncode:
            return ["project_settings.py could not write the project file from the tables: %s"
                    % (res.stdout + res.stderr).strip()[-300:]], ""
        problems = []
        for ext in (".kicad_pro", ".kicad_dru"):
            have, made = base + ext, os.path.splitext(want)[0] + ext
            if not os.path.isfile(have):
                problems.append("%s is missing; the tables give one (write it with project_settings.py or the "
                                "build)" % os.path.basename(have))
                continue
            if hwcommon.sha256_file(have) == hwcommon.sha256_file(made):
                continue
            what = settings_diff(have, made, ext)
            problems.append("%s differs from what project_settings.py writes from the tables (%s)"
                            % (os.path.basename(have), what))
        if problems:
            shown = os.path.relpath(pro, root).replace(os.sep, "/") if root else pro
            problems[-1] += (". %s. KiCad rewrites the project file when the board is opened. A change meant in "
                             "KiCad's Board Setup is read back with `project_settings.py %s --compare` and carried "
                             "into its row under a decision; any other is undone by writing both files again "
                             "(project_settings.py or the build). Then run fab.py again"
                             % (settings_in_table_terms(pro, design), shown))
        return problems, "project and rule files compared with the tables: %s" % ("same" if not problems else "differ")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def settings_in_table_terms(pro, design):
    """The differences project_settings.py --compare lists, as one sentence (it never writes the tables)."""
    try:
        import project_settings
        diffs = project_settings.compare_project(pro, design)
    except Exception as e:          # the comparison is help for the reader; the problem stands without it
        return "In table terms: not read back (%s)" % e
    if not diffs:
        return "In table terms: no difference (the files differ in form only)"
    shown = ["%s (carry it in: %s)" % d for d in diffs[:6]]
    more = " and %d more" % (len(diffs) - 6) if len(diffs) > 6 else ""
    return "In table terms, %d difference%s: %s%s" % (len(diffs), "" if len(diffs) == 1 else "s", "; ".join(shown), more)


def settings_diff(have, made, ext):
    """A short description of where two project or rule files differ."""
    if ext == ".kicad_pro":
        try:
            with open(have, encoding="utf-8") as f:
                a = json.load(f)
            with open(made, encoding="utf-8") as f:
                b = json.load(f)
        except ValueError:
            return "not readable as JSON"
        out = []

        def walk(x, y, path):
            if len(out) >= 5:
                return
            if isinstance(x, dict) and isinstance(y, dict):
                for k in sorted(set(x) | set(y)):
                    walk(x.get(k), y.get(k), path + "/" + str(k))
            elif x != y:
                out.append(path or "/")
        walk(a, b, "")
        return "at " + ", ".join(out) if out else "same settings, other bytes"
    with open(have, encoding="utf-8", errors="replace") as f:
        a = f.read().splitlines()
    with open(made, encoding="utf-8", errors="replace") as f:
        b = f.read().splitlines()
    for i, (x, y) in enumerate(zip(a, b), 1):
        if x != y:
            return "first at line %d" % i
    return "first at line %d" % (min(len(a), len(b)) + 1)


# ---------------------------------------------------------------- parts

def is_part(fp):
    a = fp["attrs"]
    if "board_only" in a or ("exclude_from_bom" in a and "exclude_from_pos_files" in a):
        return False
    return bool(fp["ref"]) and not fp["ref"].startswith(("#", "REF*"))


def technology(fp):
    """SMD or THT by the footprint's attribute alone; "other" when it has neither. Pad types are not read:
    a through-hole connector may carry SMD edge pads, and an SMD part plated holes."""
    if "smd" in fp["attrs"]:
        return "SMD"
    if "through_hole" in fp["attrs"]:
        return "THT"
    return "other"


def netlist_fitted(comps):
    """{ref: fitted} from a netlist's components (the dnp property), or None when there is no netlist."""
    if comps is None:
        return None
    return dict((ref, "dnp" not in c["properties"]) for ref, c in comps.items())


def collect_parts(board, parts_rows, variant, netlist=None, comps=None):
    """Parts on the board with their fields and fitted state. netlist: {ref: fitted} from the netlist, or
    None. comps: the netlist's components, to compare each part's value and footprint, and to find a
    schematic part missing from the board. A part is not fitted when any of the board, the netlist and
    parts.csv says so; a difference between them is a problem. Returns (parts, problems, notes)."""
    problems, notes = [], []
    by_ref = {}
    parts_rows = [r for r in parts_rows if not hwcommon.superseded(r)]     # rows kept for the record only
    for row in parts_rows:
        for ref in hwcommon.split_list(row["refs"]):
            if ref in by_ref:
                problems.append("parts.csv: %s appears in more than one row" % ref)
            by_ref[ref] = row
    have_table = bool(parts_rows)
    if not have_table:
        notes.append("design/parts.csv not found or empty: sourcing fields come from the board footprints")
    if netlist is None:
        notes.append("no netlist from the schematic: not-fitted marks taken from the board and parts.csv only")
    seen, parts = set(), []
    for fp in board["footprints"]:
        if not is_part(fp):
            continue
        ref = fp["ref"]
        if ref in seen:
            problems.append("board: designator %s is used by more than one footprint" % ref)
            continue
        seen.add(ref)
        row = by_ref.get(ref)
        p = {"ref": ref, "value": fp["value"], "footprint": fp["lib_id"].split(":")[-1],
             "side": "Bottom" if fp["layer"].startswith("B.") else "Top", "tech": technology(fp), "fp": fp}
        for k, field in BOARD_FIELDS.items():
            on_board = fp["fields"].get(field, "")
            if row is not None:
                p[k] = row[k]
                if on_board and row[k] and on_board != row[k]:
                    problems.append("%s %s: board says %r, parts.csv says %r (rebuild the schematic and board, "
                                    "or correct parts.csv)" % (ref, field, on_board, row[k]))
            else:
                p[k] = on_board
        if have_table and row is None:
            problems.append("%s is on the board but not in parts.csv" % ref)
        p["msl"] = row["msl"] if row else ""
        p["role"] = row["role"] if row else ""
        why = ""
        names = [v.lower() for v in hwcommon.split_list(row["variant"])] if row else []
        board_dnp = "dnp" in fp["attrs"]
        if names == ["not fitted"]:
            why = "not fitted (parts.csv)"
        elif names and (variant or "").lower() not in names:
            why = "variant %s only" % ", ".join(hwcommon.split_list(row["variant"]))
        if board_dnp:
            if row is not None and not names:
                problems.append("%s: the board marks it do-not-populate, parts.csv says fitted" % ref)
            why = why or "do not populate (board)"
        elif names == ["not fitted"]:
            problems.append("%s: parts.csv says not fitted, the board does not mark it do-not-populate" % ref)
        if netlist is not None:
            if ref not in netlist:
                problems.append("%s is on the board but not in the netlist" % ref)
            elif not netlist[ref]:
                if not board_dnp:
                    problems.append("%s: the netlist marks it do-not-populate, the board does not (build the "
                                    "board again from the netlist)" % ref)
                why = why or "do not populate (netlist)"
            elif board_dnp:
                problems.append("%s: the board marks it do-not-populate, the netlist does not" % ref)
        c = (comps or {}).get(ref)
        if c is not None:
            if c["value"] != fp["value"]:
                problems.append("%s: the board's value is %r, the schematic's %r" % (ref, fp["value"], c["value"]))
            if c["footprint"] and c["footprint"] != fp["lib_id"]:
                problems.append("%s: the board's footprint is %s, the schematic's %s" % (ref, fp["lib_id"], c["footprint"]))
        p["fitted"] = not why
        p["why"] = why
        parts.append(p)
    for ref in sorted(set(by_ref) - seen, key=hwcommon.ref_key):
        problems.append("%s is in parts.csv but not on the board" % ref)
    on_board = set(fp["ref"] for fp in board["footprints"])
    for ref in sorted(set(comps or {}) - on_board, key=hwcommon.ref_key):
        if "exclude_from_board" not in comps[ref]["properties"]:
            problems.append("%s is in the schematic but not on the board" % ref)
    parts.sort(key=lambda p: hwcommon.ref_key(p["ref"]))
    return parts, problems, notes


def position(board, fp):
    ox, oy = board["aux_origin"]
    return fp["x"] - ox, -(fp["y"] - oy), fp["rot"] % 360


def _csv(rows, header):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def spares_of(text):
    """(count, share) from --spares: "2" is two per line, "10%" a tenth of the line rounded up."""
    t = (text or "").strip()
    if not t:
        return 0, 0.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%", t)
    if m:
        return 0, float(m.group(1)) / 100.0
    if not re.fullmatch(r"\d+", t):
        raise ValueError("--spares must be a count (2) or a share (10%%), got %r" % text)
    return int(t), 0.0


def buy(qty, boards, spares):
    count, share = spares_of(spares)
    need = qty * (boards or 1)
    return need + count + int(math.ceil(need * share - 1e-9))


def neutral_files(board, parts, boards=None, spares=None):
    fitted = [p for p in parts if p["fitted"]]
    groups = {}
    for p in fitted:
        key = (p["value"], p["footprint"], p["manufacturer"], p["mpn"], p["supplier"], p["supplier_pn"])
        groups.setdefault(key, []).append(p["ref"])
    counted = boards is not None or bool(spares)
    bom = [[";".join(refs), len(refs)] + list(key) + ([buy(len(refs), boards, spares)] if counted else [])
           for key, refs in sorted(groups.items(), key=lambda kv: hwcommon.ref_key(kv[1][0]))]
    place = []
    for p in fitted:
        x, y, r = position(board, p["fp"])
        place.append([p["ref"], p["value"], p["footprint"], "%.4f" % x, "%.4f" % y, "%.0f" % r, p["side"], p["tech"]])
    nf = [[p["ref"], p["value"], p["footprint"], p["why"]] for p in parts if not p["fitted"]]
    return {
        "bom.csv": _csv(bom, ["Designators", "Qty", "Value", "Footprint", "Manufacturer", "MPN", "Supplier",
                              "Supplier PN"] + (["Buy"] if counted else [])),
        "placement.csv": _csv(place, ["Designator", "Value", "Footprint", "X (mm)", "Y (mm)", "Rotation",
                                      "Side", "Type"]),
        "not_fitted.csv": _csv(nf, ["Designator", "Value", "Footprint", "Reason"]),
    }


def placeholder_pn(value):
    """True for a supplier part number that is not one: words with spaces ("not checked yet"), no digit
    at all ("TBD", "none"), or a question mark. Such a value is listed, never sent to an assembler."""
    v = (value or "").strip()
    return bool(v) and (bool(re.search(r"\s|\?", v)) or not re.search(r"\d", v))


def assembler_files(board, parts, supplier):
    mine, other = [], []
    for p in parts:
        if not p["fitted"]:
            continue
        if p["tech"] != "SMD":
            other.append((p, "through-hole" if p["tech"] == "THT" else
                          "not an SMD part (the footprint has no smd attribute)"))
        elif p["supplier"] != supplier:
            other.append((p, "supplier is %s" % (p["supplier"] or "not set")))
        elif not p["supplier_pn"]:
            other.append((p, "no supplier part number"))
        elif placeholder_pn(p["supplier_pn"]):
            other.append((p, "supplier part number %r is not a part number (a placeholder?)" % p["supplier_pn"]))
        else:
            mine.append(p)
    groups = {}
    for p in mine:
        groups.setdefault((p["supplier_pn"], p["value"], p["footprint"]), []).append(p)
    bom = [[ps[0]["value"], ",".join(p["ref"] for p in ps), fpname, pn, ps[0]["manufacturer"], ps[0]["mpn"]]
           for (pn, _, fpname), ps in sorted(groups.items(), key=lambda kv: hwcommon.ref_key(kv[1][0]["ref"]))]
    cpl = []
    for p in mine:
        x, y, r = position(board, p["fp"])
        cpl.append([p["ref"], "%.4fmm" % x, "%.4fmm" % y, p["side"], "%.0f" % r])
    nf = [[p["ref"], p["value"], p["footprint"], p["manufacturer"], p["mpn"], p["supplier"], p["supplier_pn"], why]
          for p, why in other]
    return {
        "assembler_bom.csv": _csv(bom, ["Comment", "Designator", "Footprint", "%s Part #" % supplier,
                                        "Manufacturer", "MPN"]),
        "assembler_cpl.csv": _csv(cpl, ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"]),
        "assembler_not_fitted.csv": _csv(nf, ["Designator", "Value", "Footprint", "Manufacturer", "MPN",
                                              "Supplier", "Supplier PN", "Reason"]),
    }


def hand_notes(p, pin_refs):
    fp = p["fp"]
    pads = fp["pads"]
    notes = []
    if p["ref"] in pin_refs or len(pads) > 2 or any(not re.fullmatch(r"\d+", q["number"]) for q in pads if q["number"]):
        notes.append("orientation: match pin 1 or the polarity mark")
    pitch = min([((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5
                 for i, a in enumerate(pads) for b in pads[i + 1:] if a["number"] != b["number"]] or [0])
    if 0 < pitch <= 0.65:
        notes.append("fine pitch %.2f mm" % pitch)
    areas = sorted(q["w"] * q["h"] for q in pads)
    if len(pads) >= 3 and areas and areas[-1] >= 4 * areas[len(areas) // 2]:
        notes.append("exposed pad: solder it, check for voids")
    msl = re.match(r"\d+", p["msl"] or "")
    if msl and int(msl.group(0)) > 1:
        notes.append("moisture level %s: keep dry, bake if exposed" % msl.group(0))
    if p["tech"] == "THT":
        notes.append("solder after the SMD parts")
    return notes


def hand_file(parts, pin_refs):
    def size(p):
        pads = p["fp"]["pads"]
        if not pads:
            return 0.0
        xs = [q["x"] for q in pads]
        ys = [q["y"] for q in pads]
        return (max(xs) - min(xs) + 1) * (max(ys) - min(ys) + 1)
    fitted = [p for p in parts if p["fitted"]]
    order = sorted(fitted, key=lambda p: (p["tech"] != "SMD", round(size(p), 3), hwcommon.ref_key(p["ref"])))
    rows = []
    for i, p in enumerate(order, 1):
        stencil = "yes" if p["tech"] == "SMD" and any(
            l.endswith(".Paste") for q in p["fp"]["pads"] for l in q["layers"]) else "no"
        rows.append([i, p["ref"], p["value"], p["footprint"], p["side"], p["tech"], stencil,
                     "; ".join(hand_notes(p, pin_refs))])
    return {"hand_assembly.csv": _csv(rows, ["Step", "Designator", "Value", "Footprint", "Side", "Type",
                                             "Stencil", "Notes"])}


# ---------------------------------------------------------------- Gerbers, drill files and the drawing

STAMPS = (
    (re.compile(r"(TF\.CreationDate,)[0-9T:+-]+"), "{d}T00:00:00+00:00"),
    (re.compile(r"(\) date )\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"), "{d} 00:00:00"),
    (re.compile(r"(DRILL file .* date )[0-9T:+-]+"), "{d}T00:00:00"),
    # the PDF's own date, in the same number of bytes so the cross-reference offsets stay right
    (re.compile(r"(/CreationDate \(D:)\d{4}:\d\d:\d\d:\d\d:\d\d:\d\d"), "{c}:00:00:00"),
)


def fix_stamps(path, date):
    """KiCad stamps every Gerber, drill and PDF file with the export time; set the fixed date instead."""
    with open(path, encoding="latin-1", newline="") as f:
        text = f.read()
    for pat, rep in STAMPS:
        text = pat.sub(lambda m: m.group(1) + rep.format(d=date, c=date.replace("-", ":")), text)
    with open(path, "w", encoding="latin-1", newline="") as f:
        f.write(text)


def gerber_zip(cli, board_path, board, zpath, date):
    """The Gerber and drill files in one zip. The settings (EXPORT_SETTINGS) are fab.py's defaults, not
    verified against a board maker's export guide unless design/fab-capabilities.csv cites one
    (item export_guide). Castellated pads are plated holes, so KiCad writes them to the plated drill file."""
    layers = ",".join(list(board["copper_layers"]) + list(TECH_LAYERS))
    gdir = hwcommon.scratch_dir(board_path, "fab_gerbers-")
    try:
        for args in (["pcb", "export", "gerbers", "--layers", layers, "--subtract-soldermask", "--check-zones",
                      "--no-x2", "--no-netlist", "-o", gdir + os.sep, board_path],
                     ["pcb", "export", "drill", "--format", "excellon", "--excellon-units", "mm",
                      "--excellon-separate-th", "--excellon-oval-format", "alternate", "-o", gdir + os.sep,
                      board_path]):
            res = subprocess.run([cli] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if res.returncode:
                raise RuntimeError("kicad-cli %s failed:\n%s%s" % (" ".join(args[:3]), res.stdout, res.stderr))
        files = sorted(f for f in os.listdir(gdir) if not f.endswith(".gbrjob"))
        stamp = (int(date[:4]), int(date[5:7]), int(date[8:10]), 0, 0, 0)
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for f in files:
                fix_stamps(os.path.join(gdir, f), date)
                info = zipfile.ZipInfo(f, date_time=stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                with open(os.path.join(gdir, f), "rb") as src:
                    z.writestr(info, src.read())
        return files
    finally:
        shutil.rmtree(gdir, ignore_errors=True)


def assembly_pdf(cli, board_path, parts, path, date):
    """The assembly drawing: the fab layer of each side that holds parts, with the outline on every page,
    black and white, title block, pads sketched, not-fitted parts crossed out."""
    sides = [l for l, s in (("F.Fab", "Top"), ("B.Fab", "Bottom")) if any(p["side"] == s for p in parts)] or ["F.Fab"]
    res = subprocess.run([cli, "pcb", "export", "pdf", "--mode-multipage", "--layers", ",".join(sides),
                          "--common-layers", "Edge.Cuts", "--black-and-white", "--include-border-title",
                          "--scale", "0", "--sketch-pads-on-fab-layers", "--crossout-DNP-footprints-on-fab-layers",
                          "--no-property-popups", "-o", path, board_path],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode or not os.path.isfile(path):
        raise RuntimeError("kicad-cli pcb export pdf failed:\n%s%s" % (res.stdout, res.stderr))
    fix_stamps(path, date)
    return sides


def _hidden(node):
    if any(x == "hide" for x in node if not isinstance(x, list)):
        return True
    if hwcommon.value(node, "hide") == "yes":
        return True
    eff = hwcommon.first(node, "effects", []) or []
    return any(x == "hide" for x in eff if not isinstance(x, list)) or hwcommon.value(eff, "hide") == "yes"


def fab_designators(root):
    """{ref: number of times its designator is drawn on a fab layer} for every footprint of a parsed board:
    a visible Reference field on a fab layer, and visible ${REFERENCE} texts on a fab layer."""
    out = {}
    for fp in hwcommon.find(root, "footprint"):
        ref, n = "", 0
        for p in hwcommon.find(fp, "property"):
            if len(p) > 2 and str(p[1]) == "Reference":
                ref = str(p[2])
                if hwcommon.value(p, "layer").endswith(".Fab") and not _hidden(p):
                    n += 1
        for kind in ("fp_text", "text"):
            for t in hwcommon.find(fp, kind):
                body = [str(x) for x in t[1:] if not isinstance(x, list)]
                if "${REFERENCE}" in body and hwcommon.value(t, "layer").endswith(".Fab") and not _hidden(t):
                    n += 1
        if ref:
            out[ref] = out.get(ref, 0) + n
    return out


def designator_problems(root, parts):
    counts = fab_designators(root)
    missing = [p["ref"] for p in parts if counts.get(p["ref"], 0) == 0]
    twice = [p["ref"] for p in parts if counts.get(p["ref"], 0) > 1]
    out = []
    if missing:
        out.append("assembly drawing: designators not on their fab layer: %s (show the Reference field on the fab "
                   "layer, or add a ${REFERENCE} text there)" % ", ".join(missing))
    if twice:
        out.append("assembly drawing: designators drawn more than once on the fab layer: %s" % ", ".join(twice))
    return out


# ---------------------------------------------------------------- figures for the order notes

def rot(x, y, deg):
    """KiCad's rotation (board y points down; a positive angle turns anticlockwise on screen)."""
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return x * c + y * s, -x * s + y * c


def _xy(node, key):
    n = hwcommon.first(node, key)
    return (hwcommon.num(n[1]), hwcommon.num(n[2])) if n else (0.0, 0.0)


def outline_edges(root):
    """The board outline (Edge.Cuts, the board's and the footprints') as straight pieces [(a, b)]."""
    out = []

    def add(g, kind, tf):
        if kind.endswith("line"):
            out.append((tf(_xy(g, "start")), tf(_xy(g, "end"))))
        elif kind.endswith("arc"):
            a, m, c = tf(_xy(g, "start")), tf(_xy(g, "mid")), tf(_xy(g, "end"))
            out.extend([(a, m), (m, c)])
        elif kind.endswith("rect"):
            (x1, y1), (x2, y2) = _xy(g, "start"), _xy(g, "end")
            c = [tf(p) for p in ((x1, y1), (x2, y1), (x2, y2), (x1, y2))]
            out.extend(zip(c, c[1:] + c[:1]))
        elif kind.endswith("circle"):
            (cx, cy), (ex, ey) = _xy(g, "center"), _xy(g, "end")
            r = math.hypot(ex - cx, ey - cy)
            c = [tf((cx + r * math.cos(k * math.pi / 18), cy + r * math.sin(k * math.pi / 18))) for k in range(36)]
            out.extend(zip(c, c[1:] + c[:1]))
        elif kind.endswith("poly"):
            pts = hwcommon.first(g, "pts", []) or []
            c = [tf((hwcommon.num(p[1]), hwcommon.num(p[2]))) for p in pts if isinstance(p, list) and p[0] == "xy"]
            out.extend(zip(c, c[1:] + c[:1]))
    for kind in ("gr_line", "gr_arc", "gr_rect", "gr_circle", "gr_poly"):
        for g in hwcommon.find(root, kind):
            if hwcommon.value(g, "layer") == "Edge.Cuts":
                add(g, kind, lambda p: p)
    for fp in hwcommon.find(root, "footprint"):
        fx, fy, fa = hwcommon._at(fp)
        tf = lambda p, fx=fx, fy=fy, fa=fa: (fx + rot(p[0], p[1], fa)[0], fy + rot(p[0], p[1], fa)[1])  # noqa: E731
        for kind in ("fp_line", "fp_arc", "fp_rect", "fp_circle", "fp_poly"):
            for g in hwcommon.find(fp, kind):
                if hwcommon.value(g, "layer") == "Edge.Cuts":
                    add(g, kind, tf)
    return out


def board_figures(board_path):
    """Figures read from the board file: outline size, copper layers, thickness, holes, castellated pads."""
    root = hwcommon.read_sexpr(board_path)
    summary = hwcommon.board_summary(root)
    fig = {"layers": list(summary["copper_layers"]),
           "thickness": hwcommon.num(hwcommon.value(hwcommon.first(root, "general", []) or [], "thickness"), None)}
    edges = outline_edges(root)
    pts = [p for e in edges for p in e]
    if pts:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        fig["size"] = (max(xs) - min(xs), max(ys) - min(ys))
    holes = []
    for fp in hwcommon.find(root, "footprint"):
        fx, fy, fa = hwcommon._at(fp)
        ref = next((str(p[2]) for p in hwcommon.find(fp, "property") if len(p) > 2 and str(p[1]) == "Reference"), "")
        for pad in hwcommon.find(fp, "pad"):
            if len(pad) < 3 or str(pad[2]) != "thru_hole":
                continue
            drill = hwcommon.first(pad, "drill")
            d = hwcommon.num(drill[1]) if drill and len(drill) > 1 and not isinstance(drill[1], list) else 0.0
            if drill and len(drill) > 2 and str(drill[1]) == "oval":
                d = min(hwcommon.num(drill[2]), hwcommon.num(drill[3] if len(drill) > 3 else drill[2]))
            size = hwcommon.first(pad, "size", ["size", 0, 0])
            px, py, _ = hwcommon._at(pad)
            rx, ry = rot(px, py, fa)
            castellated = hwcommon.value(pad, "property") == "pad_prop_castellated"
            holes.append({"drill": d, "pad": min(hwcommon.num(size[1]), hwcommon.num(size[2] if len(size) > 2 else size[1])),
                          "where": "%s.%s" % (ref, pad[1]), "at": (fx + rx, fy + ry), "castellated": castellated})
    for v in hwcommon.find(root, "via"):
        holes.append({"drill": hwcommon.num(hwcommon.value(v, "drill")), "pad": hwcommon.num(hwcommon.value(v, "size")),
                      "where": "via", "at": _xy(v, "at"), "castellated": False})
    fig["holes"] = [h for h in holes if h["drill"] > 0]
    fig["castellated"] = [h for h in holes if h["castellated"]]
    fig["corners"] = outline_corners(edges)
    return fig


def outline_corners(edges):
    """Points where two outline pieces meet at an angle (not the joins inside an arc)."""
    ends = {}
    for a, c in edges:
        for p, q in ((a, c), (c, a)):
            ends.setdefault((round(p[0], 3), round(p[1], 3)), []).append((q[0] - p[0], q[1] - p[1]))
    out = []
    for p, vs in ends.items():
        if len(vs) != 2:
            continue
        (ax, ay), (bx, by) = vs
        na, nb = math.hypot(ax, ay), math.hypot(bx, by)
        if na and nb and abs((ax * bx + ay * by) / (na * nb)) < math.cos(math.radians(20)):
            out.append(p)
    return out


def class_nets(pro_path, cls, nets):
    """Nets of net class cls, from the project file's patterns and assignments."""
    try:
        with open(pro_path, encoding="utf-8") as f:
            ns = json.load(f).get("net_settings", {})
    except (OSError, ValueError):
        return []
    pats = [p.get("pattern", "") for p in ns.get("netclass_patterns", []) or [] if p.get("netclass") == cls]
    out = []
    for n in nets:
        assigned = (ns.get("netclass_assignments") or {}).get(n)
        if assigned == cls or (isinstance(assigned, list) and cls in assigned) or \
                any(fnmatch.fnmatchcase(n, p) or fnmatch.fnmatchcase(hwcommon.net_key(n), p) for p in pats):
            out.append(n)
    return sorted(out)


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


def _samples(t):
    out = []
    for a, c in zip(t["pts"], t["pts"][1:]):
        L = math.hypot(c[0] - a[0], c[1] - a[1])
        k = max(1, int(L / SAMPLE))
        out += [((a[0] + (c[0] - a[0]) * (i + 0.5) / k, a[1] + (c[1] - a[1]) * (i + 0.5) / k), L / k) for i in range(k)]
    return out


def line_figures(b, nets, layer, ref_layers, coplanar, pair):
    """As-built figures of one controlled line on a board (board_check.Board, fills poured again)."""
    import board_check
    tracks = [t for t in b.tracks if t["net"] in nets]
    fig = {"nets": nets, "vias": sum(1 for v in b.vias if v["net"] in nets),
           "layers": sorted(set(t["layer"] for t in tracks)), "widths": {}, "length": {}}
    for t in tracks:
        w = round(t["width"], 4)
        fig["widths"][w] = fig["widths"].get(w, 0.0) + t["length"]
        fig["length"][t["net"]] = fig["length"].get(t["net"], 0.0) + t["length"]
    on = [t for t in tracks if t["layer"] == layer]
    if not on:
        return fig
    wl = {}
    for t in on:
        wl[round(t["width"], 4)] = wl.get(round(t["width"], 4), 0.0) + t["length"]
    main = max(wl, key=lambda w: (wl[w], w))
    fig["width"] = main
    line = [t for t in on if round(t["width"], 4) == main]
    box = board_check.bbox([q for t in line for q in t["pts"]], 3.0)
    others = []
    for n in sorted(set(p["net"] for p in b.pads) | set(t["net"] for t in b.tracks) | set(v["net"] for v in b.vias)
                    | set(z["net"] for z in b.zones)):
        if n in nets:
            continue
        others += [s for _, _, s in b.items(n, layer) if board_check.boxes_near(s.box, box, 0)]
    planes = [s for z in b.zones if not z["keepout"] and z["net"] not in nets
              for l in ref_layers for s in z["fills"].get(l, [])]
    gaps, bare = [], 0.0
    for t in line:
        for q, step in _samples(t):
            if any(p["net"] in nets and p["shape"].contains(q) for p in b.pads):
                continue                    # inside the line's own pads
            pt = board_check.Shape([q], False, 0.0)
            if coplanar and others:
                d = min(board_check.distance(pt, s, 3.0) for s in others)
                gaps.append(d - t["width"] / 2)
            if not any(s.box[0] <= q[0] <= s.box[2] and s.box[1] <= q[1] <= s.box[3] and board_check.inside(q, s.pts)
                       for s in planes):
                bare += step
    fig["gap"] = (min(gaps), _median(gaps)) if gaps else None
    fig["no_reference"] = bare
    if pair and len(nets) == 2:
        a = [t for t in on if t["net"] == nets[0]]
        c = [t for t in on if t["net"] == nets[1]]
        sp = []
        for t in a:
            for q, _ in _samples(t):
                pt = board_check.Shape([q], False, 0.0)
                if c:
                    sp.append(min(board_check.distance(pt, u["shape"], 5.0) for u in c) - t["width"] / 2)
        fig["spacing"] = (min(sp), _median(sp), max(sp)) if sp else None
    return fig


def impedance_section(rows, b, pro_path, tol):
    """(lines, not verified) for the order notes, from design/impedance.csv and the poured board."""
    lines = ["Measured by fab.py on a copy with the zones poured again: widths by length; the gap from the line's "
             "edge to the nearest copper of another net on its layer, fills included, and the length with no fill "
             "under it on the reference layers, both sampled every %g mm along the main width outside the line's "
             "own pads; the pair spacing edge to edge, sampled along the first net." % SAMPLE, ""]
    unchecked, ask = [], []
    nets_all = sorted(set(p["net"] for p in b.pads if p["net"]) | set(t["net"] for t in b.tracks if t["net"]))
    for r in rows:
        mode = r["mode"]
        coplanar, pair = mode.startswith("coplanar"), mode.endswith("differential")
        spec = "%s, %s ohm %s on %s over %s" % (r["class"], r["target_ohm"], mode, r["layer"], r["ref_layers"])
        figs = ["width %s mm" % r["width_mm"]] + (["gap %s mm" % r["gap_mm"]] if coplanar else []) + \
            (["spacing %s mm" % r["spacing_mm"]] if pair else [])
        lines.append("- %s: specified %s (%s)." % (spec, ", ".join(figs), r["source"] or "no source given"))
        nets = class_nets(pro_path, r["class"], nets_all)
        if not nets:
            lines.append("  No net of class %s found in the project file: not measured." % r["class"])
            unchecked.append("the %s line: no nets found for the class, so nothing was measured" % r["class"])
            continue
        fig = line_figures(b, nets, r["layer"], hwcommon.split_list(r["ref_layers"]), coplanar, pair)
        if "width" not in fig:
            lines.append("  Nets %s: no track on %s: not measured." % (", ".join(nets), r["layer"]))
            unchecked.append("the %s line: no track on %s" % (r["class"], r["layer"]))
            continue
        other = sorted(w for w in fig["widths"] if w != fig["width"])
        built = ["track %.4f mm over %.1f mm" % (fig["width"], fig["widths"][fig["width"]])]
        if other:
            built.append("other widths %s mm" % ", ".join("%.3f" % w for w in other))
        built.append("on %s, %d vias" % (", ".join(fig["layers"]), fig["vias"]))
        if fig.get("gap"):
            built.append("gap to other copper: median %.3f mm, smallest %.3f mm" % (fig["gap"][1], fig["gap"][0]))
        if pair:
            sp = fig.get("spacing")
            built.append("pair spacing %.3f to %.3f mm, median %.3f mm" % (sp[0], sp[2], sp[1]) if sp else
                         "pair spacing not measured (the class does not have two nets on the layer)")
        built.append("%.2f mm with no fill of %s under it" % (fig["no_reference"], r["ref_layers"]))
        lines.append("  As built (nets %s): %s." % (", ".join(nets), "; ".join(built)))
        why = []
        w_spec = hwcommon.num(r["width_mm"], None)
        if w_spec is None or abs(fig["width"] - w_spec) > tol + 1e-9:
            why.append("track %.4f mm against %s mm" % (fig["width"], r["width_mm"] or "none"))
        if coplanar:
            g_spec = hwcommon.num(r["gap_mm"], None)
            if not fig.get("gap") or g_spec is None or abs(fig["gap"][1] - g_spec) > tol + 1e-9:
                why.append("gap %s against %s mm" % ("%.3f mm" % fig["gap"][1] if fig.get("gap") else "not measured",
                                                       r["gap_mm"] or "none"))
        if pair:
            s_spec, sp = hwcommon.num(r["spacing_mm"], None), fig.get("spacing")
            if not sp or s_spec is None or abs(sp[1] - s_spec) > tol + 1e-9 or sp[0] < s_spec - tol - 1e-9:
                why.append("spacing %s against %s mm" % ("%.3f to %.3f mm" % (sp[0], sp[2]) if sp else "not measured",
                                                          r["spacing_mm"] or "none"))
        if why:
            lines.append("  Does not match the specification within %.3f mm: %s." % (tol, "; ".join(why)))
        else:
            lines.append("  Matches the specification within %.3f mm." % tol)
            ask.append("%s (%s ohm %s)" % (r["class"], r["target_ohm"], mode))
    lines += ["", "What to ask the board maker for:", ""]
    if ask:
        lines.append("- Impedance control on %s, with the figures above; nothing else." % ", ".join(ask))
    else:
        lines.append("- No impedance control with these files: no line as routed matches its specification.")
    unchecked.append("the impedance of the routed lines (no field solver and no test coupon: only the copper is "
                     "measured against the calculator's figures)")
    return lines, unchecked


def capability(caps, item):
    return next((r for r in caps if r["item"] == item), None)


def order_notes(name, files, fig, parts, accepted, found, stack, imp_lines, unchecked, caps, date, boards,
                banner=None):
    """ORDER_NOTES.md, from the board and the tables. Its "Files" section is fab.py's manifest. banner: the
    out-of-sync block when the user overrode it, written first so it travels with the order files."""
    L = (["```text"] + banner + ["```", ""]) if banner else []
    L += ["# Order notes: %s" % name, "",
         "Written by fab.py from the board and the tables in design/; do not edit by hand. Dates in the files: %s."
         % date, "Prices are not given here: read them from the board maker's order form.", "", "## Files", ""]
    what = {name + "_gerbers.zip": "the Gerber and drill files (upload as the Gerber file)",
            "bom.csv": "bill of materials, fitted parts", "placement.csv": "placement of the fitted parts",
            "not_fitted.csv": "parts not fitted, with the reason",
            "assembler_bom.csv": "the assembler's BOM", "assembler_cpl.csv": "the assembler's placement file",
            "assembler_not_fitted.csv": "parts the assembler does not fit, with the reason",
            "hand_assembly.csv": "hand-assembly order", name + "_assembly.pdf": "assembly drawing (not uploaded)",
            NOTES: "these notes"}
    L += ["- `%s`: %s" % (f, what.get(f, "")) for f in sorted(files)]
    L += ["", "## Board", ""]
    if fig.get("size"):
        L.append("- Size %.2f x %.2f mm (the outline's extent)." % fig["size"])
    else:
        L.append("- Size: the board has no outline on Edge.Cuts.")
    L.append("- %d copper layers (%s)." % (len(fig["layers"]), ", ".join(fig["layers"])))
    board_row = next((r for r in stack if r["kind"] == "board"), None)
    if board_row:
        L.append("- Thickness: order %s mm. Stack-up %s (record: %s)." % (board_row["thickness_mm"],
                                                                         board_row["material"] or "not named",
                                                                         board_row["source"] or "none"))
        layers = [r for r in stack if r["kind"] != "board"]
        total = sum(hwcommon.num(r["thickness_mm"], 0.0) for r in layers)
        if layers:
            L.append("- The stack-up's layers add up to %.4f mm:" % total)
            L += ["  - %s %s %s mm%s%s" % (r["layer"] or "-", r["kind"], r["thickness_mm"],
                                          ", %s" % r["material"] if r["material"] else "",
                                          ", Dk %s" % r["dk"] if r["dk"] else "") for r in layers]
        if fig["thickness"] is not None and abs(fig["thickness"] - hwcommon.num(board_row["thickness_mm"], -1)) > 1e-6:
            L.append("- The board file says %g mm, not the ordered %s mm." % (fig["thickness"], board_row["thickness_mm"]))
    else:
        L.append("- Thickness: the board file says %s mm; design/stackup.csv has no board row, so no ordered "
                 "thickness or stack-up is on record." % ("%g" % fig["thickness"] if fig["thickness"] is not None else "nothing"))
        unchecked.append("the ordered thickness and the stack-up (no design/stackup.csv board row)")
    if fig["holes"]:
        small = min(h["drill"] for h in fig["holes"])
        at = [h for h in fig["holes"] if abs(h["drill"] - small) < 1e-6]
        L.append("- Smallest plated hole: %.3f mm drill with a %.3f mm pad or via, %d hole%s (%s)."
                 % (small, min(h["pad"] for h in at), len(at), "" if len(at) == 1 else "s",
                    ", ".join(sorted(set(h["where"] for h in at), key=hwcommon.ref_key))))
        cap = capability(caps, "min_via_drill")
        if cap:
            L.append("  The rules allow %s mm (design/fab-capabilities.csv min_via_drill, %s)." % (
                cap["rule_value"] or cap["manufacturer_value"], cap["source_url"] or "no source"))
        unchecked.append("the board maker's price class for the smallest hole and its pad (no price is read)")
    else:
        L.append("- No plated holes.")
    L += ["", "## Castellated holes", ""]
    cas = fig["castellated"]
    if cas:
        drills = sorted(set(round(h["drill"], 3) for h in cas))
        pts = sorted(cas, key=lambda h: h["at"])
        gaps = [math.hypot(p["at"][0] - q["at"][0], p["at"][1] - q["at"][1]) - (p["drill"] + q["drill"]) / 2
                for p, q in zip(pts, pts[1:])]
        corner = min((math.hypot(h["at"][0] - c[0], h["at"][1] - c[1]) for h in cas for c in fig["corners"]),
                     default=None)
        L.append("- %d castellated holes (%s), drill %s mm, in the plated drill file." % (
            len(cas), ", ".join(h["where"] for h in cas), ", ".join("%g" % d for d in drills)))
        if gaps:
            L.append("- Smallest hole-to-hole gap %.2f mm, edge to edge." % min(gaps))
        if corner is not None:
            L.append("- Nearest outline corner %.2f mm from a castellated hole centre." % corner)
        L.append("- Select the castellated-hole option on the order form; it is charged.")
        for item, value, label in (("castellated_hole", min(drills), "hole"),
                                   ("castellated_hole_to_hole", min(gaps) if gaps else None, "hole to hole"),
                                   ("castellated_hole_to_corner", corner, "hole to corner")):
            cap = capability(caps, item)
            if cap and value is not None:
                lim = hwcommon.num(cap["manufacturer_value"], None)
                L.append("- The board maker's %s limit %s mm (%s): %s." % (
                    label, cap["manufacturer_value"], cap["source_url"] or "no source",
                    "met" if lim is not None and value >= lim - 1e-6 else "NOT met"))
            elif value is not None:
                unchecked.append("the castellated %s figure against the board maker's limit (no %s row in "
                                 "design/fab-capabilities.csv)" % (label, item))
    else:
        L.append("- None.")
    L += ["", "## Impedance control", ""]
    L += imp_lines or ["- design/impedance.csv has no rows: no controlled line is specified; ask for no impedance "
                       "control."]
    fitted = [p for p in parts if p["fitted"]]
    L += ["", "## Assembly", "",
          "- %d parts fitted (%d SMD, %d through-hole), %d not fitted%s." % (
              len(fitted), sum(1 for p in fitted if p["tech"] == "SMD"), sum(1 for p in fitted if p["tech"] == "THT"),
              len(parts) - len(fitted), "; quantities for %d boards in bom.csv" % boards if boards else ""),
          "- Rotations are KiCad's; check every part in the assembler's placement preview before paying.",
          "- Parts not fitted:"]
    L += ["  - %s %s: %s" % (p["ref"], p["value"], p["why"]) for p in parts if not p["fitted"]] or ["  - none"]
    L += ["", "## Accepted DRC items", ""]
    L += ["- %s: %s" % (row.get("decision", ""), hwcommon.describe_row(row)) for _, row in accepted] or ["- none"]
    L += ["- Expected note %s: \"%s\" on %s" % (e[2], e[0], e[1]) for e in found]
    guide = capability(caps, "export_guide")
    L += ["", "## Export settings", ""]
    L += ["- %s." % s for s in EXPORT_SETTINGS]
    if guide and guide["source_url"]:
        L.append("- Checked against the board maker's export guide: %s (read on %s)." % (guide["source_url"],
                                                                                          guide["read_on"] or "no date"))
    else:
        unchecked.append("the Gerber and drill settings above: no board maker's export guide is on file (a row "
                         "export_guide in design/fab-capabilities.csv with its source)")
    L += ["", "## Not verified", ""]
    L += ["- " + u[0].upper() + u[1:] + ("" if u.endswith(".") else ".") for u in unchecked] or ["- nothing"]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- the output folder

def own_outputs(out, name):
    """(own, foreign) file names in the output folder: own are fab.py's file names and the files the last
    ORDER_NOTES.md lists; foreign is everything else."""
    if not os.path.isdir(out):
        return [], []
    own = set(n.format(n=name) for n in OUTPUT_NAMES)
    notes = os.path.join(out, NOTES)
    if os.path.isfile(notes):
        with open(notes, encoding="utf-8", errors="replace") as f:
            inside = False
            for line in f:
                if line.startswith("## "):
                    inside = line.strip() == "## Files"
                    continue
                m = re.match(r"^- `([^`/\\]+)`", line)
                if inside and m:
                    own.add(m.group(1))
    have = sorted(n for n in os.listdir(out) if n not in IGNORED)
    return [n for n in have if n in own], [n for n in have if n not in own]


def swap_in(new_dir, out, old_own):
    """Remove fab.py's earlier outputs from out and move the new files in."""
    os.makedirs(out, exist_ok=True)
    for n in old_own:
        p = os.path.join(out, n)
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.exists(p):
            os.remove(p)
    for n in sorted(os.listdir(new_dir)):
        os.replace(os.path.join(new_dir, n), os.path.join(out, n))


# ---------------------------------------------------------------- read-back check (FB-01)

def read_csv_text(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.reader(f))


def consistency(out, board, parts, assembler):
    """Read the written files back and compare them with the board. Returns problems."""
    problems = []
    board_refs = [fp["ref"] for fp in board["footprints"] if is_part(fp)]
    fitted = set(p["ref"] for p in parts if p["fitted"])
    not_fitted = set(p["ref"] for p in parts if not p["fitted"])
    smd = set(p["ref"] for p in parts if p["fitted"] and p["tech"] == "SMD")

    def refs_of(rows, col, sep):
        out_refs = []
        for r in rows[1:]:
            out_refs += [x for x in r[col].split(sep) if x]
        return out_refs

    bom = refs_of(read_csv_text(os.path.join(out, "bom.csv")), 0, ";")
    place = refs_of(read_csv_text(os.path.join(out, "placement.csv")), 0, ";")
    nf = refs_of(read_csv_text(os.path.join(out, "not_fitted.csv")), 0, ";")
    for name, got in (("bom.csv", bom), ("placement.csv", place)):
        dup = sorted(set(r for r in got if got.count(r) > 1))
        if dup:
            problems.append("%s lists %s more than once" % (name, ", ".join(dup)))
        if set(got) != fitted:
            problems.append("%s differs from the fitted parts: missing %s, extra %s" % (
                name, sorted(fitted - set(got)) or "none", sorted(set(got) - fitted) or "none"))
    if set(nf) != not_fitted:
        problems.append("not_fitted.csv differs from the not-fitted parts")
    if set(bom) & set(nf) or set(place) & set(nf):
        problems.append("a not-fitted part appears in the BOM or placement file")
    unknown = sorted(set(bom + place + nf) - set(board_refs))
    if unknown:
        problems.append("designators not on the board: %s" % ", ".join(unknown))
    if assembler:
        ab = refs_of(read_csv_text(os.path.join(out, "assembler_bom.csv")), 1, ",")
        ac = refs_of(read_csv_text(os.path.join(out, "assembler_cpl.csv")), 0, ",")
        an = refs_of(read_csv_text(os.path.join(out, "assembler_not_fitted.csv")), 0, ",")
        if sorted(ab) != sorted(ac):
            problems.append("assembler BOM and placement list different parts")
        if len(ab) != len(set(ab)):
            problems.append("assembler BOM lists a part more than once")
        if set(ab) & set(an):
            problems.append("a part is both fitted and not fitted by the assembler")
        if set(ab) | set(an) != fitted:
            problems.append("assembler files do not cover every fitted part exactly once")
        if not set(ab) <= smd:
            problems.append("assembler BOM holds a part that is not a fitted SMD part")
        if (set(ab) | set(ac)) & not_fitted:
            problems.append("a not-fitted part appears in the assembler BOM or placement file")
    return problems


# ---------------------------------------------------------------- main

SYNC = "OUT OF SYNC WITH THE SCHEMATIC"
NEVER = "NEVER OVERRIDDEN"
WAIVABLE = "WAIVABLE WITH --waive"


def problem_listing(waivable, out_of_sync, never, drc_items):
    """The problems found, in their three classes, named as verdict() names them."""
    total = len(waivable) + len(out_of_sync) + len(never) + len(drc_items)
    if not total:
        return []
    out = ["Violation: %d problems:" % total]
    for name, why, items in (
            (NEVER, "fix the cause; a DRC item is accepted one by one in design/drc-accepted.csv",
             never + drc_items),
            (SYNC, "only the user's recorded decision, --out-of-sync DC-nnn, overrides it", out_of_sync),
            (WAIVABLE, "the user's recorded decision, --waive DC-nnn", waivable)):
        if items:
            out.append("  %s (%s): %d" % (name, why, len(items)))
            out += ["    - " + p for p in items]
    return out


def sync_banner(diffs, overrides=()):
    """The loud block for a board out of sync with the schematic: capital letters, framed, every difference
    listed. With overrides (the user's decisions), it says the order files were written anyway; fab.py prints
    it and writes it at the top of ORDER_NOTES.md."""
    bar = "#" * 78
    head = [SYNC,
            "THE BOARD AND THE SCHEMATIC DO NOT AGREE: %d DIFFERENCES." % len(diffs),
            "THE SCHEMATIC IS THE SOURCE OF TRUTH. ORDER FILES FROM THIS BOARD MAY NOT",
            "BE THE CIRCUIT THE SCHEMATIC DESCRIBES."]
    if overrides:
        tail = ["OVERRIDDEN BY THE USER'S DECISION %s (--out-of-sync)." % ", ".join(overrides),
                "THE ORDER FILES WERE WRITTEN FROM THIS BOARD ANYWAY. THE RISK IS THE USER'S."]
    else:
        tail = ["NOTHING WRITTEN. CHANGE THE SCHEMATIC AND UPDATE THE BOARD FROM IT, OR RECORD",
                "THE USER'S DECISION AND PASS --out-of-sync DC-nnn. --waive DOES NOT PASS THIS."]
    return ([bar] + ["##  " + h for h in head] + ["##", "##  DIFFERENCES:"] + ["##    - " + d for d in diffs]
            + ["##"] + ["##  " + t for t in tail] + [bar])


def verdict(waivable, out_of_sync, never, drc_items, waivers, overrides=()):
    """(go ahead, lines to print) from the problems found, in three classes.
    never: never overridden (ERC, a track with no net, the project and rule files, the stack-up, a hand edit
    with no read-back): fix the cause. drc_items: never overridden either; each is accepted one by one in
    design/drc-accepted.csv. out_of_sync: the board and the schematic do not agree (parity items, part
    differences, nets the schematic lacks); only the user's decision passed as --out-of-sync DC-nnn
    overrides it, never --waive. waivable: the board checkpoint and the assembly drawing's designators;
    --waive DC-nnn passes them."""
    lines, blocked = [], False
    if drc_items:
        lines.append("Nothing written. %d DRC items: fix each, or accept each one by one in design/drc-accepted.csv "
                     "under its decision; neither --waive nor --out-of-sync passes a DRC item." % len(drc_items))
        blocked = True
    if never:
        lines.append("%s%d problems are %s: fix the cause, then run fab.py again." % (
            "Also, " if blocked else "Nothing written. ", len(never), NEVER.lower()))
        blocked = True
    if out_of_sync and not overrides:
        lines += sync_banner(out_of_sync)
        blocked = True
    if waivable and not waivers:
        lines.append("%s%d problems are %s: fix them (record the board checkpoint for this board once the user "
                     "agrees it; show each designator once on the fab layer), or record the user's decision to go "
                     "on (DC-nnn) and pass --waive DC-nnn." % ("Also, " if blocked else "Nothing written. ",
                                                              len(waivable), WAIVABLE))
        blocked = True
    if blocked:
        if out_of_sync and overrides:
            lines.append("note: --out-of-sync %s given, but the other problems above stop the run" % ", ".join(overrides))
        return False, lines
    if waivable:
        lines.append("WAIVED by %s: going ahead with %d waivable problems (the board checkpoint, the assembly "
                     "drawing's designators)." % (", ".join(waivers), len(waivable)))
    elif waivers:
        lines.append("note: nothing to waive; %s not used" % ", ".join(waivers))
    if out_of_sync:
        lines += sync_banner(out_of_sync, overrides)
    elif overrides:
        lines.append("note: the board agrees with the schematic; --out-of-sync %s not used" % ", ".join(overrides))
    return True, lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("board")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--design")
    ap.add_argument("--assembler", metavar="SUPPLIER")
    ap.add_argument("--variant")
    ap.add_argument("--hand", action="store_true")
    ap.add_argument("--boards", type=int, metavar="N")
    ap.add_argument("--spares", metavar="S")
    ap.add_argument("--tolerance", type=float, default=0.005, metavar="MM")
    ap.add_argument("--date", default="1980-01-01")
    ap.add_argument("--waive", action="append", default=[], metavar="DC-nnn")
    ap.add_argument("--out-of-sync", action="append", default=[], metavar="DC-nnn", dest="out_of_sync")
    a = ap.parse_args(argv)
    try:
        return run_fab(a)
    except Stop as e:
        print("fab: %s" % e, file=sys.stderr)
        return e.code


def run_fab(a):
    board_path = os.path.abspath(a.board)
    if not os.path.isfile(board_path):
        raise Stop(2, "%s does not exist" % a.board)
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", a.date) or a.date < "1980-01-01":
        raise Stop(2, "--date must be YYYY-MM-DD, 1980-01-01 or later")
    if a.boards is not None and a.boards < 1:
        raise Stop(2, "--boards must be 1 or more")
    try:
        spares_of(a.spares)
    except ValueError as e:
        raise Stop(2, str(e))
    hw = os.path.dirname(board_path)
    out = os.path.abspath(a.out or os.path.join(hw, "fab"))
    design = a.design or hwcommon.design_dir_for(board_path)
    name = os.path.splitext(os.path.basename(board_path))[0]

    bad_waivers = hwcommon.check_waivers(a.waive + a.out_of_sync, design)
    if bad_waivers:
        raise Stop(2, "; ".join(bad_waivers))
    try:
        parts_rows = hwcommon.read_table(os.path.join(design, "parts.csv"))
        pin_rows = hwcommon.read_table(os.path.join(design, "pins.csv"))
        stack = hwcommon.read_table(os.path.join(design, "stackup.csv"))
        imp = hwcommon.read_table(os.path.join(design, "impedance.csv"))
        caps = hwcommon.read_table(os.path.join(design, "fab-capabilities.csv"))
        accepted_rows, acc_problems = hwcommon.drc_accepted(design)
    except hwcommon.TableError as e:
        raise Stop(2, str(e))
    if acc_problems:
        raise Stop(2, "; ".join(acc_problems))
    expected, status_errors = hwcommon.expected_drc_notes(design)
    erc_expected, erc_errors = hwcommon.expected_erc_items(design)
    status_errors += erc_errors + hwcommon.check_waivers(sorted(set(e[2] for e in erc_expected)), design)
    if status_errors:
        raise Stop(2, "; ".join(status_errors))
    old_own, foreign = own_outputs(out, name)
    if foreign:
        raise Stop(2, "%s holds files fab.py did not make: %s. The order folder holds fab.py's outputs only: "
                      "move these elsewhere, then run fab.py again. Nothing done." % (out, ", ".join(foreign)))
    cli = kicad_env.find_kicad_cli()
    if not cli:
        raise Stop(3, "kicad-cli not found; set KICAD_CLI (python3 kicad_env.py shows the search)")

    board = hwcommon.read_board(board_path)
    root = hwcommon.read_sexpr(board_path)
    settings_problems, settings_note = settings_check(board_path, design)
    before = hwcommon.sha256_file(board_path)
    try:
        drc = run_drc(cli, board_path)
    except RuntimeError as e:
        raise Stop(3, str(e))
    if hwcommon.sha256_file(board_path) != before:
        raise Stop(3, "the board file changed during DRC; it should not have. Stop and report this.")
    review = drc_review(drc, expected, accepted_rows)
    # the schematic, the source of truth: ERC, and a netlist exported from it now
    sch = os.path.splitext(board_path)[0] + ".kicad_sch"
    erc_found, erc_line, fresh, sync_notes = [], "", None, []
    if os.path.isfile(sch):
        try:
            erc_found, erc_line = erc_problems(run_erc(cli, sch, board_path), erc_expected)
            fresh = export_netlist(cli, sch, board_path)
        except RuntimeError as e:
            raise Stop(3, str(e))
        beside = os.path.splitext(board_path)[0] + ".net"
        if os.path.isfile(beside):
            try:
                stale = netlist_differences(hwcommon.read_netlist(beside), fresh)
            except (OSError, ValueError) as e:
                stale = ["it cannot be read: %s" % e]
            if stale:
                sync_notes.append("%s beside the board is stale: it differs from a netlist exported from the schematic "
                                  "now (%s%s). fab.py used the fresh export; export it again (build.py netlist)."
                                  % (os.path.basename(beside), "; ".join(stale[:5]),
                                     "; and %d more" % (len(stale) - 5) if len(stale) > 5 else ""))
    else:
        erc_found.append("no schematic %s beside the board: ERC cannot run and agreement with the schematic "
                         "cannot be proved" % os.path.basename(sch))
    try:
        import board_check
    except ImportError:
        raise Stop(2, "the board's nets are compared with the schematic's by board_check.py, which must be beside "
                      "fab.py (copy the skill scripts again)")
    netless, unknown_nets = board_check.net_agreement(root, set(fresh[1]) if fresh else None)
    parts, part_problems, notes = collect_parts(board, parts_rows, a.variant,
                                                netlist_fitted(fresh[0] if fresh else None),
                                                fresh[0] if fresh else None)
    rule_problems, rule_lines = constraint_problems(board_check, board_path, design, cli)

    print("DRC (zones poured again, board not saved): %d violations, %d unconnected, %d parity items, "
          "%d of them expected; %d violations accepted by design/drc-accepted.csv" % (
              len(drc.get("violations", [])), len(drc.get("unconnected_items", [])),
              len(drc.get("schematic_parity", [])), len(review["found"]), len(review["accepted"])))
    for v, row in review["accepted"]:
        print("    accepted (%s): %s" % (row.get("decision", ""), hwcommon.describe_row(row)))
    if erc_line:
        print(erc_line)
    for line in rule_lines:
        print(line)
    if settings_note:
        print("note: " + settings_note)
    for n in notes + sync_notes:
        print("note: " + n)
    drc_items = ["DRC " + describe(v) for v in review["drc"]]
    out_of_sync = (["DRC parity " + describe(v) for v in review["parity"]] + part_problems
                   + unknown_nets + hwcommon.board_only_joined(board))
    never = (erc_found + ["copper with no net: " + x for x in netless] + rule_problems + settings_problems
             + stackup_problems(board_path, design) + ownership_problems(board_path, design))
    waivable = checkpoint_problems(board_path, design) + designator_problems(root, parts)
    for line in problem_listing(waivable, out_of_sync, never, drc_items):
        print(line)
    lines = accept_lines(review["new"])
    if lines:
        print("To accept a DRC item one by one, record the decision and add its line to design/drc-accepted.csv "
              "(%s):" % ",".join(hwcommon.TABLES["drc-accepted.csv"]))
        for line in lines:
            print("    " + line)
    go, lines = verdict(waivable, out_of_sync, never, drc_items, a.waive, a.out_of_sync)
    for line in lines:
        print(line)
    if not go:
        return 1
    banner = sync_banner(out_of_sync, a.out_of_sync) if out_of_sync else None

    parent = os.path.dirname(out)
    os.makedirs(parent, exist_ok=True)
    new_dir = tempfile.mkdtemp(prefix="." + os.path.basename(out) + ".new-", dir=parent)
    tmp_board = None
    try:
        try:
            files = gerber_zip(cli, board_path, board, os.path.join(new_dir, name + "_gerbers.zip"), a.date)
            sides = assembly_pdf(cli, board_path, parts, os.path.join(new_dir, name + "_assembly.pdf"), a.date)
        except RuntimeError as e:
            raise Stop(3, str(e))
        texts = neutral_files(board, parts, a.boards, a.spares)
        if a.assembler:
            texts.update(assembler_files(board, parts, a.assembler))
        if a.hand:
            pin_refs = set(r["designator"] for r in pin_rows)
            texts.update(hand_file(parts, pin_refs))
        for fname, text in sorted(texts.items()):
            hwcommon.write_text(os.path.join(new_dir, fname), text)
        fig = board_figures(board_path)
        imp_lines, unchecked = [], []
        if imp:
            try:
                import board_check
            except ImportError:
                raise Stop(2, "design/impedance.csv has rows, and the figures need board_check.py beside fab.py")
            try:
                copy, _, tmp_board = board_check.repour(board_path, cli)
            except board_check.InputError as e:
                raise Stop(3, str(e))
            imp_lines, unchecked = impedance_section(imp, board_check.Board(copy),
                                                     os.path.splitext(board_path)[0] + ".kicad_pro", a.tolerance)
        names = sorted(os.listdir(new_dir)) + [NOTES]
        hwcommon.write_text(os.path.join(new_dir, NOTES), order_notes(
            name, names, fig, parts, review["accepted"], review["found"], stack, imp_lines, unchecked, caps, a.date,
            a.boards, banner))

        missing = [(p["ref"], [k for k in SOURCING if not p[k]]) for p in parts if p["fitted"]]
        missing = [(r, ks) for r, ks in missing if ks]
        fitted = [p for p in parts if p["fitted"]]
        print("Gerber and drill files: %d, in %s_gerbers.zip (%s)" % (len(files), name, ", ".join(files)))
        print("Copper layers: %d (%s)" % (len(board["copper_layers"]), ", ".join(board["copper_layers"])))
        print("Parts: %d fitted (%d SMD), %d not fitted: %s" % (
            len(fitted), sum(1 for p in fitted if p["tech"] == "SMD"), len(parts) - len(fitted),
            ", ".join("%s (%s)" % (p["ref"], p["why"]) for p in parts if not p["fitted"]) or "none"))
        print("Assembly drawing: %s_assembly.pdf (%s)" % (name, ", ".join(sides)))
        print("Order notes: %s (%d controlled lines from design/impedance.csv)" % (NOTES, len(imp)))
        if missing:
            print("Missing sourcing fields (not guessed): " + "; ".join("%s: %s" % (r, ", ".join(ks)) for r, ks in missing))
        odd = [(p["ref"], p["supplier_pn"]) for p in fitted if placeholder_pn(p["supplier_pn"])]
        if odd:
            print("WARNING: supplier part numbers that are not part numbers (placeholders?): %s. They stay in the "
                  "neutral bom.csv as written%s; fill parts.csv with the real numbers before ordering."
                  % ("; ".join("%s %r" % x for x in odd),
                     ", and are left out of the assembler BOM (listed in assembler_not_fitted.csv)" if a.assembler else ""))
        if a.hand:
            print("Hand-assembly list: ordered by technology and footprint size; part heights are not read, "
                  "so check tall and heat-sensitive parts go last.")
        for w in a.waive:
            print("Waiver in force: %s" % w)
        if banner:
            print("\n".join(banner))
        check = consistency(new_dir, board, parts, a.assembler)
        if check:
            print("Consistency (FB-01): FAIL; the earlier files in %s are left as they were" % os.path.basename(out))
            for c in check:
                print("    " + c)
            return 4
        swap_in(new_dir, out, old_own)
        if old_own:
            print("Earlier outputs replaced: %d files" % len(old_own))
        print("Consistency (FB-01): pass. BOM, placement and not-fitted files agree with the board.")
        return 0
    finally:
        shutil.rmtree(new_dir, ignore_errors=True)
        if tmp_board:
            shutil.rmtree(tmp_board, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
