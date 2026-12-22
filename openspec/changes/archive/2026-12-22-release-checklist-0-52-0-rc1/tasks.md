## 1. docs/releases/0.52.0.md

- [x] 1.1 The first paragraph as the proposal says (the image rebuilt on Node 26, uv 0.13.15,
  mise 2026.12.5; installers unchanged, so 4.5 without them; 4.6 also the move from Node 22
  to 26), and the sentence on the release task completing the section removed. Check:
  `git diff v0.51.0 origin/main --stat -- docker/` matches what the paragraph says.
- [x] 1.2 `### What the tests cannot see` with the approved hand checks, and `### What covers
  the CHANGELOG's items` with every item of `## 0.52.0 (unreleased)` as it stands after 2.1,
  in its order and groups, each with its check by hand or "no check by hand" and its tests
  with their layers, taken from the item's archived change; the closing paragraph. Each
  top-level `- [ ]` item's first line names its check alone. Check: every quoted line is the
  code's (`grep` in `src/lado/`, `docker/`, `docs/install.md`), every named test file exists
  (`ls`), and the map has as many entries as the section has items.
- [x] 1.3 The checklist prints without a warning: a one-off, uncommitted call of
  `scripts/rc_check.py`'s `checklist` for `0.52.0rc1`, as
  `tests/test_rc_check.py::test_the_repositorys_own_checklists_have_no_warning` does it.
  Check: no line that does not start with `[ ] `; the command and its output in the build
  report.

## 2. CHANGELOG.md

- [x] 2.1 In `## 0.52.0 (unreleased)`: the three merged items with the proposal's texts, the
  two items moved to the end of Improved word for word, nothing else changed. Check:
  `git diff` touches only that section; `python3 scripts/release_notes.py v0.52.0rc1` (or
  the script's current form) prints it without an error.

## 3. .lado/sdlc.md and BACKLOG.md

- [x] 3.1 `.lado/sdlc.md`: the timeout trap names the P2 group "Tests time out when the
  machine is loaded". Check: `grep -n "P1" .lado/sdlc.md` finds no BACKLOG reference.
- [x] 3.2 `BACKLOG.md`: the two swallowed-message entries made one; the four new entries in
  their tiers by the file's header (Size, Why here, Wanted, Found). A commit of its own.
  Check: `grep -c test_the_loop_types_a_swallowed_message_again BACKLOG.md` names one entry.

## 4. Before the pull request

- [x] 4.1 `git fetch origin` and merge `origin/main` right before opening the pull request
  (LAD-394 #478 and LAD-418 #482 may have been merged); read the 0.52.0 section again by
  docs/release.md's rules 1-7 and add each new item to the checklist's map (1.2, 2.1 again
  for what changed). Check: every item of the section has an entry in the map.
  Done at `092bc6dc`: LAD-418 (#482) merged with no item (rule 6); LAD-394 (#478) merged
  with one Fixed item, one change and in its right group, so it stays as written; it is
  entry 11 of the map, with a hand check of its own from the human's Mac run.
- [x] 4.2 `make lint`; `openspec validate release-checklist-0-52-0-rc1 --strict`; the trial
  archive with `--skip-specs` in a copy of `openspec/` followed by
  `openspec validate --specs --strict`. All green; the numbers in the build report.
