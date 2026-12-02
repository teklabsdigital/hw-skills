# Repository checklist

The starting checklist for the project layout (ST0) and publication (ST13). The procedure is `references/repository.md`. The columns work as in the logical checklist (`references/checklist-logical.md`, How to use it). Switch names are in `references/packs.md` (Board-type switches).

Setup copies this file to `design/checklists/repository.md`, so `table_check.py checklists` counts its items with the others. Use the project's copy; it may have grown.

## Release items (PB-)

| ID | What to check | Authority | Stage | Script | Switch |
|---|---|---|---|---|---|
| PB-01 | Licences of copied library parts and 3D models allow publishing (each vendor's download terms) | vendor download terms, fetched | ST13 | none | always |
| PB-02 | Files readable by Windows users: line endings, path lengths, no names that differ only by case, no characters Windows forbids | user; platform rules | ST13 | none | always |
| PB-03 | Datasheet copyright note in `datasheets/README.md` | user | ST13 | none | always |
| PB-04 | Repository naming prefix asked | user | ST13 | none | always |
| PB-05 | Generated artefacts such as rule-check reports not committed | `.gitignore` | ST0, ST13 | `table_check.py writers` | always |
| PB-06 | Datasheets and text extracts kept; dead files removed; every committed file has a writer (a script, or hand-owned in the ownership record) | `design/ownership.csv` | ST13 | `table_check.py writers` | always |
| PB-07 | README: images asked for; lead with the real-board result when there is one; repository description and tags | user | ST13 | none | always |
| PB-08 | Confidentiality scan clean | `design/.private-terms`; scan rules | ST13 | `table_check.py scan` | always |
| PB-09 | Fresh-context "clone, build, compare" review offered | build output | ST13 | `build.py --twice` | always |
| PB-10 | No change to the visibility of any other repository | user | ST13 | none | always |
| PB-11 | Licence terms of every committed simulation model allow publishing; a model that does not is removed and named in `design/sim-models.csv` with its source | each maker's model licence, fetched | ST13 | none | always |
| PB-12 | Committed third-party documents (datasheets, application notes, standards) may be published; one that may not is removed and listed as "not committed" with its source and revision | each document's terms; user | ST13 | none | always |
| PB-13 | A licence line printed on the board names the licence the repository puts the hardware under; checked against the licence files when the silkscreen plan is agreed, before the order and before publication; a line the user dictates is read back against them | the repository's licence files; the user | ST8, ST12, ST13 | none | always |
| PB-14 | Stale-file audit before the first public push: every tracked file classed as current, kept as a record, orphaned or not redistributable; datasheets of parts no longer fitted, unused assets and stray build files removed with the user's yes; README pictures rendered from the current board; each live table checked against the current BOM and netlist | `design/ownership.csv`; the BOM and netlist; user | ST13 | `table_check.py writers`; `table_check.py stale` | always |
| PB-15 | Every published folder is named by a licence statement; every script with a licence header has that licence's text in the repository | the licence files; user | ST13 | none | always |
| PB-16 | Status words on generated pages and documents ("draft", review dates, counts, "old design") come from the current state and are re-checked before every build that publishes them; the page fit is checked before that build | the latest tool output (WR-15) | ST12, ST13 | none | always |
| PB-17 | Private folders: decided at setup, before the first commit, and kept out as decided; the public build reads none of them and no public file cites a path inside one; the firmware instructions are public in `firmware/instructions.md`; a copy of the tree without the private folders builds to byte-identical outputs | the `Private folders:` line of `design/status.md`; build output | ST0, ST13 | `build.py --twice` on the copy; `table_check.py scan` | always |
