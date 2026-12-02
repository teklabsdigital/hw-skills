# Hand edits and existing projects

The skills' convention is AI-driven: the user says what they want, and workers make the change, normally by editing a generator script and rebuilding. Engineers will also edit files in KiCad themselves, or bring an existing KiCad project. This file is how a worker adapts to that, quietly and without fuss.

Report anything that behaves unexpectedly on this path as a finding.

## Contents

File ownership; Detecting a hand edit; Checks on the files as they are; Proposing an edit; Editing KiCad files safely; A hand edit round; Adopting an existing project; Routing a hand-placed board.

## File ownership

`design/ownership.csv` records every design file: path, owner (script or hand), writer (script and stage), the hash of the bytes the script last wrote, and the commit (template in `references/project-files.md`).

- Mixed ownership is normal: a generated schematic and a hand-placed board, for example.
- A design file with no record is hand-owned.
- `design/status.md` carries a one-line summary, for example "schematic: script; board: hand since DC-041". Update it when ownership changes.
- A file moves from hand to script ownership only in a sprint of its own, when the user wants it.

## Detecting a hand edit

Before any script writes a design file, `build.py` hashes the file on disk and compares it with the recorded hash.

- **Equal:** the script writes the file and records the new hash.
- **Different:** that file is not written. Stop that step and report it. The coordinator asks the user.

Your report says what changed in meaning, not only that bytes differ. KiCad may re-save a file with byte changes even when nothing that matters changed.

- Schematic: export the netlist and the symbol fields from the file on disk and compare them with those from the last build: nets added, removed or changed (with pins), parts added or removed, field values changed.
- Board: `build.py` reads the board file as text and lists footprints added, removed, moved or rotated, value and pad-net changes, and changed counts of tracks, vias and zones. A moved track at the same count does not show there, so for the full list run `python3 hwskills/board_check.py compare` on the board on disk against the last build: it compares two boards in meaning, every layer and object type, ignoring only UUIDs, item order and zone fills. Add net classes and rules from the `.kicad_pro` and `.kicad_dru`.
- Where the project is in git, add `git diff --stat` and the relevant hunks.
- If nothing changed in meaning, say so plainly.

A schematic that KiCad has only opened and re-saved is a common case. KiCad's own writer reorders items and rewrites some values, so the bytes differ from what the script wrote, though the netlist and fields are the same. The build then stops with exit 3, "NOT WRITTEN", and says for that file "no change in meaning found by this summary (N text lines differ; KiCad may have re-saved the file)". This is expected, not a fault. Report it as a change with no change in meaning, and put the same three choices below to the user.

Put three choices to the user, numbered:

1. keep the edit, and the file becomes hand-owned (`build.py --keep-hand <path>`). For a board a generator wrote, `fab.py` then makes no order files until a read-back carries the edit in; this is never waived;
2. carry the edit into the script, rebuild, and show the rebuilt file matches the edit in meaning (for a board, the read-back unit of A hand edit round, below);
3. overwrite the edit, recorded as a decision (`build.py --overwrite <path>=DC-nnn`).

Never overwrite a hand edit silently.

## Checks on the files as they are

Every check, table and review reads the KiCad files and `kicad-cli` output: the `.kicad_sch` symbols and fields, the netlist exported from it, the `.kicad_pcb` (as text or through `pcbnew`), the `.kicad_pro` and `.kicad_dru`, and the ERC and DRC reports. None reads a generator's variables or tables. So the checks run the same on generated, hand-edited and adopted projects.

- Checks never write to a design file.
- DRC with a zone re-pour saves the board, so on a hand-owned board run it on a copy. `python3 hwskills/pcblib.py drc BOARD` does this: a board with no script-owned row in `design/ownership.csv`, or whose hash no longer matches, is treated as hand-owned and copied first, and its bytes are checked unchanged afterwards. The same holds when the board, or its `.kicad_pro` or `.kicad_dru`, is recorded as written by the project's own build (`(own build)` writer): only a skill generator's files are written in place. A table problem that stops the project file being written ends the run with a plain message and exit 2, and nothing is written.
- For a hand-owned schematic, `design/parts.csv` is read from the symbol fields, not written into them, unless the user asks for the fields to be updated.

## Proposing an edit

The default for a hand-owned file: describe the change for the engineer to make.

For each change give:

- what: the part, net, field, track or zone;
- where: sheet and position, or board layer and coordinates;
- the new value or connection;
- why: the DS-, FR-, QC-, CN- or FD- item it serves, with the quote where it is a datasheet row;
- how to check it afterwards: the command to run.

Number the changes so the engineer can answer by number.

## Editing KiCad files safely

Only when the engineer asks you to make the edit yourself.

1. The engineer closes the KiCad editor. KiCad rewrites files it has open. Check for KiCad lock files beside the project files (`references/tooling.md`, KiCad facts) and say what you found. A lock file is a reason to stop and ask. Never remove one, and never work in a copy to get round one.
2. Commit before you touch it, as the commit settings allow (`references/repository.md`, Git and commits). The commit is the backup: no dated copy of the file is kept.
3. Board edits: through `pcbnew` on the closed file, in a short script you show in the report.
4. Schematic edits: version one limits these to field values (value, footprint, MPN and sourcing fields), made as careful text edits of the S-expression file. Change only the field's quoted value. Keep every other byte.
5. Do not rewire or redraw a hand-owned schematic by text edit. Propose those changes for the engineer instead.
6. After any edit: run ERC or DRC; export the netlist and compare it with the intent; show the diff. Then tell the engineer they can reopen the file.
7. Record the edit in the report's diff explanation. Ownership stays "hand".

## A hand edit round

The user may place or route by hand at any point, on a script-owned board too. Hand placement and hand routing are offered at the placement and routing checkpoints. A round is a hand-over, the user's edit, and a read-back unit, which always follows. The router stays the main method afterwards.

The schematic is the source of truth. A part or connection changes in the schematic first and is updated into the board. Hand tracks go only on existing nets. `fab.py` checks the two agree before any order file (`references/checklist-board.md` BD-52).

**Hand-over.**

1. Build the board into the project's KiCad folder as a complete project the user can open: board, rule file, project file, footprint library and its table, 3D models, the review layers and the class-coloured ratsnest, with every position in the generator's tables. Commit first, as the commit settings allow. Keep a copy of the board as given in `design/handover/<your brief ID>.kicad_pcb`, whether or not commits are on: it is the "given" board of the read-back's compare and `pcblib.py readback --given`. It stays until the read-back report exists.
2. Write the hand-over note, a required artefact in your report, in plain words for the user: what the round is for; that every part move, track, via, zone, board graphic and silkscreen change is read back and kept; that rule and net-class changes in board setup are not kept (they belong in the tables, so say them to the coordinator instead); and how to finish: save, close KiCad, commit the edit if the commit setting allows, and say so. Never tell the user a hand-drawn track will be lost.

**Read-back unit.** It starts when the user says the edit is saved and KiCad is closed.

1. Look for lock files (Editing KiCad files safely, step 1).
2. **DRC on the board as the user saved it**, before anything else: command-line DRC with re-pour on a copy, with the same rule file (`python3 hwskills/pcblib.py drc BOARD` copies a hand-owned board first). Trace each item to the user's edit or to the generator, and report it while the editor is still at hand.
3. **Compare** the board the user was given (`design/handover/<hand-over brief ID>.kicad_pcb`) with the board they saved. When no hand-over ran (the user edited a script-owned board on their own), the given board is the last board the build wrote: the one whose sha256 is the `hash` of the board's row in `design/ownership.csv`. Find it in this order:
   1. walk `git log --format=%H -- <board path>`, newest first, hash each `git show <commit>:<board path>`, and take the first whose sha256 equals the recorded hash;
   2. if none matches, copy the project into `.hwtmp/<your brief ID>/copy/` without the board file and without `.hwtmp/` itself, run `python3 hwskills/build.py --root .hwtmp/<your brief ID>/copy board` from the project root, and accept the board it writes only if its sha256 equals the recorded hash;
   3. if neither gives it, never run `readback` without `--given`, which fixes all copper: stop and report, and the coordinator asks the user whether to freeze all copper (step 6).

   Save the given board found this way in your scratch folder, and name the route and the commit in the report. Then compare it with the board the user saved: `python3 hwskills/board_check.py compare`, in meaning, over every layer and object type. Give the list of differences. The editor changes some things on its own when it saves, such as dropping the mask's dielectric constant from the stack-up (`references/tooling.md`, KiCad facts): list those apart as the editor's, not the user's, and do not carry them in.
4. **Unannounced changes.** List each change the user did not announce, for the user to confirm or reject. Never judge one accidental on your own.
5. **Carry it into the generator** with `python3 hwskills/pcblib.py readback` (its help gives the arguments): part positions and rotations, field text angles, zone outlines and settings, tracks and vias by net, board graphics and silkscreen, at nanometre precision, each to its source in the generator's tables. It proves the rebuild matches the user's board with `board_check.py compare`; the result must be zero differences in meaning, apart from the editor's own changes listed in step 3, which the rebuild puts back (the generator writes the stack-up from `design/stackup.csv`): pass those with `--scope board:<node>` (for the stack-up, `board:setup`) and say so. Give the output.
6. **Copper.** Only the user's own edits become fixed copper. Router copper the user did not touch stays as routed but may be ripped up, and the router routes what is still open. A whole-board freeze is a decision with the user, never a default.
7. **Checks as findings.** Run every placement and setup check the board's state allows. Report each failure as a finding for the user to rule on. Never move what the user placed to make a check pass.
8. **Report** the hand-over note it answers, the DRC of the user's saved board, the compare output before and after the rebuild, the unannounced changes, and the generator's state (fixed tables, routed, or frozen).

No fab files are made from a hand-edited board until its read-back report, with a zero-difference compare, exists. `fab.py` enforces this from `design/ownership.csv`: it stops on a script-owned board whose hash differs from its record, and on a hand-owned board that a generator wrote before (a kept hand edit). `--waive` does not pass either: the read-back comes first. The edit changes the board, so the board checkpoint is needed again for it (`references/project-files.md`, status.md).

## Adopting an existing project

When the folder already holds a KiCad project, the setup brief includes adoption. Adoption adds only `design/`, `datasheets/`, `hwskills/` and the scratch folder `.hwtmp/` beside the user's files. Do not redesign anything unless asked. Do not change any design file, and do not move any file: the project keeps its own layout, file naming and assistant file, and the scripts find the KiCad files where they are. Add no folder nobody asked for, and list each skill default you do not apply as a decision the user sees.

0. **Setup first.** Adoption comes after the setup steps of `references/repository.md` (Layout), done beside the user's files: `design/` with every file from the templates in `references/project-files.md` that is not there yet, except `requirements.md` and `decisions.md` (step 4), the six checklist copies in `design/checklists/`, the skill scripts (with `build.py`) in `hwskills/` by `build.py --copy-skill-scripts <project root>`, `datasheets/`, and the tool check in `design/status.md`. Nothing goes into the project's own `scripts/` or root, so its own `build.py`, `kicad_env.py`, `project_settings.py` and other files are never overwritten; the copy stops with a list if `hwskills/` already holds a file with other bytes. The skill scripts import only each other, whatever modules of the same name the project holds. In a project with its own generators, ask the user before using any skill script that writes design files there. Do not add an empty `hardware/` when the KiCad files are somewhere else. If setup has not been done, do it first, in the same brief if it allows, else stop and report.
1. **Inventory.** Files and folders; where the KiCad project is (the folder holding the `.kicad_pro`); KiCad version that saved them; sheets; board state (outline only, placed, routed, poured); libraries used and whether they are in the project; the rule file; BOM fields present; datasheets present; any generator scripts; the git branches. Report the branches; the work goes on the one the brief names (`references/repository.md`, Git and commits).
2. **Ownership.** Record every design file as hand-owned in `design/ownership.csv`: `python3 hwskills/build.py --adopt`. It finds the KiCad project wherever it is. When the files are not in `hardware/`, it writes their folder into `design/status.md` as one line, `KiCad folder: <folder>` (`KiCad folder: .` for the project root), and every script reads the KiCad files there from then on. If KiCad projects sit in several folders, it stops and lists them: ask the user which one is the board, write that line yourself, and run `--adopt` again (the build is always `python3 hwskills/build.py`). Exception: if the project has its own generator scripts and the user chose to keep them as the writers (first-session table), run the user's own build into a scratch folder (`python3 hwskills/build.py --adopt --reproduce "COMMAND"`, with the user's build command run from the project root of a scratch copy). Each file it reproduces byte for byte is recorded as script-owned, with that script as `writer` and the hash of the file on disk. A file it does not reproduce stays hand-owned; say why in the report (the script prints the reason for each file). From then on, a change to such a file is a change to the user's script and a run of the user's build. After each run of that build, record ownership by command, never by hand: `python3 hwskills/build.py --record PATH... --writer "COMMAND (own build)"`. The skill's build stages do not run on such a project, but its checks do: every build brief names `sch_check.py`, `table_check.py` and, at the board, `board_check.py` on the project's outputs. A layout check that a `board_check.py` sub-command can express is a constraint with a `check:` enforcer, not code in the project's generator, so it also runs on a hand-edited board.
3. **Exports.** `python3 hwskills/build.py erc netlist bom`. With no generator scripts, no stage writes a design file: ERC runs, and the netlist (machine path and export time stripped) and the BOM are written beside the KiCad files. Exports are always written again and never protected: a netlist or BOM the project keeps by hand is overwritten, so move it aside first if it matters. An ERC violation stops the build before the exports: record the violations as findings, then export with `python3 hwskills/build.py netlist bom`, which runs no ERC. The report is `ERC.json` beside the KiCad files. Violations the user decides to carry are listed under "Expected ERC items" in `design/status.md`, and the build then stops only when the list changes. A waiver is the user's decision, not yours.
4. **State files.** The minimum set for an adopted project, each copied from its template only when it does not exist: `status.md`, `parts.csv`, `pins.csv`, `compliance.csv`, `sections.csv`, `constraints.csv`, `fab-capabilities.csv`, `findings.csv`, `net-review.csv`, `ownership.csv` (step 2), and the checklist copies. A table with no rows yet still has its header line. `table_check.py` reports a table that is not there as "not present, check not run": listed, not failed, in an ordinary run, and a fail from the checkpoint on (`--stage ST6` or later; `ST11` for `constraints.csv` and `fab-capabilities.csv`). So copy every template that is missing: a missing file is a check that never ran. `design/decisions.md` is the coordinator's, and `design/requirements.md` the requirements-draft worker's, which drafts it from the schematic, its notes and any README; adoption writes neither. Then fill the rest:
   - `design/parts.csv` from the symbol fields, with missing sourcing fields listed;
   - `design/pins.csv` as `references/datasheets.md` (Pin tables) says: every IC, module and connector, and every polarised part (diodes, LEDs, transistors, electrolytic and tantalum capacitors), one row per pin. For a plain connector or header pin, `name` is the symbol's pin name (for example "Pin_1"), and `functions` and `used_function` both hold the signal the pin carries in this design (or "passive");
   - no DS- rows and no section inventory: fetches and datasheet passes are units of their own (`references/datasheets.md`). Every part goes on the `Unread parts:` line of `design/status.md`, by designator, and is listed under "Not verified" in your report. The first sprint you propose (step 7) names the parts its change touches; their fetch and passes run in that sprint;
   - `design/fab-capabilities.csv` if the manufacturer is known;
   - `design/constraints.csv` seeded from the user's own rules: each rule in an existing `.kicad_dru`, and each net class the user set in the `.kicad_pro` (a class other than Default, or a Default changed from KiCad's own values). One CN- each, with `from` "user", `note` "existing rule file" or "existing net class", and `enforced_by` `dru:<rule name>` or `dru:netclass <Name>`. KiCad's untouched Default class is not a constraint; say in the report when it is the only rule.

   **Datasheets not read yet.** Write the pin rows from the schematic symbols, with `source` "schematic symbol, datasheet not read yet" and `confirmed` empty; leave `compliance_done` and `pins_done` "no"; and list the datasheets not in the project among the open items of the report. Nothing from memory. The passes run when a change needs the part.

   **Net classes with no rule file.** A hand-made project often has no `.kicad_dru`, only the net classes in its `.kicad_pro`. These count: KiCad's own DRC applies them, and `table_check.py constraints` accepts a `dru:netclass <Name>` row when there is no rule file and the class's value in the project file reaches the row's limit, and says so in its output. A zone's own clearance setting can override a net class, so a clearance carried this way is "partial" for zones; say what covers the rest (a board check or a review).
5. **Checks.** Run every check the stage allows: the ERC of step 3; `python3 hwskills/sch_check.py all --record`; `python3 hwskills/table_check.py all`; DRC on a copy with `python3 hwskills/pcblib.py drc BOARD` (run with KiCad's Python); `python3 hwskills/board_check.py` for constraints enforced by `check:`, and the board checks the board's state supports. In an ordinary run (no `--stage`), open review items, checklist items with no result, tables not present, and board severities left at KiCad's defaults are listed and counted, not failed. Report each list and count.
   - **Severities.** An existing project file usually holds KiCad's own board severities, lower than the skills' raised list (dangling tracks and vias, for example, are warnings there). `table_check.py suppress` lists each with the recommended value. They are the user's project settings in a hand-owned file: do not change them. Put them to the user as one numbered decision: raise them (the user does it in KiCad's board setup, or asks you to, under Editing KiCad files safely), or keep them, recorded as a DC- decision that names each check. They fail from the board checkpoint (`--stage ST11`) until one or the other is done. A severity lower than KiCad's own default is a suppression, and fails in any run without a decision.
6. **Findings.** Rank them (severity, then category) and report. Hard datasheet rows the design does not meet are violations, stated as such.
7. **First sprint.** Propose one, tied to the user's goal. Moving files to script ownership is not part of it unless the user asks.

## Routing a hand-placed board

This is for a hand-owned board: an adopted project, or a board the user keeps by hand. A script-owned board the user placed in a hand edit round is not routed this way: it is read back into the generator (A hand edit round), and the generator routes it.

The grid router does not read KiCad files itself. The driver in `pcblib.py` does: `python3 hwskills/pcblib.py route BOARD OUT_DIR` (run with KiCad's Python) reads a placed `.kicad_pcb` (pads, keep-outs, existing tracks and zones, net classes), routes only the unrouted nets, keeps existing tracks, and writes the result to a copy in OUT_DIR for the engineer to review. The input board is never written; its hash is checked afterwards. The routing order and the rest of `references/board.md` (Routing, Router) apply as for a generated board.

- It uses the two outer layers, and inner layers only where the router version in use supports inner-layer links.
- Run DRC with re-pour and the board checks on the routed copy. Report results before the engineer adopts the copy.
- The engineer decides whether the copy replaces the board. If it does, record it; ownership stays "hand" unless the user decides otherwise.
