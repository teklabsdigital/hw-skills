# Questions by stage

Read only the section for the stage at hand. The board-type switch table is at the end.

How to ask:

- Ask for facts only the user has (measurements, the enclosure, habits, the board maker, money) and the kinds of decision that go to the user first (SKILL.md, "Decide and report"). An open design point inside the requirements is not a question: decide it and report it.
- Open each question, and each proposed fix, with the problem in one plain sentence: what fails, for whom, why it matters. Then the proposal.
- Ask each stage's questions as one short batch, with a proposed answer for each, so a "yes" or "ok" is enough. An "ok" covers only the numbered items that had one proposed answer. An item marked "to confirm", or one with two options, stays open until the user answers it. Silence is never a yes.
- Search `design/decisions.md` and `design/status.md` before you ask. Do not ask what the user has already answered.
- Ask few questions. Put the ones that block work first, and say what you held back for later.
- Ask only what the stage needs. Environment questions are asked only for the areas the switches turned on.
- When the user states a preference, ask which default it replaces, and record it in `design/status.md`.
- Record every answer with its source (the user, the date) in the file the stage names. A "no" is recorded with its reason, so a reviewer can see it was considered.
- Read back dictated names and numbers before they go into a file.

---

## First session

**The opening.** The greeting in `process.md` ("The greeting"): what you do, the five steps, the folder the work goes in, and one open question. The folder is confirmed as `process.md` ("The folder") says; when the plan is written to a file, row 1 says "the project root", not the path. For a folder that holds a KiCad project, it ends with the "Existing project" text instead.

If the user's first message already says what they are building or changing, give the greeting without its question and go straight to the table. Do not ask again. Whatever the message left out (who uses it, sold or not) becomes a "to confirm" row.

**The reply.** One numbered table, filled from the answer and from what is in the folder. Propose; do not ask item by item. Plain names only; no IDs.

```
| #  | Item                          | Proposed                                   | Why |
|----|-------------------------------|--------------------------------------------|-----|
| 1  | Project folder                | <the folder's full path>; <empty, a KiCad project, or what it holds> | where this session is working; say if the board belongs elsewhere |
| 2  | Switching converter           | on                                         | <one line from the answer> |
| 3  | Radio                         | off                                        | <one line> |
| .. | (every switch that is on or uncertain, one row each, by its short name) |   |     |
| .. | All other switches            | off: <the remaining short names, in one line> | not mentioned |
| n  | Sold; region of use; market scan | <inferred, or "to confirm">; market scan <none, light or full> if sold | <one line> |
| .. | User interface                | <on the board, in an app, or both; or "to confirm"> | <one line> |
| .. | Suppliers; tool version rule  | to confirm: suppliers in order, preferred makers; tool versions at least 30 days old, pinned | your rule replaces the default |
| n+1| Stop and ask                  | I decide open design points inside the requirements and report each with its reason; I ask first only before a requirement change, a duty moved to firmware, an install, a deletion, a push, an order, a part that breaks your cost target or ceiling, a choice against an idea of yours, or closing a hard datasheet row (one batched list) | default |
| .. | Run                           | normal; or lean: one build worker at a time, filing and reviews gathered at each stage's end; cheaper, but findings surface later | default normal; offered again if you signal a limit |
| n+2| Model split                   | I coordinate; workers run on <the model set in this tool's worker wrapper, read from it>; <"same as mine: no saving" when it matches mine or none is set> | a cheaper worker model saves cost; your setting, changed in the wrapper |
| n+3| Report length                 | normal: brief, with depth on complex points | default |
| n+4| Assembly; package size        | all SMD; <hand or machine, inferred>; package size as a floor ("nothing below <size>"), a default <size>, and exceptions only by decision, each with its scope | <reason> |
| n+5| Datasheet passes; datasheet reading | three separate workers for complex or sensitive parts, one combined pass for simple parts; read up front (or as parts are placed: faster, but can miss an instruction outside the sections read) | default |
| n+6| Commits; backup commits       | offer a commit at sprint close (or: on request only; or when needed, local commits at clean points, never pushed); backup commits on: a commit before each build, never pushed; saved third-party PDFs <committed or not> | default |
| .. | Private folders               | to confirm: which folders never go public (for example the design records), and whether they are ignored or kept in a separate repository; settled before the first commit | the public build must not read them |
| .. | Log every prompt              | on: each question you ask and its answer goes in the decision log | default; it tracks decisions and helps improve the skills |
| n+7| Setup plan                    | private git repository, no remote, on the branch <proposal: the current branch of an existing repository>; project layout; tool check (KiCad, Python, C compiler, PDF route); the grid router at a recorded tag or commit: cloned and built here (needs your approval; the setup worker proposes the exact versions for one more ok), or your own checkout if you develop it (to confirm: where it is); copy the scripts into the project, so it builds without the skills installed, at a recorded version | |
| n+8| Existing project              | adopt it: inventory, state files, checks, ranked findings, a proposed first sprint; no redesign; its naming, layout and assistant file kept. If it has its own generator scripts: <keep them as the writers of their files, or treat the files as hand-owned> | only if one is in the folder |

Reply ok, or the numbers you want changed.
```

The switch rows use the exact short names in the switch table at the end; the scripts read those names. A "Fast digital" row states the bus speed or edge rate it was tested against, or asks for it. A "to confirm" row is not settled by "ok": ask for it by number.


Package size and form factor are settings, not rules: a size chosen for hand assembly on one board is not a rule for the next. Ask "ultra small, or larger for hand assembly? SMD, through-hole, or mixed?" only if the answer gives no hint; the default is all SMD.

---

## Problem and user story (ST1)

Ask these first, before any feature.

1. What problem does the product solve, and for whom?
2. One user story: who uses it, where, to do what, and what a good result looks like.

Test every feature against the story before it becomes a requirement. A feature the story does not need is put to the user, not added. A question the user asks is a question; it is not a requirement until the user says so.

## Environment (ST1)

Asked only for the areas switched on. Each item is answered, or recorded as "does not apply" with its source.

1. Every supply the board might see: nominal, lowest, highest, transients, reversed, hot-plugged. Ask about every system it could be plugged into (a 12 V design later needed 24 V once; ask early). For each external input, ask what surge or over-voltage it must survive, and on what basis: a named standard, a measured figure or the user's own figure.
2. How each power source really behaves: its limits, its impedance, and how it responds to load. The answer becomes the source model used before the input block is drawn or simulated.
3. Operating temperature range. Ask; never assume. It is a quality characteristic (QC-).
4. Storage and transport temperature.
5. Humidity, condensation, water and dust.
6. Vibration and shock.
7. Where it is used and by whom: indoors, outdoors, in a vehicle, on a bench. The region of use, recorded on the `Region of use:` line.
8. For high-impedance or outdoor circuits: coating and cleaning (decided at ST5 for those circuits, recorded at order).
9. Named standards for the environment, if the board is sold: fetched and cited by a research worker, never from memory.

## Misuse (ST1)

"What could a user do wrong?" Propose a list from the answer, for example: wrong supply, reversed supply, hot-plug, shorted output, wrong cable, plugged into the wrong port, user ESD, water. For each case, record the required behaviour. The part that gives the behaviour is filled in later.

Ask how protection ranks against cost for this product, and offer the most protective option first. Ask whether the product may ever draw power from something it supplies. Treat a protection trip as an emergency, not a normal state: ask what the user must see and do when one happens.

## Interfaces (ST1)

1. Each interface with its exact variant and speed. Ask the question that separates variants (for example "classic only, or the faster variant too?").
2. Protocols, profiles or apps it must work with.
3. Connectors and what mates with them.
4. Indicators and buttons: what each one tells the user or lets the user do. One indicator per user-visible function is a good starting proposal. Ask whether controls and display are on the board, in an app, or both; record it on the `User interface:` line.
5. Size and enclosure, if known. If not known, the board shape will be provisional. When a later change raises the power level, ask about the enclosure, the heat path and the mounting again.
6. Service life and duty cycle.

## Preferences (ST1, ST2)

1. Budget, and what drives cost for this user: layer count, assembly on one or both sides, assembled by the board house or hand-built, quantity. Ask; do not assume a cost sensitivity.
2. Suppliers and makers: which suppliers to use, in what order, and any preferred makers. Record the answer on the `Suppliers:` line. With no answer, the default is the best fit for the purpose, usually from a leading brand.
3. Part families or ecosystems the user knows well. Familiar is a preference, not a requirement.
4. Jellybean parts by default, except where a sensitive analog circuit needs care with noise and drift.
5. When a stated preference would change a default or the architecture, ask which default it replaces before acting on it.
6. For a board that will be sold: the market scan (none, light or full) and a cost target, before part research.

## Parts and derating (ST3)

1. The derating policy: margins for voltage, current, power and temperature. Ask once; record it. If the user has none, record "none" and the reviewer reports stress without a policy.
2. Approval for a part that breaks a cost target or ceiling the user set, with the cost effect stated. A dearer part inside them is chosen and its cost reported.
3. Temperature grade and automotive or industrial qualification, where the switches call for it.
4. Whether to fit alternates for parts with a single source or a short lifecycle.
5. For a microcontroller: does the user want to assign its pins in the vendor's configuration tool and hand over the export? That is the highest-trust source for the pin table, so ask before the pin table is written.

## Logical design (ST4)

1. Sheet style, asked before the logical design proposes any sheets. Propose a style sized to the design, by module and part count: one circuit sheet with functional frames for a simple board; a hierarchy for a large one (a top sheet of module boxes, one sub-sheet per module, the main power path drawn as wires with the net names visible). An adopted single-sheet project stays single-sheet unless the user asks. There is no skill default: it is the user's habit, recorded on the `Habits:` line.
2. The gap between courtyards to allow in the area budget. Report the budget as a figure with that gap and the routing allowance stated.
3. The package-size floor and default, if not settled at setup: the area budget runs when they are set.
4. The physical choices that shape parts: Physical and enclosure, the items marked ST4.

## Schematic (ST5)

1. The feature list as it stands. Show it before the first sheet is drawn and ask the user to confirm it.
2. Sheet style is already set (Logical design, above). For a hierarchy, ask how the nets other than the main power path are shown on the top sheet: as wires or as labels.
3. Drawing habits: how the user likes rails, labels, wires, text and page balance. Record them on the `Schematic drawing habits:` line.
4. The user's default pull resistor value, used unless a datasheet stipulates another or a worked reason needs a stiffer one; and whether enable, shutdown and standby pins are driven by the controller with a resistor that holds a safe state before it runs, or tied. Record both on the `Habits:` line. Neither has a skill default.
5. What testing is planned (see Test points).
6. Simulation. It is a step for each module and needs no install. Say which modules it matters most for (`stages.md`, ST5) and what it can and cannot show. The user may decline it for a module; that is logged as "not done" with the reason. Where firmware closes a control loop, offer controller in the loop, with what it costs in time.
7. Pin assignment in the vendor's configuration tool: asked at ST3 (Parts and derating), not here.
8. Sheet comments are on every sheet by default. Do not ask whether they are wanted; ask only about wording, if the user has a preference.
9. Whether any grounding or layout instruction in the datasheet rows needs something in the schematic: its own net, a net tie, a sense connection or a footprint. A worker proposes the list from the carried rows; you decide each and report it.
10. Pins a second worker could not confirm against their source: one batch, at the schematic checkpoint, each with the source page to look at.

## Security and boot (ST5)

A research worker first lists the hardware-set features of the chosen microcontroller from its reference manual. Then ask, for each one found:

1. Debug lock and readout protection: used or not.
2. Secure boot.
3. One-time fuses. Flag every irreversible step plainly.
4. Boot-mode and strapping pins: the required level at reset, and how it is set.

Firmware-side settings belong to the later firmware stage.

## Test points (ST1, confirmed at ST5)

At the start of the schematic stage, ask what testing the user plans: bench work, production test, programming. No test access is drawn before the test sweep. The sweep runs after the last module, writes `design/test-sweep.md`, and its pads and links are then added (`stages.md`, ST5).

1. For bench work: which rails, grounds, signals and clocks to probe. Propose: each supply rail, ground, reset, programming and debug pins, and the key signals of each block.
2. For production test and programming: the programming route and fixture, and the pads it needs.
3. Access in the enclosure, if there is one.

## Physical and enclosure (ST1 briefly; the items marked ST4 at the logical design; the rest at ST8)

The items marked ST4 shape the parts and the schematic, so they are asked before the first sheet is drawn. At ST8 only their positions are asked.

1. Outline, size, shape, orientation and thickness. The shape in full: corner radii, cut-outs, slots and edge features, and whether the outline comes from the enclosure drawing. A first size and shape are asked at ST1, so the stack-up can be priced at ST7 against the board's area; mark them provisional if the enclosure is not known yet.
2. The enclosure: drawing or 3D model, mounting holes, openings. If unknown, the shape is provisional. The maximum part height it allows on each side: record it, and pass it to every parts research brief as a ceiling.
3. Keep-outs: mechanical, antenna, under connectors.
4. (ST4) How the board attaches to what it mates with: a header, edge soldering, castellated edge pads, mounting. Its footprint is designed at the physical definition. Connectors and their mating parts; header types and pitches.
5. (ST4) Where power enters; battery on the board or external supply.
6. (ST4) LEDs: sizes and colours; light pipes. Positions at ST8.
7. (ST4) Buttons and button caps. Positions at ST8.
8. Antenna position, and its trade-offs with user-facing parts.
9. (ST4) Which end faces the user, and which parts must be visible or reachable from there.
10. Whether to check the fit against the enclosure's 3D model.
11. Whether whoever designs the enclosure wants the board outline and parts as a STEP or DXF file.
12. The silkscreen plan. Propose it whole: connector labels; labels that name each LED's and button's function, not its colour; polarity and pin-1 marks; the revision mark; which designators are printed (all of them stay on the fab layer for the assembly drawing); the back side (licence line, logos, web address); the fonts; where the label row for fixed parts sits and how it aligns. For logos and decorative text, offer the editor first: the user places them and a worker reads them back. A licence line the user dictates is read back against the repository's licence files.
13. For machine assembly: fiducials and tooling holes, as the assembler asks.
14. (ST4) Mounting holes: how many, where (positions at ST8), the screw size and the keep-out for its head, plated or not, and whether each joins a net (for example ground or chassis). A hole that joins a net comes from the schematic, as a mounting-hole symbol, so its connection is in the source of truth. A hole that joins nothing may be placed on the board directly, as a board-only footprint with no net. Both are allowed; record which.

Measured figures. For every position or size the user measures, ask what it is measured to (near edge, centre or far edge) and from which board edge. Write the figures verbatim in the "Physical definition" section of `design/requirements.md`, with one coordinate frame (origin, axis directions, viewing side), and say which readings are your own. A worker converts them to KiCad's frame in one place and reads them back. Never ask the user to measure again.

## Board definition (ST4 size and sides, ST7 the rest, ST8 the last three)

Asked when the board process starts, as one batch with a proposed answer for each. Items 1 and 2 come at the logical design (ST4), with the area budget, before any stack-up is priced; items 3 to 10 at the board rules (ST7); items 11 and 12, and the final outline, at the physical definition (ST8). Each answer is a row of `design/board-definition.csv` (worker reference project-files.md), and `table_check.py boarddef` checks the rows are there when due.

1. Size and shape, and the board's area: from the Physical and enclosure answers given at ST1; asked now only if not given then, and confirmed at ST8. Due before any stack-up is priced, since the area sets the price. Provisional is allowed under a decision.
2. Assembly sides: parts on one side or both. Both sides costs more at most assemblers and frees space; propose one side unless the area budget says otherwise.
3. Layer count, thickness and copper weight (the stack-up itself is then selected by cost, under Manufacturer).
4. Surface finish. Fine-pitch, leadless and ball-grid parts need a flat finish; propose the cheapest finish that suits the finest part, with the reason. Chosen here, not at order time.
5. What each copper layer is for: for example, inner layer 1 solid ground, signals on the outer layers, where power runs. Every controlled line has a solid reference beside it.
6. Power widths: for each rail in `design/rails.csv`, its peak current from the current budget per rail (LG-10), the allowed temperature rise, and the width that follows for the chosen copper weight, with the calculation saved in `design/calcs/`. Each width becomes a constraint.
7. Ground plan: one ground or several; where a connector shield or chassis ground joins; which grounds stay apart (`design/separate-nets.csv`).
8. Via plan: the standard via size; whether via-in-pad is allowed (a fee at most makers); vias tented or plugged.
9. Quality class: the IPC class (2 for most products, 3 for high reliability). Propose 2 and report it unless the use calls for 3.
10. Copper fill and stitching: spare copper on the outer layers filled with ground or left bare; the stitching via spacing; teardrops on or off.
11. Heat: which parts run hot, and the copper area or thermal vias each needs. Due at the physical definition (ST8), before placement.
12. Mounting holes: from Physical and enclosure, question 14. Due at the physical definition (ST8).

Most of these are design points inside the requirements: decide them and report them, with the reason. Ask the user only for facts the user has (sizes, the enclosure, the screws) and for a choice that costs more than the standard one.

## Manufacturer (ST7; items 1 and 2 at ST1 for machine assembly)

For a board assembled by machine, items 1 and 2 are asked with the requirements (ST1), so parts are chosen from what the assembly service can place. The answer is provisional until ST7 confirms it.

1. The board maker and service level (standard or a higher-capability option). Record them on the `Board maker:` line.
2. The assembly service, and its limits: moisture level, reflow profile, part classes, fees; the stack-ups and features it accepts (castellated holes, special stack-ups); its smallest single board; whether a panel is needed and who makes it.
3. Thickness and copper weights.
4. The stack-up is not asked by name. Propose the board maker's standard stack-up by default, and a dearer one only for a stated need, with the price read (`stages.md`, ST7, Stack-up selection). Where no worker can drive the maker's pages, send the one exact request from the worker's report in a single message.
5. Impedance control, if a bus needs it. A unit reads which nets need it from the bus and part documents first. When the user must run the board maker's calculator, give one complete input set per line, in the calculator's own units.
6. The clearance standard, if any. Otherwise the clearance is recorded as "own figure".
7. The user's own rule habits.

Every capability comes from the board maker's published pages, with the page and date. If a value cannot be found, ask the user for it.

## User's own habits (ST7, in the board rules batch)

Asked together, before the floor plan, so each habit is a constraint with its sufficiency verdict before any part is placed.

1. Placement: functional blocks; support parts at the pins they serve; anything the user always does.
2. Switching converters, before placement: how the user lays them out, for example copper fills joining high-current nodes, or the feedback sense taken through vias on another layer clear of the current loops. They become constraints beside the datasheet's layout rows.
3. Routing: the user's own routing habits, for example "no vias on the bus". For a habit about a bus, ask which nets it covers (the bus pair only, or the logic lines between the transceiver and the controller too), and whether vias are allowed as a fallback, by decision. The routing order is not asked: it is the floor plan's channel order, shown in the routing plan (`stages.md`, ST10).
4. Record each habit in `design/status.md`: converter copper on the `Habits:` line, placement and routing habits on the `User's own habits:` line. Each one the board must keep becomes a constraint. A habit that disagrees with a datasheet is put to the user as a numbered decision quoting both; the datasheet wins by default.

## Order (ST12)

1. Assembled by the board house or hand-built. Asked early where it changes the design; confirmed here.
2. Offered checks: open the Gerbers in a viewer; compare placement rotations in the manufacturer's preview; a fabrication and mechanical drawing. The user decides.
3. If the shape is provisional: "ordering now risks paying twice".
4. Order options: quantity, colour, stencil. The user's choice at order time, usually by price. The surface finish is not one of them: it is set in the board definition, and a change here is a change to `design/board-definition.csv`. Record the user's usual choices as defaults (for example, always order the paste stencil).
5. Whether to tag the commit that was ordered.
6. Designators are not tidied here. Whether to renumber them in board order is asked at the board review (ST11), so the review sees the names that are ordered; a renumbering asked for now sends the board back through the board review.

## Repository (ST13)

1. Licence: the user's choice. Do not pick one.
2. README: which images, what text.
3. Public or private. Before any remote is made: the repository name, the user's naming convention, and the organisation or account it goes under.
4. Whether saved third-party PDFs are committed (`Third-party PDFs committed:`), and whether each simulation model's licence allows it to be published.
5. Never change the visibility of any other repository.
6. The private folders were settled at setup (`Private folders:`). Before publishing, a worker builds a copy of the tree without them and compares the outputs (`stages.md`, ST13). The firmware instructions, `firmware/instructions.md`, are public.

---

## Board-type switches

Every check item exists for every board. Infer the switches from the first answer and show them in the first-session table with a one-line reason each. They also switch on by part choice: a part whose category in `parts.csv` belongs to a pack switches that pack on, and you say so in your next report. `table_check.py packs` flags a part whose pack is off.

This table says only which answer turns a switch on, and which packs that switch adds. It does not say what any check item means. Each checklist and pack item states its own switch in its own file: it applies always, always with more weight under a named switch, or only when a named switch is on. The pack codes in brackets are the hw-worker skill's; its packs reference lists them with the short switch names the items use.

| Short name | Switch: on when the answer or a part choice shows | Packs it adds | Also |
|---|---|---|---|
| Switching converter | Switching converter (buck, boost, inverting, charger) | the switching-converter checks (SC) | |
| Battery | Battery, or very low sleep current | the battery checks (GS-BAT), if the battery is rechargeable | |
| Rechargeable | Rechargeable battery or coin cell on the board | the battery checks (GS-BAT) | |
| Radio | Radio (module or chip-down) | the radio checks (RM) | |
| USB | USB (connector, role, power delivery) | the USB checks (GS-USB) | |
| Ethernet | Ethernet or an isolated interface | the Ethernet and isolated-interface checks (GS-ETH) | |
| Fast digital | Fast digital buses, tested against a figure: the bus speed or edge rate recorded with the switch | the fast-digital checks (GS-FAST) | |
| Analog | Analog signals measured on this board (ADC inputs, analog sensor outputs, references); not a sensor read over a digital bus | the precision-analog checks (GS-ANA) | |
| Motors | Motors, solenoids, relays, high current | the motor and inductive-load checks (GS-MOT) | |
| Mains | Mains, or above the safety extra-low voltage limit (the limit from the safety standard, fetched) | the mains and high-voltage checks (GS-MAINS) | recommend a qualified safety reviewer |
| Vehicle | Connects to a vehicle | the vehicle supply and bus checks (VB) | |
| Industrial | Industrial (24 V field I/O, long cables) | the industrial field I/O checks (GS-IND) | |
| Cables | Cables or connectors a user can touch or plug | none; checklist items only | |
| Multi-rail | More than one supply rail, or a multi-rail chip | the multi-rail power checks (GS-RAIL) | |
| Microcontroller | Microcontroller with strapping, boot or security features | the security and boot checks (GS-SEC) | |
| Sold | Sold, and where | none; checklist items only | ask again when the signs change |
| Enclosure | Enclosure, outdoors, humidity, dust or vibration | none; checklist items only | ask the environment questions in full; offer a 3D fit check against the enclosure model |

Items marked "always" apply to every board, whatever the switches: among them the assembly checks, the protection walk on every pin that leaves the board, the test points, and worst case by script.

When an answer fits two rows (for example a board on a 12 to 24 V supply with a field bus, not said to be in a vehicle), ask where it is used; until the answer comes, switch on both and say so.

A switch kept off on a stated condition records the condition. Test it again at every requirements change. When a decision adds a feature a switch covers, turn the switch and its pack on in the same turn, and say so. The short names are the exact names the scripts read; use them in the first-session table and the board profile.

Form factor (package size; SMD, through-hole or mixed) and hand or machine assembly are settings in the first-session table, not switches.

Board types the earlier board did not exercise (the GS- packs) take their content from the vendor's design guide and the named specification, fetched and read each time. Say so when one switches on.
