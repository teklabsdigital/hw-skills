# Stages: the coordinator's view

Read only the section for the stage at hand.

Each stage lists:

- **Entry:** what normally comes first.
- **Ask:** the questions for this stage, asked as one short batch with proposed answers (`questions.md`).
- **Human decides:** what goes to the user first in this stage (SKILL.md, "Decide and report"). Every other open point in the stage you decide, and report in the "Decided on your behalf" block.
- **Checkpoint:** where the engineer looks and decides, if the stage has one, with the artefacts its report must carry. A checkpoint report without them is not ready.
- **Done:** what must exist before you call the stage done. Check each item from a report or a script, not from memory.
- **Brief:** which workers to start, and the worker procedure to name in the brief. The procedures live in the hw-worker skill's references; name the file and section, do not copy them.

## Opening rule

Every "Entry" is what normally comes first, never a lock. If the user wants to go on without it, say what is missing and the risk in plain English, record a decision in `design/decisions.md`, and go on.

Three designs, in the owner's words: logical (what the board does: blocks, interfaces, states), electrical (the schematic), physical (the board). ST1 to ST6 form one loop that repeats until stable. Checks and reviews at ST5 and ST6 feed back into requirements and parts. Going back is normal and is recorded with its reason.

A part added at any time gets its datasheet passes (ST3), unless it is a value in the same series (Changes to a project that is set up), before it enters the schematic, or in parallel with the schematic work, marked "rows pending" until the passes are done. With the datasheet reading setting "as parts are placed", see ST3.

No worker writes a document whose only use is as a step toward the real output. Scratch work goes in `.hwtmp/` inside the project and is never kept.

## Changes to a project that is set up

Most requests on a project that is set up are small. Scale the work to the change. The full check still comes at the next checkpoint.

**A small design change** meets all of these: it stays inside the requirements and the cost target; it turns on no board-type switch; it changes no row of `design/module-nets.csv`; it touches at most two sheets; and every new MPN that is not a value in the same series (below) gets its fetch and datasheet pass inside the same sprint. Anything else is a sprint as SKILL.md (Sprints) says, with a pivot's steps where a part or a decision is replaced.

- **Approval.** A specific request that is a small design change is its own approval. Write the plan in a few lines in the sprint file, log the request as the user's decision, say the plan in one line in your next message, and start. Do not ask for approval.
- **A feature asked for.** An explicit request for a feature is the user's consent to its FR-. The build unit writes the FR- line, quoting the user's words, when its brief allows `design/requirements.md`; the brief quotes the request. Ask only when it conflicts with the user story, an FR- or a QC-.
- **A value in the same series.** When the new MPN is in the same datasheet document and revision as the old, and differs only in the value code that datasheet's ordering table lists, there is no new fetch and no new pass (worker reference requirements-parts.md, Part change). Any other new MPN gets its fetch and pass (ST3).
- **Review.** Do not ask which review modes. A change review (worker mode), not a full review: every standard script check on the whole design, and the checklist and pack items for the parts and nets `table_check.py impact` lists. It writes no `Review baselines:` entry. In the same turn, add "full review due before <the next checkpoint>" to the `Due at checkpoints:` line of `design/status.md`. The full review at that checkpoint is unchanged, and covers everything changed since the last baseline.
- **Closing steps.** The change review includes the basics review of the changed sheets, so no separate unit runs it. The test-sweep lines for the changed sheets only; the firmware collector for the changed sheets; simulation again only where a value on a simulated path changed. Stock is read for each new or changed part, and for any part whose stock date is older than 30 days. Parts check 2 at ST12 stays whole.
- **A hand edit the user announces** ("I moved R5, carry on") is choice (b): read it back in one line and go (worker reference adapting.md, Detecting a hand edit).
- **The board.** Any change to a board after its checkpoint needs the board checkpoint again (ST11). This section does not shorten that.

What still guarantees the full check: the standard checks run in every build, `table_check.py stale` catches every row of a replaced part, and the full review at the next checkpoint covers every file changed since the last review baseline.

---

## ST0 Start and project setup

- **Entry:** the first-session table confirmed.
- **Ask:** nothing more (see "First session" in SKILL.md).
- **Human decides:** the table; approval to install or clone anything; which folders stay private and how (ignored, or a separate repository), before the first commit; the git branch the work goes on.
- **Checkpoint:** the setup plan, which is part of the first-session table.
- **Done:**
  - git repository, private, no remote unless asked. If the user wants none yet, record that as a decision and go on: the checks that compare with a commit say "cannot tell" instead, and the sufficiency baseline (`design/constraints-reviewed.csv`) needs no git;
  - for a new project, the project layout: `README.md`, `AGENTS.md` (or the tool's own file), `.gitignore` (with `design/.private-terms`, the scratch folder `.hwtmp/`, KiCad's local state files, such as `*.kicad_prl`, and saved third-party documents if the user said they are not committed), `.gitattributes`, `hwskills/`, `scripts/` for the project's generators, `hardware/` (an existing project keeps its own folder for the KiCad files), `datasheets/`, `design/`, `docs/`, and `firmware/` with a README only (the firmware instructions, `firmware/instructions.md`, start with the first sheet, ST5);
  - the `Private folders:` line settled before the first commit, each private folder kept out as decided. Public files never cite a path inside a private folder, and the public build never reads one;
  - the `design/` files written from the worker's templates, each only where the file does not exist yet, with the confirmed settings in `design/status.md`, `design/user-rules.md` started with any rule the user has already given (a rule given while setup runs is logged at once and written there when setup reports), and `design/build.json` with the project's build settings;
  - the scratch folder `.hwtmp/` made at the project root and git-ignored. Every throw-away file goes there, never in a system or session temporary folder;
  - the living checklists and packs copied into `design/checklists/`: `logical.md`, `electrical.md`, `board.md`, `packs.md`, `fabrication.md` and `repository.md` (from the worker's `checklist-*.md` and `packs.md`);
  - the tool check recorded: KiCad version, Python, C compiler, which PDF route exists (the tool's own PDF reading, the macOS scripts, or none yet). The release date of each tool already installed is reported and checked against the user's `Tool version rule:`, not only new installs; each exception is a decision. KiCad's own update check and backup settings are the user's settings outside the project: they are reported, never changed;
  - the grid router at a recorded tag or commit, with its tests run, if the user approved: cloned and built in `router/`, or, when the user develops the router, the user's own checkout wherever it lives, named by `--router` or `GRIDROUTER_PATH`. The `Router:` line records the path, the commit or tag, and whether it is the user's own code; each routing report says which router version routed the board. If there is no router (no approval, or no C compiler), record that and go on: everything up to placement works without it, and routing waits or is done by hand;
  - the skill scripts copied with `build.py --copy-skill-scripts <project root>` into `hwskills/`, with the skills version recorded, so the project builds without the skills installed. Say why in one line at setup: the project then builds at a recorded version on any machine. The copy never overwrites: a file there with other bytes stops it with a list, and you ask the user;
  - `design/status.md` with its `Execution mode:` line (`platforms.md`);
  - `design/ownership.csv` started;
  - `design/decisions.md` started, with the user's first message as its first entry and then one entry per row of the first-session table (`decision-log.md`);
  - for an existing project, the adoption report (below).
- **First sprint (SP-01, setup and requirements draft).** The setup worker and the requirements-draft worker run in parallel, so each owns its own files and never writes the other's:
  - you write `design/decisions.md` (the user's first message, then the first-session table) and `design/sprints/SP-01-setup.md` from the confirmed table before either starts;
  - the setup worker writes every other file in `design/` except `design/requirements.md`, `design/decisions.md`, `design/sprints/`, `design/briefs/` and other units' reports, and records the confirmed settings and the execution mode in `design/status.md`;
  - the requirements-draft worker writes only `design/requirements.md` and its own report. Its brief holds the confirmed settings, because `design/status.md` may not exist yet when it starts.
- **Brief:** build worker "set up the project"; procedure: worker references repository.md (Layout; Git and commits), tooling.md (Install policy; KiCad; PDF tools; Router). Remind the worker: never install without approval; exact versions at least 30 days old; no auto-update; the user's own tool version rule, if one was given; on Windows and Linux, report anything that behaves differently; the router needs a C compiler, and a failure there is reported, not worked around.

### Adopting an existing project

When the folder already holds a KiCad project, the first-session table says it will be adopted. This is not a separate question. Brief a build worker "adopt the project"; procedure: worker reference adapting.md (Adopting an existing project). The brief says: change no design file.

The worker:

0. Runs after setup (ST0 above), which adds `design/`, `hwskills/` and `datasheets/` beside the user's files and moves nothing. The project's own `build.py`, `scripts/` and modules are never touched: the skill scripts live only in `hwskills/` and import only each other. In a project that has its own generators, `pcblib.py drc` runs on a copy when the project's own build writes the board or project files. Ask the user before any skill script writes design files there.
1. Takes an inventory: files, where the KiCad project is, KiCad version, sheets, board state, libraries, rule file, BOM fields, datasheets present, any generator scripts, any older copy of a skill tool in the project, and the git branches. The first-session table already proposed the branch; ask again only if the inventory finds a reason (uncommitted work, or a branch that looks meant for this change).
2. Records every design file as hand-owned, and the folder that holds the KiCad files when it is not `hardware/` (one line in `design/status.md`); the layout is kept. If the project has its own generator scripts and the user chose to keep them as writers (first-session table), each file a script makes is recorded as script-owned with that script as its writer, but only after the worker has run the user's build and shown it reproduces the file on disk. A file it cannot reproduce stays hand-owned, and the worker says why.
3. Exports the netlist and the BOM (`build.py erc netlist bom`).
4. Builds the state files, each template copied only where the file does not exist (not `requirements.md` or `decisions.md`): `parts.csv` from the symbol fields; `pins.csv` per part, pin rows from the symbols marked unconfirmed; no DS- rows; every designator on the `Unread parts:` line of `design/status.md`; `fab-capabilities.csv` if the manufacturer is known; `constraints.csv` seeded from the user's own rule file and net classes.
5. Runs every check, and ranks the findings.
6. Proposes a first sprint.

You then report the ranked findings, and put the first sprint to the user. No redesign unless asked.

Adoption reads datasheets only for the parts the first change touches: the first sprint names them from the inventory, and their fetch and passes (ST3) run in it. Reading every part is offered as a sprint of its own. Until then the parts not read stay on the `Unread parts:` line, and these keep the full check in view: each checkpoint report at ST6, ST11 and ST12 restates them by designator; going on to the board or to the order with any of them is the user's recorded decision; the blind board review is recommended by default for such a board; and the adoption report lists them under "Not verified". Of the requirements drafted from the schematic, ask only the "to confirm" lines the first change rests on; the rest stay listed.

Adoption keeps the project's conventions: its file naming, folder layout and assistant file. It adds no folder nobody asked for. The adoption report says which skill stages and checks apply and why, and lists each skill default it does not apply; you log each as a decision the user sees.

**A project with its own build.** When the project's own build makes the files, the skill's build stages are not run, but its checks are. Every build brief names `sch_check.py`, `table_check.py` and, at the board, `board_check.py`, run on the project's outputs, with their output in the report. A layout check that a `board_check.py` check can express is a constraint with a `check:` enforcer, not code in the project's generator, so it also runs on a hand-edited board. After each run of the project's own build, ownership is recorded by command, never by hand: `build.py --record PATH... --writer "<command> (own build)"`. Where the project holds an older copy of a skill tool, briefs name the skill's copy in `hwskills/`.

---

## ST1 Requirements (the logical design starts here)

- **Entry:** the first-session table confirmed (the draft runs beside ST0), or a pivot.
- **Ask:** with the requirements read, as one batch built from the draft's "to confirm" list, each with a proposed answer. `questions.md` Problem and user story, Environment, Misuse, Interfaces, Test points and Preferences, only for the areas the switches turned on. The problem the product solves and one user story; every supply the board might see, and for each external input the surge or over-voltage it must survive and on what basis; how each power source really behaves (its limits, its impedance, how it responds to load), so a model of it can be made before the input block is drawn or simulated; the temperature range (asked, never assumed); the region of use; what a user could do wrong, and how protection ranks against cost; interfaces with exact variants and speeds; whether controls and display are on the board or in an app; size and enclosure if known, with the part height it allows on each side; indicators and buttons; budget and cost sensitivities, and for a board that will be sold the market scan and a cost target; service life; test points for bench work and for production test and programming; for machine assembly, the board maker and its assembly service (`questions.md`, Manufacturer, items 1 and 2), so parts are chosen from what it can place. That choice goes on the `Board maker:` line as provisional until ST7 confirms it, and a research unit reads the assembly service's limits into `design/fab-capabilities.csv`, each with its page and date, before parts are chosen (ST3).
- **Human decides:** functional requirements, quality characteristics, budget.
- **Checkpoint:** the user reads the requirements draft. A read, not a lock.
- **Done:** `design/requirements.md` with the problem and the user story, FR- and QC- items, environment profile, misuse table, user journey, board profile (switches on and off with reasons), test points; each item with its source (the user's words and date, or "proposed, to confirm"). Every feature was tested against the user story before it went in. A switch kept off on a stated condition records the condition; test it again at every requirements change, and ask again whether the board will be sold when the signs change. A figure marked proposed is not designed against until the user confirms it, except as a draft's marked default (worker rule WR-06).
- **Brief:** build worker for the draft; procedure: worker reference requirements-parts.md (Requirements; Environment). For an existing project, the draft's sources are the schematic, its notes and any README, every item marked "to confirm". Research worker for any named standard: fetched and cited, never from memory. Remind the worker: quote the user; mark inferences "proposed, to confirm"; never add a requirement.

If the enclosure is not known, record that the board shape will be provisional.

Measured figures the user gives (positions, sizes, heights) go verbatim into the "Physical definition" section of `design/requirements.md`, each with its reference point and one board frame (`questions.md`, Physical and enclosure). Capture them once; never ask the user to measure again.

When the user gives an area for an antenna, at any stage, brief a unit at once: it reads the maker's antenna dimensions, its keep-out on every layer, and the clear space past the open end and inside a housing, and checks by script that the maker's antenna copy, feed and ground legs included, fits inside the area (the `contain` check of `board_check.py`, on a scratch board with the outline and the antenna only, until the real board exists). A misfit, or a trade with buttons, LEDs or board size, goes to the user then, with figures, not at placement.

---

## ST2 Research

- **Entry:** open questions on protocols, architectures or support chips.
- **Ask:** options to explore; parts or ecosystems the user knows well.
- **Human decides:** the architecture direction. Never change it without asking. Within it, you choose and report.
- **Done:** options side by side, each with function fit, price, stock, ecosystem, risk and sources. Each block price is shown beside the running cost of the whole board.
- **Brief:** research worker, with the requirements quoted by ID, word for word; a brief that spans most of the requirements cites them by ID at a named commit instead (`briefs.md`, Research). Procedure: worker reference requirements-parts.md (Research; Candidates). The brief opens with the problem in one plain sentence, and asks for candidates simplest first, starting with "no added part". It passes the size ceilings, the part height on each side from the enclosure included, and each candidate is checked against them when it is proposed. The brief says: search broadly; do not narrow by one package or one filter too early; price and stock with every candidate, in the order of the user's `Suppliers:` line; a source for every fact; generic part numbers and keywords only to outside services.

**The research loop.** Research before part choice is a loop: research, report, the user reads, pivot or accept, repeat. Expect it to go round more than once. A pivot here is normal research and takes the light form (SKILL.md, "Pivots").

**Market scan.** For a board that will be sold, the scan and a cost target come before part research, in the form the user chose at setup: light (a cost target and a comparison table) or full (a research step of its own). "None" is recorded as a decision.

**Blocks researched apart.** Briefs for blocks researched in parallel carry the same stated assumptions, and each asks for the block's interface figures. A cross-block recheck follows before parts are chosen.

---

## ST3 Parts and datasheets

- **Entry:** a candidate part chosen for a block.
- **Ask:** `questions.md` Parts and derating: the user's derating policy (once, recorded); for a microcontroller, whether the user wants to assign its pins in the vendor's configuration tool, whose export is the highest-trust source for the pin table, asked before its pin table is written. Suppliers and preferred makers are not asked again: use the `Suppliers:` line in `design/status.md`.
- **Human decides:** a part that breaks a cost target or ceiling the user set; the batched row list (every "does not apply" or "not met" on a layout, grounding, protection or absolute-maximum row, asked while other work goes on); what to do about a delegated layout document that cannot be found. You choose the parts inside the requirements and ceilings, and report each with its cost. A material datasheet error (worker rule WR-22) you decide on the cautious reading and report with both readings; it goes to the user first only if the cautious reading breaks a requirement or a cost target. Log it with the MPN and revision so it is not asked again.
- **Entry rule for the schematic** (not a checkpoint: nothing stops for the user): a part enters the schematic when its DS- rows and its pin table exist. Rows may still be open.
- **Done, for each part:**
  - datasheet, revision and text extract in `datasheets/`; errata where the maker publishes them; every delegated document (evaluation board guide, layout application note, module placement guide) fetched or raised as a decision;
  - `parts.csv` row complete, including role and category. A category that belongs to a pack switches the pack on; say so in your next report;
  - `sections.csv` lists every section of the datasheet, the passes that claimed it, and the rows each took; no section unclaimed;
  - the passes done: three separate workers (logical, electrical, physical) for complex or sensitive parts, or one combined pass for simple parts, per the setting;
  - every page of the datasheet and its delegated documents rendered once by the fetch; after the merge, the pages behind figure and graph rows kept in `design/renders/`;
  - `compliance.csv` rows for every instruction and limit, including figure and graph rows read from the page renders;
  - the typical application and the evaluation board written down as a list of their parts and values. No schematic exists yet; each difference from the design gets its row and reason at ST5;
  - `pins.csv` for the part;
  - for every node shared by two blocks, one table of every part on it, with the voltage at normal, at surge and at each named single-fault case against each part's rating;
  - for every microcontroller, module and connector, and any part the user names: the pin check done by a second worker (what normally comes first; open rows are listed, never a lock).
- **Brief:** in this order:
  1. **Fetch.** One worker gets the datasheet, errata and the documents it delegates to, saves them, renders every page once, writes the `datasheets/README.md` lines and the revision in `parts.csv`, writes the section inventory, and notes any simulation model the maker publishes. Passes never fetch or render the main datasheet, so parallel passes never write the same file (`briefs.md`, Fetch). The sprint plan gives every datasheet it reads a fetch unit, including datasheets an adopted project already holds and documents a research unit saved. Before a pass brief goes out, check that the datasheet has its section inventory in `design/sections.csv` and its renders in `design/renders/`. If no fetch ran, the pass writes the renders and inventory into the shared folders, named in its allowed writes.
  2. **Passes.** Complex or sensitive parts (power, microcontroller, radio, interface ICs) and every part in a switched-on pack: three datasheet-pass workers, one per perspective, using the perspective briefs in `briefs.md`. Simple parts (passives, connectors, jellybean discretes): one combined pass with the three headings, the default; one worker may take several parts. For a datasheet too large for one worker to read well, split it by the section inventory: each pass reads the inventory and only the sections it claims, in full, from the renders. Say the expected size in the sprint plan.
  3. **Merge,** below.
  4. **Pin check.** For every microcontroller, module and connector, and any part the user names: a pin-check brief to a different worker from the one that wrote the pin table (`briefs.md`, Mode notes, Pin check). At ST3 it confirms number, name and functions; a row whose `used_function` is set or changed later, when the sheet is drawn, returns to unconfirmed until a second worker checks it (worker reference datasheets.md, Pin check). What it cannot confirm goes to the user as one batch at the schematic checkpoint.

  Procedure: worker reference datasheets.md, all sections, and the project's copy of the packs, `design/checklists/packs.md`, for the part's category. Each brief goes in its own file in `design/briefs/`.

What to watch for in the reports:

- sections with no rows, and why;
- rows needing a user decision;
- pins the pin check could not confirm;
- figures that could not be read. If no PDF route can render pages, tell the user: figure rows stay open;
- fetches a site refused, listed in one place in the report, with the sources tried;
- datasheet errors and inconsistencies: material ones are decisions for the user, the rest are findings;
- simulation models the fetch found, for the simulation step at ST5;
- choices the workers made, which you log.

When the passes are done, a worker merges rows that two passes both wrote into one row with both tags, never dropping either, and resolves every section flagged by `table_check.py sections` (worker reference datasheets.md, Merging passes).

**Datasheets read as parts are placed.** The user may choose this form at setup (the `datasheet reading` setting) in place of the up-front passes. Each part's datasheet is then read as the part is placed, and each value and connection cites its section. No pass documents are written. Say the risk when you offer it: an instruction outside the sections read can be missed. Under this form the fetch still runs first, the pin rows are still written as each part is placed, so the pin check runs, and the DS- rows for a part are written with its sheet. The entry rule above and the ST5 "Done" list then apply sheet by sheet. Recommend the blind review more strongly: it is the check for what was not read.

---

## ST4 Logical design

- **Entry:** requirements and candidate parts exist.
- **Ask:** blocks and interfaces as the user sees them; the sleep and wake strategy; what each indicator and button tells the user; the sheet style, before the logical design proposes any sheets (`questions.md`, Logical design); the gap between courtyards to allow in the area budget; the board's size and shape given at ST1 (asked now only if not given then), and the assembly sides (`questions.md`, Board definition, items 1 and 2), since the area budget and every stack-up price need them; the physical choices that shape parts, before the first sheet is drawn (`questions.md`, Physical and enclosure, the items marked ST4): connectors and their mating parts, how the board attaches, where power enters and whether a battery is on the board, LED sizes and colours and light pipes, buttons and caps, mounting holes and whether each joins a net, and which end faces the user.
- **Human decides:** the logical design, at its checkpoint; an area budget over its allowance (the courtyards and the gap leave less free area than the routing allowance the worker states with the figure), put as a decision with options and the fill figure of each (smaller packages, dropping unused not-fitted positions, edge pads).
- **Checkpoint:** the user agrees the block diagram, the states and the module definitions. Artefact: the area budget figure, made when the package policy is set: the courtyards plus the stated gap, against the free board area (outline less fixed parts, keep-outs, the antenna area and its clear space), with the routing allowance stated. With no board file yet, the worker makes the sum in a calculation script in `design/calcs/` (worker reference requirements-parts.md); once a board file with an outline exists, the `area_budget` aid of `board_check.py` makes it. It is a figure, with no fixed pass mark. Cost is reported here and does not hold the schematic unless the user says it does; the draft schematic starts right after (ST5).
- **Done:** "Logical design" in `design/requirements.md`: blocks, interfaces, power tree, states (start-up to shutdown, sleep, fault, removal), user-journey steps (unbox, plug in, power up, connect, use, fault, unplug, store) mapped to FR- IDs. The stage ends in the module definitions. Each module maps to one sub-sheet, or to one functional frame on a single sheet, as the sheet style on the `Habits:` line says:
  - `design/modules.md`: per module its purpose, edge nets, parts and open points, and the drawing order;
  - the tables the scripts read: `design/modules.csv` (one row per module, with its sheet or frame and its fixed designator block), `design/module-nets.csv` (the nets between modules), `design/rails.csv` (the declared rails) and `design/separate-nets.csv` (nets that must stay separate);
  - the `size` and `assembly_sides` rows of `design/board-definition.csv`, provisional under a decision if the enclosure is not known; `table_check.py boarddef --stage ST4` clean.
- **Drawing order,** given in `design/modules.md`: the top sheet first, so the sheet pins are fixed (on a single sheet, the frames are laid out first); then the power path, the safety path, the supplies, inputs, measurement, and user input and output; the processor last, so its pins are assigned once.
- **Brief:** build worker; procedure: worker reference requirements-parts.md (Logical design). Then a review worker with the full logical checklist (the project's `design/checklists/logical.md`). The brief says: derive the features a user needs, not only those listed (a pairing button was missed this way once); report non-obvious connections and their layout cost as decisions needed; you decide those inside the requirements and report them.

---

## ST5 Schematic (electrical design)

- **Entry:** the logical design agreed for the blocks in the sprint. The first build is a draft, started right after that checkpoint: each open point is drawn as a marked default the user can change on the drawing (worker rule WR-06), and validation units (passes, research, simulation) run beside it. A part may carry "to be chosen" sourcing fields only while a research unit is already reading its stock.
- **Ask:** `questions.md` Schematic, and Security and boot:
  - the feature list as it stands, shown before the first sheet is drawn, for the user to confirm;
  - the sheet style is already on the `Habits:` line (ST4). For a hierarchy, ask only how the nets between module boxes are joined, by wires or by labels; the main power path is drawn as wires with each net name visible;
  - the user's schematic drawing habits: rails, labels, wires, text and page balance. Record them on the `Schematic drawing habits:` line;
  - the user's default pull resistor value, and whether enable, shutdown and standby pins are driven by the controller with a resistor that holds a safe state before it runs, or tied. Record both on the `Habits:` line; they are the user's habits, never a skill default;
  - what testing the user plans (`questions.md`, Test points);
  - simulation: which modules, if any, the user declines, and controller in the loop where firmware closes a control loop (see below);
  - the hardware-set security and boot features found for this microcontroller: debug lock, readout protection, secure boot, one-time fuses, boot-mode pins;
  - whether any grounding or layout instruction in the carried rows needs its own net, a net tie, a sense connection or a footprint in the schematic (a worker proposes the list; you decide each and report it).
- **Human decides:** simulation declined for a module (only the user declines it); controller in the loop (it costs time); ordinary parts of a standard circuit left out, on the batched row list; the hardware-set security and boot choices, since they set what the product allows. Circuit trade-offs inside the requirements you decide and report, each shown with a drawing.
- **Done:**
  - schematic built; ERC 0 violations, or each one listed as an expected item; a waiver passes one build run only, and `fab.py` accepts only the expected items (worker reference schematic.md, ERC and netlist);
  - the netlist read back for every changed net, with its pins;
  - every part has a footprint and a 3D model (or a waiver) and four sourcing fields: manufacturer, part number, supplier, supplier part number, with its stock read. No board work starts on a part with no stock read. A part not in the KiCad libraries gets its symbol, footprint and 3D model made, or taken from the maker, and checked against the datasheet's drawing (worker reference schematic.md, Footprints and models);
  - for each carried grounding or layout row, a note whether the schematic must provide anything (its own net, a net tie, a sense connection, a footprint); if so, it is a schematic row too;
  - the typical-application list from ST3 compared with the schematic, each difference a row with a reason;
  - the scripted checks run, the whole standard set (worker reference schematic.md, Scripted checks; Done); every review-list item in `net-review.csv` closed with a written reason;
  - worst-case scripts in `design/calcs/` run for every threshold, divider, timing network and current limit. `design/calcs/` is the one calculations folder: generators and sheet comments read their values from it;
  - the user-journey walk-through done;
  - sheet comments on every sheet. This is the default, not an option: a very short theory of operation in plain English, a short paragraph for each important part of the circuit, and the thresholds that matter for testing with what to look at. The text is generated with the sheet from the same calculation that sets the values, holds no value that is not on the sheet or in a calculation, and is updated with every change;
  - the firmware instructions in `firmware/instructions.md` collected for every sheet drawn so far, starting with the first sheet. The file is public and cites no path inside a private folder;
  - the closing steps below, in their order.
- **Closing steps,** after the last sheet, in this order:
  1. **Basics review.** For each sheet, start a worker that did not draw it. It reads the sheet circuit by circuit. Each standard small circuit is compared with what a circuit of that kind ordinarily carries. Each ordinary part that is absent is added, or listed with the reason it is not needed, for the batched row list. It comes first because it may add parts. Procedure: worker reference review.md (Basics review).
  2. **Simulation** of the modules not yet simulated (see below).
  3. **Test sweep.** One sweep through every module lists what must be tested, how (the signal, what is applied, what is expected, from the sheet's testing notes), and which test pads, connector pins and isolation links that needs. Output: `design/test-sweep.md`. The pads and links it finds are then added to the schematic. No test access is drawn before the sweep. The sweep is a list; it runs no test.
  4. **Firmware page.** The schematic closes with a text sheet that lists all the work the hardware leaves to firmware, made from `firmware/instructions.md`. Procedure: worker reference firmware-instructions.md (Collecting; The firmware page). The skills list what firmware must do and write none.
  5. The user examines the schematic (ST6).
- **Brief:** build worker per module, with the DS- rows in scope quoted; procedure: worker reference schematic.md, all sections. Build work is serial, in the drawing order, and one build brief covers at most two sheets. A read-only job (a simulation that adds no model, a review) may run beside a build; the firmware collection runs after a sheet's build, never beside one. The brief sets the rail budget level above which a load is flagged. A multi-sheet build that fails is reported; it is never silently replaced by one flat sheet. For a hand-owned schematic, add worker reference adapting.md (Proposing an edit; Editing KiCad files safely). Remind the worker: designators shift when parts are added; render a whole sheet from a PDF, not a square thumbnail; do not rely on internal pulls a datasheet rules out; KiCad must be closed while regenerating, and a lock file stops the build; with backup commits on, commit before each build; a worker that leaves out an ordinary part of a standard circuit lists it for the batched row list.

**Simulation.** Simulation is a step of this stage, done module by module. It is not an install: `spice.py` loads the simulator library that ships inside KiCad. The procedure is the worker reference simulation.md; do not copy it into a brief. A module is simulated once its sheet is drawn, as a read-only job unless it adds a model (worker reference simulation.md), and the rest at closing step 2. It matters most for: converter loop stability where the datasheet leaves the compensation to the designer; an input filter in front of a converter; analog circuits with dynamic or frequency behaviour; timing networks. These fail in ways hand checks miss.

- On a new project, send one module to simulation first, to prove the set-up. Only then brief the others.
- Each power input needs a source model that behaves like the real source (ST1). An ideal source hides the faults the source causes.
- The brief starts from the module's edge-case list (`briefs.md`, Simulation).
- Where firmware closes a control loop, offer controller in the loop: the control rule runs beside the circuit model. Say what it costs in time and what it shows. The user chooses; record the answer as the `controller in the loop` setting.
- The user may decline simulation for a module. Log it in `design/decisions.md` as kind "not done", with the reason.

Say plainly what simulation can and cannot show:

- what it can show: how the circuit behaves (start-up, loop response, transients, filter response, timing), and whether the design understands the part as the datasheet describes it;
- what it cannot show: the board. Layout, grounding, parasitics and heat are not in the model, so a good simulation never closes a layout or grounding row;
- that a model is the maker's, at a version, and is only as good as the maker made it.

Models are committed in `sim/models/` and listed in `design/sim-models.csv`. Results go in `sim/<module>/results/`, with the model's name and version, and are reported as simulation results, never as a bench test.

---

## ST6 Schematic review

- **Entry:** ST5 done for the scope, or a block changed since the last review (the baseline is the commit recorded at that review).
- **Ask:** which review modes. Offer a blind review.
- **Human decides:** whether the loop is finished; a finding whose fix changes a requirement or breaks a cost target or ceiling. You decide the fix of every other finding and report it.
- **Checkpoint: the schematic checkpoint.** Report the counts from `table_check.py summary`:
  - FR- ticked with evidence; QC- with results;
  - datasheet rows by schematic result; layout rows "carried" with constraints;
  - sections with no rows; sections no pass claimed; extraction misses found so far;
  - parts with no checked pin table, by designator, and the pins the pin check could not confirm, as one batch for the user;
  - the parts on the `Unread parts:` line, by designator: going on with any of them is the user's recorded decision;
  - the parts check: stock and price checked on a stated date (a check, not a freeze; parts can still change);
  - the engineer's own read of each block (for example power stage, drivers, interfaces, protocols, filtering), recorded.

  The engineer decides whether to go on to the board.
- **Done:** review reports; `findings.csv` triaged; checklist results.
- **Brief:** review workers with the full logical and electrical checklists and the switched-on packs; procedure: worker reference review.md. Pin assignment is item one, for every part. Thermal review at rising ambient. The board is out of scope here, except that datasheet layout sections are read and their rows carried. The blind worker gets only the schematic files, netlist, BOM, datasheets and requirements (`briefs.md`, Blind review prompts).

---

## ST7 Board rules

- **Entry:** the schematic checkpoint, or the user goes on with items open (recorded).
- **Ask:** `questions.md` Board definition, items 3 to 10, as one batch with a proposed answer each (most are decided and reported, not asked); then `questions.md` Manufacturer: the board maker and service level (the `Board maker:` line; confirmed now where it was asked at ST1); the assembly service and its limits; thickness and copper weights; impedance control if a bus needs it; the clearance standard, if any (otherwise "own figure"); the user's own rule habits; and in the same batch the user's placement, converter and routing habits (`questions.md`, User's own habits), so every habit becomes a constraint before the floor plan. The stack-up is not asked by name: it is selected as below.
- **Human decides:** the board maker and service level; a stack-up, service or option that costs more than the maker's standard one; whether the constraints that rest on a reviewer's verdict alone are enough. The user sees verdicts, not the raw table. You decide the rest of the rules and report them.
- **Stack-up selection,** in this order:
  1. The rules worker states the selection criteria first: the maker's standard or cheapest stack-up for the layer count and thickness by default; a dearer one only for a stated need, such as an RF line width or a controlled impedance the standard one cannot give, each with its source.
  2. For each candidate it reads the price class, the fee and the effect on the assembly service from the maker's pages, for the board's size from `design/board-definition.csv` and the surface finish chosen there. A price not read is written "price not read", never "same price".
  3. Where the worker cannot drive the maker's interactive pages (stack-up options, price, impedance calculator), its report holds one exact request, and you send it to the user in a single message: which stack-ups to compare; for each, the fields to copy back or the page to save (price, layer thicknesses, materials, dielectric constants); and for each controlled line, one complete calculator input set in the calculator's own units (structure, with or without mask, signal and reference layers, target, gap) and the results to send back. If a worker in your tool can browse the pages, it does it and says so.
  4. Each page, price or calculator result is filed the same turn as a dated record (the user saves the file into the project at the path you give; a filing unit records it): `datasheets/<maker>_stackup_<code>_<date>.png` (or `.pdf`) and a `.txt` reading that names the stack-up, the line type, the gap, the tolerance and the units. `<maker>` is a short generic word the user chooses.
  5. The standard stack-up you choose and report, also when the worker could not drive the pages: the user is then asked only for the data in the one exact request (step 3), never for the choice. A dearer one goes to the user with the price difference read. Either way, log the choice at once with its cost.
  6. The choice is written to `design/stackup.csv` (the one stack-up record in force) and the controlled lines to `design/impedance.csv`. The board's stack-up, the rules and the order notes all read those two tables. The rules worker also writes a `check:stackup` constraint. Whenever `design/stackup.csv` exists, the `stackup` check of `board_check.py` compares the saved board with it: `build.py` runs it after the board stage and `fab.py` before any order file, and a difference stops either, with or without the constraint row.

  Before the calculator runs, a unit reads which nets need controlled impedance, and at what value, from the bus specification and the transceiver and radio documents. The calculator's line type must match the copper the board will have: a line with ground fill beside it is coplanar, and its gap to ground becomes a clearance rule.
- **Checkpoint:** reported before any placement, with these artefacts: the capability table and the constraint verdicts; the stack-up selection with its criteria and the prices read; `design/stackup.csv` and `design/impedance.csv` in force. The stack-up and impedance geometry are fixed here. A later change reopens the routing of every impedance net (widths, gaps, vias in the gap): put it to the user with that cost.
- **Done:**
  - `fab-capabilities.csv`, every value sourced (page and date, or "from the user"), including the assembler's limits (moisture level, reflow) and fees, and the assembly service's limits: the stack-ups and features it accepts (castellated holes, special stack-ups), its smallest single board, and whether a panel is needed and who makes it. A value that cannot be found is asked for, never filled from memory;
  - silkscreen rules set to the board maker's limits, before placement;
  - `constraints.csv` with every carried layout row, every design-intent rule (for example no vias on a bus), every user habit (placement, converter and routing habits included, asked in this stage's batch), a `check:stackup` constraint, and a default plane-link width rule (a minimum width for plane links: short tracks from a pad to its plane via). A habit the user gives later still becomes a constraint, and its row gets its sufficiency verdict from a review worker before the next checkpoint, with the baseline recorded again. Each constraint uses a `check:` or `dru:` enforcer wherever one fits; a `review:` enforcer alone carries a written reason why no script fits. Report plainly how many rest on a reviewer's verdict alone; the user decides whether that is enough;
  - rule file and project file generated from the tables;
  - a later rule change is a decision and a row change in the tables. One made in KiCad's Board Setup is read back with `project_settings.py --compare` and carried into its row;
  - rule severities start from the raised list in `project_settings.py` (checks such as dangling vias raised to errors); any lowering is a recorded decision;
  - the board definition rows due at the board rules filled (`design/board-definition.csv`): layers, thickness, copper weight, surface finish, what each layer is for, power widths (each a constraint), ground plan, via plan, quality class, copper fill;
  - `table_check.py fabcap constraints suppress boarddef --stage ST7` clean;
  - the constraint-sufficiency review done: for each carried row, whether its constraints together enforce the whole quoted text (whole, partial, no). Partial or no gets more constraints or a `review:` enforcer.
- **Brief:** research worker for the board maker's pages: the capability page for the exact layer count, copper weight and service, the stack-up options and their prices, and the board maker's export guide. The brief carries the selection criteria and the request form above as required parts. Build worker for the rules; review worker for sufficiency (`briefs.md`). Procedure: worker reference board.md (Rules; Stack-up and impedance; Constraints; Constraint sufficiency). Remind the worker: never tighter than capability, and compare each rule both ways; every clearance names its standard or says "own figure"; a placement preference stated at the schematic becomes a constraint.

---

## ST8 Physical definition

- **Entry:** ST7 under way or done.
- **Ask:** `questions.md` Physical and enclosure, the items left for ST8: the final outline, size, shape (corner radii, cut-outs, slots, edge features), orientation, thickness; the positions of the parts chosen at ST4 (connectors, LEDs, buttons, mounting holes); each measured figure with its reference point; keep-outs; the enclosure (drawing or 3D model) and the part height it allows on each side; antenna position; an outline file for the enclosure designer; the silkscreen plan; fiducials and tooling holes for machine assembly. The choices that shape parts were asked at ST4.
- **Human decides:** the physical figures the user gives (they are requirements); a trade that moves a user-facing part the user positioned. A choice the user raised, even as "perhaps", that you turn down (for example an edge connection style) goes back to the user here, with the reason and a sourced cost. Other physical choices you decide and report, each trade with its figures.
- **Checkpoint:** the physical definition agreed. If the enclosure is unknown, say the shape is provisional. Artefacts: the "Physical definition" section of `design/requirements.md` read back in one board frame; the area budget figure again (`area_budget`), per zone once zones exist; the antenna fit figures (the `contain` check on the maker's antenna copy, and the clear space against the maker's figure); the silkscreen plan.
- **Done:**
  - outline, holes, fixed parts and keep-outs in the board; decisions recorded;
  - the `outline`, `mounting_holes` and `heat` rows of `design/board-definition.csv` filled, and `table_check.py boarddef --stage ST8` clean (it also fails a board-only footprint joined to a net: that part goes into the schematic);
  - for a new board with no board generator yet, the project's board generator written (worker reference board.md, Board generator), unless the board is hand-owned;
  - the footprint for the way the board attaches (header, edge solder, castellated edge pads, mounting) designed now, not at routing;
  - fiducials and tooling holes placed as the assembler asks, if the board is machine-assembled;
  - the silkscreen plan agreed: connector labels; labels that name each LED's and button's function, never its colour; polarity and pin-1 marks; the revision mark; which designators are printed (at the board maker's minimum height; all of them on the fab layer for the assembly drawing); the back side (the licence line, checked against the repository's hardware licence files, logos, web address); the fonts; where the label row for fixed parts sits and how it aligns. Label spots for fixed parts are reserved at placement, and a label sweep after routing is planned; the `silk` check of `board_check.py` (which tests the label row) may be switched off until then by decision. For logos and decorative text, offer the user the editor first, with a read-back;
  - the outline exported as STEP or DXF for whoever designs the enclosure, if the user asked, and again whenever the outline or a user-facing part moves.
- **Brief:** build worker; procedure: worker reference board.md (Physical definition; Board generator for a new board). Remind the worker: a plain rectangle fits nothing; never give up an antenna keep-out without saying so.

---

## ST9 Placement and 3D sign-off

- **Entry:** ST8 agreed.
- **Ask:** nothing new about habits: placement and converter habits were asked at ST7 and are constraints already. Ask only what this stage needs: hand placement, and the floor plan.
- **Human decides:** the floor plan, before any part is placed; the 3D sign-off before routing; whether to place by hand; a whole-board freeze.
- **Floor plan first.** Placement starts with a floor plan, not with parts (worker reference board.md, Floor plan). A unit writes `design/floorplan.csv`: zones by function (for example power, interfaces, digital, radio), each long cross-board net planned as a channel with a layer, a path and a routing order, and the keep-outs. The channels' order, accepted with the floor plan, is the routing order of the long nets; nothing else sets it, and changing it is a change to the floor plan. The generator draws them on the review layers User.1 "Zones" and User.2 "Channels", never plotted, so they survive a rebuild. Show the user the zone map, the channels with their order, and the crossing table (crossings between zones, from the `floorplan` check of `board_check.py`). No placement unit starts without an accepted floor plan. Run the area budget again, per zone, before placement.
- **Escapes before their neighbours.** For each side of a fine-pitch part, its escape ring (the band in front of its pins kept free for the tracks and vias that lead out) is reserved and its exits counted (the `escape` check) before the parts beside it are placed. A side that needs more exits than it has is a placement fault, not a routing task.
- **Checkpoint: the 3D sign-off.** Not a parts-only picture. Artefacts:
  - the ratsnest coloured by net class, with the review layers shown;
  - the crossing table and the nets between each pair of zones, as `board_check.py floorplan` prints them (no script draws a picture of the crossings or a bundle view; a worker may draw one by hand as an aid, and says so);
  - the crossing count, the zone-membership count, the escape count per fine-pitch side, and the area budget figure per zone;
  - the open datasheet layout rows, each with the checkpoint at which it can first be judged (`table_check.py compliance --stage ST9`, from the enforcers of its constraints): rows judged by part positions get their board result here, and that command fails until each has one, or a "does not apply" or "not met" proposal on the batched row list; rows that need copper are listed for the routed-board checkpoint, and rows enforced by a reviewer's verdict for the board review. None is skipped. A block layout copied from an earlier board is checked against its datasheet: "unchanged from the earlier board" is not a pass, and a row not met on an earlier board is listed by name;
  - the 3D view: LEDs, buttons, antenna, connectors, headers, all parts with their 3D models, unrouted.

  At this checkpoint, offer hand placement (SKILL.md, "How changes are made"). A read-back unit always follows a hand edit, before any routing unit.
- **Done:** every part placed inside its zone; every 3D model present and checked for height and offset (or waived); courtyard DRC clean; placement constraints checked by `board_check.py`; each placement result written into the board-result column of its datasheet row.
- **Brief:** build worker; procedure: worker reference board.md (Floor plan; Constraints; Placement; Placement checkpoint; 3D sign-off). For a hand edit round, add worker reference adapting.md (A hand edit round). Ask for renders the user can look at. A picture is not a model check.

---

## ST10 Routing

- **Entry:** the 3D sign-off, and the read-back of any hand edit.
- **Ask:** nothing new about habits: routing habits were asked at ST7 and are constraints already. The order is not asked again: it is the default below, with the long nets in the channel order of the accepted floor plan, and the routing plan shows it. Say plainly which layers the router version on the `Router:` line routes.
- **The default order:**
  1. first, the fine-pitch escapes and the datasheet-drawn critical lines (nets whose geometry a datasheet or the user prescribes: an RF line with its match parts, a crystal pair, a symmetric bus pair, a converter's hot loop as fills), laid as fixed copper drawn to their datasheet geometry, or through the router's escape step where its version has one;
  2. then the long cross-board nets, power paths laid as tracks included, in the channels and the channel order of the floor plan, longest first within a channel. Nets with no-via or length rules come early and stay put;
  3. then the block-local nets.

  The guidelines, which "may be bent": widths sized for the load, per net class; buses with length matching and impedance where the speed needs it; one direction per outer layer; power on inner layers as planes; short inner-layer links only where they cut no island and narrow no current path, laid as fixed copper with a length cap (the `run:<mm>` key of the `plane_one_piece` check) or by the router where its version routes inner layers, else not used and reported as a bent guideline; no isolated copper islands; few vias, to the board maker's specification; return paths checked.
- **Human decides:** a bend of one of the user's own habits; whether to route by hand; a whole-board freeze after hand routing. Other bends you decide and report.
- **Routing plan.** Before the first routing unit, a worker writes the routing plan in its report, and you show it with the next report: the order as `pcblib.py route BOARD --plan` prints it (the queue, without routing), the datasheet-drawn nets and how each is laid, and the units. For a board with a fine-pitch part and controlled lines, routing is several units in order, each with its own budget: the fine-pitch escapes as fixed copper, the critical lines as fixed copper, then one routing run for the rest (the driver routes every open connection in one run, in the plan's order).
- **Stop rule.** A routing run that spends its rip-up budget (the run prints a warning), leaves the same part's pins open in two runs, or keeps ripping up over one area (the run's congestion line names it) is reporting a placement fault. Stop routing units and go back to placement (ST9) with the congestion summary in the report: where rip-ups and failed pads cluster, the reason for each failed pad where the router gives one, and the escape count per fine-pitch side. Use fast runs (a short `--budget` in seconds, with `--no-refine`) to test a placement, not to grind. Placement redone under this rule ends in a new 3D sign-off before routing starts again.
- **Checkpoint: the routed board,** before the board review. Artefacts: the DRC and unconnected counts, the routing report with the router version, the carried rows that can be judged on the copper with their board results (`table_check.py compliance --stage ST10` fails while one has none), and renders. Offer hand routing here (SKILL.md, "How changes are made"). A read-back unit always follows a hand edit, and the router then routes the rest around the user's copper.
- **Done:** DRC 0 violations and 0 unconnected, or each accepted by a decision in `design/drc-accepted.csv`; `board_check.py` passed; artefact scan clean or listed; known improvements listed. Never "done" with a list of improvements in hand. Builds in this stage name their stages; with no stages named, `build.py` skips the fab stage until the board checkpoint is recorded for the board as built (ST11).
- **Brief:** build worker; procedure: worker reference board.md (Routing; Planes and vias; Router; DRC and layout checks; Artefacts; Improvements before done). For a hand-owned board, add worker reference adapting.md (Routing a hand-placed board); a script-owned board placed in a hand-edit round is routed by the generator after its read-back. Remind the worker: two fill engines, so re-pour with the command-line tool; a failed plane drop is listed and fixed, never routed as track; report progress on long runs, and set the budget from past runs of the same kind.

Changes after the 3D sign-off are expected; the router makes re-routing fast. Record the lost sign-off and show the change at the routed-board checkpoint.

---

## ST11 Board review

- **Entry:** ST10 done, or anything changed after a board review.
- **Ask:** which review modes. Recommend the blind board review whenever the board has carried layout rows, or any part on the `Unread parts:` line: it is the only check for datasheet instructions the passes missed. The user may decline; if so, say once what is lost and record the decision. Also ask now whether to tidy the designators: a tidy is done before the review, so the review sees the board that is ordered.
- **Human decides:** declining the blind board review; a finding whose fix changes a requirement or breaks a cost target or ceiling. You decide the fix of every other finding and report it.
- **Checkpoint: the board checkpoint.**
  - DRC clean, or each item accepted in `design/drc-accepted.csv`;
  - every constraint enforced, or bent with a decision;
  - every carried layout row has a board result, written by the review into the board-result column of `design/compliance.csv`;
  - every review-enforced constraint has a per-row verdict in the board review report (`table_check.py constraints`), with measurements or coordinates from the board file as evidence;
  - every check done by hand, listed under "Not verified";
  - extraction misses from the blind review logged and turned into rows;
  - the parts on the `Unread parts:` line, by designator: going on with any of them is the user's recorded decision;
  - findings triaged.

  Never tell the user the board is done until the board review's findings are triaged. When the user agrees the board checkpoint, in the same turn run `board_check.py compare --hash BOARD` on the board the user agreed, and add the item `board checkpoint board:<hash>` with the date and the decision (DC-) to the `Checkpoints:` line of `design/status.md`, in place of any earlier board checkpoint item. The hash ties the checkpoint to that board: UUIDs, item order and zone fills do not count, any other change does. `fab.py` makes no order files while the item is missing, has no hash, or has a hash that is not the board's, and `build.py` with no stages named skips its fab stage then and says why. Any later change to the board needs the checkpoint again: the board review again, the user's agreement, and a new hash.
- **Done:** review reports; checklist results.
- **Brief:** the board gets its own reviewer. Review worker with the full board checklist and the switched-on packs, the datasheet layout pages, the rule file, DRC output, constraints and renders; procedure: worker reference review.md (Board review). Pin item one at board level: pads against the package drawing of the exact part ordered. Blind board review per `briefs.md`: it gets the datasheets, not the compliance table or the constraints.

---

## ST12 Fabrication files

- **Entry:** the board checkpoint, recorded for this board on the `Checkpoints:` line of `design/status.md` (`board checkpoint board:<hash>`, ST11). Never start a fab unit on your own before it, while a board review is running, or from a hand-edited board whose read-back is not done. `fab.py` stops in each of these cases. The board checkpoint can be passed by the user's decision (`--waive DC-nnn`): no item, an item with no hash, or a hash that is not the board's (the board changed since). `fab.py` prints the board's current hash for the record. A hand edit with no read-back (a script-owned board whose file hash differs from its record, or a generated board kept by hand) and a stack-up that differs from `design/stackup.csv` are never overridden: fix the cause. Fab files made earlier are rebuilt after every fix the review brings.
- **Ask:** `questions.md` Order: assembled by the board house or hand-built (asked earlier where it changes the design; confirmed here); the offered checks; order options. Designators are tidied before the board review (ST11), not here; a renumbering asked for now sends the board back through the board review.
- **Human decides:** order or not; any waiver; going on with a board out of sync with the schematic, always the user's own decision.
- **Checkpoint: parts check 2** (a check before ordering, not a freeze). Report:
  - stock and price read again for this order, with the date (`table_check.py parts --stage ST12` fails only a date older than 30 days; a date that is not today is reported with its age);
  - the capability table restated with its sources, and the stack-up in force from `design/stackup.csv` with its dated record, so the user can see they match the service ordered;
  - parts with no checked pin table, by designator;
  - the parts on the `Unread parts:` line, by designator: ordering with any of them is the user's recorded decision;
  - constraints with no board result;
  - open waivers;
  - if the shape is provisional: "ordering now risks paying twice";
  - the manufacturer checks manufacturability only. Pin assignment and circuit correctness are ours.
- **Done:** order files in the order folder (`order_folder` in `design/build.json`, inside the KiCad folder; set it to the board maker's short word once the maker is confirmed at ST7, else it is `fab`), with `ORDER_NOTES.md` and the assembly drawing written by `fab.py` from the board and the tables, never typed; BOM and placement files in the assembler's format and a neutral set; not-fitted and variant lists; consistency check; hand-assembly list if hand-built; files repeatable (built twice, same bytes); a release record (schematic PDF, assembly drawing, every FR- re-checked with its evidence, open waivers, what is not verified, the commit); an offer to tag the ordered commit.
- **Brief:** build worker; procedure: worker reference fabrication.md. An unclean check at export is a violation, and the export goes ahead only when its cause is fixed, with these exceptions (worker reference fabrication.md, Waivers). The user may waive the board checkpoint or the assembly drawing's designators, offered in the same message so one reply records it. A board out of sync with the schematic stops with a banner that lists every difference: show the user that full list, and go on only on the user's own decision passed as `--out-of-sync DC-nnn`; never decide it for the user. A DRC item is never waived for the whole run: each one the user accepts is a row of `design/drc-accepted.csv` under its decision. A script-owned board saved from the editor shows up in the ownership check; put the three choices to the user.

Stock problems found here can send work back into the ST1 to ST6 loop. That is normal.

---

## ST13 Repository and publication (optional)

- **Entry:** a commit (per the commit setting or the user's request), or a request to publish.
- **Ask:** `questions.md` Repository: licence (the user's choice); README images and text; public or private; before any remote is made, the repository name, the user's naming convention and the organisation or account it goes under; whether saved third-party PDFs are committed. Before publishing, check the licence of each simulation model in `sim/models/`; a model whose licence does not allow it is left out, with a note of where to get it.
- **Human decides:** everything that is published.
- **Checkpoint:** the confidentiality scan, shown only when it finds something.
- **Done:** README; licence files; release items checked; a fresh-context "clone, build, compare" review offered. With private folders, before publishing: a worker builds a copy of the tree without them and compares the outputs byte for byte, and checks that no public file cites a path inside them. Where unpushed history holds a private folder, a squash into one commit, with the step-by-step history kept on a local branch, is done only after the user agrees the method.
- **Brief:** build worker; procedure: worker reference repository.md. Review worker for the cold read. Never change the visibility of any other repository.

---

## Later stages (reserved)

Bring-up, firmware and test are not in this version. `firmware/instructions.md` holds the firmware instructions (what firmware must do: pins, drive strengths, start-up sequence, fuses), and `design/test-sweep.md` lists what must be tested. The skills write no firmware and run no test. Firmware pin definitions generated from `pins.csv` are reserved for the firmware stage.
