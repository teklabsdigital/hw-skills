# Fabrication files

Procedure for the order files (ST12). The manufacturer checks only whether the board can be made. It never checks pin assignment or whether the circuit is right; that is ours, done before this stage.

## Contents

Pre-checks; Export; Waivers; BOM and placement files; Consistency; Hand assembly; Offered checks; Alternative export; Order (and order notes); Tag; Release record; Fabrication items (FB-).

## Pre-checks

Designators are tidied (renumbered in board order) before the board review, at ST11, if the user asked; a renumbering asked for at this stage is a change after the review and goes back through the board review. The procedure: For a script-owned design, change the order in the generator and rebuild; for a hand-owned one, propose it, since KiCad's own annotation tool is the engineer's to run. Then export the netlist and show it is unchanged apart from the names, update every table that names a designator (`design/parts.csv`, `design/pins.csv`, `design/compliance.csv`, `design/constraints.csv`, `datasheets/README.md`), and re-run every check. A renumbering that changes a connection is a finding.

Before any export:

1. **Ownership.** `build.py` checks the board against its last recorded write. A script-owned board saved from the KiCad editor shows up here: stop and report it with what changed in meaning (`references/adapting.md`); the user chooses keep, carry into the script, or overwrite. No order files are made from a hand-edited board until its read-back report, with a zero-difference compare, exists (`references/adapting.md`, A hand edit round). `fab.py` stops on a script-owned board whose hash differs from its record, and on a generated board kept by hand with no read-back. This is never waived: the read-back comes first.
2. **Board review first.** The board checkpoint is passed and recorded for this board, and the board review's verdicts are in the `board_result` column of `design/compliance.csv`. After the user agrees the checkpoint, the coordinator runs `board_check.py compare --hash BOARD` and records `board checkpoint board:<hash>` with the date and decision on the `Checkpoints:` line of `design/status.md`. The hash is the board's meaning: UUIDs, item order and zone fills do not change it, any other change does. `fab.py` stops while there is no such item, the item has no hash, or the hash is not this board's, and prints the board's current hash; it goes on only under the user's decision (`--waive DC-nnn`). `build.py` with no stages named skips its fab stage in the same cases and says why. Any later change to the board needs the checkpoint again. A fab unit never runs beside a board review.
3. **Parts check 2.** Stock and price for every fitted part on the supplier's page today; lifecycle; newer datasheet or errata revisions (`references/requirements-parts.md`, Parts check). Run `table_check.py parts --stage ST12`: a stock and price date older than 30 days fails here.
4. **Checkpoint lists, by designator:** parts with no checked pin table; carried rows and constraints with no board result; open waivers; open severity 1 and 2 findings.
5. **Capabilities restated.** The capability table the rules were built from, with its sources and dates, the service level and the assembly service's limits; the stack-up in force (`design/stackup.csv`; `fab.py` runs `board_check.py`'s stack-up check on this board itself and stops on a difference, which is never waived). The user checks they match the service being ordered.
6. **Shape.** If the board shape is provisional (enclosure unknown), say: "ordering now risks paying twice".

## Export

`fab.py` makes the order files, in the manufacturer's own upload format, into the order folder: `order_folder` in `design/build.json`, inside the KiCad folder (`fab` until set; set it to the board maker's short word when the maker is chosen at ST7):

- Gerber and drill files, zipped as the manufacturer requires, with no loose copies beside the zip;
- BOM and placement files (below);
- not-fitted and variant lists;
- the order notes, `ORDER_NOTES.md`, and the assembly drawing, `<board>_assembly.pdf` (Order, Release record);
- fixed dates inside the files, so two builds give the same bytes.

The order folder holds `fab.py`'s outputs and nothing else. Before the export, list any other file in it (an earlier board's files, a hand-made BOM) and remove each only with the user's yes; old order files beside new ones get ordered by mistake. Export settings follow the board maker's export guide saved at the rules stage (`references/board.md`, Rules); until it is cited, say "export settings not verified". Castellated pads go to the plated drill file.

The files: `<name>_gerbers.zip`; the neutral set `bom.csv`, `placement.csv` and `not_fitted.csv`; with `--assembler <supplier>`, the assembler set `assembler_bom.csv`, `assembler_cpl.csv` and `assembler_not_fitted.csv`, in a column format to compare with the assembler's file-format page; with `--hand`, `hand_assembly.csv`. `--variant <name>` fits that variant's parts; `--date` sets the date stamped into the files. Exit codes: 0 written; 1 violations, nothing written; 2 bad input; 3 `kicad-cli` missing or failed; 4 written, but the read-back check failed.

It runs DRC with re-pour first (zones poured in memory; the board file is not saved, though `kicad-cli` creates the project's `.kicad_prl` if it is missing). Any violation or unconnected item not accepted in `design/drc-accepted.csv`, or schematic parity item not listed as expected in `design/status.md`, stops the export (see Waivers).

Then build twice and compare: `python3 hwskills/build.py --twice` (proven so far on the two test fixtures only, one with a two-sheet schematic and a routed board; not yet on a real project). Where the project's own build writes the files instead, build twice yourself and compare checksums. Give the result: the order files must be byte-identical between two builds. Run `table_check.py scan` on the folder: no machine paths, user names or private terms.

## Waivers

A failed check at export is a violation. Report it plainly: "Violation: DRC reports <n> errors: <list>." Recommend a fix.

`fab.py` sorts every problem into one of three classes and names the class in its output.

- **Never overridden.** ERC (each expected item listed one by one under "Expected ERC items" in `design/status.md`, as for the build), and a board with no schematic beside it, since ERC cannot run; DRC violations and unconnected items; a track, arc or via with no net; every `design/constraints.csv` rule (`dru:` rows by DRC, `check:` rows by `board_check.py`'s own runner, where a FAIL, a row that cannot run and NO TRACK each stop the export and its `--waive` passes nothing, and `review:` rows by a verdict in the latest board review, where a missing verdict, or not met or cannot tell with no decision covering it, stops it); the project and rule files drifting from the tables, so DRC runs on the project's rules (the problem lists each difference in table terms and points at `project_settings.py hardware/<name>.kicad_pro --compare`); a stack-up that differs from `design/stackup.csv`; a hand edit not read back. Fix the cause. A DRC item the user accepts is a row of `design/drc-accepted.csv` (type, description, position, items, rule, net, decision), one row per item, never a waiver of the whole run: an accepted item at a new place stops the export again, and an accepted item no longer reported is listed.
- **Out of sync with the schematic.** The schematic is the source of truth. `fab.py` runs ERC on it and exports a fresh netlist from it for every check; a `.net` beside the board that differs is reported as stale and not used. Schematic parity items not listed under "Expected DRC notes", part differences between the board, that netlist and `design/parts.csv` (designators, values, footprints, sourcing fields, not-fitted marks), and copper on a net the schematic does not have stop the export with a loud banner that lists every difference. Report the full list. Going on is the user's own decision, never yours: offer it as a numbered decision with that list, and pass it as `--out-of-sync DC-nnn`. Then the banner is written at the top of `ORDER_NOTES.md`, so it travels with the order files. `--waive` never passes this class.
- **Waivable** with `--waive DC-nnn`: the board checkpoint (not recorded, recorded with no hash, or recorded for a board that has changed since) and the assembly drawing's designators (a drawing for people, not a factory file). Offer the waiver as a numbered decision in the same report, so one reply records it; the script prints it in its output.

List every waiver, override and accepted item in the report and in every later report until it is closed.

## BOM and placement files

- Two sets: the assembler's own format, and a neutral set (designators, value, footprint, manufacturer, MPN, supplier, supplier part number, quantity; placement with designator, X, Y, rotation, side).
- Both paths are covered: assembled by the board house (their format, their part numbers) and parts bought and hand-assembled (distributor part numbers).
- Fields come from `design/parts.csv` (or the symbol fields for a hand-owned schematic). Missing fields are listed, never guessed.
- Not-fitted parts are excluded the same way from BOM and placement. Variant BOMs where the project has variants.
- Placement rotations follow the assembler's convention; differences between KiCad's footprint zero and the assembler's are a known source of error. Ask for the assembler's zero-orientation offset of each polarised or multi-pin footprint when the part is chosen; until it is known, list those parts by designator for the preview check (below).
- For parts bought for hand assembly, `fab.py` takes a board count and a spare allowance for the neutral BOM (its help gives the options).

## Consistency

`fab.py` checks that the BOM, the placement file and the board agree: every fitted SMD part appears once in both, not-fitted parts are excluded the same way, designators match. Give the output.

## Hand assembly

If the board is hand-built, `fab.py` writes a hand-assembly list: placement order (SMD parts by footprint size, then through-hole; part heights are not read, so check that tall and heat-sensitive parts go last), polarity and pin-1 marks, parts that need care (moisture-sensitive, fine pitch, exposed pads, heat-sensitive), and which parts use the stencil. The user's habit of ordering the stencil is recorded in `design/status.md`.

## Offered checks

Offer these; the user decides:

- the Gerbers opened in a viewer (KiCad's own viewer needs no new install);
- placement rotations compared in the manufacturer's online preview;
- a fabrication and mechanical drawing (outline with dimensions, hole table, stack-up notes);
- the KiCad 3D view, then the manufacturer's preview and quote on upload (the user's usual final look).

## Alternative export

Some manufacturers publish their own KiCad fabrication plugin. It is an alternative export path, not used so far. `fab.py` stays the tested route; if the user prefers the plugin, compare its output with `fab.py`'s and report the differences.

## Order

Order options are the user's choice at order time, usually by price: quantity, finish, colour, stencil, assembly. Options that change the design (thickness, stack-up, finish for fine pitch or exposed pads, via plugging, impedance control, assembled or hand-built) should have been asked earlier; if one changed, say what it affects.

**Order notes.** `fab.py` writes `ORDER_NOTES.md` into the order folder from the board and the tables. They are never typed. Every figure comes from the board or a cited saved page: the size from the outline, the layer count, the ordered and finished thickness, the stack-up option as the order form shows it, the smallest plated hole and its pad against the maker's price tiers, castellated holes and their option, the assembly service's limits, the parts not fitted and why, and the accepted DRC items. The impedance section gives each controlled line's specified figures from `design/impedance.csv` beside its as-built figures measured from the copper (width, gap to the nearest other copper along the track, length with no reference plane under it, pair spacing), and asks for impedance control only on lines that meet their specification. A claim that cannot be checked is listed as not verified. Read the notes through before the order and report anything they mark.

## Tag

Offer to tag the commit the order was made from, so the ordered files can always be found. A revision mark on the board itself is item FB-09.

## Release record

At order time, write `docs/release-<revision>.md` (or where the user keeps such records), so the ordered board can be understood later without the conversation:

- the commit and the order files' folder;
- the schematic as a PDF (`kicad-cli sch export pdf`) and the assembly drawing `fab.py` writes (from the fab layer, silkscreen and outline: every designator, pads sketched, not-fitted parts crossed out, black and white, with a fixed date; check that every designator appears once), saved beside the record;
- every FR- re-checked now with its evidence, and every QC- with its result; anything not ticked, said plainly;
- open waivers and open findings of severity 1 and 2;
- what is not verified, copied from the reports, and what is provisional (shape, enclosure fit);
- the parts check 2 date, and the capability table's service level.

The user decides what goes into any public README; this record is the plain account.

## Fabrication items (FB-)

The FB- items are in `references/checklist-fabrication.md`. Setup copies them to `design/checklists/fabrication.md`, where `table_check.py checklists` counts them.

## Report

File list; checks run, with output; checks offered and the user's answers; waivers listed; the checkpoint lists by designator; what is provisional; the release record's path.
