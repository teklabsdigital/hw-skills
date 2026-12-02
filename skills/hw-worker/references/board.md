# Board

Procedures for the physical design: board rules (ST7), physical definition (ST8), floor plan, placement and 3D sign-off (ST9) and routing (ST10). For a board the engineer placed or edited by hand, also read `references/adapting.md` (A hand edit round).

The schematic is the source of truth. A part or connection changes in the schematic first and is updated into the board. Hand tracks go only on existing nets. `fab.py` checks the two agree before any order file (BD-52; `references/fabrication.md`, Waivers).

The normal order is rules, then physical definition, then floor plan, then placement, then routing. Rules come before any placement, because the datasheet layout rows must be constraints before parts are put down. The floor plan comes before any part is placed, because the long nets need their channels before the blocks fill the board.

## Contents

Rules; Stack-up and impedance; Constraints; Constraint sufficiency; Physical definition; Board generator; Floor plan; Placement; Placement checkpoint; 3D sign-off; Routing; Planes and vias; Router; DRC and layout checks; Artefacts; Improvements before done.

## Rules

Start from `design/board-definition.csv` (`references/project-files.md`): the size, the assembly sides, the layers, the surface finish, what each layer is for, the power widths, the ground plan, the via plan, the quality class and the copper fill are decided there before any rule is written. A rule that needs an item not yet given is a gap to report, not a value to guess.

1. **Board maker's capabilities.** For the board maker and service level the user chose (the `Board maker:` line of `design/status.md`), fill `design/fab-capabilities.csv` from the maker's own published pages for the exact layer count, copper weight and service: multilayer limits are often finer. Track and space; drill and annular ring for vias and plated holes; via types; board thickness; copper weights; solder mask and silkscreen minimums; edge and slot clearances. Keep apart what the maker keeps apart: via hole to hole and pad hole to pad hole, outer and inner plated-hole clearance, SMD pad to pad, mask web and mask to copper. Record the assembly service and its limits: the stack-ups and features it accepts (castellated holes, special stack-ups), its smallest single board, whether a panel is needed and who makes it, moisture level, peak reflow, part classes and fees. Every value has its URL and the date read. If a value cannot be found, ask the user; never fill it from memory (an earlier board's plated-hole ring limit was written from memory and never checked). Where two of the maker's pages disagree, say so, design to the cautious figure, and get the answer on the quote.
2. **Export guide.** Fetch the board maker's guide for Gerber and drill export now, and save it in `datasheets/` with its README line. Export settings from memory stay "not verified" until the guide is cited (`references/fabrication.md`, Export).
3. **Rule values, both ways.** Compare every rule with the maker's limit both ways. A rule looser than the limit lets DRC pass copper the maker refuses; a rule coarser than needed wastes routing room. Set the default track and clearance at the finest value that costs no fee, keep supply and power nets at their own widths, and give vias a size per class. Note where the design uses a more generous value and why. Rules carried in from an adopted project or an earlier board are read again against today's pages.
4. **Footprints against the maker's limits.** Check every footprint against the capability table now: smallest SMD pad, hole sizes and their fee class, via-in-pad treatment. A maker's land pattern under a limit goes to the user now, not to the final review.
5. **Clearances.** Every clearance and creepage value names its standard (fetched and cited) or says "own figure". A user's "must be compliant" needs the standard named; until it is, the value is "own figure" and an open question.
6. **Generated files.** The rule file (`.kicad_dru`) and the project file (`.kicad_pro`) are written whole by `project_settings.py` from `design/fab-capabilities.csv` and `design/constraints.csv`, starting from `kicad_pro_defaults.json`. The project file also carries pre-defined track widths and via sizes (every class width, every width and via the board uses), a net class for every net group with its own width or clearance, assigned by name or pattern, and the class colours for the ratsnest, so a net picked in the editor gets its width and clearance. A setting changed in the KiCad editor is overwritten by the next build, so every setting the design depends on belongs in the tables.
7. **Classes, minimums and order.** KiCad uses a net class width only as the default for new tracks; DRC fails a thinner track only with a minimum-width rule, so every class whose width matters (impedance, supply, power) gets one. A custom rule at the maker's floor clearance overrides a class clearance, so class clearances are written as rules after the floor rules, the Default class included. KiCad applies the last matching rule of a kind, so an exception comes after its general rule: `project_settings.py` writes the design rules in the order of their rows in `design/constraints.csv`, so write an exception's row after the row it excepts. When the default track, clearance or via changes, list every class that inherits it and decide each one.
8. **Severities.** Start from the raised list in `project_settings.py`, where checks such as dangling vias and starved thermal connections are errors, not warnings. Lowering any severity, adding an exclusion or a rule exception is a decision (DC-). An exception is scoped to what it is for (named footprints, a named area, a named pair of nets), never a global lowering. `table_check.py suppress` reports any without a decision. A hand-owned project file left at KiCad's own board severities (an adopted project) is listed with the recommended values, not failed, until the board checkpoint (`--stage ST11`); put the choice to the user as `references/adapting.md` (Adopting an existing project, step 5) says.
9. **Constraints.** Write every carried DS- layout and grounding row into `design/constraints.csv` (Constraints, below) before reporting, with its `carried_to` filled in `design/compliance.csv`. A placement preference stated at the schematic (a part close to the one it serves) becomes a constraint now too.
10. **Checks.** Run `table_check.py fabcap`, `table_check.py constraints` and `table_check.py suppress`; give their output.
11. **Report** the capability table with its sources, the stack-up selection and the impedance record (below), the constraints by enforcer (how many by rule, by check, by a reviewer's verdict alone), and the constraint-sufficiency verdicts.

## Stack-up and impedance

The stack-up and the impedance geometry are fixed at the board-rules checkpoint, before routing. A later change reopens the routing of every controlled line (widths, gaps, vias in the gap), and the user hears that cost before it is made.

1. **Criteria first.** State the selection criteria before any option: the maker's standard or cheapest stack-up for the layer count first; a dearer one only for a stated need (a width a controlled line needs, an impedance the specification asks for). For each option give its price class, fee and effect on the assembly service, read from the maker's pages. A price not read is written "price not read", never "same price". Recommend the standard stack-up when it meets the criteria: the coordinator decides it and reports it with the read price, also when the maker's pages could not be driven (the user is then asked only for the data in the one exact request, item 4, never for the choice). Only a dearer stack-up is put to the user, with its cost.
2. **Which lines are controlled.** Read from the bus specification and the transceiver and radio documents which nets need controlled impedance, and at what value. A differential figure means something only for a pair routed coupled at the calculated spacing; if the pair will be routed as two single lines, say so and order no differential control. A spacing chosen by judgement is marked as such.
3. **The calculator's line type matches the copper.** A line with ground fill beside it is coplanar: enter its gap to ground in the calculator, then write that gap as a clearance rule between the line and ground copper, with the match network's own ground pads exempted by a rule scoped to them. Keep mil and mm side by side.
4. **Pages you cannot drive.** Some maker pages (stack-up options, prices, the impedance calculator) need interaction or load their tables by script, so a fetch reads nothing. If your tool can browse them, do it and say so. If not, hand the user one exact request in a single message: which stack-ups to compare, the settings to enter, and the fields to copy back (price, layer thicknesses, dielectric constants, and for each controlled line the calculator's inputs and results in its own units: structure, with or without mask, signal and reference layers, target, gap). Ask early for a saved paged PDF or a screenshot.
5. **File every record in the same turn.** Each stack-up page, price page or calculator result the user supplies or you read is saved as `datasheets/<maker>_stackup_<code>_<date>.<png or pdf>`, with a text reading beside it (`.txt`) that names the stack-up, the line type, the gap, the tolerance and the units, and a line in `datasheets/README.md` that marks it in force or superseded. `<maker>` is a short generic word the user chooses. Never act on a figure typed from a screenshot that was not saved.
6. **One record in force.** `design/stackup.csv` holds the stack-up in force and `design/impedance.csv` the controlled lines (templates in `references/project-files.md`), each row citing its saved record. Everything downstream reads them: the generator writes the board's stack-up from `design/stackup.csv`, each controlled line's width and gap rules are `dru:` constraints that cite its `design/impedance.csv` row, and `fab.py` writes the order notes from both. Three thicknesses stay apart: the thickness ordered, the maker's finished thickness with its tolerance, and the sum of the calculator's layers. The board's stack-up takes the calculator's layers and the ordered thickness.
7. **Drift.** Write a `check:stackup` constraint. Whenever `design/stackup.csv` exists, `board_check.py stackup` reads the saved board back against it (never the generator's own copy) and fails on a difference, with or without that row: in a run of every check, after the board stage of `build.py` (a difference stops the build), and in `fab.py` before any order file. When a stack-up, width or part is replaced, the choice is a decision logged at once with its cost; every file that holds the old figure is listed and fixed (order notes, calculator records, generator constants, the rule-file header, documents); the controlled copper is widened or moved; and the old records are marked superseded.

## Constraints

`design/constraints.csv` (template in `references/project-files.md`) holds every placement and routing constraint:

- every carried DS- layout and grounding row, as one or more constraints (`from` = the DS- ID);
- every design-intent rule the user or a decision set (for example no vias on a bus, a clearance class for battery-side nets);
- every user habit the board must keep, from both the `Habits:` and the `User's own habits:` lines of `design/status.md`;
- the floor plan, as `check:floorplan` constraints (Floor plan, below);
- a default minimum width for plane links (short tracks from a pad to its plane via), so thin links cannot slip through.

Net rules are set when the board starts, from `design/constraints.csv`, and the build writes them into the project and rule files. They are checked at every DRC and again by `fab.py` before any order file, where every row must hold (BD-53). To change a rule, change its row under a decision (a DC- ID in its `note`) and build again. If the engineer changes it in KiCad's Board Setup instead, read it back with `python3 hwskills/project_settings.py hardware/<name>.kicad_pro --compare`: it lists each difference in table terms with the row change that carries it in, and writes nothing. Carry each one into its row, then build again. A change left only in KiCad is undone by the next build and stops `fab.py`.

Each constraint has exactly one enforcer:

- `dru:<rule name>`: a rule in the generated rule file (clearance, width, length, matched length, via count on a net class or net);
- `check:<board_check sub-command> <CN- ID>`: a board check that can fail. Sub-commands: `distance`, `same_island`, `single_point`, `plane_one_piece` (option `neck:<mm>`: no neck narrower than that), `via_count` (with via position relative to the pad), `keepout`, `contain` (a part wholly inside a named area), `net_length`, `noisy_distance`, `decouple_per_pin`, `edge_distance` (by dielectric), `ref_plane`, `via_in_pad`, `artefacts`, `floorplan` (zone membership and crossings), `escape` (exits per fine-pitch side), `stackup`, `path_width` (a controlled line as a series path), `pad_snap`, `pad_join` (a pad joined solid to its fill), `silk` (the silkscreen plan as built), `fill_area` (each zone's poured area against the last build);
- `review:<checklist ID>`: a verdict the board reviewer must give for this constraint in every board review.

Use a `check:` or `dru:` enforcer wherever a sub-command or rule fits. Use `review:` alone only with a written reason in `note` why no script fits; the sufficiency reviewer checks that reason. If `board_check.py` is not yet in the project's `hwskills/` folder, still write the `check:` enforcer: the check is then done by hand and listed under "Not verified" until the script exists. None of this stops the work. The report says plainly how many constraints rest on a reviewer's verdict alone, and the user decides whether that is enough.

A no-via constraint says in its `note` whether vias are allowed as a fallback, and by which decision. Some come from a datasheet with no exception (an RF line, a crystal line); the user may waive others one net at a time. Without that, a net whose one-layer route fails is reported as failed, never routed with vias and only logged.

The aids `copper_area`, `loop_area`, `node_capacitance` and `area_budget` print numbers for a reviewer. They are never an enforcer on their own: a constraint that relies on one is enforced by `review:`, and the reviewer compares the number with the datasheet. `loop_area` names its method with every figure; quote that output, and compare before and after figures by the same method only.

Design intent must live in constraints, not only in how a generator happens to place and route. On an earlier board, "no vias on the bus", a battery-side minimum width and the converter keep-outs were router behaviour only; a hand edit or a fallback route would not have been caught.

## Constraint sufficiency

A review worker, not the worker who wrote the constraints, judges each carried row:

1. Read the row's quoted text, and the datasheet page it came from.
2. Read the constraints that carry it, with their enforcers.
3. Ask: if every one of these passes, is the whole quoted text met? Verdict: whole, partial or no, with the reason.
4. Watch for constraints that test something nearby instead of the instruction itself. A check that two pads share one copper area says nothing about how that area meets the rest of the board; a check of distance says nothing about which layer or side a part is on. "Within 3 mm" is a proxy for "as close as possible": state the number, its basis (the datasheet's layout example, the package size), and pair it with a `review:` verdict against the datasheet figure.
5. Partial or no: propose more constraints, preferring a `check:` or `dru:` enforcer; a `review:` enforcer only where no script fits, with the reason.
6. A `review:` enforcer with no written reason, where a sub-command could check the text, gets the verdict "partial".
7. Write the verdicts into the `sufficiency` column with your report ID.
8. Record the baseline: `python3 hwskills/table_check.py constraints --project <root> --record-review <your report ID>`. It writes `design/constraints-reviewed.csv` only when the check has no fails. From then on, a constraint whose kind, objects, limit or enforcer changes needs a DC- ID in its `note`, or it is listed, and fails from the board rules checkpoint (`--stage ST7`). A limit loosened after a check failed is exactly what this catches. The baseline is a plain file, so it works with no git.

The user sees the verdicts in plain English, not the raw table.

## Physical definition

From the user's answers (asked by the coordinator) put into the board:

- outline, size, thickness and orientation; which end faces the user;
- every measured figure from the "Physical definition" section of `design/requirements.md`: each with what it is measured to (near edge, centre or far edge) and from which board edge, in one frame (origin, axis directions, viewing side), converted to KiCad's frame in one place and read back. Never ask the user to measure again. A fixed part measured to its body edge is placed by its body edge (`place_by_edge()` in the generator);
- mounting holes (keep-out, plating, grounding), slots and cut-outs, edge keep-outs. A hole joined to a net (ground, chassis) comes from the schematic as a mounting-hole symbol; a hole joined to nothing may be placed on the board directly as a board-only footprint with no net. The `mounting_holes` row of `design/board-definition.csv` says which;
- the enclosure, from its drawing or 3D model; light pipes and button caps aligned with its features;
- fixed parts: connectors and their mating parts, headers and their pitch, where power enters, battery holders, LEDs and their sizes and colours, buttons;
- castellated edge pads, if any: hole size, ring, hole to hole and hole to corner from the maker's castellation page in the capability table; the outline through the hole centres; mask open on the strips; a copper-to-edge exception scoped to that footprint only; the fee from the quote; and a line in the order notes;
- the antenna (below);
- fiducials and tooling holes, if the board is machine-assembled, as the assembler's own pages ask (panel rails are FB-08);
- the silkscreen plan (below).

**The antenna.** The moment the user gives an area for an antenna, read the module's own placement guide (a delegated document; WR-17) or the maker's antenna drawing: the antenna's dimensions, its keep-out on every layer, and the clear space past the open end and inside a housing. Copy the maker's antenna in the maker's orientation, with the ground point where the guide shows it; mirroring it is a design change that needs evidence. Check by script, with a `check:contain` constraint, that the copy (feed and ground legs included) sits inside the area, and report the fit figures. A misfit, or a trade against buttons, LEDs or board size, goes to the user now, not at placement. For a chip-down radio where the maker gives only module guidance, apply it by analogy and say so.

**The silkscreen plan**, agreed with the user: connector labels; what each LED and button means, named by function, not colour; polarity and pin-1 marks; the revision mark; which designators are printed, at the maker's minimum height or above (all of them stay on the fab layer for the assembly drawing); what goes on the back (a licence line, logos, a web address); the fonts; and where the label row for fixed parts sits and how it aligns. A licence line names the licence the repository puts the hardware under: check it against the licence files now, and again before the order and publication. Set the silkscreen rules to the maker's limits before placement, reserve label spots for fixed parts at placement, and plan a label sweep after routing. A `check:silk` constraint tests the plan as built; it may be switched off until the sweep only by decision. For logos, artwork and decorative text, offer the user to place them in the editor and read them back, or ask before writing conversion code: the user's taste decides these.

**The area budget.** Run `board_check.py area_budget` now and again before placement, per zone once zones exist: it sums the courtyards, plus the gap between them the user chose (ask), against the free area (the outline less fixed parts, keep-outs, the antenna area and its clear space), with an estimate of the room routing needs (via sites, channels for no-via nets). Report the figure with the gap and the routing allowance it used. There is no fixed pass mark. A figure over the stated allowance goes to the user as a decision with options and their figures (smaller packages, dropping unused not-fitted positions, edge pads).

If the enclosure is unknown, the shape is provisional: say so in the report. Never give up a keep-out the datasheet or module guide asks for to fit something else without saying so; put the trade-off to the user as a decision (an earlier board gave up an antenna clear zone to fit LEDs and a button, and reported it only in passing).

If the user asked for it, export the outline, holes and part positions as STEP or DXF for whoever designs the enclosure, with `kicad-cli pcb export` (check its help in the installed version for the options). Export again whenever the outline or a user-facing part moves, and say so in the report.

Report with a rendered view (an aid, not a check), the antenna fit figures, the area budget and the silkscreen plan.

## Board generator

For a new board that will be script-owned, the first board build writes the project's board generator, `gen_pcb.py` in the project's own `scripts` folder, before placement. It builds on the skill's `pcblib.py`, imported from `hwskills/`, where that exists; if it is not there, say so and write only what the brief covers.

1. Inputs: the netlist from `build.py netlist`, `design/parts.csv`, `design/constraints.csv`, `design/floorplan.csv`, `design/stackup.csv` and the physical definition. Never the schematic generator's internals.
2. Stages that can run alone: rules and project file (through `project_settings.py`); outline, fixed parts and keep-outs; the review layers (`review_layers()`, from `design/floorplan.csv`); a park stage (`park()`) that puts every other part in rows beside the board, grouped by block, for the user to place by hand; placement (positions in one table in the script, by block); fixed copper (`fixed_copper()`, below); routing; re-pour and checks.
3. Every check that applies runs at every stage the board's state allows (containment, edge distance, keep-outs on every layer after placement and after routing), so a hand edit is caught at its first rebuild.
4. Repeatable: a seeded ID generator, so two builds give the same bytes; positions from millimetre tables rounded to the nearest nanometre (`references/tooling.md`, KiCad facts and Repeatability).
5. Design intent lives in `design/constraints.csv`, not only in the script (Constraints, above).
6. Record the board, rule file and project file in `design/ownership.csv` as script-owned, with `gen_pcb.py` as writer.
7. Verify: build twice and compare the bytes; DRC with re-pour; the board checks. Give the output.

A hand-owned board gets no generator unless the user asks for one in a sprint of its own (`references/adapting.md`).

## Floor plan

Placement starts with a floor plan, not with parts. On an earlier board, three placements by block alone put bus logic across the power path, and routing failed three times; the zoned placement routed in one unit.

1. **Zones.** Divide the board into zones by function (for example power, interfaces, digital, radio), each a named area. An antenna's keep-out and clear space take area from the zone beside it.
2. **Channels.** Plan each long cross-board net or group as a channel with a layer, a path and a routing order: buses and their logic lines to the controller, battery and supply paths laid as tracks, sense lines, indicator, debug and USB nets, the RF line.
3. **What the plan keeps.** Supplies cross zones by plane only. The reference plane under buses and RF lines stays unbroken. A crystal sits on the controller's side, away from the power zone. Where a part's datasheet says otherwise, the datasheet wins (WR-19).
4. **Pin groups.** Map each controller pin group to the zone it serves and count the crossings the pin order forces. If a swap would remove most of them, propose it as a schematic change before placement, keeping strap and special-function pins.
5. **Area per zone.** Run `board_check.py area_budget` per zone (Physical definition, The area budget).
6. **Write it down.** Write the zones, channels and keep-outs into `design/floorplan.csv` (template in `references/project-files.md`), and a `check:floorplan` constraint for it. `board_check.py floorplan` counts zone membership and the ratsnest crossings between zones and between classes against the plan. The target is zero crossings between power and signal.
7. **Show it.** The generator draws the plan on two review layers, User.1 "Zones" and User.2 "Channels", never plotted, so it survives every rebuild. The artefact for the user is the zone map, the channels with their order and the crossing table. A bundle view (zones as boxes, one line per zone pair with its net count) is optional: no script draws one, so draw it by hand as an aid only, and say so.

The coordinator reviews the floor plan with the user before any part is placed. No placement unit starts without an accepted floor plan.

## Placement

1. Start from the accepted floor plan. Place each block inside its zone and round the channels. Each block's parts sit together, in the order its datasheet's layout guidance gives.
2. **Fine-pitch parts and their escapes first.** For each side of a fine-pitch part, before the parts beside it are placed, reserve its escape ring (sized from the pitch, track, space and via rules) and count the pins that need an exit against the corridors and via sites the placement leaves. Check that series parts sit in the pins' order, and what sits between a pin and the part it goes to. A `check:escape` constraint gives the count per side (`board_check.py escape`). A side that needs more exits than it has is a placement fault, not a routing task: move parts now. Inner-layer links do not make an outer-layer via site.
3. For each switching converter, find the hot loop or loops in its datasheet first and place those parts first, as the datasheet shows them. Then the ground scheme the datasheet describes, then the sensitive nodes it names. The user's converter habits (for example fills joining high-current nodes, the feedback sense taken on another layer clear of the loops) are constraints too; where one differs from the datasheet, WR-20 applies.
4. **A copied layout is checked, never the target.** A block layout copied from an earlier board is checked against its datasheet, row by row. Figures "unchanged from the earlier board" are not a pass. A row found not met on an earlier board is carried to this board's checkpoint list by name.
5. Support parts sit at the pins they serve: decoupling at its supply pin, pulls at their pin, the crystal or oscillator and its capacitors as their datasheets say. Do not park pull resistors in a row away from their pins, unless the datasheet or the bus specification places them elsewhere (for example at one end of a bus).
6. Feedback networks and other sensitive nodes: place them as this part's datasheet says, every time (WR-19). There is no general rule here.
7. Apply every placement constraint and the user's placement habits. Reserve the label spots the silkscreen plan gives.
8. Every part has its 3D model, checked for height, offset and rotation against the part drawing (`model_checked` in `design/parts.csv`), or a waiver. A render is not a model check: check that the model file exists and its offset and rotation, in code.
9. Run courtyard DRC and `board_check.py` for the placement constraints, `floorplan`, `escape` and `contain` among them, and `area_budget`. Give the output.
10. Do not route.

## Placement checkpoint

The user signs off the placement at ST9, before routing. The artefact is not a parts-only picture; on an earlier board the user approved one and saw the crossings only after routing. It holds:

- the zone outlines and names and the channels, on the review layers in the board;
- the ratsnest coloured by net class, from the class colours in the project file;
- optional, drawn by hand as an aid and said so, since no script draws them: a review picture with only the airwires that leave a zone, each crossing between classes circled and numbered, and the bundle view;
- in the report summary: the crossing count and zone-membership count (`board_check.py floorplan`), the escape count per fine-pitch side (`board_check.py escape`) and the area budget figure;
- the list of open datasheet layout rows: every carried layout or grounding row with no board result, or not met, each with the checkpoint at which it can first be judged, set by the enforcers of its constraints (`table_check.py compliance --stage ST9` and `summary --stage ST9`). A row judged by part positions alone (`contain`, `distance`, `edge_distance`, `escape`, `floorplan`, `stackup`, `decouple_per_pin` without `direct:yes`) gets its board result here; `compliance --stage ST9` fails until it has one, or a "does not apply" or "not met" proposal goes on the batched row list. A row that needs copper (a rule-file rule or any other check) is listed for the routed-board checkpoint (`--stage ST10`), and a row with a `review:` enforcer for the board review (`--stage ST11`). None is skipped.

The user may place parts by hand here: `references/adapting.md` (A hand edit round).

## 3D sign-off

The engineer signs off the placement in 3D before routing.

- Render top, bottom and angled views with every model shown. Renders hide the models of not-fitted parts by default, so a "missing model" may be a not-fitted part: check models by file, not by picture.
- List the user-facing and mechanical parts with their positions: LEDs, buttons, antenna, connectors, headers, holes.
- Say what is provisional (shape, enclosure fit).
- A 3D render gives different bytes on every run: compare renders by eye (`references/tooling.md`, Repeatability).
- After sign-off, changes are still normal; a routing rebuild is cheap. Record a lost sign-off when placement changes.

## Routing

**The routing plan** comes first, as the ST10 artefact: the order, the datasheet-drawn nets, and the units, each unit with its own budget. For a board with a fine-pitch part and controlled lines, routing is several units: the escapes, the critical lines, then the long nets and the rest.

**Order.** One place sets it: the default below, with the long nets in the channel order of `design/floorplan.csv`, accepted with the floor plan at ST9. A change to the order is a change to the floor plan:

1. Reserve the fine-pitch escapes and the datasheet-drawn critical lines first: as fixed copper, or through the router's escape step where the router version in use has one, so later nets cannot wall them in.
2. Then the long cross-board nets, power paths laid as tracks included, longest first, along the channels the floor plan gave them. Nets with no-via or length rules come early and stay put.
3. Then the block-local nets.

The driver applies this order from the floor plan and the constraints. `pcblib.py route BOARD --plan` prints the queue it will route, group by group and net by net, without routing or writing anything: quote it in the routing plan. `pcblib.py route --order NET,NET` is an input, not a printout: it puts the named nets ahead of all others; use it only for nets the routing plan names, and say so. The old order, "power first; each block routed internally before blocks are joined", boxed the long nets in on an earlier board and is not used.

**Datasheet-drawn nets.** A few short nets have a geometry the datasheet or the user prescribes: an RF line with its match parts and tuning branches, a crystal pair, a symmetric bus pair, a converter's hot loop as fills. The routing plan names them. They are laid as fixed copper or zones drawn to that geometry and checked (`board_check.py path_width` for a controlled line, as a series path between named pads with each branch classed), and the router does the rest around them. The user's tuning branches are kept as drawn.

**Stop and go back to placement.** A routing run that hits its rip-up budget, that leaves the same part's pins open in two runs, or that keeps ripping up over one area is reporting a placement fault. Stop routing units. Report a congestion summary (where rip-ups and failed pads cluster, the reason for each failed pad where the router gives one, and the escape count) and send the work back to placement. Fast runs make this cheap: use them to test the placement, not to grind.

**Guidelines**, which "may be bent":

- the order above;
- widths sized for the load by a cited calculation method;
- analog and sensitive inputs, crystals and clocks as their datasheets say;
- buses with length matching and impedance control where the bus speed needs it, on the stack-up in force; a bus stub at a connector is judged by its length, not by matching;
- one direction per outer layer;
- planes on inner layers; short links on a plane layer only where they cut no island and narrow no current path (Planes and vias);
- no isolated copper islands;
- few vias, all to the manufacturer's specification;
- return paths checked: an unbroken reference under each fast signal, stitching where it changes layer.

Where you bend a guideline, say where and why in the report's Deviations section. Never let a bend break a constraint without a decision.

## Planes and vias

- Ground and supply planes on inner layers where the stack-up has them. Each plane in one piece, with no neck too narrow for its return or supply current (`board_check.py plane_one_piece`, with `neck:<mm>`).
- Converter grounding: build exactly what this part's datasheet and the documents it delegates to say. Converters differ widely here, even within one maker's family. Quote the instruction in the constraint. The datasheet decides, not habit (WR-20).
- Plane links: short, at least the default link width, vias placed relative to the pad as the datasheet and assembler allow. Vias may sit under parts unless a datasheet says otherwise.
- Via counts per pad where a datasheet asks (for example "at least two vias" for a bypass capacitor or protection part): a `via_count` constraint.
- Via in pad, tenting and plugging as the package drawing and assembler require (`via_in_pad`).
- Thermal vias under exposed pads as the datasheet asks. A pad the datasheet asks to join its fill in full contact is joined solid (`board_check.py pad_join`).
- Short inner-layer links on a plane layer are allowed where they make no island and narrow no current path. Lay them as fixed copper with a length cap, or let the router lay them where the router version in use supports inner-layer links. After routing, run `plane_one_piece` with `neck:<mm>` on each plane.
- A failed plane drop is never routed as track. The driver lists every plane drop it could not make; fix the drop, never accept the result. In an earlier project's own driver, a supply net routed as a long track after failed drops gave shorting items.
- Zones: island removal and pad connection set; a solid connection for named pads where a datasheet asks for full contact; holes cut from the outline, never a hole that crosses it; overlapping zones with distinct priorities. A fill hole that crosses the outline can pour almost nothing and still pass DRC, so after any placement or outline change `board_check.py fill_area` compares each zone's poured area with the last build and fails on a large drop.

## Router

The grid router is the standard method, and stays the main method after a hand edit. It makes re-routing after a change fast. It is a separate library, used at a recorded tag or commit (`references/tooling.md`, Router). `pcblib.py` is the glue between the board and the router.

- **Classes.** Each net class is routed at its own width, clearance and via size. A net never falls back to a thinner track in silence; where the router version in use cannot keep a class width, the net is reported as failed.
- **Pad centres.** Every track end that lies on a pad of its own net ends at the pad's anchor, on generator, read-back and hand copper alike, so tracks move with a part when the user moves it. Neighbouring pads join with a straight line, not a Z, unless a datasheet asks for a specific entry (a sense or Kelvin connection); make that a constraint. `board_check.py pad_snap` lists every run that ends inside a pad but off its anchor; an exception a rule forces (a keep-out, a length limit) goes on its named accepted list, which fails once the exception is no longer needed. Snapping can push a length-limited net over its rule: check the length afterwards.
- **Fixed copper.** The generator lays fixed copper (escape stubs and vias, a coupled pair, an RF chain, short inner-layer links, read-back hand copper) from a table, given relative to its part so it moves with the part (`fixed_copper()`). The router treats it as its own net's copper, and prune never cuts it.
- **Inner layers and escapes.** Where the router version in use routes more than two layers, it may lay short links on plane layers within their limits, and its escape step plans a fine-pitch side's exits before ordinary nets. Where it does not, the escapes and inner links are fixed copper.
- **Failures.** The run lists each pad it could not reach, with the router's reason where it gives one, and says when the rip-up budget ran out. Put both in the report; a cluster of them is a placement signal (Routing).
- Diagonal steps cost less than wrong-way steps, so 45-degree segments are preferred over dog-legs.
- Clearance classes (for example a wider clearance on the nets a constraint sets apart) are kept while those nets route.
- A refine pass lifts each net in turn, routes it again in several ways, and keeps the new route only if it has fewer vias or less track. Run it for a second quality pass instead of ripping everything up.
- A prune step removes dangling stubs and unused vias; it keeps vias that join zones or inner-layer copper.
- **Recording.** `pcblib.py route --record` records a run for the router's viewer. It is off by default; offer it on a failed run, or when the user asks for the replay.
- **After a hand edit.** The user's copper is read back as fixed copper; router copper the user did not touch stays as routed but may be ripped up; the router routes only what is still open, and never lays a construct twice. A whole-board freeze that stops the router is a decision with the user, never a default. The routing report says which state the generator is in: fixed tables, routed, or frozen.
- Long runs: set a time budget and report progress (`references/tooling.md`, Long runs).
- For a board the engineer placed by hand, see `references/adapting.md` (A hand edit round; Routing a hand-placed board).

## DRC and layout checks

1. Re-pour zones with `kicad-cli pcb drc --refill-zones --save-board`, never with the Python filler alone: the Python filler ignores the custom rules (`references/tooling.md`, Two fill engines). On a hand-owned board, do this on a copy.
2. Expected: 0 violations, 0 unconnected items, and no schematic parity items other than those listed in `design/status.md` with their decisions. A DRC item the user accepts is a row of `design/drc-accepted.csv`, named one by one (type, description, position, items, rule, net) with its decision. A new item still stops the build, an accepted item at a new place stops it, and an accepted item no longer reported is reported. A run-wide waiver by decision ID is not used for DRC items: neither `--waive` nor `--out-of-sync` passes one in `fab.py`. Parity items not listed as expected are a board out of sync with the schematic (`references/fabrication.md`, Waivers). (`pcblib.py drc --waive` and `route --waive` only let a working run end with exit 0; they accept nothing, and the item still stops `fab.py`.)
3. Run `board_check.py` for every `check:` constraint. Each prints pass or fail per CN-. Run the aids for the reviewer. If the script is not in `hwskills/`, check by hand from the board file, give the measurements or coordinates, and list each result under "Not verified".
4. Check the board is not empty and count unrouted nets.
5. Fill `board_result` in `design/compliance.csv` for each carried row whose constraints were all checked; rows with a `review:` enforcer wait for the board review.
6. A DRC figure in a report or a brief comes from a command-line run on the committed file, with its counts, never from the editor or memory.
7. During routing, name the build's stages (for example `build.py board`): with no stages named, `build.py` skips its fab stage until the board checkpoint is recorded for the board as built (`board checkpoint board:<hash>` on the `Checkpoints:` line of `design/status.md`, the hash from `board_check.py compare --hash BOARD`), and `fab.py` itself stops before it. Any later change to the board needs the checkpoint again.

## Artefacts

Measure the routed board for routing artefacts before anyone looks at it (`board_check artefacts`, and `pad_snap` for track ends off a pad's anchor):

- track width steps on power nets (a wide track that narrows and widens again);
- dog-legs and needless bends;
- odd joins between neighbouring pads (a Z where a straight line fits);
- track ends inside a pad but off its anchor;
- dangling track ends and unused vias;
- starved thermal connections;
- doubled stubs on one pad, and same-net copper laid twice.

Then render the board for the engineer. The render is an aid; the measurement is the check. On an earlier board only the human looked, and found width steps, dog-legs and an empty board in screenshots.

## Improvements before done

A clean DRC is not "done". Before you report done:

1. List every known defect and improvement: thin links, long nets with many vias, a bus with vias where it should have none, an unchecked datasheet row, a bent guideline that could be straightened.
2. Fix those the brief covers.
3. Hand the rest over in the report, each with its cost and benefit.
