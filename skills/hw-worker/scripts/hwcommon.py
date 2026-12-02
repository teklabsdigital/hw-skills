# Copyright 2026 Teklabs Digital (hw-skills)
# SPDX-License-Identifier: Apache-2.0
"""Shared helpers for the hw-worker scripts. Python 3 standard library only.

Holds, once for every script:
  - the project table formats (columns and allowed values of the CSV files in design/),
    the hard-row categories, and the three enforcer forms of constraints.csv;
  - readers for KiCad files: an S-expression reader, the exported netlist, the board file;
  - small file helpers: repeatable text writes, hashes, the decisions log, status.md fields.

Every check reads the KiCad files and kicad-cli output, never a generator's internals.
None of this needs KiCad's Python module (pcbnew). It runs on KiCad's bundled Python too.


"""
import csv
import hashlib
import io
import os
import re
import subprocess

SKILLS_VERSION = "0.3.0"        # the hw-skills version these scripts belong to

# ---------------------------------------------------------------- project tables
# Columns exactly as in the worker's references/project-files.md. Scripts check them.
TABLES = {
    "compliance.csv": ("id", "designator", "mpn", "datasheet", "revision", "section", "page", "figure",
                       "kind", "category", "perspective", "text", "design_value", "margin",
                       "schematic_result", "board_result", "decision", "carried_to", "evidence", "found_by"),
    "sections.csv": ("datasheet", "revision", "section", "title", "pages", "category", "claimed_by",
                     "rows_logical", "rows_electrical", "rows_physical", "note"),
    "pins.csv": ("designator", "mpn", "pin", "name", "functions", "used_function", "net", "supply", "levels",
                 "abs_max", "current_limit", "reset_state", "boot_activity", "control_input",
                 "required_in_reset", "given_by", "sleep_state", "fault_state", "source", "source_page",
                 "confirmed"),
    "parts.csv": ("refs", "value", "footprint", "package", "manufacturer", "mpn", "supplier", "supplier_pn",
                  "role", "category", "dielectric", "tolerance", "voltage_rating", "unit_price", "qty_price",
                  "stock", "checked", "lifecycle", "temp_grade", "msl", "peak_reflow", "alternate", "variant",
                  "datasheet", "datasheet_revision", "errata", "compliance_done", "pins_done", "model",
                  "model_checked"),
    "fab-capabilities.csv": ("item", "manufacturer_value", "source_url", "read_on", "service_level",
                             "rule_value", "note"),
    "constraints.csv": ("id", "from", "kind", "objects", "limit", "enforced_by", "sufficiency",
                        "standard_or_own", "note"),
    "findings.csv": ("id", "report", "severity", "category", "location", "text", "source", "status",
                     "decision"),
    "net-review.csv": ("id", "list", "net_or_pin", "item", "reason", "closed_by", "date"),
    "ownership.csv": ("path", "owner", "writer", "hash", "commit"),
    # The constraints as the sufficiency review saw them (table_check.py constraints --record-review):
    # the baseline a later change of limit or enforcer is compared with, git or not.
    "constraints-reviewed.csv": ("id", "kind", "objects", "limit", "enforced_by", "review", "date"),
    # Scan hits a person looked at and accepted (table_check.py scan).
    "scan-reviewed.csv": ("file", "line", "kind", "reason", "decided_by"),
    # The board's floor plan, before placement: zones, channels and keep-outs (board_check.py floorplan).
    "floorplan.csv": ("kind", "name", "layer", "area", "nets", "order", "note"),
    # The one stack-up record in force (board_check.py stackup; fab.py order notes).
    "stackup.csv": ("layer", "kind", "thickness_mm", "material", "dk", "source"),
    # Controlled lines (fab.py order notes; board_check.py path_width).
    "impedance.csv": ("class", "mode", "target_ohm", "layer", "ref_layers", "width_mm", "gap_mm", "spacing_mm",
                      "source"),
    # DRC items accepted one by one (fab.py; drc_accepted() below).
    "drc-accepted.csv": ("type", "description", "position", "items", "rule", "net", "decision"),
    # The board definition, asked when the board process starts (table_check.py boarddef).
    "board-definition.csv": ("item", "value", "source", "note"),
}
FLOORPLAN_KINDS = ("zone", "channel", "keepout")
STACKUP_KINDS = ("board", "copper", "prepreg", "core", "mask")
IMPEDANCE_MODES = ("single", "coplanar", "differential", "coplanar-differential")

# Allowed values (compliance.csv, sections.csv, parts.csv, findings.csv).
KINDS = ("must", "should", "recommend", "limit", "typical-only", "calculation", "figure", "graph", "errata",
         "typical-application", "data")
# Rows of these categories close later than the schematic checkpoint: package rows when the footprint
# and 3D model are checked against the drawing (the board checkpoint), assembly rows with the order files.
LATE_CATEGORIES = {"package": "ST11", "assembly": "ST12"}
COMPLIANCE_CATEGORIES = ("pin", "absolute-maximum", "operating", "electrical", "timing", "thermal",
                         "protection", "decoupling", "external-component", "configuration", "power-up",
                         "layout", "grounding", "package", "assembly", "errata", "typical-application",
                         "other")
SECTION_CATEGORIES = ("pins", "absolute-maximum", "operating", "electrical", "timing", "thermal",
                      "functional", "configuration", "application", "typical-application", "power-supply",
                      "layout", "grounding", "package", "assembly", "errata", "revision-history",
                      "ordering", "other")
# A section in one of these categories with zero rows needs a note.
SECTIONS_NEEDING_ROWS = ("layout", "grounding", "application", "thermal", "typical-application")
# Hard rows (WR-21): only a DC- decision sets them to "not met" or "does not apply".
# ESD, surge and reverse-polarity ratings are protection; placement, routing, keep-out and via
# rules are layout (references/datasheets.md, Compliance rows).
HARD_CATEGORIES = ("layout", "grounding", "protection", "absolute-maximum")
PERSPECTIVES = ("logical", "electrical", "physical")
SCHEMATIC_RESULTS = ("open", "met", "not met", "does not apply", "carried")
BOARD_RESULTS = ("open", "met", "not met", "does not apply")
FOUND_BY = ("pass", "review", "blind review")
ROLES = ("protection", "decoupling", "bulk", "pull", "connector", "switch", "button", "indicator",
         "regulator", "clock", "interface", "radio", "sensor", "other")
FINDING_CATEGORIES = ("violation", "risk", "question", "improvement", "remark", "extraction miss")
OWNERS = ("script", "hand")
PROPOSED = "proposed"           # a decision the user has not made yet: counts as open

DC_RE = re.compile(r"\bDC-\d{3,}\b")
CN_RE = re.compile(r"\bCN-\d{3,}\b")


def decision_closes(value):
    """True only when the decision field names a DC- decision. "proposed" and empty are open."""
    v = (value or "").strip()
    return bool(DC_RE.fullmatch(v))


def is_hard(row):
    return (row.get("category") or "").strip() in HARD_CATEGORIES


# ---------------------------------------------------------------- constraint enforcers
# enforced_by takes exactly one of three forms:
#   dru:<rule name>                       a rule in the generated rule file
#   check:<board_check sub-command> <CN-> a board check that can fail
#   review:<checklist ID>                 a verdict in every board review
BOARD_CHECKS = ("distance", "same_island", "single_point", "plane_one_piece", "via_count", "keepout",
                "net_length", "noisy_distance", "decouple_per_pin", "edge_distance", "ref_plane",
                "via_in_pad", "artefacts", "escape", "pad_snap", "contain", "stackup", "path_width", "pad_join",
                "silk", "fill_area", "floorplan")
BOARD_AIDS = ("copper_area", "loop_area", "node_capacitance", "area_budget")     # numbers only, never an enforcer
ENFORCER_RE = re.compile(
    r"^(?:dru:(?P<rule>\S(?:.*\S)?)"
    r"|check:(?P<check>[a-z_]+) (?P<cn>CN-\d{3,})"
    r"|review:(?P<review>[A-Z]{2,4}-\d{2,}))$")


def parse_enforcer(text):
    """(form, name, constraint ID) for a valid enforced_by value, else None.

    form is "dru", "check" or "review"; name is the rule name, the sub-command or the checklist ID.
    """
    m = ENFORCER_RE.match((text or "").strip())
    if not m:
        return None
    if m.group("rule"):
        return ("dru", m.group("rule"), None)
    if m.group("check"):
        if m.group("check") not in BOARD_CHECKS:
            return None
        return ("check", m.group("check"), m.group("cn"))
    return ("review", m.group("review"), None)


# When a carried layout or grounding row can first be judged on the board, from the enforcers of its
# constraints: a check that reads only part positions at the placement checkpoint (ST9); a rule file
# rule or any check that reads copper once the board is routed (ST10); a reviewer's verdict at the
# board review (ST11). A row takes the latest of its constraints; a row with no constraint, ST9.
PLACEMENT_CHECKS = ("contain", "distance", "edge_distance", "escape", "floorplan", "stackup")
LAYOUT_PHASES = ("ST9", "ST10", "ST11")


def constraint_phase(row):
    """ST9, ST10 or ST11 for one constraints.csv row (see PLACEMENT_CHECKS)."""
    enf = parse_enforcer(row.get("enforced_by", ""))
    if not enf or enf[0] == "review":
        return "ST11"
    if enf[0] == "check" and enf[1] in PLACEMENT_CHECKS:
        return "ST9"
    if enf[0] == "check" and enf[1] == "decouple_per_pin" and "direct:yes" not in row.get("objects", ""):
        return "ST9"
    return "ST10"


def layout_phase(row, constraints):
    """The checkpoint at which a carried compliance row can first get its board result: the latest
    phase of the constraints it is carried to (carried_to, or constraints whose from is the row)."""
    ids = set(split_list(row.get("carried_to", "")))
    mine = [c for c in constraints if c.get("id") in ids or c.get("from") == row.get("id")]
    if not mine:
        return "ST9"
    return max((constraint_phase(c) for c in mine), key=LAYOUT_PHASES.index)


# ---------------------------------------------------------------- CSV tables

class TableError(Exception):
    pass


def read_table(path, name=None):
    """Rows of a project table as dicts. The header must match TABLES[name] exactly.

    name defaults to the file name. A missing file returns []. Raises TableError on a wrong header.
    """
    name = name or os.path.basename(path)
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        try:
            header = next(reader)
        except StopIteration:
            raise TableError("%s is empty; it needs the header row" % path)
        want = TABLES.get(name)
        header = [h.strip() for h in header]
        if want and tuple(header) != want:
            missing = [c for c in want if c not in header]
            extra = [c for c in header if c not in want]
            raise TableError("%s: header differs from the template (missing %s, extra %s, or out of order)"
                             % (path, missing or "none", extra or "none"))
        rows = []
        for n, rec in enumerate(reader, 2):
            if not any(x.strip() for x in rec):
                continue
            if len(rec) != len(header):
                cause = ("likely an unquoted comma inside a value: put that value in double quotes"
                         if len(rec) > len(header) else "a field is missing, or a value holds a line break")
                raise TableError("%s line %d: %d fields, the header has %d (%s)" % (path, n, len(rec), len(header),
                                                                                  cause))
            row = dict(zip(header, (x.strip() for x in rec)))
            row["_line"] = n
            rows.append(row)
    return rows


def write_table(path, name, rows):
    """Write a project table with the template header, rows in the order given, \\n line ends."""
    cols = TABLES[name]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow([r.get(c, "") for c in cols])
    write_text(path, buf.getvalue())


def split_list(value):
    """A field holding several values separated by ';'."""
    return [v.strip() for v in (value or "").split(";") if v.strip()]


SUPERSEDED_RE = re.compile(r"^\s*superseded\b", re.I)


def superseded(r):
    """A pins.csv row (its confirmed cell) or parts.csv row (its variant cell) kept for the record after a
    part change: the cell starts with "superseded" and names the DC- decision that changed the part.
    It is history: the checks that compare rows with the design pass it over."""
    cell = r.get("confirmed") if "confirmed" in r else r.get("variant", "")
    return bool(SUPERSEDED_RE.match(cell or "")) and bool(DC_RE.search(cell or ""))


# ---------------------------------------------------------------- files

def write_text(path, text):
    """UTF-8 with \\n line ends on every OS, so the same input gives the same bytes anywhere."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args):
    """Output of a git command in root, or None when git or the repository is not there."""
    try:
        res = subprocess.run(["git", "-C", root] + list(args), capture_output=True)
    except OSError:
        return None
    if res.returncode:
        return None
    return res.stdout


def git_head(root):
    out = git(root, "rev-parse", "--short", "HEAD")
    return out.decode().strip() if out else ""


# ---------------------------------------------------------------- design/ text files

# design/decisions.md, the decision log (references/project-files.md, decisions.md). An entry opens with
# "## <plain statement> (DC-nnn)" and holds one "Field: value" line per field. A line that starts with
# the ID ("DC-nnn <date> ...") is the older one-line form: still read for its ID, and listed by
# table_check.py decisions as needing the log form.
DECISION_HEAD_RE = re.compile(r"^##\s+(?P<title>.*?)\s*\((?P<id>DC-\d+)\)\s*$")
DECISION_OLD_RE = re.compile(r"^(?P<id>DC-\d+)\b(?P<title>.*)$")
DECISION_FIELDS = ("Kind", "Decided by", "Date", "Stage", "Options", "Reason", "Affects", "Status")
DECISION_KINDS = ("decision", "waiver", "pivot", "not done", "question answered")
ANSWERED_KIND = "question answered"     # the lighter entry: nothing chosen, nothing changed
ANSWERED_STATUS = "closed (answered)"
AFFECTS_PARTS = ("requirements", "parts", "schematic", "board", "cost")
DECISION_WHO = ("user", "coordinator", "worker")
DECISION_STATUS = ("in force", "open", "closed", "superseded by")


def decision_entries(design_dir):
    """[{id, title, old, line, fields: {name: value}, text}] from design/decisions.md, in file order
    ([] if the file is missing). `fields` holds the "Name: value" lines of a log-form entry."""
    path = os.path.join(design_dir, "decisions.md")
    if not os.path.isfile(path):
        return []
    entries, cur = [], None
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip("\n")
            head, old = DECISION_HEAD_RE.match(line), DECISION_OLD_RE.match(line)
            if head or old or line.startswith("## ") or line.startswith("# "):
                cur = None
                m = head or old
                if m:
                    cur = {"id": m.group("id"), "title": m.group("title").strip(), "old": bool(old and not head),
                           "line": n, "fields": {}, "text": line}
                    entries.append(cur)
                continue
            if cur is None:
                continue
            cur["text"] += "\n" + line
            fm = re.match(r"^\s*(?:[-*]\s+)?([A-Z][A-Za-z ]{1,20}):\s*(.*)$", line)
            if fm and not cur["old"]:
                cur["fields"].setdefault(fm.group(1).strip(), fm.group(2).strip())
    return entries


def decision_ids(design_dir):
    """DC- IDs that start an entry in design/decisions.md (empty set if the file is missing)."""
    return set(e["id"] for e in decision_entries(design_dir) if DC_RE.fullmatch(e["id"]))


def check_waivers(waivers, design_dir):
    """Problems with waiver IDs: wrong form, or not in design/decisions.md when that file exists."""
    out = []
    known = decision_ids(design_dir)
    have_log = os.path.isfile(os.path.join(design_dir, "decisions.md"))
    for w in waivers:
        if not DC_RE.fullmatch(w):
            out.append("waiver %r is not a decision ID (DC-nnn)" % w)
        elif have_log and w not in known:
            out.append("waiver %s is not in design/decisions.md; record the decision first" % w)
    return out


def status_lines(design_dir):
    path = os.path.join(design_dir, "status.md")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


BOARD_CHECKPOINT_ITEM = "board checkpoint"


def checkpoints_passed(design_dir):
    """The checkpoints on the 'Checkpoints:' line of design/status.md, lower case, one per item joined
    by ';' (for example "requirements read; schematic checkpoint; 3D sign-off; board checkpoint"). The
    coordinator writes an item when the user has agreed that checkpoint. A line that still holds the
    template's angle brackets records nothing."""
    for line in status_lines(design_dir):
        m = re.match(r"^Checkpoints:\s*(.*)$", line.strip())
        if m:
            value = m.group(1)
            if "<" in value or ">" in value:
                return []
            return [x.strip().lower() for x in value.split(";") if x.strip()]
    return []


def board_checkpoint_items(design_dir):
    """The board checkpoint items (ST11) on the 'Checkpoints:' line of design/status.md, in order."""
    return [x for x in checkpoints_passed(design_dir)
            if x == BOARD_CHECKPOINT_ITEM or x.startswith(BOARD_CHECKPOINT_ITEM + " ")]


def board_checkpoint_recorded(design_dir):
    """True when the 'Checkpoints:' line of design/status.md names the board checkpoint (ST11), with or
    without a board hash. Order files need the hash too (board_checkpoint_hash)."""
    return bool(board_checkpoint_items(design_dir))


BOARD_HASH_LEN = 16         # hex characters of the board's meaning hash recorded and compared
BOARD_HASH_RE = re.compile(r"(?:^|\s)board:([0-9a-f]{%d,64})(?![0-9a-z])" % BOARD_HASH_LEN)


def board_checkpoint_hash(design_dir):
    """The board's meaning hash recorded with the board checkpoint, or None. The item reads
    "board checkpoint board:<hash>" and any free text after it (a date, a DC-); <hash> is at least the
    first 16 hex characters of `board_check.py compare --hash BOARD`. When the line holds more than one
    board checkpoint item, the last one is in force. None when there is no item, or the item in force
    has no board:<hash>."""
    items = board_checkpoint_items(design_dir)
    if not items:
        return None
    m = BOARD_HASH_RE.search(items[-1])
    return m.group(1) if m else None


EXPECTED_NOTE_RE = re.compile(r'^\s*-\s*"(?P<text>[^"]+)"\s+on\s+(?P<item>.+?),\s*(?P<dc>DC-\d{3,})\s*$')


def expected_drc_notes(design_dir):
    """Expected schematic-parity notes from design/status.md, as (text, item, DC-) tuples.

    Format (references/project-files.md, status.md):
        Expected DRC notes: none
    or
        Expected DRC notes:
          - "<text in the note>" on <item, for example Footprint J1>, DC-nnn
    Returns (notes, errors).
    """
    return expected_list(design_dir, "Expected DRC notes", "DRC note")


def expected_erc_items(design_dir):
    """Expected ERC items from design/status.md, as (text, item, DC-) tuples, in the same form:
        Expected ERC items:
          - "<text in the violation>" on <item, for example Symbol U1 Pin 3>, DC-nnn
    No such line means none. Returns (items, errors)."""
    return expected_list(design_dir, "Expected ERC items", "ERC item")


def review_baselines(design_dir):
    """[(kind, BR- ID, commit)] from the 'Review baselines:' line of design/status.md (placeholders skipped)."""
    field = next((line.split(":", 1)[1] for line in status_lines(design_dir) if line.startswith("Review baselines:")), "")
    return [m.groups() for m in re.finditer(r"(schematic|board) review (BR-\d+-\d+) at ([0-9a-fA-F]{4,40})", field)]


class ReviewError(Exception):
    pass


def board_review_verdicts(design_dir):
    """(report name, {CN-: (verdict, {DC- on the line})}) from section 6 of the latest board review named in
    status.md, or (None, {}) when none is recorded. table_check.py constraints and fab.py read the verdicts
    here. Raises ReviewError when status.md names a report that is missing."""
    boards = [b for b in review_baselines(design_dir) if b[0] == "board"]
    if not boards:
        return None, {}
    br = boards[-1][1]
    path = os.path.join(design_dir, "reports", br + ".md")
    if not os.path.isfile(path):
        raise ReviewError("status.md names board review %s, but design/reports/%s.md is missing" % (br, br))
    verdicts, inside = {}, False
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("## "):
                inside = bool(re.match(r"^## 6\b", line))
                continue
            if inside:
                for cn in CN_RE.findall(line):
                    m = re.search(r"\b(not met|met|cannot tell)\b", line, re.I)
                    if m:
                        verdicts[cn] = (m.group(1).lower(), set(DC_RE.findall(line)))
    return br, verdicts


def review_verdict_state(row, br, verdicts, comp, dcs):
    """How one constraints.csv row stands in the latest board review: (state, covering decisions). state is
    "no review" (none recorded), "missing" (no verdict for a review: row), "met", "covered" (not met or
    cannot tell under a DC- on the verdict line or of the row's DS- source), "not met" or "cannot tell"
    (with no decision), or "" (not a review: row and no verdict)."""
    enf = parse_enforcer(row["enforced_by"])
    is_review = bool(enf) and enf[0] == "review"
    if row["id"] not in verdicts:
        if not is_review:
            return "", []
        return ("missing" if br else "no review"), []
    verdict, line_dcs = verdicts[row["id"]]
    ds = comp.get(row["from"], {})
    cover = sorted(d for d in line_dcs if d in dcs) or ([ds["decision"]] if decision_closes(ds.get("decision")) else [])
    if verdict == "met":
        return "met", []
    return ("covered" if cover else verdict), cover


POWER_REF_RE = re.compile(r"#(PWR|FLG)\w*")     # the reference of a power symbol or a power flag


def erc_form(text):
    """An ERC text with the number of every power symbol and power flag reference left out (#PWR104
    reads as #PWR). Several power symbols sit on one net, and KiCad names any one of them, not the
    same one in every run."""
    return POWER_REF_RE.sub(lambda m: "#" + m.group(1), text)


def erc_hits(expected, violation):
    """The expected ERC items, as (text, item, DC-) tuples, that one violation of the ERC report matches:
    the text is in the violation's description, and the item starts one of its item descriptions.
    Both sides are compared in erc_form(), so the match does not depend on which power symbol is named."""
    text = erc_form(violation.get("description", ""))
    items = [erc_form(i.get("description", "")) for i in violation.get("items", [])]
    return [e for e in expected if erc_form(e[0]) in text
            and any(d == erc_form(e[1]) or d.startswith(erc_form(e[1]) + " ") for d in items)]


def erc_review(report, expected):
    """A kicad-cli ERC report (JSON, every severity) against the expected ERC items of design/status.md.
    Returns (violations, new, gone): every violation, those no expected item matches, and the expected
    items no violation matches. build.py's ERC stage and fab.py use this one comparison."""
    bad = [v for sheet in report.get("sheets", []) for v in sheet.get("violations", [])]
    new, seen = [], set()
    for v in bad:
        hit = erc_hits(expected, v)
        seen.update(hit)
        if not hit:
            new.append(v)
    return bad, new, [e for e in expected if e not in seen]


def erc_text(v):
    """One ERC violation as a line: severity, type, description and its items."""
    items = [i.get("description", "") for i in v.get("items", [])]
    return "%s %s: %s (%s)" % (v.get("severity"), v.get("type"), v.get("description"), "; ".join(items))


def erc_lines(bad, new, gone, expected):
    """The lines that list an ERC review: each violation (new ones marked when items are expected) and
    each expected item no longer found."""
    out = ["%s%s" % ("new: " if expected and v in new else "", erc_text(v)) for v in bad]
    out += ['no longer found: "%s" on %s, %s' % e for e in gone]
    return out


def expected_list(design_dir, heading, what):
    lines = status_lines(design_dir)
    notes, errors = [], []
    for i, line in enumerate(lines):
        if not line.startswith(heading + ":"):
            continue
        rest = line.split(":", 1)[1].strip()
        if rest and rest.lower() not in ("none", "(one per line below)"):
            errors.append("status.md: put each expected %s on its own '  - ' line below the heading" % what)
        for follow in lines[i + 1:]:
            if not follow.startswith((" ", "\t")) or not follow.strip():
                break
            m = EXPECTED_NOTE_RE.match(follow)
            if m:
                notes.append((m.group("text"), m.group("item").strip(), m.group("dc")))
            else:
                errors.append('status.md: cannot read expected %s %r; write  - "<text>" on <item>, DC-nnn'
                              % (what, follow.strip()))
        break
    return notes, errors


def expected_missing(expected, found):
    """The expected items (text, item, DC-) that no reported item matched. KiCad gives no item for some
    faults (a footprint that lacks a pad the symbol has), so an expected item that disappears is a change
    to look at, not a pass: every caller reports these as problems."""
    return [e for e in expected if e not in found]


# ---------------------------------------------------------------- accepted DRC items (design/drc-accepted.csv)
# One key function for every script that reads the list. A row accepts one DRC violation, keyed by:
#   one board item:   type, description (the item's description as KiCad's JSON report gives it) and
#                     position "x y" (mm, to 0.01 mm);
#   two board items:  type and items: "<item description> at <x> <y>" for each, joined by ";", in either
#                     order (KiCad gives the two in either order from run to run);
#   a via-count kind: type, rule (KiCad's whole description of the violation, the count included) and
#                     net. KiCad names any one item of the connection from run to run, so the item is
#                     not part of the key.
# A violation that matches no row still stops the build; an accepted item at a new place is a new item;
# a row that matches nothing any more is reported as gone, so the list never hides anything.
VIA_COUNT_TYPES = ("too_many_vias",)
NET_IN_ITEM_RE = re.compile(r"\[([^\]]*)\]")


def _pos(item):
    p = item.get("pos") or {}
    return round(num(p.get("x")), 2), round(num(p.get("y")), 2)


def drc_key(v):
    """The key of one violation of kicad-cli's DRC JSON report (see above); None when it has no items."""
    items = v.get("items", []) or []
    if v.get("type") in VIA_COUNT_TYPES and items:
        m = NET_IN_ITEM_RE.search(items[0].get("description", ""))
        return ("count", v.get("type"), v.get("description", ""), m.group(1) if m else "")
    if not items:
        return None
    return ("items", v.get("type"), tuple(sorted((i.get("description", ""), _pos(i)) for i in items)))


def _xy_text(text):
    parts = (text or "").replace(",", " ").split()
    if len(parts) != 2 or num(parts[0], None) is None or num(parts[1], None) is None:
        return None
    return round(float(parts[0]), 2), round(float(parts[1]), 2)


def drc_row_key(row):
    """(key, problem) of one row of design/drc-accepted.csv."""
    t = row.get("type", "").strip()
    if not t:
        return None, "no type"
    if row.get("net", "").strip() or t in VIA_COUNT_TYPES:
        if not row.get("rule", "").strip() or not row.get("net", "").strip():
            return None, "a via-count item needs rule (KiCad's description) and net"
        return ("count", t, row["rule"].strip(), row["net"].strip()), ""
    items = split_list(row.get("items", ""))
    if items:
        out = []
        for it in items:
            desc, sep, at = it.rpartition(" at ")      # the position is always last
            xy = _xy_text(at)
            if not sep or xy is None:
                return None, "items: write each as <description> at <x> <y>, joined by ';' (got %r)" % it
            out.append((desc.strip(), xy))
        return ("items", t, tuple(sorted(out))), ""
    xy = _xy_text(row.get("position", ""))
    if not row.get("description", "").strip() or xy is None:
        return None, "one item needs description and position \"x y\" in mm"
    return ("items", t, ((row["description"].strip(), xy),)), ""


def drc_accepted(design_dir):
    """(rows, problems) of design/drc-accepted.csv: each row gets "_key". A missing file is no rows.
    A row with no DC- decision, a key that cannot be read or a key used twice is a problem."""
    rows = read_table(os.path.join(design_dir, "drc-accepted.csv"))
    problems, seen = [], {}
    known = decision_ids(design_dir)
    have_log = os.path.isfile(os.path.join(design_dir, "decisions.md"))
    for r in rows:
        where = "design/drc-accepted.csv line %d" % r["_line"]
        key, bad = drc_row_key(r)
        r["_key"] = key
        if bad:
            problems.append("%s: %s" % (where, bad))
        elif key in seen:
            problems.append("%s: the same item as line %d" % (where, seen[key]))
        else:
            seen[key] = r["_line"]
        dc = r.get("decision", "").strip()
        if not DC_RE.fullmatch(dc):
            problems.append("%s: decision must be one DC- ID, got %r" % (where, dc))
        elif have_log and dc not in known:
            problems.append("%s: %s is not in design/decisions.md" % (where, dc))
    return rows, problems


def split_accepted(violations, rows):
    """(accepted [(violation, row)], other [violation], gone [row]) of a DRC report's violations against
    the rows of drc_accepted(). A row matches at most one violation; a second identical violation is other."""
    by_key = {}
    for r in rows:
        if r.get("_key"):
            by_key.setdefault(r["_key"], []).append(r)
    used, accepted, other = set(), [], []
    for v in violations:
        cands = [r for r in by_key.get(drc_key(v), []) if id(r) not in used]
        if cands:
            used.add(id(cands[0]))
            accepted.append((v, cands[0]))
        else:
            other.append(v)
    gone = [r for r in rows if r.get("_key") and id(r) not in used]
    return accepted, other, gone


def describe_row(row):
    """One accepted row as a line for a report."""
    k = row.get("_key")
    if not k:
        return "%s (unreadable row)" % row.get("type", "")
    if k[0] == "count":
        return "%s on net %s: %s" % (k[1], k[3], k[2])
    return "%s: %s" % (k[1], "; ".join("%s at %s %s" % (d, x, y) for d, (x, y) in k[2]))


def accepted_row_text(v):
    """The drc-accepted.csv fields (type, description, position, items, rule, net) that accept violation v,
    for a report that lists new items so the user can accept them one by one."""
    k = drc_key(v)
    if not k:
        return None
    if k[0] == "count":
        return {"type": k[1], "description": "", "position": "", "items": "", "rule": k[2], "net": k[3]}
    if len(k[2]) == 1:
        d, (x, y) = k[2][0]
        return {"type": k[1], "description": d, "position": "%g %g" % (x, y), "items": "", "rule": "", "net": ""}
    return {"type": k[1], "description": "", "position": "", "rule": "", "net": "",
            "items": ";".join("%s at %g %g" % (d, x, y) for d, (x, y) in k[2])}


# ---------------------------------------------------------------- the firmware instructions

FIRMWARE_FILE = "firmware/instructions.md"      # public, in every project (relative to the project root)
OLD_FIRMWARE_FILE = "design/firmware.md"


def firmware_instructions(root):
    """Path of the firmware instructions, firmware/instructions.md under the project root. When only the
    old design/firmware.md is there, ProjectError says to move it. The path may not exist yet."""
    new = os.path.join(root, *FIRMWARE_FILE.split("/"))
    old = os.path.join(root, *OLD_FIRMWARE_FILE.split("/"))
    if not os.path.isfile(new) and os.path.isfile(old):
        raise ProjectError("the firmware instructions are in %s; move the file to %s (the firmware "
                           "instructions are public, the design records need not be)" % (OLD_FIRMWARE_FILE,
                                                                                          FIRMWARE_FILE))
    return new


# ---------------------------------------------------------------- S-expressions

class Q(str):
    """A quoted string atom (an unquoted atom is a plain str)."""


_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+')


def _unescape(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def parse_sexpr(text):
    """Parse a KiCad S-expression file into nested lists. Quoted atoms come back as Q."""
    stack = [[]]
    for tok in _TOKEN_RE.findall(text):
        if tok == "(":
            stack.append([])
        elif tok == ")":
            if len(stack) < 2:
                raise ValueError("unbalanced ')' in S-expression")
            node = stack.pop()
            stack[-1].append(node)
        elif tok.startswith('"'):
            stack[-1].append(Q(_unescape(tok[1:-1])))
        else:
            stack[-1].append(tok)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("unbalanced S-expression")
    return stack[0][0]


def read_sexpr(path):
    with open(path, encoding="utf-8") as f:
        return parse_sexpr(f.read())


def find(node, key):
    """Child lists of node whose first atom is key."""
    return [n for n in node if isinstance(n, list) and n and n[0] == key]


def first(node, key, default=None):
    found = find(node, key)
    return found[0] if found else default


def value(node, key, default=""):
    """The first atom after key in the first child (key ...), for example (layer "F.Cu")."""
    n = first(node, key)
    if n is None or len(n) < 2 or isinstance(n[1], list):
        return default
    return str(n[1])


def num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- netlist (kicad-cli, kicadsexpr)

def read_netlist(path):
    """(components, nets) from a netlist exported by kicad-cli in kicadsexpr form.

    components: ref -> {"value", "footprint", "datasheet", "description", "fields": {name: text}}
    nets: net name -> sorted list of (ref, pin, pinfunction, pintype)
    """
    root = read_sexpr(path)
    comps = {}
    for c in find(first(root, "components", []), "comp"):
        ref = value(c, "ref")
        fields = {}
        for f in find(first(c, "fields", []), "field"):
            name = value(f, "name")
            texts = [str(x) for x in f[1:] if not isinstance(x, list)]
            fields[name] = texts[0] if texts else ""
        props = {value(p, "name"): value(p, "value") for p in find(c, "property")}
        comps[ref] = {"value": value(c, "value"), "footprint": value(c, "footprint"),
                      "datasheet": value(c, "datasheet"), "description": value(c, "description"),
                      "uuid": value(c, "tstamps"), "fields": fields, "properties": props}
    nets = {}
    for n in find(first(root, "nets", []), "net"):
        nodes = [(value(nd, "ref"), value(nd, "pin"), value(nd, "pinfunction"), value(nd, "pintype"))
                 for nd in find(n, "node")]
        nets[value(n, "name")] = sorted(nodes)
    return comps, nets


# ---------------------------------------------------------------- board file (.kicad_pcb)

def _at(node):
    a = first(node, "at")
    if not a:
        return 0.0, 0.0, 0.0
    vals = [num(x) for x in a[1:] if not isinstance(x, list)]
    vals += [0.0] * (3 - len(vals))
    return vals[0], vals[1], vals[2]


def _pad_net(pad):
    n = first(pad, "net")
    if not n:
        return ""
    names = [x for x in n[1:] if isinstance(x, Q)]     # (net "/A") in KiCad 10, (net 1 "/A") before
    return str(names[0]) if names else ""


def read_board(path):
    """A plain summary of a .kicad_pcb, read as text (no pcbnew). See board_summary."""
    return board_summary(read_sexpr(path))


def board_summary(root):
    """Summary of a parsed .kicad_pcb.

    Returns {"version", "copper_layers", "aux_origin", "footprints", "counts", "nets"}.
    Each footprint: ref, value, lib_id, layer, x, y, rot, attrs (set), fields (dict), pads (list of
    number, type, x, y (relative to the footprint), w, h, layers, net, drill).
    """
    layers = first(root, "layers", [])
    copper = [str(l[1]) for l in layers[1:] if isinstance(l, list) and len(l) > 2 and str(l[1]).endswith(".Cu")]
    setup = first(root, "setup", [])
    ao = first(setup, "aux_axis_origin")
    origin = (num(ao[1]), num(ao[2])) if ao else (0.0, 0.0)
    fps = []
    for fp in find(root, "footprint"):
        x, y, rot = _at(fp)
        fields = {}
        for p in find(fp, "property"):
            if len(p) > 2:
                fields[str(p[1])] = str(p[2])
        attr = first(fp, "attr", [])
        attrs = set(str(a) for a in attr[1:] if not isinstance(a, list))
        if value(fp, "dnp") == "yes":
            attrs.add("dnp")
        pads = []
        for pad in find(fp, "pad"):
            px, py, _ = _at(pad)
            size = first(pad, "size", ["size", 0, 0])
            lay = first(pad, "layers", ["layers"])
            drill = first(pad, "drill")
            pads.append({"number": str(pad[1]), "type": str(pad[2]), "shape": str(pad[3]) if len(pad) > 3 else "",
                         "x": px, "y": py, "w": num(size[1]), "h": num(size[2]),
                         "layers": [str(l) for l in lay[1:]], "net": _pad_net(pad),
                         "drill": num(drill[1]) if drill and len(drill) > 1 and not isinstance(drill[1], list)
                         else 0.0})
        fps.append({"ref": fields.get("Reference", ""), "value": fields.get("Value", ""),
                    "lib_id": str(fp[1]) if len(fp) > 1 and not isinstance(fp[1], list) else "",
                    "layer": value(fp, "layer"), "x": x, "y": y, "rot": rot, "attrs": attrs,
                    "fields": fields, "pads": pads})
    nets = set()
    for fp in fps:
        nets.update(p["net"] for p in fp["pads"] if p["net"])
    counts = {k: len(find(root, k)) for k in ("segment", "arc", "via", "zone", "gr_line", "gr_rect")}
    return {"version": value(root, "version"), "copper_layers": copper, "aux_origin": origin,
            "footprints": fps, "counts": counts, "nets": sorted(nets)}


def board_only_joined(board):
    """Board-only footprints whose pads join a net, as problem lines, from a board_summary. A part joined to
    a net comes from the schematic, the source of truth; only a part joined to nothing (a bare mounting hole,
    a logo) is placed on the board directly. table_check.py boarddef and fab.py (out of sync) use it."""
    out = []
    for fp in board["footprints"]:
        nets = sorted(set(p["net"] for p in fp["pads"] if p["net"]))
        if "board_only" in fp["attrs"] and nets:
            out.append("%s is a board-only footprint joined to %s: a part joined to a net comes from the schematic "
                       "(add its symbol there), or joins no net" % (fp["ref"] or fp["lib_id"], ", ".join(nets)))
    return out


def schematic_summary(root):
    """Summary of a parsed .kicad_sch: symbols by reference, and counts of drawn items.

    Returns {"symbols": {ref: {"lib_id", "x", "y", "rot", "fields"}}, "counts": {...}}.
    Hierarchical sheets keep their own files; this reads one file.
    """
    symbols = {}
    for s in find(root, "symbol"):
        fields = {}
        for p in find(s, "property"):
            if len(p) > 2:
                fields[str(p[1])] = str(p[2])
        x, y, rot = _at(s)
        ref = fields.get("Reference", "")
        for inst in find(first(s, "instances", []), "project"):
            for path in find(inst, "path"):
                ref = value(path, "reference") or ref
        symbols[ref] = {"lib_id": value(s, "lib_id"), "x": x, "y": y, "rot": rot, "fields": fields,
                        "dnp": value(s, "dnp")}
    counts = {k: len(find(root, k)) for k in ("wire", "junction", "label", "global_label",
                                              "hierarchical_label", "no_connect", "sheet", "text")}
    return {"symbols": symbols, "counts": counts}


def ref_key(ref):
    """Sort designators as people read them: C2 before C10."""
    m = re.match(r"([^0-9]*)(\d*)(.*)", ref)
    return (m.group(1), int(m.group(2) or 0), m.group(3))


# ---------------------------------------------------------------- project paths (the check scripts)

class ProjectError(Exception):
    pass


# The folder that holds the KiCad project: hardware/ by default. An existing project keeps its own
# layout; `build.py --adopt` records where its KiCad files are as one line in design/status.md:
#     KiCad folder: hardware/
#     KiCad folder: . (the project root)
# Every script finds the KiCad files through kicad_folder() and find_project().
KICAD_FOLDER_KEY = "KiCad folder"
DEFAULT_KICAD_FOLDER = "hardware"
# The folder at the project root that holds the copies of the skill scripts (build.py too). Its own
# name, so the copies never land on a project's own build.py, scripts/ or modules of the same name.
SKILL_FOLDER = "hwskills"
# Top-level folders of the skills' layout. When the KiCad files sit in the project root, these are
# never searched or copied as part of the KiCad project.
LAYOUT_FOLDERS = ("design", "scripts", SKILL_FOLDER, "datasheets", "docs", "firmware")
# Design files: what the ownership record covers (exports such as the netlist and BOM are not).
DESIGN_EXT = (".kicad_sch", ".kicad_pcb", ".kicad_pro", ".kicad_dru", ".kicad_sym", ".kicad_mod",
              ".wrl", ".step", ".stp")
DESIGN_NAMES = ("fp-lib-table", "sym-lib-table")


def is_design_file(path):
    name = os.path.basename(path)
    return name in DESIGN_NAMES or name.endswith(DESIGN_EXT)


def recorded_kicad_folder(design_dir):
    """The folder on the 'KiCad folder:' line of design/status.md, relative to the project root as a
    posix path ("." for the root itself); None when there is no such line or it holds a <placeholder>."""
    for line in status_lines(design_dir):
        if not line.startswith(KICAD_FOLDER_KEY + ":"):
            continue
        v = re.split(r"\s+\(", line.split(":", 1)[1].strip())[0].strip().strip("`").replace("\\", "/")
        if v.startswith("<"):
            return None
        v = v.rstrip("/") or "."
        if v.startswith("/") or re.match(r"^[A-Za-z]:", v) or ".." in v.split("/"):
            raise ProjectError("design/status.md: 'KiCad folder: %s' must name a folder inside the project root" % v)
        return os.path.normpath(v).replace(os.sep, "/")
    return None


def kicad_folder(root, design_dir=None):
    """(absolute path, relative name) of the folder that holds the KiCad project: the folder recorded in
    design/status.md, else hardware/. The folder may not exist yet."""
    rel = recorded_kicad_folder(design_dir or os.path.join(root, "design")) or DEFAULT_KICAD_FOLDER
    return os.path.normpath(os.path.join(root, rel)), rel


def folder_label(rel):
    """A KiCad folder as messages name it: "hardware/", or "the project root"."""
    return "the project root" if rel in (".", "") else rel.rstrip("/") + "/"


def kicad_project_folders(root, depth=3):
    """Folders at or under root that hold a .kicad_pro, as relative posix paths ("." for the root), sorted.
    Hidden folders, KiCad backups and the skills' own top-level folders (LAYOUT_FOLDERS) are skipped."""
    out = []
    for d, dirs, names in os.walk(root):
        rel = os.path.relpath(d, root).replace(os.sep, "/")
        level = 0 if rel == "." else rel.count("/") + 1
        dirs[:] = sorted(x for x in dirs if level < depth and not x.startswith(".") and not x.endswith("-backups")
                         and not (rel == "." and x in LAYOUT_FOLDERS))
        if any(n.endswith(".kicad_pro") for n in names):
            out.append(rel)
    return sorted(out)


def record_kicad_folder(design_dir, rel):
    """Write the 'KiCad folder:' line into design/status.md (replaced if there, else put after the
    Ownership line, else at the end; the file is made if missing). Returns the line written."""
    line = "%s: %s" % (KICAD_FOLDER_KEY, ". (the project root)" if rel in (".", "") else rel.rstrip("/") + "/")
    lines = status_lines(design_dir)
    for i, old in enumerate(lines):
        if old.startswith(KICAD_FOLDER_KEY + ":"):
            lines[i] = line
            break
    else:
        at = next((i + 1 for i, old in enumerate(lines) if old.startswith("Ownership:")), len(lines))
        while at < len(lines) and lines[at].startswith((" ", "\t")) and lines[at].strip():
            at += 1                     # after the Ownership line's indented continuation lines
        lines.insert(at, line)
    write_text(os.path.join(design_dir, "status.md"), "\n".join(lines) + "\n")
    return line


def project_root_of(path):
    """The project root a KiCad file or folder belongs to: the nearest folder at or above it that holds
    design/; None when there is none."""
    here = os.path.abspath(path)
    if not os.path.isdir(here):
        here = os.path.dirname(here)
    d = here
    while True:
        if os.path.isdir(os.path.join(d, "design")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def scratch_dir(path, prefix="scratch-"):
    """A new folder for one run's scratch files in .hwtmp/ at the root of the project that path belongs to
    (project_root_of), never a system temporary folder; the caller removes it. With no project root
    found (a board outside any project), a system temporary folder, as there is no project to use."""
    import tempfile
    root = project_root_of(path)
    if not root:
        return tempfile.mkdtemp(prefix=prefix)
    top = os.path.join(root, ".hwtmp")
    os.makedirs(top, exist_ok=True)
    return tempfile.mkdtemp(prefix=prefix, dir=top)


def design_dir_for(path):
    """design/ of the project a KiCad file or folder belongs to (project_root_of); with no project root
    found, design/ beside the file's folder, which may not exist."""
    root = project_root_of(path)
    if root:
        return os.path.join(root, "design")
    here = os.path.abspath(path)
    if not os.path.isdir(here):
        here = os.path.dirname(here)
    return os.path.join(os.path.dirname(here), "design")


def find_project(start=".", name=None, design=None, hardware=None):
    """Paths of a project laid out as references/repository.md says: design/ under one root, and the
    KiCad files in the folder kicad_folder() names (hardware/ unless design/status.md records another).

    start may be the root or any folder or file inside it; the root is the nearest folder upwards that
    holds design/ or hardware/. Returns a dict: root, design, hardware (the KiCad folder), kicad_rel (its
    name relative to the root), name, and the paths sch, net, pcb, pro, dru (each may not exist yet).
    Raises ProjectError when no root is found or the KiCad folder holds several projects and no name
    is given.
    """
    here = os.path.abspath(start)
    if os.path.isfile(here):
        here = os.path.dirname(here)
    root = here
    while not (os.path.isdir(os.path.join(root, "design")) or os.path.isdir(os.path.join(root, "hardware"))):
        parent = os.path.dirname(root)
        if parent == root:
            raise ProjectError("no design/ or hardware/ folder in %s or above it; pass --project" % here)
        root = parent
    design = os.path.abspath(design) if design else os.path.join(root, "design")
    if hardware:
        hw = os.path.abspath(hardware)
        rel = os.path.relpath(hw, root).replace(os.sep, "/")
    else:
        hw, rel = kicad_folder(root, design)
    if not name and os.path.isdir(hw):
        for ext in (".kicad_pro", ".kicad_sch", ".kicad_pcb"):
            found = sorted(f[:-len(ext)] for f in os.listdir(hw) if f.endswith(ext))
            if len(found) == 1:
                name = found[0]
                break
            if len(found) > 1 and ext == ".kicad_pro":
                raise ProjectError("%s holds several projects (%s); pass --name" % (folder_label(rel), ", ".join(found)))
    p = {"root": root, "design": design, "hardware": hw, "kicad_rel": rel, "name": name or ""}
    for key, ext in (("sch", ".kicad_sch"), ("net", ".net"), ("pcb", ".kicad_pcb"), ("pro", ".kicad_pro"),
                     ("dru", ".kicad_dru")):
        p[key] = os.path.join(hw, name + ext) if name else ""
    return p


def net_key(name):
    """A net name compared without the leading "/" of a root-sheet label: "/SPI_SCK" equals "SPI_SCK"."""
    return (name or "").strip().lstrip("/")


def kicad_dir(kind):
    """KiCad's own library folder ("footprints", "symbols" or "3dmodels"), or None when not found."""
    try:
        import kicad_env
        return {"footprints": kicad_env.footprint_dir, "symbols": kicad_env.symbol_dir,
                "3dmodels": kicad_env.model_dir}[kind]()
    except (ImportError, SystemExit):
        return None


def lib_table(hw_dir, table="fp-lib-table"):
    """{library name: folder or file} from a project library table, with ${KIPRJMOD} filled in."""
    path = os.path.join(hw_dir, table)
    if not os.path.isfile(path):
        return {}
    out = {}
    for lib in find(read_sexpr(path), "lib"):
        uri = value(lib, "uri").replace("${KIPRJMOD}", hw_dir)
        out[value(lib, "name")] = os.path.normpath(uri) if "${" not in uri else uri
    return out


def resolve_footprint(lib_id, hw_dir):
    """Path of the .kicad_mod for "lib:name": the project's fp-lib-table first, then KiCad's own folder.

    Returns (path or None, where it looked)."""
    lib, _, name = (lib_id or "").partition(":")
    if not name:
        return None, "footprint %r has no library prefix" % lib_id
    places = []
    folder = lib_table(hw_dir).get(lib)
    if folder:
        places.append(os.path.join(folder, name + ".kicad_mod"))
    kd = kicad_dir("footprints")
    if kd:
        places.append(os.path.join(kd, lib + ".pretty", name + ".kicad_mod"))
    for p in places:
        if os.path.isfile(p):
            return p, ""
    return None, "looked in " + (", ".join(places) if places else "no library folder (KiCad's not found)")


MODEL_VARS = ("KICAD10_3DMODEL_DIR", "KICAD9_3DMODEL_DIR", "KICAD8_3DMODEL_DIR", "KICAD7_3DMODEL_DIR",
              "KICAD6_3DMODEL_DIR", "KISYS3DMOD")


def resolve_model(path, hw_dir):
    """Path of a 3D model file named in a footprint, with ${KIPRJMOD} and KiCad's model variables filled in.

    Returns (path, exists)."""
    p = path.replace("${KIPRJMOD}", hw_dir)
    for var in MODEL_VARS:
        placeholder = "${%s}" % var
        if placeholder in p:
            base = os.environ.get(var) or kicad_dir("3dmodels") or ""
            p = p.replace(placeholder, base)
    if not os.path.isabs(p) and "${" not in p:
        p = os.path.join(hw_dir, p)
    return p, "${" not in p and os.path.isfile(p)
