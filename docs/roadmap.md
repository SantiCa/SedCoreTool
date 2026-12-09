# Roadmap

The current state, the next task cards and the decisions waiting for the maintainer. Working rules are in
[AGENTS.md](../AGENTS.md); the structure that the cards build is in [ARCHITECTURE.md](ARCHITECTURE.md); commands
are in [DEVELOPMENT.md](DEVELOPMENT.md). Later milestones and ideas: [roadmap-future.md](roadmap-future.md).
Finished tasks: [roadmap-history.md](roadmap-history.md).

**How to use it.** Read *Status and handoff*. Do the first step listed there. A task is described by a card
([format and roles: AGENTS.md §6](../AGENTS.md#6-working-on-a-task)); carry out one card at a time, in order, and
only when the maintainer has authorised it. When you stop, update the status block so that a new session can
continue from this file alone. When a card is done, link its changelog entry, move its long record to the history
file and leave one line here.

## Status and handoff

Updated 30 November 2026. Rules for this block: [AGENTS.md §1 step 8](../AGENTS.md#1-every-session-in-this-order) (about 30 lines, rewritten,
not appended). Earlier status records, check logs and audit texts: [roadmap-history.md § Status log](roadmap-history.md#status-log-until-21-november-2026).

- **Branch:** `work/2026-11-13` (pushed); `master` (V0.154, `1db156a`) is contained in it.
- **Versions:** V0.154 (27 Nov 2026) on `master` as `1db156a`, no tag or Release. V0.153 (`ba98eb1`) has tag and Release; V0.84 and V0.48
  remain. V0.155 waits for more cards (maintainer, 27 Nov 2026); it also carries the fix of the broken V0.154 offline file (`2170fec`).
- **Slice (a) of M8.5 complete on the branch:** M8.5.8a-o, h2, i2 and p1-p4 done (cards and *As built* below); decisions Z1-Z18 and
  P1-P23 approved. Every card checked on Windows (`npm test` 876, pytest 1,752/9 skipped at the last cards, typecheck, ruff, desktop e2e
  engine off and on). Rule of 28 Nov 2026: Python may improve on the JavaScript (AGENTS §4 "Migrating a method to Python").
- **GitHub:** `7843a47` (M8.5.8p3): `tests` and *Desktop builds* green on Windows, macOS and Linux. Runs show "cancelled" when a newer
  push arrives while the macOS runners are still queued (about 10 min); that is not a failure.
- **Milestone gate M8.5.9 met (30 Nov 2026)** on `be9c3db`: `tests` and *Desktop builds* green on Windows, macOS and Linux.
- **Next:** slice (d): decisions **W1-W26** approved (30 Nov 2026); cards M8.5.9a-M8.5.15 in order, **M8.5.9a** first (most capable, medium).
- **Checks due:** none.
- **Found, not done:** **Q17** (spurious BUSY notices), **Q19** (intermittent macOS "window: labels"), council audit of 28 Nov 2026
  **Q24-Q29** (Q24 has "Also" items from M8.5.8l and n).
- **Decisions waiting for the maintainer:** promote or remove the flags marked so in the [flag table](#flags); `Q5` part 3 only if a save
  benchmark shows a slow save.
- **Open pull requests (Dependabot, against `master`, not merged):** #26 Electron 45.2.2 → 45.3.4, #24 `softprops/action-gh-release` 2 → 3.
  They wait for the maintainer (AGENTS §5.1).
- **Standing reminders:** remind the maintainer to run the release-gate tests (the [release checklist](#release-checklist)) when an M8
  milestone finishes and before any flag is switched on by default or a version with the engine is announced. Libraries that make the
  program faster or more stable may be added (16 Nov 2026), each with its capability, smallest alternative and cost (AGENTS §3.9).

## How work is accepted

Adopted on 12 November 2026 when the maintainer asked for this restructuring; it replaces the earlier rule that
every platform and performance gate had to pass before the next task could start.

| Level | Needed for | What must be true |
|---|---|---|
| **Development gate** | Starting the next card | The card's "Done when" holds; its tests and the session checks pass on the maintainer's Windows workstation; anything unfinished is behind a flag that is off by default; evidence states what was not measured. |
| **Milestone gate** (added 14 November 2026) | Starting the next milestone or M8.5 slice; integrating a version into `master` | On one commit of the work branch: the `tests` and *Desktop builds* workflows (both run on every push of a `work/**` branch) pass on Windows, macOS (Apple Silicon runner) and Linux, including `tests/e2e/desktop.mjs` with the engine experiment on and off and the package check ([how: DEVELOPMENT §8](DEVELOPMENT.md#8-versions-ci-and-releases)). Each failure is fixed, or recorded with its message and a decision of the maintainer. It is the last card of every milestone. |
| **Release gate** | Switching a flag on by default, or publishing a version to users | Everything in the [release checklist](#release-checklist): all supported platforms, clean machines, and the numerical, timing, memory and recovery gates of [contract §7](roadmap-engine-contract.md#7-predeclared-verification-and-performance-gates). |

Never report the release gate as met from development or milestone evidence. A failed gate is recorded with its
measurement; it is not hidden, and limits are not relaxed to pass it.

### Flags

Every experimental switch, with the decision it is waiting for ([policy: ARCHITECTURE §5.3](ARCHITECTURE.md#53-add-promote-or-remove-an-experimental-flag)).

| Flag | Owner | How it is switched | Default | Waiting for |
|---|---|---|---|---|
| Engine experiment | M8 | environment variable `SEDCORETOOL_ENGINE_EXPERIMENT=1` | off | Removed at M8.6 after the release gate |
| NumPy multi-row counting in the Python API | M3.1.5 / M3.1.6 / M8.3.3 | environment variable `SEDCORETOOL_EXPERIMENTAL_COUNTS=1` | no effect: the multi-row kernel is the only implementation since M8.3.3 | Maintainer: remove the variable and its tests/benchmark in a cleanup |
| Navigation preview rollback | M2.2.4 | session control in the Sections panel | preview on | Maintainer: remove the rollback control, or keep it until more memory evidence exists |
| Tiled sections | M8.4.15 | environment variable `SEDCORETOOL_TILED_SECTIONS=1`, with the engine experiment | off | The release gate (milestone gate of part C met; kept off until then, decided by the maintainer on 21 Nov 2026) |
| Visible-row table rendering | M2.1.3 | session-only checkbox in the Data table (turns it off for the session) | **on** (since 16 Nov 2026) | Release gate before publishing; then the maintainer decides whether to remove the checkbox and the native path |
| Desktop operating diagnostics | M1.2.3 | opt-in control in the desktop program | off | Removed after the hang diagnosis of M1.2.2 is accepted |

## Scope of version 1.0

Decided by the maintainer on 13 November 2026.

- **In:** M8 complete (one scientific engine; desktop packages for Windows, macOS and Linux passing the release
  gate); **advanced statistics (M6.1–M6.6)** and **radiographs (M7.1–M7.4)**, both built on the engine and its
  image/data services (so after M8.4 parts A, C and B); M5.1 compatibility and reproducibility; M5.2 scientific validation and
  documentation, including a comparison with expert estimates on real cores; software paper and archived release (DOI).
- **Also in (decided 14 November 2026):** individual images of several gigabytes (M2.3.1–M2.3.5), delivered as part C of M8.4.
- **Not required:** optional acceleration (M4), a new interface shell (M9).
- **Consequence for the order:** after M8.6 the next milestones are M6 and M7, in that order unless the
  maintainer changes it; their cards are written by a design session when M8.4 has passed its milestone gate,
  because they use the engine's image and data services.

## Active priority: desktop and one scientific engine

Direction approved by the maintainer on 12 November 2026; the design, its rules and the recorded decisions are in
[ARCHITECTURE.md](ARCHITECTURE.md). In one sentence: every scientific method is implemented once in Python and
runs in a local engine process; the Electron/JavaScript interface requests and shows results; the Python API and
command line call the same code directly.

| Order | Milestone | State |
|---|---|---|
| 1 | M8.1 Inventory and engine contract | done ([V0.141](../CHANGELOG.md#v0141--2026-11-12)) |
| 2 | M8.2 Engine process, bundled runtime, packaging | done at the development gate; milestone gate in card M8.3.9; release items in the checklist |
| 3 | **M8.3 First scientific slice: section intervals** | **done; milestone gate M8.3.9 passed (14 Nov 2026)** |
| 4 | M8.4 Engine-resident section data and fast analysis | part A done up to M8.4.5 (M8.4.7, M8.4.8 left); then part C (tiles, option A of 15 Nov 2026); then part B |
| 5 | M8.5 Remaining methods, one slice at a time | first cards written by A1 (22 Nov 2026); decisions Y1-Y11 waiting |
| 6 | M8.6 Release gate, default-on, duplicate JavaScript science removed, HTML version frozen | idem |
| 7 | Statistics (M6) and radiographs (M7), both **required for 1.0**; then validation and publication | [roadmap-future.md](roadmap-future.md) |
| 8 | Conditional: acceleration (M4), interface shell (M9) | [roadmap-future.md](roadmap-future.md) |

### Cross-cutting objective: modularity and reviewability

Requested by the maintainer on 12 November 2026: the program must be modular, easy to understand and easy to
edit, so that a change needs little reading and few review rounds. It is applied through the layer rules of
[ARCHITECTURE §3](ARCHITECTURE.md#3-layers-and-dependency-rules), the recipe for moving a workflow out of
`app.js` (§5.2) and the "Read first / Change / Do not touch" fields of every card. It does not start a
whole-program refactor: each M8 slice moves the workflow it touches.

## M8 - Desktop simplification and a single scientific engine

- [x] **M8.1 - Engine inventory and migration contract.** [V0.141](../CHANGELOG.md#v0141--2026-11-12) ·
      [contract](roadmap-engine-contract.md) · [record](roadmap-history.md#m8---completed-engine-migration-tasks)
- [x] **M8.2 - Local engine process and reproducible packaging** (development gate, Windows).
  - [x] M8.2.1 Process and transport — [V0.142](../CHANGELOG.md#v0142--2026-11-12)
  - [x] M8.2.2 Bundled runtime — [V0.143](../CHANGELOG.md#v0143--2026-11-12)
  - [x] M8.2.3 Windows packaging and lifecycle — [V0.149](../CHANGELOG.md#v0149--2026-11-13), [record](roadmap-history.md#m823---packaging-and-lifecycle-acceptance-windows)
  - [x] M8.2.4 Follow-up of 12 November 2026 — [V0.149](../CHANGELOG.md#v0149--2026-11-13), [record](roadmap-history.md#m824---follow-up-of-the-windows-acceptance)
  - Numbers to remember (Windows 11, Ryzen 7 7700X): window visible 0.45 s; engine ready 0.7–0.8 s with the
    verification record, 1.5–2.0 s with a full verification, 3.7–3.9 s on the first launch after extracting the
    ZIP; forced stop 5 ms; idle process tree 5 processes, about 310–410 MiB summed working set.

### Release checklist

What the development gate does **not** cover. All of it must hold before M8.6 switches the engine on by default
or a version with the engine is published. Tick an item only with recorded evidence.

- [ ] macOS (Intel, Apple Silicon, universal disk image) and Linux (AppImage, DEB): runtime preparation, native
      smoke check, packaged start-up and close. The milestone gates cover runtime preparation, the desktop end-to-end
      test from source and packaging on the Apple Silicon and Linux x64 runners; still needed for the release gate:
      launching the packaged program (not only building it) on each system, and an Intel Mac (GitHub's Intel macOS
      runners are being retired; check what is offered before relying on them).
- [ ] `tools/release.sh` cannot run as it is: it looks for `const DELIVERY` at the start of a line and the code says `export const DELIVERY`, so it stops with
      "DELIVERY not found" (found on 16 November 2026; it fails before doing anything). It also calls `python3`, which this Windows computer does not have. Fix and try it
      when the owner decides the first tagged release; it was not changed now because it cannot be tried without pushing a tag.
- [ ] Clean Windows machine (no Python, no Node) and at least one other antivirus configuration.
- [ ] First launch with a cold disk cache (after a reboot) against the 5 s engine-ready gate. Measured so far:
      3.7–3.9 s right after extraction; 11–25 s before the runtime was pruned. Measure once after the next reboot
      with `tools/measure_packaged_startup.mjs <exe> --runs 1`.
- [ ] Whole-process memory, timing, responsiveness, cancellation and recovery gates of contract §7 on the first
      scientific slice. Measured in card M8.3.8 on Windows: responsiveness, cancellation and recovery pass; **matched
      timing fails** and the memory peak was not evaluated. Measured again in card M8.4.1 and after each M8.4 card.
- [ ] Engine start-up with all CPUs saturated: runtime verification took 16 s median before pruning and the
      verification record; repeat `tools/measure_engine_lifecycle.mjs --load 16`.
- [ ] Installer and portable sizes recorded for every platform.
- [ ] Deadlines of the mask-store operations (`STORE_DEADLINES_MS`, card M8.4.34; 30-300 s, chosen with a margin, not measured): measure
      `mask.commit`, `mask.copy`, `mask.retain` and `mask.derived.put` of a 10 % `rgb8g` section on a slow disk (USB or network folder) and
      keep each deadline above the measured time with a stated margin (approved as built on 20 Nov 2026, on condition of this measurement).
- [ ] Interactive targets of contract §7 (part C) on macOS and Linux hardware and on a computer with 16 GiB of memory; the targets are
      decided on the primary reference host only, and shared CI runners cannot measure them reliably.

### M8.3 - First scientific slice: section intervals

**Outcome.** With the experiment on, the interval percentages, per-class percentages, BI and ii of a section are
computed by the engine method `section.intervals/1` and shown by the existing interface; with it off, nothing
changes. Inputs and results are defined in [contract §4–§5](roadmap-engine-contract.md#4-scientific-input-contract-sectionintervals1);
the path of a request is [ARCHITECTURE §4](ARCHITECTURE.md#4-path-of-one-scientific-request-built-in-m83).
Cards are done in order. Each one claims the development gate only.

- [x] **M8.3.1 - Move the section analysis out of `app.js`** (done 12 Nov 2026; record: [history](roadmap-history.md#m831---move-the-section-analysis-out-of-appjs)).

- [x] **M8.3.2 - Reference fixtures for `section.intervals/1`** (done 13 Nov 2026; record: [history](roadmap-history.md#m832---reference-fixtures-for-sectionintervals1)).

- [x] **M8.3.3 - Python kernels** (done 13 Nov 2026; record: [history](roadmap-history.md#m833---python-kernels)).

- [x] **M8.3.4 - Method `section.intervals/1`, called directly** (done 13 Nov 2026; record: [history](roadmap-history.md#m834---method-sectionintervals1-called-directly)).

- [x] **M8.3.5 - The engine process runs registered methods** (done 13 Nov 2026; record: [history](roadmap-history.md#m835---the-engine-process-runs-registered-methods)).

- [x] **M8.3.6 - Main-process client and renderer bridge** (done 14 November 2026; record: [history](roadmap-history.md#m836---main-process-client-and-renderer-bridge)).

- [x] **M8.3.7 - The interface shows engine results under the flag** (done 14 November 2026; record: [history](roadmap-history.md#m837---the-interface-shows-engine-results-under-the-flag)).

- [x] **M8.3.8 - Acceptance measurements and decision** (record: [history](roadmap-history.md#m838---acceptance-measurements-and-decision)).

- [x] **M8.3.9 - Milestone gate of M8.2 and M8.3 on Windows, macOS and Linux** (done 14 Nov 2026; record: [history](roadmap-history.md#m839---milestone-gate-of-m82-and-m83-on-windows-macos-and-linux)).

### M8.4 - Engine-resident section data and fast analysis

Proposed by the design review of 14 November 2026; replaces the earlier summary ("bounded engine data and image
services, implements M2.3.1-M2.3.5"). Every card claims the development gate; M8.4.8 is the milestone gate.

**Why the plan changed.** Measured on one 6.1-Mpixel section with the worker already running: snapshot 56 ms,
upload 195 ms (24 round trips of 1 MiB through page, main process and engine, written to the scratch disk and
hashed in the page and again in the engine), engine 132 ms, download 9 ms (about 35 result buffers, one read
each): about 392 ms. JavaScript takes 17 ms, and under 1 ms when only the interval size changes, because it keeps
its row counts. The NumPy method itself takes about 50 ms in-process (parse 8 ms, run 41 ms). So the engine path is
slow because it moves the whole label image for every analysis, even when only a setting changed; copying and
hashing in the page are not the main cost (6 ms and 15 ms in Node 22). Moving image ownership to the engine, as the
earlier summary proposed, would not remove that cost for editing: every brush stroke would then cross two processes.

**Decisions of the maintainer (14 November 2026, all five answered):**

1. **Who owns live masks: the renderer**, on the condition that the program stays as fast, fluid and protected against errors as
   possible. The renderer keeps live editing, undo/redo and saving (decision D1); the engine holds a verified copy of each
   section's analysis inputs, which the renderer updates with the changed rows. This withdraws the last paragraph of contract §2
   (engine-owned masks, edit commands sent to the engine, tiles sent back). The condition becomes acceptance criteria (card M8.4.4):
   the edit path never waits for the engine; the renderer's data is always authoritative and a failure of the engine, of a transfer
   or of the copy never loses or changes an edit or a saved project; a copy that is not proven identical (full SHA-256) is never
   used; input-to-next-frame during an edit is not worse with the engine on than off.
2. **Multi-gigabyte images are required for 1.0** (the maintainer rejected moving them after 1.0). M2.3.1–M2.3.5 are delivered as
   **part C of M8.4** (since 15 November 2026 part C comes before part B and builds its own image access, the tile store); V0.151
   does not wait for them. They also constrain M8.5:
   from slice (b) on, an image method works on regions of an engine-held image, never on a whole decoded raster.
3. **Timing scenarios: accepted.** Contract §7's "warm end-to-end median" is evaluated on three named warm scenarios: (a) the
   interval size changes on all sections, (b) one edit, its undo and its redo on the largest section, (c) an unchanged re-analysis.
   Cold opening of a project is reported separately, as §7 already allows. The limits do not change.
4. **V0.151 goes to `master` after part A** (M8.4.1–M8.4.8), not after part B.
5. **Engine restart: accepted.** The error state of a section offers "Retry", which starts a new engine session and resubmits
   only the current snapshots (contract §3 already requires fresh tokens), plus at most one automatic restart per program session,
   announced to the user.

**Decision of 15 November 2026 (option A; roadmap status and [ARCHITECTURE D10-D12](ARCHITECTURE.md#7-decisions-on-record)).** The
whole-image path cannot reach the JavaScript-relative limits; the fluid path for every image size is the tile store of part C. So:
part A closes with M8.4.7 and M8.4.8; part C follows (cards below, its first card measures and applies rule D11); part B comes after
part C and is reviewed then; M8.4.6 is deferred. Interactive paths are accepted from part C on against the absolute targets of
[contract §7](roadmap-engine-contract.md#7-predeclared-verification-and-performance-gates).

**Outcome of part A.** With the experiment on, changing a setting re-analyses without uploading any image, and an
edit uploads only the changed rows; scenarios (a)-(c), the memory peak and parity have verdicts on the maintainer's Windows computer.
Nothing changes with the experiment off; no fallback to JavaScript. The maintainer wants an efficient program (14 November 2026): part A
was not to be accepted while a scenario still failed, and a design session was to add the next card. That session (15 November 2026)
chose part C as the fix: part A closes with the matched-timing failure of (a) and (b) **recorded, not hidden**, and the engine
experiment stays off by default.

- [x] **M8.4.1 - Measure the scenarios and give every gate a verdict** (done 14 Nov 2026; record: [history](roadmap-history.md#m841---measure-the-scenarios-and-give-every-gate-a-verdict)).

- [x] **M8.4.2 - Section inputs stay resident in the engine** (done 14 Nov 2026; record: [history](roadmap-history.md#m842---section-inputs-stay-resident-in-the-engine)).

- [x] **M8.4.3 - Row counts reused in the engine; one result buffer per job** (done 14 Nov 2026; record: [history](roadmap-history.md#m843---row-counts-reused-in-the-engine-one-result-buffer-per-job)).

- [x] **M8.4.4 - After an edit, only the changed rows travel** (done 14 Nov 2026; record: [history](roadmap-history.md#m844---after-an-edit-only-the-changed-rows-travel)).

- [x] **M8.4.5 - Recount only the changed rows** (done 14 Nov 2026; record: [history](roadmap-history.md#m845---recount-only-the-changed-rows)).

#### M8.4.6 - Several sections in one request — state: Deferred (15 November 2026)

- **Deferred** by the decision of 15 November 2026: a whole-project setting change already measures 229-259 ms (M8.4.5), within the
  300 ms interactive target of contract §7, and the whole-image path is not where the fluidity work goes. Resumed only if a part C
  measurement shows that the fixed cost of one request per section (about 15 ms of bridge calls) makes a tiled project miss that target.
  The design below stays valid.
- **Why:** an interval-size change touches every section of a project. Measured after M8.4.3, one request per section costs
  33-36 ms of which about 15 ms is the engine (starting the job, reading the settings, computing from remembered counts, writing
  the result) and about 15 ms is six calls through the page, the main process and the engine. Eight sections one after another
  cannot meet the limit of about 51 ms for all of them, whatever is tuned inside one request.
- **Goal:** the sections that need an analysis are sent in ONE request, computed one after another from remembered counts
  and returned in ONE packed result; scenario (a) meets §7.
- **Design:**
  1. New operation `section.analyze_batch`: `{method, items: [{project, section, revision, settings_hash, inputs}, ...]}`,
     at most 16 items; each item has the inputs and checks of `section.analyze`; the settings of an item may travel in the
     request as an object (at most 8 KiB each, 64 KiB the frame) instead of as an uploaded buffer, and the coordinator writes
     them as the `settings` input and derives the hash itself, so nothing is uploaded per item.
  2. One job: the description lists the items; the worker runs them in order with its memories, polls the cancellation marker
     between items and between blocks, and writes ONE packed file whose layout has one section per item. An item with a
     rejected input returns `{error}` for that item only. The answer lists `items: [{section, revision, settings_hash,
     dimensions, layout | error}]` and the one `outputs.result`.
  3. The page asks for the batch from `analyzeSections(sections)` (and from a project load); `engineanalysis.js` keeps its
     per-section revisions, cancellation and stale-result rules: a result is published per item and only if its revision is
     still current.
  4. Limits: the packed result obeys the 256 MiB buffer limit; a batch whose estimated result would exceed it is split.
- **Do not touch:** `section.analyze` (kept for a single section), the method, the columns and their formulas.
- **Tests:** a batch equals the same sections analysed one by one, for every fixture and for mixed valid and invalid items;
  cancellation during a batch; a stale item is not published while its neighbours are; a batch with 17 items, an item whose
  inputs are not resident, and the result-size split; a misbehaving worker for the batch frame; mutation tests.
- **Done when:** the tests pass and scenario (a) is measured with its verdict. If it still fails, record the stage breakdown
  and stop: the next change would be to run the interval table of resident sections inside the engine without a request per
  change, which needs a decision of the maintainer.

- [x] **M8.4.7 - Restart after a coordinator failure** (done 15 Nov 2026; record: [history](roadmap-history.md#m847---restart-after-a-coordinator-failure)).

- [x] **M8.4.8 - Milestone gate of part A** (done 16 Nov 2026; record: [history](roadmap-history.md#m848---milestone-gate-of-part-a)).

#### Part C - Multi-gigabyte images and fluidity (option A)

Decided on 15 November 2026 and done **before part B**; required for 1.0 (decision 2 above). It delivers M2.3.1-M2.3.5 of
[roadmap-future.md](roadmap-future.md#m2---large-projects-and-responsive-display) on the tile store of
[ARCHITECTURE §3.4](ARCHITECTURE.md#34-tile-store-for-large-images-planned-part-c-of-m84), whose rules every card follows. Acceptance is
measured against the interactive targets of [contract §7](roadmap-engine-contract.md#7-predeclared-verification-and-performance-gates).
Cards M8.4.12, M8.4.13 and M2.1.4 are detailed below and only measure; **M8.4.14-M8.4.19 were detailed by the design session of
16 November 2026 with those measurements** (decisions in ARCHITECTURE §3.4, questions Q1-Q3 in the status). Every card claims the development gate; M8.4.19 is the milestone gate. Not in part C:
filtering, detection, object features and U-Net on tiles, which are M8.5 slices (b) and (e) working on regions of the store. Known trap for
any card that moves float data: the coordinator checks float64 buffers in pure Python (63 ns per value, about 1 s per 128 MiB); large float
data must be checked in the worker with NumPy.

- [x] **M8.4.12 - Round trip of a one-tile edit, and rule D11** (done 15 Nov 2026; record: [history](roadmap-history.md#m8412---round-trip-of-a-one-tile-edit-and-rule-d11)).

- [x] **M8.4.21 - Interval sums without a per-interval loop; rule D11 measured again** (done 16 Nov 2026; record: [history](roadmap-history.md#m8421---interval-sums-without-a-per-interval-loop-rule-d11-measured-again)).

- [x] **M8.4.13 - Multi-gigabyte fixtures and the baseline (M2.3.1)** (done 16 Nov 2026; record: [history](roadmap-history.md#m8413---multi-gigabyte-fixtures-and-the-baseline-m231)).

- [x] **M2.1.4 - Tables and figures with 100,000 rows: measure** (done 16 Nov 2026; record: [history](roadmap-history.md#m214---tables-and-figures-with-100000-rows-measure)).

- [x] **M2.1.5 - Multiproxy: build the depth-age relation once per core (found by M2.1.4)** (done 16 Nov 2026; record: [history](roadmap-history.md#m215---multiproxy-build-the-depth-age-relation-once-per-core-found-by-m214)).

- [x] **M2.1.6 - Multiproxy: interval membership with a lookup (proposed by M2.1.5)** (done 16 Nov 2026; record: [history](roadmap-history.md#m216---multiproxy-interval-membership-with-a-lookup-proposed-by-m215)).

##### Design of M8.4.14-M8.4.19 (design session of 16 November 2026)

The decisions are in [ARCHITECTURE §3.4, "Design of part C"](ARCHITECTURE.md#34-tile-store-for-large-images-planned-part-c-of-m84). Three of them are
proposals that the maintainer answered on 16 November 2026 (Q1-Q3 in the roadmap status); decoding uses libvips (decision 4, revised the same day). Every card claims
the development gate; each later card is re-read by its implementing session against what the earlier cards measured, and stops if a number
invalidates a step. Measured inputs used here: M8.4.12/M8.4.21 (one-tile edit p95 85 ms; D11 = D), M8.4.13 (all seven fixtures open today only at
1/6-1/19 of their resolution, peak 1.1-2.8 GiB, 3-61 s to the first frame), M2.1.4-M2.1.6.

- [x] **M8.4.14 - Tile store format and pyramid import (engine only)** (done 17 Nov 2026; record: [history](roadmap-history.md#m8414---tile-store-format-and-pyramid-import-engine-only)).

- [x] **M8.4.15 - Tiled sections in the viewer (behind a flag)** (done 17 Nov 2026; record: [history](roadmap-history.md#m8415---tiled-sections-in-the-viewer-behind-a-flag)).

- [x] **M8.4.16 - Masks of tiled sections: storage, editing and undo** (done 17 Nov 2026; record: [history](roadmap-history.md#m8416---masks-of-tiled-sections-storage-editing-and-undo)).

- [x] **M8.4.17 - Interval table of tiled sections** (done 18 Nov 2026; record: [history](roadmap-history.md#m8417---interval-table-of-tiled-sections)).

- [x] **M8.4.22 - Objects table of tiled sections beyond 4 MiB** (done 18 Nov 2026; record: [history](roadmap-history.md#m8422---objects-table-of-tiled-sections-beyond-4-mib)).

- [x] **M8.4.23 - Desktop tests refuse a stale program copy or engine runtime** (done 18 Nov 2026; record: [history](roadmap-history.md#m8423---desktop-tests-refuse-a-stale-program-copy-or-engine-runtime)).

- [x] **M8.4.24 - The intermittent viewer probe of the tiled-sections test** (done 18 Nov 2026; record: [history](roadmap-history.md#m8424---the-intermittent-viewer-probe-of-the-tiled-sections-test)).

- [x] **M8.4.25 - Sending the tables of a tiled section without a pause** (done 18 Nov 2026; record: [history](roadmap-history.md#m8425---sending-the-tables-of-a-tiled-section-without-a-pause)).

- [x] **M8.4.26 - Two intermittent GitHub failures: runtime downloads and an engine start on Windows** (done 18 Nov 2026; record: [history](roadmap-history.md#m8426---two-intermittent-github-failures-runtime-downloads-and-an-engine-start-on-windows)).

##### M8.4.18 - Saving, reopening, backup and export of tiled sections — split into M8.4.18a-d by the design session of 18 Nov 2026

The summary written on 16 November (record naming the store version, the manifest and the source; save order of rule 4; incremental folder backup;
the source by path, size and SHA-256 with an option to copy it; a missing source located by the user; streamed export; failure tests) is four
deliveries, each with its own failure tests. Facts from the code that shape them: (1) the mask store **never deletes anything** today: every
background round of `MaskSync` writes a manifest, and old manifests and tiles stay forever (`store/masks.py` has no removal); (2) the renderer never
sees a path (contract §8.1), so the source's path must be remembered by the main process, not by the project record; (3) `zip.js` has no ZIP64 and
refuses packages above 4 GiB, while the masks of one `rgb8g`-sized section can exceed that; (4) after reopening, the interval table of M8.4.17 needs
every non-empty tile counted once, which means reading them back. **Decisions D1-D4 below were answered by the maintainer on 18 November 2026: each as
  proposed (the first option).**

- **D1, saving while the engine cannot take the edits:** the save writes everything else and keeps, for that section, the last manifest the store
  acknowledged *with all its edits* (never a newer one that misses some); the section shows "unsaved changes" and the save is retried; closing the
  program warns, as today for a failed save. *Alternative:* the whole save fails.
- **D2, a project with tiled sections opened without the engine** (browser build, standalone file, engine experiment off): the section is shown as
  a placeholder that says what it needs, its record is kept byte for byte on every later save, and nothing that would change it is allowed.
  *Alternative:* the project does not open.
- **D3, copying the source into the project:** not by default; an action per section copies it into `<user data>/projects/<project>/sources/` (with
  the size shown first); the copy is used when the original is missing. *Alternatives:* always copy; never copy.
- **D4, packages (`.sedcoretool`) with tiled sections:** the package holds the masks (tiles and manifest) and the source's identity, and the source
  itself only when the user ticks it; this needs ZIP64 in `zip.js` (own code, no dependency). *Alternative:* packages refuse tiled sections and only
  the folder backup carries them.

- [x] **M8.4.18a - Save and reopen tiled sections on the same computer** (done 18 Nov 2026; record: [history](roadmap-history.md#m8418a---save-and-reopen-tiled-sections-on-the-same-computer)).

- [x] **M8.4.18b - A missing or moved source; copying the source into the project** (done 18 Nov 2026; record: [history](roadmap-history.md#m8418b---a-missing-or-moved-source-copying-the-source-into-the-project)).

- [x] **M8.4.27 - The store folder follows its project** (done 18 Nov 2026; record: [history](roadmap-history.md#m8427---the-store-folder-follows-its-project)).

- [x] **M8.4.28 - Object operations right after reopening a tiled section** (done 19 Nov 2026; record: [history](roadmap-history.md#m8428---object-operations-right-after-reopening-a-tiled-section)).

- [x] **M8.4.31 - The store and the saves keep every committed version** (done 19 Nov 2026; record: [history](roadmap-history.md#m8431---the-store-and-the-saves-keep-every-committed-version)).

- [x] **M8.4.32 - The tiled tests run on GitHub on three systems** (done 20 Nov 2026; record: [history](roadmap-history.md#m8432---the-tiled-tests-run-on-github-on-three-systems)).

- [x] **M8.4.33 - Backups and packages say what they leave out** (done 20 Nov 2026; record: [history](roadmap-history.md#m8433---backups-and-packages-say-what-they-leave-out)).

- [x] **M8.4.30 - The tiled-section controller leaves `app.js`** (done 20 Nov 2026; record: [history](roadmap-history.md#m8430---the-tiled-section-controller-leaves-appjs)).

- [x] **M8.4.29 - Reopening without reading every stored tile** (done 20 Nov 2026; record: [history](roadmap-history.md#m8429---reopening-without-reading-every-stored-tile)).

- [x] **M8.4.35 - Failures of `tiled-sections.mjs` on GitHub** (done 20 Nov 2026; record: [history](roadmap-history.md#m8435---failures-of-tiled-sectionsmjs-on-github)).

- [x] **M8.4.34 - Desktop hardening** (done 20 Nov 2026; record: [history](roadmap-history.md#m8434---desktop-hardening)).

- [x] **M8.4.18c - Folder backup and restore of tiled sections** (done 20 Nov 2026; record: [history](roadmap-history.md#m8418c---folder-backup-and-restore-of-tiled-sections)).

- [x] **M8.4.18d - Packages with tiled sections** (done 20-21 Nov 2026; record: [history](roadmap-history.md#m8418d---packages-with-tiled-sections)).

- [x] **M8.4.36 - Opening a tiled section whose tiles are all masked** (done 21 Nov 2026; record: [history](roadmap-history.md#m8436---opening-a-tiled-section-whose-tiles-are-all-masked)).

- [x] **M8.4.37 - A memory bound for the statistics of the objects of tiled sections** (done 21 Nov 2026, development gate; record: [history](roadmap-history.md#m8437---a-memory-bound-for-the-statistics-of-the-objects-of-tiled-sections)).

- [x] **M8.4.38 - Security hardening: close M8.4.34 store bypass and harden `trainer` IPC** (done 21 Nov 2026; record: [history](roadmap-history.md#m8438---security-hardening-close-m8434-store-bypass-and-harden-trainer-ipc)).

- [x] **M8.4.39 - Frontend lifecycle teardown, tiled-viewer stale closure, multi-core save/backup & memory leaks** (done 21 Nov 2026, development gate; record: [history](roadmap-history.md#m8439---frontend-lifecycle-teardown-tiled-viewer-stale-closure-multi-core-savebackup--memory-leaks)).

- [x] **M8.4.40 - Engine session-request limit, non-blocking store I/O and Windows/handle robustness** (done 21 Nov 2026, development gate; record: [history](roadmap-history.md#m8440---engine-session-request-limit-non-blocking-store-io-and-windowshandle-robustness)).

##### M8.4.19 - Milestone gate of part C — state: Done (milestone gate met, 21 Nov 2026); decisions taken 21 Nov 2026: rule 6 keeps both paths; the tiled flag stays off until the release gate

- **As built (21 Nov 2026):** GitHub on `f896132` (code of M8.4.37): `tests` and *Desktop builds* passed on Windows, macOS and Linux, including
  `desktop.mjs` with the engine experiment off and on, `tiled-sections.mjs` and `large-16bit-desktop.mjs`. Windows (Ryzen 7 7700X, 31 GiB,
  warm disk cache, headless, one run): `tools/measure_tiled_viewer.mjs` on `rgb8g` ([json](validation/M8.4.19-viewer-rgb8g-windows.json)) meets
  every target: first useful view 956 ms (≤ 2 s), cached pan/zoom 4.7 / 6.7 ms median / p95, with masks 10.8 / 13.1, strokes p95 28.0, 20.1 and
  31.4 ms (≤ 33), refusal beyond the edit budget, jumps never blank and complete at 176 ms p95 (≤ 250), process-tree peak 1,851 MiB (≤ 2,048).
  `--small` ([json](validation/M8.4.19-small-windows.json), public 620 x 16,726 example): tiled against today's path, first view 1,394 / 496 ms,
  frame cost 5.6 / 6.7 ms median and 7.5 / 10.0 p95, peak 753 / 813 MiB. **Not measured:** a 16 GiB computer, an Intel Mac, clean machines,
  macOS and Linux timing, a real display, repeated runs, the synthetic section with its image in the program (only extrapolated by M8.4.37).
  The intermittent Linux hang of `tiled-sections.mjs` did not recur on this run. List S2 said "Before M8.4.19"; decision U's order was followed.

- **Model:** fast, effort low (running and recording the gate); the most capable with effort high for the decisions that follow it.
- Windows, macOS and Linux on one commit (`tests` and *Desktop builds*, including the desktop end-to-end test with the engine experiment and the
  tiled flag on and off); the interactive targets measured on the primary host with the M8.4.13 fixtures; listed as not measured: a 16 GiB computer,
  an Intel Mac, clean machines, macOS and Linux timing. Then the decision on rule 6 (move small sections to the tiled path or keep both) and on
  promoting the flag (release gate).

- **Result of the measurements (15 November 2026):** [summary](validation/M8.4.8-final-summary.md). Matched timing still fails for (a) and (b) (public 226 and 166 ms against limits of 51 and 60; synthetic 305 and 271 against 51 and 68); (c), the memory peak and parity pass; the interactive targets are met for (a) on the public example and not for (b); input during a stroke is 15.6 ms p95 with the engine on and off; the desktop end-to-end test survives a coordinator killed during an undo. The three-system milestone gate is the push of the work branch (item 3 above needs the CI runners).

**Splitting a section too dense for its object statistics (requested by the maintainer on 21 Nov 2026, after M8.4.37).** When the statistics
of a tiled section go beyond `STATS_BUDGET_BYTES`, reopening does not help: they trip again at every opening, and delete, merge and cut stay
refused. The program should suggest splitting the section and then do it. Three cards, in this order, after M8.4.19 (not part of its gate).
Decisions **X1-X4** below were **approved by the maintainer on 21 Nov 2026, as recommended** (X1 b, X2 a, X3 a, X4).

- **X1 (number of parts):** (a) always two, as first asked; (b) **recommended:** the number of parts the estimate says each needs to fit with a
  margin (at least 2), offered only up to 8 parts; beyond 8 the message says that splitting would not be enough (masks this dense usually come
  from a detection that marked noise) and suggests reviewing the detection. Two halves fix only a section up to about twice the budget.
- **X2 (how the parts see the image):** (a) **recommended:** each part is a row window over the same stored image (a new optional field of the
  tiled record, no copy of the image); (b) the image is cut into new image files, one per part (no format change, but the image is stored again:
  gigabytes for the sections this concerns).
- **X3 (the original section):** (a) **recommended:** replaced by the parts after a confirmation that names the parts and their depths; the
  original's stored masks stay in the store until the project's next clean-up, and in the folder backup's history; (b) kept next to the parts
  (its statistics keep tripping).
- **X4 (saved format, with X2a):** **recommended:** the window is written only for sections that have one, and a project that has such a section
  is saved with format version 7, so an older SedCoreTool opens it read-only (as for any newer project) instead of showing each part as the
  whole image. Every other project keeps format 6.

- [x] **M8.4.41 - The message of a section too dense for its object statistics suggests splitting it** (done 21 Nov 2026, development gate; record: [history](roadmap-history.md#m8441---the-message-of-a-section-too-dense-for-its-object-statistics-suggests-splitting-it)).

##### M8.4.42 - A tiled section can show a row window of its image — state: Done (21 Nov 2026, development gate)

- **As built (21 Nov 2026):** new pure module `tiledrecord.js` (record written and validated, moved from `app.js` and
  `tiledproject.js`; format 7 and read-only of newer formats; translation of level-0 tile rows, zero rows below the window in its last tile,
  the working image's band); wired in `loadTiledSection`, `level0Rgba`, `tiledWorkingImage` and `drawTiles`. `app.js` 4457 → 4445 lines.
  `MaskSync.lastError` kept for reports. Tests: `tests/app/tiledrecord.test.mjs` (7; they fail with the row translation removed); the new
  block of `tests/e2e/tiled-sections.mjs` (rows 4096-9096 cut from the image and added twice, one record pointed at the whole pyramid with the
  window: identical working image, 2,253 label runs, objects with statistics and 300 bins, exactly; saved as format 7) **passes**. Windows: `npm
  test` 593, typecheck, `pytest -q` 924 / 9 skipped, ruff, `sync_version --check`.
  `tiledrecord.js` reads the record's `window` by destructuring, as the architecture test reserves `window.` for the browser's object.
- **Was blocked by Q13** (found here): with the block, the later step "(3) deleting a project deletes its folder" failed 3 runs of 3
  (`mask.forget` BUSY): two sections' mask rounds had been refused with BUSY by the desktop's limit of requests in flight, and
  `desktop/tile-ipc.js` forgot the staged version when a commit failed before reaching the engine, or when its discard was refused, so the
  engine kept it open. **Q13 done** (21 Nov 2026; Opus sub-agent, high, reviewed line by line): `discardStaged` retries `mask.discard` on
  BUSY; a failed commit closes its staged version; a refused discard keeps the record for a later try. 3 tests in `tests/app/tile-ipc.test.mjs`
  (2 failed before the fix). With it, `tiled-sections.mjs` passes whole on Windows.

- **Goal:** a tiled section can cover only source rows `y0`-`y1` of its stored image (`tiled.window`, X2a): the viewer, the mask tiles, the
  counts, the statistics, the source reads and the depths all work in the window's coordinates; a section without a window is unchanged.
- **Read first:** `serTiledSection` and `sectionRecord` (`app.js`), `loadTiledSection` (`tiledproject.js`), `createTiledView` (`tiledview.js`:
  tile placement and reads), `level0Rgba` and `sourceRoi`, `FORMAT_VERSION_TILED` and `readOnlyProject`; ARCHITECTURE §3.4; the saved-format
  section of `docs/TECHNICAL_DOCUMENTATION.md`.
- **Change:** those files and the technical documentation (format 7 and the window field, X4). The window starts on a multiple of 512 source rows
  (a mask-tile boundary); coarser pyramid levels are drawn with the window's offset in source pixels.
- **Do not touch:** the pyramid and mask-store formats, sections without a window, the interval table's formulas.
- **Model:** most capable, effort high (a saved-format change and every coordinate path of tiled sections).
- **Tests:** a section with a window over rows `[y0, y1)` and a section made from a source holding only those rows give identical masks, objects,
  statistics and interval table (exact equality, Node and `tests/e2e/tiled-sections.mjs`); a format-6 project opens and saves unchanged
  (byte-equal record); a format-7 project opens read-only in a build that knows only format 6 (simulated).
- **Done when:** the tests pass; development gate. Nothing in the interface creates a window yet.

- [x] **M8.4.43 - Split a tiled section into parts** (done 21 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased); record: [history](roadmap-history.md#m8443---split-a-tiled-section-into-parts)).

#### M8.4.20 - Engine speed: what is left of the "velocidad del motor" list — state: Ready after M8.4.8 (placed here at the maintainer's request, 15 November 2026)

- **Origin:** the maintainer asked for a card "Velocidad del motor" with six items: a persistent worker, uploading each label image once and reusing it by hash, shared memory instead of IPC chunks, a faster hash, several sections in parallel or in one job, and the 25 ms memory sampler with the M8.3.8 measurements repeated; approved or failed by the timing comparison. Four of the six exist (persistent worker: corrections after M8.3.8; label image uploaded once and reused: M8.4.2; only changed rows travel: M8.4.4; sampler at 25 ms and the repeated measurements: M8.3.8, M8.4.1, M8.4.8). The number M8.3.9 of the request was already the cross-platform gate.
- **Goal:** evaluate, with measurements, the three items that are not done, and decide for each: adopt, reject, or ask the maintainer.
- **Read first:** [M8.4.8 summary](validation/M8.4.8-final-summary.md) (where the time goes: upload about 50 ms per edit, engine about 20 ms, bridge about 15 ms per request); M8.4.6 (batch design, deferred); contract section 3 (SHA-256 in `buffer.begin` and `buffer.commit`, 1 MiB frames).
- **Change:** evidence only unless a measurement justifies a change; any change is its own card. Items:
  1. **Shared memory instead of 1 MiB chunks** for large buffers: measure the copy and framing cost of one 25 MB upload (page, main process, engine) against a memory-mapped file in the scratch folder written by the main process. The page still never names paths; the file is in the engine's private scratch folder; the same hash check applies.
  2. **A faster hash** (xxHash, BLAKE3): the contract requires SHA-256 for identity (cache keys, settings hash, verified copies). **A change of hash is a decision for the maintainer, not an implementation detail**: report the measured saving first (the page hashes about 15 ms per 24 MB and the engine verifies again).
  3. **Several sections in one job**: resume the design of M8.4.6 only if a measurement shows that the per-request cost (about 33 ms per section) matters for the interactive targets of contract section 7.
- **Acceptance (as the maintainer stated it; measured, not argued):** (i) analysis of one large section <= 100 ms with a cold cache and the worker already running; (ii) the whole public example <= 2x the JavaScript time; (iii) the ten-cycle memory test within +64 MiB; (iv) identical results on the fixtures. Measured today: (i) not met (a cold analysis of the six public sections took 1.6 s in M8.3.8, about 0.6 s with resident inputs); (ii) not met (226 ms against 2 x 1.4 ms); (iii) met (M8.3.8, corrected); (iv) met. **Criteria (i) and (ii) cannot be met by the whole-image path** with a separate process that verifies every image by its full hash; the design session of 15 November 2026 chose the tile store of part C for that reason. This card therefore reports the verdicts and **does not block part C** unless the maintainer declares it blocking.
- **Do not touch:** the hash in the contract, the transport and the method, without a decision.
- **Model:** fast, effort medium (measurements); the hash question goes to the maintainer.
- **Done when:** the three evaluations are recorded with numbers, the four criteria have a verdict, and the maintainer has been asked about the hash if its saving is worth a change.

**Part B - what M8.5 needs from the engine (cards written in the design review of 14 November 2026).**

**Order (15 November 2026): part B comes after part C** and the design session that closes part C reviews these cards: if every section
moves to the tile store ([ARCHITECTURE §3.4](ARCHITECTURE.md#34-tile-store-for-large-images-planned-part-c-of-m84) rule 6), M8.4.9 is
replaced by reading tiles from the store; M8.4.10 does not depend on images and stays as written.

Why part B exists: the image methods of M8.5b/e and the table methods of M8.5a/d would otherwise upload their inputs on every
call, which is exactly what made the first slice 30-60 times slower than JavaScript. Design choice recorded here: **in part B the
engine receives the pixels the interface has already decoded** (the working array after downsampling, crop and rotation), once per
section, and does not decode image files itself. Reason: the renderer's decoders (browser decoding, `tiff.js`, the downsampling
factor) are the authority for what a section's pixels are; a second decoder in the engine would need its own proof of identity
for every format and would still disagree on JPEG. The engine decodes files only in part C, where a multi-gigabyte file cannot
be decoded by the interface at all, and that card will carry the parity evidence.

- [x] **M8.4.9 - Section pixels resident in the engine** (done 22 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased); record: [history](roadmap-history.md#m849---section-pixels-resident-in-the-engine)).

- [x] **M8.4.10 - Record tables resident in the engine** (done 22 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased); record: [history](roadmap-history.md#m8410---record-tables-resident-in-the-engine)).

- [x] **M8.4.11 - Milestone gate of part B** (done 22 Nov 2026, milestone gate on `1d166e7`; [CHANGELOG](../CHANGELOG.md#unreleased); record: [history](roadmap-history.md#m8411---milestone-gate-of-part-b)).

### M8.5 and M8.6 - summaries

Cards are written by a design session when the previous milestone passes its milestone gate. **Prerequisites of M8.5:** the milestone gates of
M8.4 part C (card M8.4.19: the tile store) and part B (card M8.4.11: pixels of small sections and tables). From slice (b) on, an image
method works on regions of the tile store, never on a whole decoded raster.

- [ ] **M8.5 - Migrate the remaining scientific methods,** one slice at a time with the recipe of
      [ARCHITECTURE §5.1](ARCHITECTURE.md#51-add-or-migrate-a-scientific-method): (a) depth/age parsing and
      record/formula transformations; (b) image filters, detection and object features; (c) ichnotaxon
      classifiers and embeddings; (d) multiproxy rules, models, interpolation and fitted statistics; (e) U-Net
      inference, then training integration after M3.2.5. Slices (a) and (d) use M8.4.10, (b) and (e) use the tile store
      (and M8.4.9 for small sections if it is kept), (c) follows (b).
  - Lessons of M8.3, for every slice: the inputs are resident in the engine from the start (M8.4 services); the
    second card measures the matched timing of the first end-to-end path with the M8.4 tool, before any interface
    card (M8.3 found its 30-60 times slowdown only at its last card); each slice ends with a milestone gate.
  - Second council of 19 November 2026: card A1 (engine methods of core or project scope) is a prerequisite of slices (a) and (d).
  - Council audit of 19 November 2026 (card S5): slice (c) uses an established library (scikit-learn) as the implementation or as the
    reference (AGENTS §3 item 9), standardises inside each fold, groups by core by default and selects the method with nested cross-validation;
    slice (d) averages over intervals when the grid step is coarser than a record's spacing, reports the effective sample size and adds
    event-level and boundary-position errors to the multiproxy evaluation. Decision H applies to the JavaScript exceptions of tiled sections.
  - Acceptance per slice: independent reference fixtures, explicit provenance, unchanged public contracts; exact
    counts/masks/labels and predeclared tolerances elsewhere; figures and exports unchanged.
- [ ] **M8.6 - Promote desktop and retire duplicate computation.** After the release checklist passes: the engine
      becomes authoritative, migrated JavaScript calculations are removed from the desktop program, their role as
      reference passes to versioned fixtures, and the last supported HTML version is frozen with a tested
      export/import path for its stored projects.
  - Acceptance: one implementation per method; identical API, CLI and desktop results; complete desktop and
    interrupted-save regressions; storage identifiers and old project readers retained; documents and CI updated
    in the same delivery; engine errors stay visible; every earlier milestone gate passed.

#### Decisions for M8.5 (A1)

Collected by design card A1 (22 Nov 2026) so that they are answered once (AGENTS §6). Each card below names the decisions it waits for.
**Answered 22 Nov 2026: the maintainer approved Y1-Y11 as recommended, and the engineering limits of contract §9.7.**
Design card A4 (30 Nov 2026, waiting for the maintainer) proposes that Y3, Y4 (in part), Y5 and Y11 be superseded under the rule of
28 Nov 2026: see [W1](#decisions-for-slice-d-a4).

- **Y1 - Order of the slices.** A slice starts only after the previous slice's milestone gate ([How work is accepted](#how-work-is-accepted)).
  (a) Slice (a) first, then (d); (b) (d) first; (c) the first path of both, up to their timing cards, before either gate (an exception to
  the rule). *Recommended: (a)*: its first method is small and reuses `kernels/ages.py`, and (d) uses each core's ages.
- **Y2 - First method of slice (a).** (a) `core.ages/1`: the age model applied to the depths of a core's rows (`core.js::interpAge`,
  `interpAgeRange`); (b) the record reader (`log.js::parseTable`: large; its rules decide what is imported and saved); (c) computed columns
  (`sheet.js`). *Recommended: (a).*
- **Y3 - First method of slice (d).** (a) `multiproxy.samples/1`, an exact port of `geo.js::buildSamples` (resampling, ratios, logarithms,
  missing values, scaling, interval-layer columns), on which rules, classifiers, cross-validation and maps depend; (b) rules and labels;
  (c) one classifier. *Recommended: (a).*
- **Y4 - Parity of floating values that later decisions use.** `Math.log10`, the sums of means and standard deviations and z-scores may
  differ in the last bits between JavaScript and NumPy, and a classifier's threshold can then fall on the other side. (a) Bit-identical
  required; a card that cannot reach it stops. (b) Tolerances fixed now: exact for grids, core indices, missing-value patterns, resampled
  raw values, converted depths and ages, and 0/1 layer columns; 2 units in the last place for logarithms; |Δ| ≤ 1e-12 · max(1, |reference|)
  for means, standard deviations, z-scores and model variables; labels exact on the fixtures, and a label that differs is shown to the
  maintainer with its sample, never accepted by the card. *Recommended: (b).*
- **Y5 - Interval averaging (council, card S5).** With a grid step coarser than a record's spacing, interpolation keeps one value out of
  many and can alias. (a) Interpolation only. (b) A setting `resample: interpolate | interval_mean` (the mean of the samples with
  g − step/2 ≤ x < g + step/2, like the core-column CSV's `mean(lo, hi)` of card Q4), default `interpolate`: no result changes unless chosen.
  (c) As (b), with `interval_mean` for new projects when the step exceeds the record's median spacing; existing projects keep their stored
  setting (the pattern of decision K). (b) and (c) add an optional saved field `geo.settings.resample` (AGENTS §3.5) and a method version
  `multiproxy.samples/2`; `/1` stays exact. *Recommended: (c)*, after `/1` is accepted and a comparison on the demo data has been shown.
- **Y6 - Effective sample size and event-level errors (council, S5).** Needed by the evaluation cards of slice (d), not by the cards
  written now. (a) Added metrics, existing ones unchanged: n_eff = n · (1 − ρ1) / (1 + ρ1) per core, ρ1 the lag-1 autocorrelation of
  the correct/incorrect indicator along the axis, clipped to [0, 1); an event is a run of consecutive samples of one class; event recall =
  share of described intervals overlapped at least 50 % by a predicted event of their class; boundary error = distance from each described
  boundary to the nearest predicted boundary between the same two classes, in axis units (median and 90th percentile). (b) Other
  definitions given by the maintainer. *Recommended: (a).*
- **Y7 - Results reproducible by script.** The migrated methods are callable in-process (D7) but no public function exposes them. (a) At
  the end of each slice one card adds thin public functions (for example `sedcoretool.records.ages_at`,
  `sedcoretool.multiproxy.build_samples`), documented and tested: an addition, nothing breaks; (b) only at M8.6; (c) none.
  *Recommended: (a).*
- **Y8 - Capacity of project tables.** The 16 MiB of resident tables (M8.4.10) hold about 1.8 million cells (9 bytes each); with the
  flag on, a larger project is refused visibly (`LIMIT_EXCEEDED`). (a) Keep 16 MiB and decide from card M8.5.12's measurement of a large
  generated project, as M8.4.9 decided the session budget; (b) raise it now (for example 64 MiB taken from the 192 MiB pixel bound).
  *Recommended: (a).*
- **Y9 - Timing targets of the new paths, fixed before measuring** (contract §7). The matched formula compares with JavaScript work of a
  few milliseconds that no out-of-process path can match (D11). (a) The matched formula as the gate. (b) Absolute targets on the primary
  reference host, warm, from the request to the decoded result, the matched formula still reported: `core.ages/1` for a core of up to
  100,000 rows p95 ≤ 150 ms (the edit target of §7); `multiproxy.samples/1` for the whole project p95 ≤ 300 ms (the project-wide setting
  target of §7). A failed target stops the slice's interface card until the maintainer decides. *Recommended: (b).*
- **Y10 - Batch jobs** (training, cross-validation). (a) A second worker for batch jobs (contract §9.4, stage 2): interactive work never
  waits; one more Python process while a batch job runs, its memory measured by card M8.5.14. (b) One worker; the running batch job is
  cancelled and started again after each interactive job: no extra memory, repeated work. *Recommended: (a).*
- **Y11 - Classifiers of slice (d).** (a) Exact ports of `geo.js` (random forest, k-NN, naive Bayes, perceptron, k-means) with the same
  mulberry32 generator and seeds, so results do not change (ARCHITECTURE §5.1); (b) scikit-learn implementations (a new dependency, AGENTS
  §3.9, and changed results); (c) (a), with scikit-learn as an independent reference in tests only. *Recommended: (a).*

#### Decisions for the rest of slice (a) (A2)

Collected by design card A2 (27 Nov 2026), which wrote cards M8.5.8a-M8.5.8o, so that they are answered once (AGENTS §6). Y1-Y11 still
apply (Y4 parity, Y7 public functions, Y9 the form of timing targets). Each card names the decisions it waits for.
**Answered 27 Nov 2026: the maintainer approved Z1-Z17 as recommended.**

- **Z1 - Too many core requests at once.** `engineages.js::request` sends one `core.ages/1` job per core with no limit in the page; the
  engine keeps 1 running and 4 waiting jobs per priority (shared with section analyses) and the page allows 9 runs (`engine-ipc.js`
  `MAX_RUNS_PER_PAGE`), so opening a project with more than about 5 cores that need engine ages probably shows `BUSY` on some of them (not
  measured: the M8.5.8 desktop test has one core). Every new core path would add to it. (a) Card M8.5.8a first: one page-side gate shared by
  every core-scope engine module, at most 2 core jobs in flight, the others wait in the page in order (a superseded or aborted waiter leaves
  the queue), so section analyses keep room; (b) a larger engine queue (more memory held by waiting jobs, the same flood); (c) nothing.
  *Recommended: (a)*, measured before and after on a generated 20-core project.
- **Z2 - Order of the paths.** (a) The gate (Z1), then record depths (`core.depths/1`, the smallest), age-model text and Bacon tables,
  computed columns (the largest and riskiest, after their JavaScript fixes of Z9), one timing card for all of them, then the interface
  cards and the public functions; (b) computed columns first; (c) each path through its interface before the next starts. *Recommended:
  (a)*: the timing card can measure the chain ages → computed columns (Z14), which only exists when every method exists.
- **Z3 - Which conversions of `log.js::toAxis` move.** The age → depth conversion of age-axis records feeds the merged core table (Data tab,
  exports, Multiproxy: `coredata.js::collectCoreParts`); about fifteen drawing sites (`columns.js`, `figures.js`, `app.js`, `multiproxy.js`)
  convert positions on every render and must stay synchronous. (a) The data path only, by a method `core.depths/1`; the drawing sites keep
  `interpAge`/`toAxis` as display helpers, and M8.6 decides whether they are presentation or are fed from a cache; (b) every site, through
  a per-core cache of converted record axes filled by the engine (pending states in every figure; `app.js` extraction first). The depth →
  age direction needs no new method: row ages already come from `core.ages/1`. *Recommended: (a).*
- **Z4 - Tolerance of `core.depths/1`.** (a) Exact (bit-identical) depths and missing pattern, as Y4 says for converted depths and ages, by a
  kernel that repeats the binary search and operation order of `core.js::interpAge` on the inverted model (`np.interp` is undefined for the
  equal ages that `invertModel` can produce, so `kernels/ages.py::interpolate_age` cannot be reused); (b) 1e-9 age/depth units as
  `core.ages/1`. `core.ages/1` keeps its 1e-9 in both cases. *Recommended: (a).*
- **Z5 - Age-model text in the engine.** `parseAgeModelDetailed` runs at every keystroke in the age box and for every core at opening.
  (a) With the flag on, `core.age_model/1` parses it; while a new parse is pending the core keeps its last published model (contract §9.4:
  a pending job changes nothing) and the age status says so; at opening a core has no model until its first result; (b) as (a), but no
  model while pending (the age axis and ages disappear while typing); (c) no engine method: the Python port is only a kernel and a public
  function checked against the same fixtures, and the program keeps parsing in JavaScript until M8.6 (two implementations). *Recommended:
  (a)*: the parsing rules (header, range, repeated depth) are scientific rules documented in TECHNICAL §5.
- **Z6 - How text reaches the engine.** `utf8json` strings are limited to 4,096 bytes (contract §3), and age-model texts and Bacon tables
  are longer. (a) An input of dtype `u8`, rank 1, holding UTF-8 bytes (1 byte to 4 MiB, the metadata cap), decoded strictly by the method;
  an empty text is not sent (no model, as today); a larger text is refused visibly; (b) a `utf8json` list of lines (each ≤ 4,096 bytes,
  ≤ 65,536 lines; a longer line refused); (c) text inside `settings` (too small). *Recommended: (a).*
- **Z7 - Bacon tables and the saved text.** `baconToAgeText` writes the age-model text that is saved in the project (`age.text`), from
  numbers rounded with `toPrecision(8)` (ties away from zero on the exact binary value; Python's formatting rounds ties to even).
  (a) `core.bacon/1` returns the rounded numbers, exactly; the page writes the text with today's template, so the saved text is
  byte-identical; (b) the engine returns the text (a Python port of the JavaScript number-to-text rules). *Recommended: (a).*
- **Z8 - Saved age-model fields on load.** The parsed model is never saved: it is derived from `age.text` at every opening. A malformed
  project can still hold a non-text `age.text`/`age.bacon` or a `center` that names another column (`center: "depth"` makes
  `baconToAgeText` use the depths as ages). (a) Nothing changes; the engine path sends `String(text)` and maps an unknown `center` to
  `median`, so modes differ only for malformed files; (b) on load, a `center` other than `median`/`mean` becomes `median` and a non-text
  `text`/`bacon` becomes empty, in both modes (malformed files only; the next save writes the normalised values). *Recommended: (b).*
- **Z9 - Quirks of the formula language** (`sheet.js`, text from project files). Found: (1) function names are looked up through the object
  prototype (`constructor(x)` works); (2) so are column names (`[toString]`, `[__proto__]` resolve instead of `noCol`); (3) a lone `.` throws
  a TypeError; (4) a column where a number is expected (`round(x, y)` rounds to integers, `movavg(x, y)` gives all missing); (5) a number
  where a column is expected (`movavg(3)`, `diff(3)`, `cumsum(3)`, `corr(3, x)`) and `round(x, 101)` throw errors whose browser text is shown
  and saved in `col.error`; (6) text results (`if(c, "a", "b")`) put strings into numeric columns; (7) no bound on nesting or on the cost of
  `movavg`. Kept on purpose, because results would change: `log` is the natural logarithm (undocumented), `mean(a, b)` uses only `a` while
  `sum(a, b)` uses both, `movavg(x, n)` averages 2⌊n/2⌋+1 rows (TECHNICAL §17.3 says n), `sum()` of nothing is 0, and a text or missing
  scalar condition of `if` picks by truthiness. (a) Port every quirk exactly (impossible for the browser's messages); (b) well-formed
  formulas keep their results exactly; (1)-(3) give `unkFn`, `noCol`, `badChar`, (4)-(5) a new key `argKind`, any other thrown error
  `invalid`, (6) missing values, (7) Z10; fixed in JavaScript first (card M8.5.8f, CHANGELOG "For users"), so both implementations agree;
  (c) the engine refuses the quirks and JavaScript stays as it is (modes differ). *Recommended: (b).*
- **Z10 - Bounds of the formula evaluator** (hostile input). (a) In both implementations: a formula of at most 4,096 UTF-8 bytes and 1,024
  tokens, nesting (parentheses, calls, unary minus, `^`) at most 64 deep, at most 64 arguments per call, at most 256 computed columns per
  core, and `movavg` at most 10⁸ element additions (rows × window); each excess is a named formula error of that column; (b) the same bounds
  in the engine only; (c) none beyond the 120 s job deadline. Python evaluates with an explicit depth counter and a fixed function table:
  never `eval`, `exec`, `compile` or attribute lookup by name. *Recommended: (a).*
- **Z11 - Parity of computed columns** (Y4 applied to each function). (a) Exact: `+ − × ÷`, comparisons, `abs`, `sqrt`, `round`, `min`,
  `max`, `count`, `sum`, `cumsum`, `diff`, `median`, `norm01`, `if`, the linear filling of `fillLinear`, the missing pattern, the error
  keys and their arguments; 2 units in the last place: `log10`, `ln`/`log`, `exp`, `pow`, `^`; |Δ| ≤ 1e-12 · max(1, |reference|): `mean`,
  `std`, `zscore`, `movavg`, `corr` and any value computed from a value of the last two groups. A comparison, `round` or `if` result that
  differs on a fixture is shown to the maintainer with its inputs, never accepted by the card (as Y4's labels). Sums follow row order (no
  pairwise summation). (b) Bit-identical everywhere; a card that cannot reach it stops. *Recommended: (a).*
- **Z12 - Inputs and outputs of `core.columns/1`.** (a) One table `data` with an axis column `x` (the core's depths, or ages for an
  age-only core: what `fillLinear` uses) and positional columns `c0…` for the columns the formulas name (the page collects the names with
  `sheet.js::formulaRefs`, syntax only; a name it misses is `noCol`, visible), `depth` and `age` only when named; user text (column names,
  formulas) only in `settings`, never as table column names; output table `columns` with positional `f0…`, all missing for a formula with
  an error; summary `{rows, errors: [{index, key, arg}]}`, the argument cut to 128 UTF-8 bytes so that it stays within 8 KiB. A core whose
  named columns exceed the 8 MiB table limit (about 7 columns at 100,000 rows) is refused visibly (`LIMIT_EXCEEDED`) until Y8's measurement;
  (b) the whole merged table of the core (refused for many more cores); (c) one table per named column (a core-scope family: a contract
  change). *Recommended: (a).*
- **Z13 - Saved computed columns on load.** `sheet.columns` is read from the project without checks; a column named `__proto__` replaces
  the prototype of the core's `proxies` object in `app.js::applyComputedColumns` (no code runs, but later lookups are corrupted).
  (a) On load, keep entries whose `name` is non-empty text of at most 256 UTF-8 bytes and not `__proto__`, `formula` text, `core` text or
  absent, `interp` boolean or absent; drop the others and say how many (malformed files only; the next save writes what was kept); `error`
  is recomputed, never trusted; (b) only the engine path refuses them. *Recommended: (a).*
- **Z14 - Timing targets, fixed before measuring** (primary reference host, warm, request to the decoded result; the matched formula still
  reported). (a) `core.depths/1`, 100,000 ages: p95 ≤ 150 ms; `core.age_model/1`, a 10,000-line text: p95 ≤ 150 ms; `core.bacon/1`, a
  10,000-row table: p95 ≤ 300 ms (a file opened or the centre changed); `core.columns/1`, 100,000 rows and 5 formulas including
  `movavg(x, 11)`: p95 ≤ 150 ms; the chain `core.ages/1` → `core.columns/1` after one value changes, 100,000 rows: p95 ≤ 300 ms. A failed
  target stops that path's interface card until the maintainer decides; (b) other numbers. *Recommended: (a).*
- **Z15 - The free sheet** (`sheet.js::evalCells`, cells across cores with `COL()`, kept only for projects that use it). (a) It stays in
  JavaScript during slice (a) (it shares the fixes of Z9); M8.6 decides whether to retire it or port it as a project-scope method;
  (b) port it now as `project.cells/1`. *Recommended: (a).*
- **Z16 - The record reader** (`log.js::parseTable`). Y2 did not choose it. (a) Not in slice (a): it stays the program's import boundary in
  JavaScript (what it reads is saved in the project as record series and reaches the engine as tables); M8.6's inventory names it, and a
  Python reader with the same rules for scripts is a separate card if wanted; (b) port it now (large; most capable, because its rules decide
  what is imported and saved). *Recommended: (a).*
- **Z17 - Public functions of slice (a)** (Y7; an addition, nothing breaks; not added to `sedcoretool.__all__`). (a) Module
  `sedcoretool.records`: `AgeModel` (frozen dataclass: `depth`, `age`, `age_min`, `age_max` NumPy arrays, the last two `None` without a
  range; `reversals`, `range_ignored`, `bacon`); `parse_age_model(text: str) -> AgeModel` (`ValueError` naming the depth when a depth has
  two ages, or when fewer than two rows remain); `bacon_age_model(text: str, *, center="median", depth_unit="cm", age_unit="ka") ->
  AgeModel` (the model the program reads from the converted text); `ages_at(model, depths) -> pandas.DataFrame` (`age`, and `age_min`,
  `age_max` with a range; NaN outside the model); `depths_at(model, ages) -> numpy.ndarray` (NaN outside). Module `sedcoretool.formulas`:
  `Formula(name, text, interpolate=True)` and `computed_columns(data: pandas.DataFrame, formulas, *, axis="depth") -> tuple[DataFrame,
  dict[str, str]]` (the computed columns, and each failed column's error key). Each calls the kernels and methods; no second copy of a
  formula. (b) Only `ages_at` and `depths_at`; (c) other names. *Recommended: (a).*
- **Z18 - Cost bounds the formula language still lacks** (found by card M8.5.8h, 28 Nov 2026; both implementations are affected; **waiting
  for the maintainer**). Measured on the largest accepted table (466,033 rows) on the primary host: (1) `movavg(x, n)` with a negative n
  escapes the 10⁸ bound (its windows, by ECMAScript `slice`, cost up to rows²/8: 14 s for one call); (2) the 10⁸ bound is per call, so a
  1,024-token formula holds about 146 `movavg` calls at the bound (11 s) and `[a]^[a]` repeated takes 25-29 s; (3) memory is not bounded:
  every argument is evaluated before its function, so one 961-token formula kept about 315 intermediate columns alive (about 1.7 GB);
  a failure would be an engine `INTERNAL`, not a wrong result. (a) Card M8.5.8h2 in both `sheet.js` and `kernels/formula.py`: `movavg`'s
  cost counted as rows × (window length after `slice`) for every n; one budget of 10⁸ cell operations per formula (each element-wise
  operation, function cell and `movavg` addition counts) giving `tooCostly`; at most 64 intermediate columns alive at once giving
  `tooCostly`; well-formed formulas within the budgets unchanged, fixtures regenerated and checked; (b) only the `movavg` fix; (c) nothing
  (the 120 s deadline and the worker's memory remain the only bounds). *Recommended: (a).* **Approved (a) by the maintainer on
  28 Nov 2026.**

#### Decisions for card M8.5.8p (A3)

Collected by the design step of card M8.5.8p (30 Nov 2026) from the quirks that slice (a) ported exactly (contract §9.11, §9.12) and the
bugs added to the card, so that they are answered once (AGENTS §4 "Migrating a method to Python", §6). Every behaviour below was read in
the code at `c3d8a8d` (`core.js`, `agemodel.js`, `columns.js`, `sheet.js`, `computedcolumns.js`, `multiproxy.js`, the Python methods and
kernels) and the examples were run in Node. **(R)** marks a decision whose recommended option changes the results of plausible real data
(those go to the CHANGELOG "For users"); *rare* marks one that changes them only for unusual files. Implementation cards M8.5.8p1-p4 name
the decisions they wait for. **Answered 30 Nov 2026: the maintainer approved P1-P23 as recommended.**

Across the cards:

- **P1 - Method names, fixtures and independent checks.** The fixes change what `core.age_model/1`, `core.bacon/1` and `core.columns/1`
  return. None of their results is saved (the model, the Bacon rows and the computed columns are derived at every opening) and the
  engine ships with the page, so no other client depends on `/1`. (a) Keep the names `/1`; change JavaScript and Python in the same
  commit; regenerate the fixtures with the existing generators after the JavaScript change and list in *As built* every fixture whose
  expected values changed, old → new; because a regenerated fixture only shows that Python equals the new JavaScript, each decision also
  gets at least one test whose inputs and expected result are written by hand; the formula corpus (`tests/fixtures/formula-corpus.json`,
  "every cell must stay identical") is changed only in the entries a decision changes, each named in *As built*; the public functions
  `sedcoretool.records` and `sedcoretool.formulas` (card M8.5.8o) change their results with the methods, keep their signatures, and their
  notes "card M8.5.8p may still correct" become the rules; (b) bump the changed methods to `/2` and remove `/1` (the same work plus the
  registry, specs, mirror and page, for no client). *Recommended: (a).*

Age-model text (`core.js::parseAgeModelDetailed`, `methods/core_age_model.py`):

- **P2 - Line ends (R).** A line ends only at `\n` or `\r\n`; a lone `\r` is whitespace inside a line. A text with old Macintosh line ends
  (Excel for Mac "CSV (Macintosh)") is one line: `10,1\r20,2\r30,3` gives no model (shown as "no model"; nothing wrong is computed). The
  Bacon reader and the record reader `log.js::parseTable` (JavaScript only, Z16) split lines the same way. (a) Keep; (b) a line ends at
  `\r\n`, `\n` or a lone `\r` in the age-model and Bacon readers of both implementations (`kernels/jstext.py::iter_lines`); U+2028 and
  U+2029 stay whitespace; (c) as (b), and also in `log.js::parseTable`, so that every text reader of the program splits lines alike.
  Such files then give a model (or a record) where they gave none; fixture `age-crlf` changes. *Recommended: (c).*
- **P3 - An absent and an empty range cell (*rare*).** `5,10` (no third cell) and `5,10,` (an empty one) are different rows, so
  `5,10\n5,10,\n6,11` stops with `dupDepth` at 5 and gives no model. (a) Keep; (b) an absent cell is *not a number*, like an empty one, so
  such rows are identical and merged (Python drops its absent/empty bookkeeping). The range itself cannot change: either cell already
  drops it. Fixture `age-absent-vs-empty-range-cell` changes. *Recommended: (b).*
- **P4 - Which first line is a header.** A first line counts as a header when a cell is not a *finite* number, so a data line holding
  `Infinity` or `1e400` is dropped as a header and, with no range names in it, the range of every later row is lost (fixture
  `age-header-infinity`). (a) Keep; (b) a header needs a cell that is not a number at all (`Number(x)` is NaN). No real file is affected.
  *Recommended: (b).*
- **P5 - Which cell is the age, the depth and the range (R).** Each column is the first header cell that matches its names, independently,
  so a range column can also be the age, and the fallbacks ignore the other choices. Run today: `depth, age_min, age, age_max` takes
  `age_min` as the age (range kept, so the model silently uses the lower bound); the header of Clam's `*_ages.txt` (`depth min.95%
  max.95% best accrate`, as recalled from the clam R package, not checked against a file in this repository) takes `min.95%` as the age;
  `Age, Tiefe` (no depth name, age first) makes depth = age (an identity model). (a) Keep; (b) the minimum and maximum are chosen first, as
  today; the age is the first cell matching the age names that is neither of them; the depth the first cell matching the depth names
  that is none of them; then a missing depth is the first column that is not the age, minimum or maximum, and a missing age the first
  column that is not the depth, minimum or maximum. Without a header, and for every header today read correctly (Bacon's, `depth, age,
  min, max`, `x, depth_cm`), nothing changes; the three examples become: age = `age`, age = `best`, depth = column 1. Fixtures
  `age-header-age-min-first` and `age-header-same-column` change. *Recommended: (b).*
- **P6 - Spanish and spaced range names (R).** The range names are ASCII prefixes, so `profundidad;edad;mínimo;máximo` reads no range
  (silently: `range_ignored` is reported only when both range columns were named), and neither do `edad mín` or `age min` with a space,
  which with P5 (b) could otherwise be taken as the age. (a) Keep; (b) the minimum names also match `mín`, `age min`, `edad min` and
  `edad mín` (`_`, a space or nothing between the words: in `;` and tab lines spaces are removed before the header is read) and the
  maximum names `máx`, `age max`, `edad max`, `edad máx`; `Í` and `Á` are lower-cased too (`String.prototype.toLowerCase` does; Python's
  `lower_ascii` must add the two letters, and contract §9.11's lower-case note changes); (c) as (b) plus `inferior` and `superior` as whole
  words (not `inf`, which `Infinity` would match). Fixture `age-header-spanish` changes. *Recommended: (b).*

Bacon tables (`core.js::baconToAgeText`, `agemodel.js::baconBoxText`, `methods/core_bacon.py`):

- **P7 - Cells of a Bacon table (R).** Header and rows are split at runs of `,`, `;`, tab and space; an empty or blank cell is 0; a decimal
  comma is a separator. A table saved by a spreadsheet with decimal commas, `depth;min;max;median;mean` then `10,5;1200,3;1300,1;1250,2;
  1251,0`, gives the row `10, 0.003, 0.005, 1.2` with no warning (run today); a leading separator shifts a row's cells. (a) Keep; (b) header
  and rows are split by the age-model cell rule (`;` or tab: decimal comma; else `,`; else whitespace) and an empty cell is not a number
  (that row is dropped, as any malformed row); (c) as (b), and the number of dropped rows is shown (a summary field and a text). rbacon's
  own output (tab or space, decimal points) gives the same rows; a line mixing separators (`1, 2 3`) is then dropped. Fixtures
  `bacon-decimal-comma-splits` and `bacon-empty-cell-is-zero` change. *Recommended: (b).*
- **P8 - Comment lines in a Bacon table (*rare*).** `#` lines are not skipped, so a table with a leading comment is not recognised: the
  file goes into the box as plain text, read with years as ages and centimetres as depths, and the status says a pasted Bacon table must
  be opened with the file button. (a) Keep; (b) lines starting with `#` after trimming are skipped, as in the age-model reader. Fixture
  `bacon-comment-first-line` changes. *Recommended: (b).*
- **P9 - A conversion that overflows.** Only a depth beyond about 1.8e307 mm: the engine refuses it (maintainer, 29 Nov 2026) and
  JavaScript writes `Infinity` into the text. (a) Keep; (b) JavaScript refuses too: `baconToAgeText` throws an error with code
  `UNSUPPORTED_INPUT` and field `table_text`, which the page's existing handler shows as the engine's refusal, writing nothing. Fixture
  `bacon-depth-overflow-mm` records the refusal in both. *Recommended: (b).*
- **P10 - The age unit «yr BP» (R).** The unit select offers `ka`, `yr BP` and `Ma`, but `baconBoxText` knows `a`, `ka`, `Ma` and divides
  by 1000 for `yr BP` (card "Also" (1)), so Bacon ages in yr BP are 1000 times too small under a header that says yr BP. Found while
  checking: `core.js::AGE_YEARS` (`unitFactor`) and `columns.js::AGE_TO_KA` lack `yr BP` too, so a record whose ages are in ka imported
  into a core in yr BP is not converted (factor 1, `columns.js::addRecordFromTable`), the record unit select (a, ka, Ma) cannot preselect
  the core's unit, and the core column's age display unit (`logStyleOf`) cannot convert from yr BP. (a) Fix only the Bacon divisor;
  (b) one table of years per age unit, `core.js::AGE_YEARS` with `'yr BP': 1`, used by `baconBoxText`, `unitFactor` and `columns.js`
  (`AGE_TO_KA` derived from it); the record dialog preselects `a` for a core in yr BP; the page sends `age_divisor` 1, so `core.bacon/1`
  is unchanged (its columns are labelled `a`). The saved unit text `yr BP` stays. Records imported earlier keep their stored values.
  *Recommended: (b).*
- **P11 - Changing the age unit of a Bacon model (R).** Changing the centre converts the stored table (`age.bacon`) again; changing the
  age unit does not, so the box keeps numbers of the old unit under the new name (ka numbers called Ma). (a) Keep; (b) with a stored
  Bacon table, an age-unit change converts it again as a centre change does (engine: `core.bacon/1`), header included; a plain age text is
  only relabelled, as today; (c) keep, with a warning. *Recommended: (b).*
- **P12 - Projects saved with the «yr BP» bug.** Their `age.text` holds the ÷1000 numbers. (a) Nothing; the CHANGELOG tells users to open
  the table again; (b) on load, a notice for each core in yr BP with a stored Bacon table; (c) on load, for each such core, convert its
  stored table with the old divisor 1000 (JavaScript, or `core.bacon/1` with the engine on); only when the data lines of the saved text
  equal that conversion exactly (an unedited buggy conversion) is the table converted again with divisor 1 and the text replaced, and a
  message names the cores; an edited text is left as it is; a refusal leaves it and is shown. The new text is written at the next save.
  *Recommended: (c)*: nothing a user edited changes, and no notice repeats after the repair.

Formulas (`sheet.js`, `kernels/formula.py`):

- **P13 - A string or name acting as an operator.** In five places the parser reads only a token's text, so `2 "^" 3` = 8, `[-]5` = −5,
  `sum(1 "," 2)` = 3. (a) Keep; (b) only operator tokens act as operators: a string or name there is an operand (`[-]` is the column
  named `-`) or a syntax error (`2 "^" 3` gives `extra`). No real formula is affected. *Recommended: (b).*
- **P14 - `mean`, `std`, `median` read only their first argument (R).** `mean(a, b)` = `mean(a)` while `sum(a, b)` uses both (Z9 kept
  it); in the free sheet `=MEAN(A1, A2)` gives A1. (a) Keep; (b) every argument, pooled as `sum` and `count` and as a spreadsheet's
  `AVERAGE`, `STDEV`, `MEDIAN` (also `average`, `stdev`); the row-wise mean of two columns stays `([a] + [b]) / 2`; (c) more than one
  argument is `argKind`. The corpus entry `mean(a, b)` changes. *Recommended: (b).*
- **P15 - Numeric arguments of `movavg` and `round`.** `movavg(x, n)` reads a text n as a number (`"5"`), a missing n as 0 and NaN bounds
  as 0, and a negative n takes ECMAScript `slice` windows from the end (`movavg(x, -3)` on 8 rows: row 0 the mean of rows 2-6, the others
  missing); `round(x, d)` reads a text d as a number and a missing or NaN d as 0. (a) Keep; (b) n and d must be present (finite) numbers,
  otherwise `argKind`; `movavg` also needs n ≥ 1; `round` keeps truncating d and requiring 0-100; an argument not given keeps its default
  (3, 0); the negative-n branch of the cost rule (contract §9.12 "Cost") goes. `movavg(x, 5)`, `round(x, 2)` are unchanged; fixture
  `bounds-cost` changes. *Recommended: (b).*
- **P16 - `movavg` with an even n.** `movavg(x, 4)` averages 5 rows (2⌊n/2⌋ + 1, stated in TECHNICAL §17.3). (a) Keep, documented;
  (b) an even n is `argKind`; (c) exactly n rows with an asymmetric window. (b) and (c) change or break saved columns of users who wrote
  an even n. *Recommended: (a).*
- **P17 - Values that are not finite.** Scalar results are not filtered (`if(exp(1000), 1, 2)` = 1, `if(sqrt(-1), 1, 2)` = 2), and
  `movavg`, `diff`, `cumsum` and `if` can leave ±Infinity or NaN cells in a computed column for later formulas (contract §9.12
  "Differences" 3), although TECHNICAL §17.3 says a computed column holds only numbers and missing values. (a) Keep; (b) a value that is
  not a finite number is missing at every step (scalars as cells, every cell a function produces), so computed columns hold only numbers
  and missing values. Only overflows and domain errors are affected; fixture `overflow-kept` changes. *Recommended: (b).*
- **P18 - A missing or text condition of `if` (R, *rare*).** A missing, text or absent scalar condition picks by truthiness (missing:
  the second branch; `"a"`: the first), while a missing cell of a column condition gives missing (Z9 kept it). `if(mean([x]) > 5, 1, 0)`
  on a core whose `x` is empty gives 0 in every row. (a) Keep; (b) such a condition gives missing in every row, as a missing cell does.
  Fixture `if-truthiness` changes. *Recommended: (b).*
- **P19 - `round(-0.4)` is −0.** The program writes −0 as `0` everywhere (`Number::toString`, CSV) and NumPy's `round` also gives −0.0;
  only `sedcoretool.formulas` shows `-0.0`. (a) Keep; (b) +0. *Recommended: (a)*: nothing visible changes.
- **P20 - `log` is the natural logarithm; `sum()` of nothing is 0.** As in R, NumPy and JavaScript and as TECHNICAL §17.3 says, while a
  spreadsheet's `LOG` is base 10. (a) Keep both; (b) `log` becomes an error asking for `ln` or `log10` (saved formulas fail visibly);
  (c) `log` becomes base 10 (saved columns change silently). *Recommended: (a).*

Interface (`sheet.js::tokenize`, `computedcolumns.js`, `datatab.js`, `multiproxy.js::addImported`):

- **P21 - `badChar` outside the BMP** (card "Also" (4)). With the engine off, `a + 😀` reports the lone unit `\ud83d` (shown as �); with
  the engine on the page shows the whole character. (a) Keep; (b) `tokenize` reports the whole code point (also in the free sheet). No
  result changes; contract §9.12 "Differences" 6 goes. *Recommended: (b).*
- **P22 - One error per computed column for every core** (card "Also" (3)). `applyComputedColumns` sets `col.error` core by core, so a
  formula that fails in one core and succeeds in a later one shows **no** error (the success clears it), and different failures show the
  last core's (with the engine, the last result to arrive). The translated `error` text is also written into the project file (`sheet:
  S.sheet`), although loading never reads it (Z13). (a) Keep; (b) errors per core, kept on the core at run time and never saved; the
  formula form lists each core where it fails with its error (the first five, then "and n more"); the project file no longer holds
  `error`; (c) one combined message ("fails in n cores: first error"). *Recommended: (b).*
- **P23 - An import merged with the previous age model (R)** (card "Also" (2)). `addImported` merges age-only and depth-based imports of
  a core with `core.ageModel?.model` and only then applies the imported age text; with the engine on, the new text's model is not even
  published yet. The merged depths are stored in `core.imp` and saved: re-importing a core table with an updated age model places its
  age-only rows at the depths of the old one. (a) Keep and document; (b) when the import brings an age text, the merge uses that text's
  model (JavaScript: parsed first; engine: `core.age_model/1` requested and awaited, so `addImported` and its callers become
  asynchronous; a failure rejects that core visibly and merges nothing with another model); otherwise the core's current model, as today.
  Only imports that bring a new age text and mix age-only with depth rows change; existing projects keep what they hold.
  *Recommended: (b).*

#### Decisions for slice (d) (A4)

Collected by design card A4 (30 Nov 2026) after the rule of 28 Nov 2026 (AGENTS §4 "Migrating a method to Python": the JavaScript is a
reference, not the specification), so that they are answered once (AGENTS §6). Read in the code at `bd08d51`, not run unless stated:
`geo.js` (`buildSamples`, `resample`, `featureSeries`, `coreAges`, `coreConverter`, `intervalsOnAxis`, `createIntervalLookup`, `colStats`,
`fitSampleTransform`, `transformSample`, `labelSamples`, `ruleMatches`, the five classifiers, `predictLabel`, `crossValidateSteps`,
`mapSummary`), `multiproxy.js` (`normalizeGeo`, `geoComputeSamples`, `trainClassifier`, `predictRun`, `syncCurrent`, `geoTestCore`,
`renderGeoMap`, `valueLayer`), `interp.js`, `plot.js` (`fitCurve`, `polyfit`, `plotStats`, `pearson`), `engineages.js::request`. **(R)**
marks a decision whose recommended option changes results users see on plausible data (CHANGELOG "For users"); *rare* marks one that
changes them only for unusual or malformed files. The prefix is W because D is taken by ARCHITECTURE's decisions. The implementation cards
below (M8.5.9a-M8.5.15) name the decisions they wait for. **Answered 30 Nov 2026: the maintainer approved W1-W26 as recommended.**

General:

- **W1 - Earlier decisions under the new rule.** Y1 and Y2 are done. Y3 (the first method of slice d is an *exact port* of `buildSamples`)
  becomes: the first method is still `multiproxy.samples/1`, with the JavaScript's rules except the differences W11-W15 decide. Y4 stays as
  the declared tolerances of kind (1) for every value whose rule is kept (exact grids, core indices, missing pattern, resampled raw values,
  converted depths and ages, 0/1 columns; 2 units in the last place for `log10`; |Δ| ≤ 1e-12 · max(1, |reference|) for means, standard
  deviations, z-scores and model variables; sums in row order), and "labels exact, a differing label shown to the maintainer" stays for the
  deterministic paths (samples, rules, kNN and naive Bayes); stochastic classifiers are checked by W18's references instead. Y5 is changed by
  W16 (three values, no `/2`, Python only). Y6, Y8, Y10 are kept; Y7 is kept with the names of W9; Y9 is kept and extended by W7. Y11 is
  superseded by W18. (a) As stated; (b) keep Y3, Y4 and Y11 as exact ports (then W18 (a)). *Recommended: (a).*
- **W2 - Where each difference goes; method names.** (a) A *bug* of the JavaScript (a hang, leakage, a silent second implementation: W13,
  W14, W23) is fixed in JavaScript as well, in its own card, with tests that fail before the fix; a *quirk* or an *improvement* (W11, W12,
  W16, W18, W20-W22, W25, W26) is made only in Python and the JavaScript keeps its behaviour until the engine is the default. Each method's
  contract carries a table "Differences from the JavaScript" (kind 1, 2 or 3, the rule, the fixtures that show it): it is the list for the
  maintainer and for the CHANGELOG at the switch (AGENTS §4). With the engine off, a setting or result that exists only in Python (W16's
  `interval_mean` and `auto`, Y6's metrics) is shown as unavailable with a note, never computed another way (AGENTS §3.6). Method names stay
  `/1`, as P1 decided for slice (a): no result of these methods is saved and the engine ships with the page. (b) Every quirk fixed in both
  implementations, as card M8.5.8p did (more JavaScript work on code that M8.6 removes); (c) everything in Python only, bugs included (the
  JavaScript keeps a hang and an optimistic core test until M8.6). *Recommended: (a).*
- **W3 - The paths of slice (d), their order and what belongs elsewhere.** (a) In this order: (1) samples, `multiproxy.samples/1` (cards
  M8.5.9a-M8.5.13); (2) interval averaging (Y5, W16; M8.5.13a); (3) labels, `multiproxy.labels/1` (M8.5.13b); (4) the classifier kernels
  (M8.5.13c), the batch lane (M8.5.14), training with cross-validation and the core test (batch) and prediction (interactive) (M8.5.14a-b);
  (5) the map grid, `multiproxy.map_grid/1` (M8.5.14c); (6) plot fits and statistics, `plot.fits/1` (M8.5.14d); one timing card for (3)-(6)
  (M8.5.14e) before their interface cards (M8.5.14f-i); the public functions (M8.5.14j); the gate (M8.5.15). Elsewhere: the ichnotaxa model
  (`learn.js::TaxonModel`, which calls `geo.js::fitModel` for `rf` and `nb`) and nested model selection go to slice (c), which reuses (4)'s
  kernels; age-model ensembles to M6.5; permutation importance and regression with intervals to M6.4; the record, catalogue and interval
  readers stay the JavaScript import boundary (as Z16; M8.6's inventory). (b) Each path through its interface before the next starts (Z2
  (c)); (c) the classifiers before the samples interface. *Recommended: (a)*: the pattern of slice (a); the samples interface comes early
  because every later path reads samples, and the JavaScript classifiers keep working on the engine's samples meanwhile (W15).
- **W4 - How the methods share samples.** Every method after samples needs them. (a) Each multiproxy method receives the same project inputs
  (family `core<k>`, table `intervals`, `settings`) and builds the samples itself with one kernel (`kernels/samples.py`); the worker may keep
  the last samples it built, keyed by the inputs key and the sample settings, within the session budget and dropped first when memory is
  needed (invisible on the wire); the page receives samples only to draw and export them; (b) the page sends the samples it received back as
  inputs (several MiB uploaded per request, limited by §4); (c) a protocol change: results kept resident in the engine and named as inputs
  of later methods. *Recommended: (a)*: no protocol change; the core tables are already resident (M8.4.10) and an edit of one core sends one
  table again.
- **W5 - Dependencies (AGENTS §3.9).** The desktop runtime holds NumPy 2.2, pandas, Pillow and pyvips (`desktop/runtime-lock.json`); no
  SciPy, no scikit-learn. (a) NumPy only in the runtime; scikit-learn and SciPy added to the `dev` extra of `pyproject.toml` as independent
  references in tests only (capability: reference results for the classifiers and linear algebra; cost: a longer CI install, not measured;
  nothing changes for the desktop or offline use); (b) SciPy in the runtime (Qhull Delaunay, `RBFInterpolator`, `cKDTree`, `least_squares`):
  roughly 35-45 MB of wheels per platform (an estimate, not measured), locked by hash on three platforms, a packaging card on the most
  capable tier; (c) scikit-learn with SciPy, joblib and threadpoolctl in the runtime (compiled random forest and k-means, cross-validation
  tools): roughly 50-60 MB more per platform (not measured), scikit-learn's random stream and algorithm details (exact CART thresholds,
  greedy k-means++), and fitted models that can cross the engine boundary only through their public attributes (never pickle). The smallest
  alternative to (b) and (c) is (a): NumPy implementations of the documented algorithms, a few hundred lines each. *Recommended: (a)*; (c)
  is the prepared alternative if the training target of W7 fails with NumPy (card M8.5.14e then stops for the maintainer).
- **W6 - Bounds of hostile input and size of outputs.** (a) Settings: at most 64 variables (`features`), 64 ratios, 128 category columns,
  each name at most 256 UTF-8 bytes; user text only in `settings`, never as table column names (Z12); a step that is a finite number > 0 and
  at most 1,000,000 samples per request, counted before anything is allocated (W13); at most 256 rules of at most 16 conditions; classifier
  parameters within what the program accepts on load (`mlsettings.js`: up to ten times the form's maximum) and a cost bound per method fixed
  in its contract before measuring (as Z18), so that the worst accepted job sends progress at least every 60 s (§9.4) and stays within the
  session byte budget; the map grid at most 400 × 400 cells and 128 points; fits at most 128 series, degree 1-6. Outputs: every table
  within §4 (256 columns, 8 MiB, 1,048,576 rows), checked before computing when the size is known, so that the coordinator never answers
  `INTERNAL` for it (as `core.columns/1`); a larger result is refused (`LIMIT_EXCEEDED`) and the page shows it; `summary` holds counts only
  (confusion matrices and metrics are tables). (b) The same bounds in the engine only. *Recommended: (a).*
- **W7 - Timing targets, fixed before measuring** (primary reference host, warm, from the request to the decoded result; the matched formula
  still reported). (a) `multiproxy.samples/1` on the demo (15 cores, step 0.5 ka, 9 variables and the demo's layers) and on a generated
  project of 20 cores × 1,000 rows × 10 variables: p95 ≤ 300 ms (Y9) for the first request, a changed step, one core changed and nothing
  changed; `multiproxy.labels/1`, the demo with its example rule: p95 ≤ 300 ms; `multiproxy.predict/1`, the demo with a resident random
  forest of 100 trees: p95 ≤ 300 ms; `multiproxy.map_grid/1`, 128 points: a 90-cell grid p95 ≤ 150 ms and a 400-cell grid p95 ≤ 500 ms for
  every method; `plot.fits/1`, 10 series × 5,000 points with a polynomial of degree 6: p95 ≤ 150 ms; `multiproxy.train/1` (batch), the
  demo's classifier (random forest, 100 trees, 9 variables, leaving one core out): median ≤ max(1.5 × the JavaScript median, the JavaScript
  median + 2 s), progress at least once a second, cancellation acknowledged within 250 ms, and the samples target still met while it runs
  (Y10). A failed target stops that path's interface card until the maintainer decides (Z14). (b) Other numbers. *Recommended: (a).*
- **W8 - Saved fields.** (a) One optional field `geo.settings.resample` (W16): an absent field is `interpolate`; new projects get the default that W16 and card
  M8.5.13a settle. On
  load, in both modes and for malformed files only, with the existing reset toast (`load.mlReset`): a `step` that is not a finite number
  > 0 becomes 1; a `maxGap` that is not a finite number ≥ 0 becomes `null` (automatic); `axis`, `scaling`, `missing` and `resample` outside
  their values become their defaults. Older files open unchanged; nothing else in `geo` changes. (b) No new field (then W16 (a)).
  *Recommended: (a).*
- **W9 - Public functions of slice (d)** (Y7; additions, not in `sedcoretool.__all__`). (a) `sedcoretool.multiproxy`: `SampleSettings`
  (frozen), `build_samples(cores: Mapping[str, DataFrame], settings, *, intervals=None, layers=None) -> DataFrame` (one row per sample:
  `core`, `x`, `depth`, `age`, then `raw`, `t`, `zc`, `f` per variable and the 0/1 category columns), `label_samples(samples, *, intervals,
  rules, layer, use_rules=True) -> DataFrame`, `Classifier` (frozen: method, params, seed), `fit(classifier, X, y) -> Model` (the frozen
  arrays of W19), `predict(model, X, *, min_prob=0.0) -> DataFrame`, `cross_validate(...) -> CrossValidation` (Y6's metrics included);
  `sedcoretool.maps.interpolate_grid(points, bbox, nx, ny, *, method="idw", **options) -> tuple[ndarray, dict]`;
  `sedcoretool.fits.fit_curve(x, y, kind, *, degree=2, window=5)` and `series_statistics(y, x=None)`. Each calls the kernels and methods; no
  second copy of a formula. (b) Only `build_samples` and `interpolate_grid`; (c) other names. *Recommended: (a).*
- **W10 - What stays in JavaScript.** (a) Drawing and presentation: record and band columns, maps (SVG, display projections, zoom, frames,
  colour ramps, contour lines, the land mask, scale bar, backgrounds), the plot SVG and the equation text; the per-core map summary
  (`mapSummary`: window means and the dominant class of the engine's samples and predictions, a display aggregation that M8.6's inventory
  decides, as Z3); interval editing (`tidyIntervals`, `orphanIntervals`, `segmentsFor`, accepting predictions as intervals: they write saved
  intervals, not results); the import readers (W3); display conversions of intervals (`intervalsOnAxis` in `datatab.js`, `segmentsOnAxis`;
  as Z3). `geo.js`, `interp.js` and `plot.js` stay as the engine-off path until M8.6. (b) As (a), with the map summary also in Python.
  *Recommended: (a).*

Samples (`geo.js::buildSamples` and its helpers; contract §9.9):

- **W11 - Grid points by multiplication (*rare*).** `buildSamples` builds the grid by repeated `g += step` from `ceil(min/step)·step`,
  tests `g ≤ max + 1e-9` on the unrounded sum, and stores `+g.toFixed(10)`. The accumulated rounding is removed by the 10 decimals for every
  point but the end test, which can add or drop the last point next to the maximum after many steps. (a) Keep; (b) point i is
  `(k0 + i) · step` with `k0 = ceil(min/step)`, kept while `(k0 + i) · step ≤ max + 1e-9`, then rounded to 10 decimals by `toFixed`'s rule
  (half away from zero on the exact binary value). *Recommended: (b).*
- **W12 - Values that are not finite (*rare*).** `resample` treats only `null` as missing, so NaN and ±Infinity are present values (sorted
  with an inconsistent comparator), while `core.js::seriesSampler` (the core-column CSV) drops them; a ratio `v / d` can overflow to
  ±Infinity, and `log10(+Infinity)` is +Infinity, which turns the mean and every z-score of that variable into NaN. (a) Keep; (b) a value
  that is not a finite number is missing at every step (input cells, ratios, logarithms), as P17 decided for formulas. *Recommended: (b).*
- **W13 - Step, grid size and settings read from a project file (bug, both).** `normalizeGeo` does not check `settings.step`: a file with a
  step of 0 or a negative step makes the grid loop of `buildSamples` endless (the page hangs when Multiproxy computes samples); a tiny step
  (the form accepts 1e-6) asks for millions of sample objects; a `maxGap` written as text disables the gap rule and a negative one empties
  every interpolated value. (a) W8's load rules in both modes; W6's bound of 1,000,000 samples in both: the JavaScript builds no samples and
  shows a message (`geo.tooManySamples`), the engine refuses with `LIMIT_EXCEEDED` naming `settings.step`; (b) only the engine. *Recommended:
  (a).*
- **W14 - Ages used by Multiproxy with the engine on (bug, engine mode).** `geo.js::coreAges` returns `core.age` or, when it is `null`,
  parses `core.ageText` with `parseAgeModel` and interpolates in JavaScript. With the engine experiment on, `core.age` holds only imported
  ages, `null` for a core without them, while `core.ages/1` is pending (`engineages.js::request`), so `buildSamples`, `geoFigureVars` and `buildGeoLog` (and `coreAges`'
  callers in `figures.js` and `app.js`) compute ages in JavaScript at that moment: a silent second implementation (AGENTS §3.6), not covered
  by a test. (a) With the engine on, Multiproxy waits while any core's ages, record depths or computed columns are pending
  (`coreEnginePending`, as the classification CSV already does) and shows the pending state; the samples request carries the merged `age`
  column, never `ageText`; the callers in `figures.js` and `app.js` follow the same rule; (b) remove the parse from `coreAges` in both modes
  (the merged `core.age` already holds the model's ages when there is one). *Recommended: (a).*
- **W15 - What the samples method returns.** JavaScript samples hold `raw`, `t`, `zc` and `f` for every variable plus the 0/1 columns; at 9
  bytes a cell, a table of 4 + 4F + C columns reaches the 8 MiB of §4 at about 21,000 samples for 10 variables. (a) Output `samples`: `core`,
  `x`, `depth`, `age`, `raw<j>`, `t<j>` only for the variables with a logarithm (otherwise t is raw), `cat<m>`; output `stats`: one row per
  core and one global row with `mu<j>` and `sd<j>` (what `colStats` gives); the page rebuilds `zc` and `f` with the same operations
  ((t − μ)/σ, 0 for a missing value; global, core or none), which gives the same doubles in both languages (one subtraction and one division
  of identical operands); a result beyond §4 is refused visibly and card M8.5.12 measures where real projects stand (as Y8); (b) all four
  copies (refused much earlier); (c) one output table per core (a contract change: output families). *Recommended: (a)*, and (c) if card
  M8.5.12 shows plausible projects beyond the limit.

Interval averaging (council card S5, Y5):

- **W16 - Interval averaging, revisited (R** for projects that choose it and for new projects**).** Y5 (c) approved a setting and a method
  `multiproxy.samples/2`. (a) As Y5 (c); (b) a setting `geo.settings.resample` with three values: `interpolate` (today; the value of an
  absent field); `interval_mean` (the mean of the samples with g − step/2 ≤ x < g + step/2; a window without a sample takes the interpolated
  value with the gap rule, so a record sparser than the step is not emptied); `auto` (per core and variable, `interval_mean` when the step
  exceeds that series' median spacing, otherwise `interpolate`), the default of new projects. The method keeps `/1` (W2); Python only; with
  the engine off the select is disabled with a note, and a project holding `auto` or `interval_mean` shows a notice that its samples are
  interpolated. Before `auto` becomes the default for new projects, card M8.5.13a shows the maintainer the demo's comparison (classifier
  accuracy and balanced accuracy leaving one core out, and one record drawn both ways); (c) as (b) without `auto`. *Recommended: (b).*

Labels (`labelSamples`, `ruleMatches`):

- **W17 - Labels and rules.** Read as documented (TECHNICAL §18.3): a described interval first, then the first enabled rule of the layer;
  `z>`/`z<` compare `zc` unless the raw value is missing, `>`/`<` the raw value. Two quirks: a condition naming a variable that is not among
  the chosen ones makes its rule never match, silently; a `z` condition on a 0/1 category column compares 0 or 1, not a z-score. (a)
  `multiproxy.labels/1` (interactive; W4's inputs and the rules in `settings`) returns, per layer, the interval label and the first matching
  rule (category indices), so the page composes "with or without rules" as `labelsFor` does; rules exact; the summary counts, per rule, the
  conditions that name an absent variable and the page shows it (no result changes); the 0/1 comparison kept and documented; (b) labels
  inside the samples result (one request, but every rule edit recomputes and sends all samples again). *Recommended: (a).*

Classifiers (`geo.js` `rfFit`, `knnFit`, `nbFit`, `kmeansFit`, `mlpFitSteps`, `predictLabel`):

- **W18 - The five classifiers (supersedes Y11) (R).** A bit-exact port is possible only by repeating JavaScript's operation order (no
  vectorisation, so the random forest and k-means would be slow in Python; not measured) and is impossible for the neural network (`exp`,
  `log`, `tanh` and `cos` are not guaranteed to be correctly rounded in either language, and training amplifies a last-bit difference). (a) Exact ports with
  mulberry32 (Y11 (a)); (b) NumPy implementations of the documented algorithms (TECHNICAL §18.4-§18.5: the same parameters and defaults,
  quantile thresholds, balanced weights, the vote 1/(d + 0.05), the smoothing rule, k-means++ with restarts, Adam with the same early
  stopping), vectorised, on NumPy's PCG64 seeded by the classifier's `seed` (generator and its version in the provenance, §9.3), checked
  against independent references in tests (W5 (a)): kNN and naive Bayes probabilities equal scikit-learn's, configured alike, within 1e-12
  relative; the random forest (with `bins` at least the number of distinct values) and k-means compared with scikit-learn by accuracy and
  inertia within bands written in the card before running; the network by a finite-difference gradient check, determinism for a seed and an
  accuracy band on the demo. The stochastic methods' results change once (another random stream); the demo's accuracy and balanced accuracy
  leaving one core out, JavaScript against Python, are shown to the maintainer. (c) scikit-learn in the runtime (W5 (c)). *Recommended: (b).*
- **W19 - Where a trained model lives.** Today a model lives in the page's memory, is retrained at opening (TECHNICAL §18.4) and predicts
  every sample, new cores included, with the transform frozen at training. (a) `multiproxy.train/1` returns the model as documented tables
  (random forest: nodes and leaf probabilities; kNN: the training matrix and labels; naive Bayes: means, variances, priors; k-means: centres;
  network: one weight table per layer; and the frozen transform and column names); the page keeps them in memory (never saved: retrained
  at opening, as today), uploads them once as resident tables and names them in each `multiproxy.predict/1` (interactive); the format is in
  the contract and is validated as hostile input; a model beyond the §4 and §9.7 limits is refused visibly and card M8.5.14e measures its
  size; (b) models held in the batch worker's memory (new engine state, lost when that worker stops after 30 s idle; predictions wait for
  it); (c) no stored model: every prediction retrains (seconds after each edit). *Recommended: (a).*
- **W20 - Order of classes and ties (*rare*).** The order of classes differs per method (first appearance in the training labels for the
  forest and naive Bayes; neighbour order for kNN's output; sorted for the network), and `predictLabel` keeps the first of equal
  probabilities in that order; `mapSummary`'s dominant class likewise. (a) Keep per method; (b) classes in the target layer's category order
  (`layer.cats`; groups G1…Gk for k-means), a tie going to the first in that order, in every method and in the map summary. *Recommended:
  (b).*
- **W21 - Small quirks of the JavaScript classifiers (*rare*).** Naive Bayes' largest variance uses `std(...) || 1`, so a constant column
  counts as variance 1 in the smoothing term; kNN distances by `Math.hypot` and the network's means as Σ x/n (kind 1 noise); `mtry` is √d
  rounded (documented); k-means picks duplicate centres when every point lies on a centre. (a) Keep all; (b) naive Bayes: a constant
  column's variance is 0 in that maximum (the formula of §18.4); the others kept. *Recommended: (b).*

Cross-validation and evaluation (`crossValidateSteps`, `trainClassifier`, `geoTestCore`):

- **W22 - Scaling inside the folds (R, small).** With global scaling, the folds rescale numeric columns with the *sample* standard
  deviation (n − 1), while the final model's transform (`fitSampleTransform` → `colStats`) uses the population one. (a) Keep; (b) the
  population standard deviation in both, as TECHNICAL §18.2 states. *Recommended: (b)*: a fold's model then follows the final model's
  procedure; metrics change in the last digits on most data.
- **W23 - The core test leaks (bug, both) (R).** `geoTestCore` trains on the samples' `f`, scaled with the mean and standard deviation of all
  samples (the tested core and reserved cores included), without the per-fold refit that training and cross-validation use; and with a
  classifier not yet trained, `syncCurrent` takes `labelsFor`, which does not hide reserved cores, so their labels can train the test. (a)
  In both: the test fits the transform on its training rows (`fitSampleTransform`, `transformSample`) and hides reserved cores' labels; the
  engine's `multiproxy.core_test/1` does the same; (b) only the engine. *Recommended: (a).*
- **W24 - What an evaluation reports.** Folds with fewer than two training classes or nothing to score are skipped silently (and still
  counted in `folds`). (a) The result reports the folds used and the folds skipped with their reason, and Y6's metrics (n_eff per core and
  summed, event recall, boundary error median and 90th percentile); the existing metrics are otherwise unchanged; (b) as today, plus Y6.
  *Recommended: (a).*

Maps and plots:

- **W25 - The map grid (`interp.js::interpolate`) (*rare*).** (a) `multiproxy.map_grid/1` ports the documented methods (TECHNICAL §19.5) to
  NumPy: the Lambert equal-area projection in km, the 10 m merge, inverse distance, nearest neighbour, moving average, linear triangulation
  (Bowyer–Watson), radial basis functions and the thin-plate spline, ordinary kriging with the same grid-search variogram fit and n_h/h²
  weights, the convex hull. Differences: linear systems by `numpy.linalg.solve` with a declared singular rule (reciprocal condition number
  below 1e-12 → inverse distance with today's warning) instead of the relative pivot of `interp.js::solve`; tolerances, declared before
  comparing: exact for nearest neighbour, moving average and the cell mask, 1e-12 relative for inverse distance and triangulation, 1e-8 of
  the value range for radial functions and kriging; a property test that triangulation estimates every cell inside the hull (a hole is a bug
  of the port or of the JavaScript, reported). (b) SciPy (`Delaunay`, `RBFInterpolator`; W5 (b)); (c) keep it in JavaScript. *Recommended:
  (a).*
- **W26 - Plot fits and statistics (`plot.js`) (R).** `polyfit` solves the normal equations with raw powers x^(i+j) (up to x^12 for degree
  6) and an absolute pivot threshold of 1e-14: with ages in years or depths in millimetres the matrix is badly conditioned and the
  coefficients lose most of their digits (expected from the formula; not measured here). (a) `plot.fits/1` (project scope, family
  `series<k>`) computes the same fits and statistics, polynomials by least squares on centred and scaled x (NumPy `Polynomial.fit`; kind 3,
  checked against hand-computed fits and `numpy.polyfit`); exponential, power, logarithmic, moving average, R² and the statistics as
  TECHNICAL §17.5 documents; the plot is drawn without the fit while it is pending; the equation text stays in JavaScript; (b) fix the
  conditioning in JavaScript and leave fits to M6.2/M6.4; (c) keep. *Recommended: (a).*

#### M8.5 cards

Written by design card A1 from [contract §9](roadmap-engine-contract.md#9-methods-of-section-core-and-project-scope-methodrun-card-a1).
Every behaviour change is behind the existing engine experiment flag (no new flag); every card records the lines of `app.js` before and
after. The order is the order of this list; cards written later go before the gate card of their slice and take the number of the card they follow with a letter suffix
(M8.5.6b, M8.5.8a-o), so that numbers named elsewhere stay valid.

- [x] **M8.5.1 - Operation table in the coordinator** (done 22 Nov 2026, development gate).
  - *Goal:* `Coordinator.dispatch` looks operations up in a table (contract §9.5) instead of a chain of conditions; nothing changes on the
    wire or in behaviour.
  - *Read first:* contract §9.5 and §3 (operations, errors); `engine/server.py` (`receive`, `dispatch`, `store_operation`, `submit_mask`,
    `admit_analysis`); `desktop/engine.js` (`OPERATIONS`); `tests/app/engine-ipc.test.mjs` (how it compares with `specs.py`).
  - *Change:* `src/sedcoretool/engine/server.py`; a test comparing the table with `desktop/engine.js` `OPERATIONS`.
  - *Do not touch:* responses, error codes and fields, the order of answers (mask requests still answered from `MaskIO`), `desktop/`, methods.
  - *Model:* most capable, effort medium (the dispatcher is the boundary for hostile requests; behaviour-preserving).
  - *Steps:* (1) `Operation(kind, handler)` and the table, kinds `control`, `job`, `mask`; `hello` alone before the handshake. (2) Each
    branch becomes a handler method, body unchanged. (3) `dispatch`: handshake check, lookup (`UNSUPPORTED_METHOD` when unknown), handler.
  - *Tests:* every existing engine test unchanged (`pytest tests/test_engine*.py`); the comparison test; `npm test`; `tests/e2e/desktop.mjs`
    engine on.
  - *Done when:* no `if operation ==` chain is left in `dispatch` and these checks pass; development gate.
  - *As built:* `server.py`: module-level `OPERATIONS` maps each of the 28 operations to `Operation(kind, handler)` (`control` 11 rows incl.
    `hello`, `job`: `section.analyze`, `buffer.digest`, `pyramid.build`; `mask`: the 14 `MASK_OPERATIONS`); each former branch is a
    `Coordinator` handler `(request, data)` with its body unchanged; `dispatch` = handshake check (`HANDSHAKE`), lookup, handler. Tests added
    in `test_engine_transport.py`: the table equals `desktop/engine.js` `OPERATIONS` and the contract kinds; refusals before the handshake
    and of unknown/unconfigured operations. Checks (Windows): engine pytest 195 passed/2 skipped before, 197/2 after; ruff clean; `npm test`
    646/646; `desktop.mjs` engine on passed. `app.js` 4,647 lines before and after.
- [x] **M8.5.2 - `method.run` in the engine** (done 22 Nov 2026, development gate).
  - *Goal:* the coordinator runs any method of its method table with scope, priority, superseding, declared dimensions and table outputs
    (contract §9.1-§9.4, §9.6, §9.7); test-only probe methods exercise every scope; no production method uses it yet.
  - *Read first:* contract §9, §3 (job execution, the `section.analyze` row), §4 "Tables"; `engine/specs.py`; `engine/server.py`
    (`admit_analysis`, `resolve_inputs`, `adopt_results`, `start_next`, `poll`, `job.cancel`); `engine/method_worker.py::run`;
    `engine/worker.py::MethodJob`; `engine/buffers.py` (handle limit); `tests/test_engine_tables.py` (the probe of M8.4.10).
  - *Change:* `engine/specs.py` (`MethodSpec`; `section.intervals/1` described in it), `server.py`, `method_worker.py` (declared dimensions,
    table outputs, `summary`), `worker.py` (`accepts`), `buffers.py` (1,024 handles); tests; contract §3 (handle limit).
  - *Do not touch:* `section.analyze` on the wire and its results; `methods/section_intervals.py`; `desktop/`; `app/`.
  - *Model:* most capable, effort high (protocol, queue and cancellation semantics; hostile input).
  - *Steps:* (1) `MethodSpec` and a test that each method module agrees with its entry. (2) Admission of `method.run` in the order and
    with the field names of §9.2, families included. (3) Two waiting queues ordered as §9.4; superseding by (method, target). (4)
    `inputs_key`; adoption generalised (declared dimensions, empty result, tables, summary ≤ 8 KiB); `section.analyze` uses the same path
    and keeps its answer. (5) 1,024 handles.
  - *Tests:* probe methods registered only by the test's worker script, one per scope (`probe.section/1` sums a mask, `probe.core/1` returns
    a table's column sums as a table output, `probe.project/1` sums a family of up to 128 tables), through the real coordinator and worker,
    exact; one refusal per row of §9.2, a family with a gap, 129 members, wrong scope or priority, a settings hash that does not match;
    superseding (a waiting job answered `cancelled`, a running one cancelled, another target untouched); a waiting interactive job starts
    before an earlier waiting batch job; `BUSY` at the fifth waiting job of one priority; an empty result; an oversized summary is
    `INTERNAL`; equal `inputs_key` for equal bytes under different revisions. `pytest tests/test_engine*.py`, `ruff`.
  - *Done when:* these and every existing engine test pass; development gate.
  - *As built:* `specs.py`: `MethodSpec(name, scope, inputs, families, priorities, dimensions, tables, deadline, same_shape)`, `Family`,
    `METHOD_SPECS` (`section.intervals/1`, inputs = `METHOD_INPUTS`). `server.py`: `method.run` is a `job` operation; `admit_method` checks
    §9.2 in order; `resolve_inputs` checks fixed names and contiguous complete families (≤ 416 names); `WaitingJobs` holds two queues of 4
    (`BUSY` beyond, interactive first; other jobs wait as interactive); `enqueue` supersedes by (method, target); `adopt_results` serves both
    operations (dimensions ≥ 0, empty result without a buffer, table outputs checked against §4 limits and cells, summary ≤ 8 KiB else
    `INTERNAL`, response must fit one frame, which `section.analyze` now also refuses as `INTERNAL` instead of ending the session);
    `inputs_key`, `queued_ms`. `method_worker.py` passes `tables`/`summary` and refuses non-zero missing slots. `buffers.py`: 1,024 handles,
    empty columns allowed. Not built: progress events and the 60 s stall of batch methods (§9.4), with the first batch method.
    `desktop/engine.js` does not allow `method.run` yet: the M8.5.1 table test excepts it, **M8.5.3 removes that exception**. Tests:
    `test_engine_method_run.py` (19; probes per scope through the real worker; 7 seeded faults all caught). Checks (Windows):
    `check_all --desktop` passed (pytest 994/9 skipped, engine 216/2 vs 197/2 before; `npm test` 646/646; typecheck; ruff; desktop e2e
    engine off and on). `app.js` 4,647 lines before and after.
- [x] **M8.5.3 - `method.run` from the page** (done 22 Nov 2026, development gate).
  - *Goal:* the page can request `method.run` through the main process and decode its columns and tables; no interface uses it yet.
  - *Read first:* contract §9; `desktop/engine-ipc.js` (`analyzeSection`, `ANALYSES`, token limit), `desktop/engine.js` (`OPERATIONS`,
    `ADVERTISED_METHODS`, timeouts), `desktop/preload.js`; `app/js/engineclient.js` (`analyze`, `ensureTable`, `put`, `unpack`),
    `app/js/tablesnapshot.js`, `app/js/residentstore.js`.
  - *Change:* `engine-ipc.js` (`runMethod` with the closed fields of §9.2, a mirror of the method table, 1,024 tokens per page),
    `engine.js` (allow `method.run`; deadline by priority), `preload.js` (`runMethod`), `engineclient.js` (`run(method, {scope, target,
    revision, priority, inputs}, {signal})` returning `{dimensions, columns, tables, summary, provenance, inputsKey}`; at most 128 resident
    tables), `tablesnapshot.js` (`readTableResult(description, values, valid)`, the inverse of `buildTableSnapshot`, `null` where missing).
  - *Do not touch:* `analyzeSection` and the section path; controllers; `app.js`.
  - *Model:* most capable, effort medium (boundary that validates the page's requests).
  - *Tests:* Node: `runMethod` refuses an unknown field, method, scope or priority, a family gap, another page's token, a call beyond the
    per-page limit; the mirror equals `specs.py`; `run` with a fake bridge decodes columns and tables exactly, an abort cancels, a cancelled
    or failed job rejects; `readTableResult` of `buildTableSnapshot(x)` equals `x` for random tables with missing values. `npm test`,
    `npm run typecheck`, `python tools/build_standalone.py`, `tests/e2e/desktop.mjs` engine on and off.
  - *Done when:* these pass; development gate. The first desktop use comes with M8.5.8.
  - *As built:* `engine-ipc.js`: `runMethod` with the closed fields of §9.2, checked in contract order against `METHODS`, a deep-frozen
    mirror of `METHOD_SPECS` (compared with `specs.py` through Python by `engine-run.test.mjs`); inputs only fixed names and contiguous,
    complete family members, at most 416; 1,024 tokens and 9 runs per page; the answer must echo the request and carry exactly the method's
    dimensions and tables, else `INTERNAL` and the result is released; empty columns allowed. `engine.js` allows `method.run` (backstop 10
    min interactive, 20 min batch, derived from 9 × 120 s; M8.5.14 revisits it). `preload.js` `runMethod`. `engineclient.js::run` uploads
    the settings, decodes columns and tables (`tablesnapshot.js::readTableResult`), rejects `AbortError` when cancelled or superseded; 128
    resident tables. The M8.5.2 `engine_only` exception is removed. Tests: `engine-run.test.mjs` (14, including `section.intervals/1`
    through the real engine; 6 seeded faults caught). Checks (Windows): `check_all --desktop` passed (pytest 994/9 skipped, `npm test`
    660/660, typecheck, ruff, desktop e2e engine off and on); standalone build. `app.js` 4,647 lines before and after.
- [x] **M8.5.4 - Contract and reference fixtures of `core.ages/1`** (done 22 Nov 2026, development gate).
  - *Goal:* the contract describes `core.ages/1`, and fixtures made by today's JavaScript fix its expected results.
  - *Read first:* contract §4 "Tables", §7 (numerical parity), §9; TECHNICAL_DOCUMENTATION §5; `app/js/core.js` (`parseAgeModelDetailed`,
    `interpAge`, `interpAgeRange`); `src/sedcoretool/kernels/ages.py`; ARCHITECTURE §5.1 steps 1-2.
  - *Change:* contract §9.8 (new); `tools/make_core_ages_fixtures.mjs`; `tests/fixtures/core_ages/`.
  - *Do not touch:* `core.js` and the callers of `interpAge`.
  - *Model:* fast, effort medium.
  - *Steps:* (1) Contract: scope `core`, priority `interactive`; inputs `settings` (`{version:1}`), table `age_model` (columns `depth`, `age`,
    and `age_min` with `age_max` or neither; nothing missing; at least 2 rows; depth strictly increasing and min ≤ max, as
    `parseAgeModelDetailed` leaves them), table `query` (column `depth`, missing allowed); output table `ages` (`age`, plus `age_min`,
    `age_max` when the model has a range), missing where the depth is missing or outside the model (no extrapolation); summary `{rows,
    outside}`; tolerance 1e-9 declared age units (§7), missing pattern exact. (2) Fixtures from `core.js` on generated models (2 rows, 1,000
    rows, age reversals, with and without range) and queries at every knot, at both ends, just outside, missing and 100,000 random depths.
  - *Tests:* the generator gives the same bytes twice; a Node test re-checks the fixtures against `core.js`.
  - *Done when:* contract entry and fixtures committed; development gate.
  - *As built:* contract §9.8 specifies `core.ages/1` (Y1, Y2, Y4 applied). `tools/make_core_ages_fixtures.mjs` (seeded, `--check`, `--out`)
    writes 8 cases (2.9 MB; the 100,000-depth case as binary `f64le`/`u8` files, marked `binary` in `.gitattributes`) to
    `tests/fixtures/core_ages/` from `core.js`: models of 2 and 1,000 rows, with and without reversals and range; queries at knots, ends,
    just outside, missing and random. `core.js` returns `null` outside the model (no extrapolation) and `NaN` for a `NaN` depth (never sent).
    `tests/app/core-ages-fixtures.test.mjs` (4): byte-identical regeneration, rows recomputed with `interpAge`/`interpAgeRange`. Checks
    (Windows): pytest 994/9 skipped, `npm test` 664/664, typecheck, ruff. `app.js` unchanged.
- [x] **M8.5.5 - Method `core.ages/1`** (done 22 Nov 2026, development gate).
  - *Goal:* the engine computes `core.ages/1` equal to the fixtures within §9.8, through `method.run`.
  - *Read first:* contract §9.8; ARCHITECTURE §5.1 steps 3-5; `methods/section_intervals.py` (shape of `parse` and `run`),
    `methods/validation.py::table`, `kernels/ages.py`, `methods/registry.py`, `engine/specs.py`.
  - *Change:* `methods/core_ages.py`, `registry.py`, `specs.py`, `desktop/engine.js` (`ADVERTISED_METHODS`), the mirror in `engine-ipc.js`;
    tests; TECHNICAL_DOCUMENTATION §5 (implementation line) and §1.4; ARCHITECTURE §2.
  - *Do not touch:* `kernels/ages.py` behaviour (the tests of `depth_to_age` unchanged); `core.js`.
  - *Model:* fast, effort medium.
  - *Tests:* every fixture directly; refusals naming the field (depth not increasing: `UNSUPPORTED_INPUT`, `age_model.depth`; a missing
    model value; one range column without the other; one row); transport through the real coordinator and worker, with cancel and
    superseding. `pytest`, `ruff`, `npm test`.
  - *Done when:* development gate.
  - *As built:* `methods/core_ages.py` (`parse`, `run` on `kernels/ages.py::interpolate_age`, no extrapolation; table `ages`, summary
    `{rows, outside}`); registered in `registry.py` and `specs.py`, mirrored in `engine-ipc.js`, advertised in `engine.js`. Refusal codes
    chosen where §9.8 named none are now written in §9.8. All 8 fixtures match (largest age error 2.3e-13 against 1e-9; missing pattern
    and summary exact). `tests/test_core_ages.py` (29; 3 fixtures through the real coordinator and worker, cancel, superseding; the running
    job ends in milliseconds, so it may end `ok` or `cancelled`). Tests pinning the advertised methods updated. Checks (Windows):
    `check_all --desktop` passed (pytest 1024/9 skipped, `npm test` 664/664, typecheck, ruff, e2e engine off and on); a later `npm test`
    run failed once in `desktop-hardening.test.mjs` with `EBUSY` removing a temp folder, then passed. `app.js` unchanged.
- [x] **M8.5.6 - Matched timing of the first path of slice (a)** (done 22 Nov 2026, development gate; **Y9 failed on 100k `first`/`one_changed`**, M8.5.8 blocked for maintainer decision).
  - *Goal:* the end-to-end time of `core.ages/1` is measured against Y9's target before any interface card (lesson of M8.3).
  - *Read first:* contract §7 (matched timing, interactive targets); `tools/measure_engine_analysis.mjs` (how it drives the page and
    records the host); the M8.4.9 record in the history.
  - *Change:* `tools/measure_engine_analysis.mjs` (phase `ages`: from `buildTableSnapshot` through `ensureTable` and `run` to the decoded
    result, against `interpAge` over the same rows with the engine off); `docs/validation/M8.5.6-ages-windows.json`; the card's *As built*.
  - *Do not touch:* the program's behaviour.
  - *Model:* fast, effort medium.
  - *Steps:* cores of the public example and generated cores of 1,000, 10,000 and 100,000 rows; first request, the same table again, one
    depth changed; one warm-up and six alternating runs (§7); stages reported separately.
  - *Done when:* the result is recorded with its host; if the target fails, the measurement and the narrowest next correction are recorded
    and M8.5.8 waits for the maintainer.
  - *As built (22 Nov 2026; `flash` sub-agent, reviewed by director):* added phase `ages` to `tools/measure_engine_analysis.mjs` and
    recorded `docs/validation/M8.5.6-ages-windows.json` (Windows 11, Ryzen 7 7700X, 31.1 GiB, Node 22.23.4, Electron 45.2.2, Python
    3.12.16; 1 warm-up + 6 alternating AB/BA pairs, fresh process per run; nearest-rank p95 of 6 samples is the maximum). Cases: `public`
    (U1385I-1H, 1,734 rows, 2 knots, no range) and seeded `gen_1000`, `gen_10000`, `gen_100000` (200 knots with reversals and
    `age_min`/`age_max`). **Parity:** 0 mismatches, 0 missing/summary mismatches across all samples (max abs error `5.68e-14` vs `1e-9`).
    **Y9 (p95 ≤ 150 ms):** `public` (p95 `90.0`/`50.7`/`65.8` ms), `gen_1000` (`78.4`/`48.3`/`62.3` ms), `gen_10000`
    (`104.0`/`60.9`/`89.5` ms) and `gen_100000` `unchanged` (med `119.2`, p95 `142.8` ms) **pass**; `gen_100000` **`first`** (med `168.8`,
    p95 **`208.2`** ms; snap `2.2` / ensure `56.2` / run `109.5` [engine `78.0`] ms) and **`one_changed`** (med `155.3`, p95 **`165.2`**
    ms; snap `1.6` / ensure `39.0` / run `114.8` [engine `78.0`] ms) **fail** (JS `off` p95 `14.5`/`19.6` ms; matched timing also fails on
    most cases as expected by Y9). **Bottlenecks & narrowest next correction:** `run_ms` (109.5–116.5 ms: ~78 ms engine file
    staging/worker/hash + ~32–39 ms settings upload, 3 `readBuffer` chunks for 2.7 MB output, and 300k boxed `Array.from(..., Number)`
    items in `unpack`/`readTableResult`) plus `ensure_ms` (56.2 / 39.0 ms from 9 sequential IPC round-trips per table: 3 buffers ×
    begin/append/commit). Narrowest fix: single-call upload for small/single-chunk table buffers (and inline `settings` in `runMethod`)
    plus avoiding boxed array copies in `unpack`/`readTableResult` (or trimming per-job file staging). **M8.5.8 waits for the maintainer.**
    Checks (Windows): `node --check tools/measure_engine_analysis.mjs`, `npm run typecheck`, `engine-gates`, `core-ages-fixtures`,
    `architecture`, `engine-run`, `trainer` all passed. `app.js` 4,647 → 4,647 lines. Not measured: macOS, Linux, clean machine.
- [x] **M8.5.6b - Coordinator `f64le` verification and wakeup latency** (done 23 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (23 Nov 2026; reviewed line by line by director):* added pure-stdlib `all_finite_f64le(chunk)` in `src/sedcoretool/engine/buffers.py`
    (scanning `chunk[7::8]` in C for `0x7F`/`0xFF` and falling back to exact `struct.iter_unpack('<d', chunk)` + `math.isfinite`), used by
    `BufferStore.verify` and `adopt_packed`; added condition-backed `CoordinatorInbox(maxsize=2)` with coalesced non-blocking `wake()` in
    `src/sedcoretool/engine/server.py` wired to `MaskIO`, `WorkerJob`/`DigestJob` and `MethodRunner` in `src/sedcoretool/engine/worker.py`.
    Unit and transport tests in `tests/test_engine_transport.py`. Re-measured on Windows (`docs/validation/M8.5.6b-ages-windows.json`, 6 pairs):
    **all 12 cases pass Y9 (p95 ≤ 150 ms)** with 0 mismatches (`max_abs_error 5.68e-14`): `public` p95 `69.9`/`30.4`/`42.7` ms, `gen_1000`
    `49.4`/`28.9`/`45.7` ms, `gen_10000` `64.1`/`39.9`/`51.7` ms, `gen_100000` `first` **`120.1` ms** (med `108.4`, down from `208.2`),
    `unchanged` **`82.1` ms** (med `70.0`, down from `142.8`), `one_changed` **`107.8` ms** (med `100.8`, down from `165.2`). **M8.5.8 unblocked.**
    Checks (Windows): `pytest -q` (1040 passed, 9 skipped), `ruff check src tests tools`, offline runtime refresh (`Runtime ready: win32-x64`),
    `tests/e2e/desktop.mjs` engine off and on. `app.js` 4,607 → 4,607 lines. Not measured: macOS, Linux, clean machine.
- [x] **M8.5.7 - A core's merged data out of `app.js`** (done 22 Nov 2026, development gate).
  - *Goal:* `coreImageParts` and `refreshCoreData` (images, records, imported data and manual columns merged into a core's table) move to
    a pure module without changing behaviour (ARCHITECTURE §5.2), so that M8.5.8 changes only where the age column comes from.
  - *Read first:* ARCHITECTURE §5.2; `app/js/app.js` (`coreImageParts`, `refreshCoreData`, `refreshAllCores`); `app/js/log.js`
    (`compositeRows`, `invertModel`); TECHNICAL_DOCUMENTATION §17.1.
  - *Change:* new `app/js/coredata.js`; one-line wrappers in `app.js`; `ORDER` in `tools/build_standalone.py`;
    `tests/app/coredata.test.mjs`; `APP_JS_CEILING`; ARCHITECTURE §3.2; TECHNICAL_DOCUMENTATION §1.4.
  - *Do not touch:* behaviour, `applyCellEdits`, `applyComputedColumns`, saved fields.
  - *Model:* fast, effort medium.
  - *Tests:* Node tests of the merge (images, records, imported data and manual columns; an age-only core; age records converted with the
    inverted model; edits applied); `npm test`, typecheck, standalone build, `tests/e2e/smoke.mjs`.
  - *Done when:* `app.js` is shorter and the checks pass; development gate.
  - *As built (22 Nov 2026; `flash` sub-agent, reviewed line by line by director):* new pure module `app/js/coredata.js` (`// @ts-check`,
    added to `tsconfig.strict.json`, `ORDER` in `tools/build_standalone.py`, ARCHITECTURE §3.2 and TECHNICAL_DOCUMENTATION §1.4) exporting
    `collectCoreParts`, `computeCoreAges` (clean hook point for M8.5.8) and `mergeCoreData`; `app.js::refreshCoreData` is now a one-line
    wrapper delegating to `mergeCoreData` with `afterMerge` running `applyCellEdits` and `applyComputedColumns` untouched. `app.js` 4,647
    → 4,607 lines (-40); `APP_JS_CEILING` lowered to `4607`. Tests: `tests/app/coredata.test.mjs` (7). Checks (Windows): `npm test`
    674/674, `npm run typecheck` (0 new diagnostics), `tools/build_standalone.py` (2.94 MB, no name clashes), `tests/e2e/smoke.mjs` passed.
- [x] **M8.5.8 - Row ages of a core from the engine** (done 25 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (25 Nov 2026; director on most capable / medium):* added pure module `app/js/engineages.js` (`// @ts-check`, added to
    `tsconfig.strict.json`, `ORDER` in `tools/build_standalone.py`, ARCHITECTURE §3.2 and TECHNICAL_DOCUMENTATION §1.4) managing per-core
    `core.ageAnalysis` (`pending`/`ready`/`error`) keyed by `(target, revision)`, caching unchanged inputs, aborting superseded requests,
    recovering from resident-table loss (`INVALID_BUFFER`) and one automatic `ENGINE_UNAVAILABLE` restart, preserving imported ages and
    never falling back to JavaScript on error. Hooked `app/js/coredata.js::mergeCoreData` (`resolveAges`/`clearAges`), shared one
    `engineClient` in `app/js/app.js` (exposing `settleCoreAges`/`retryCoreAges`, wired into `refreshCoreData`, `setAge`, `resetState`),
    added Data-tab pending/error banner with `#engineAgesRetry` and export waits in `app/js/datatab.js` (`dCsv`, plot CSV) and
    `app/js/multiproxy.js` (`geoPredCsv`). `app.js` 4,602 → 4,602 lines (unchanged). Tests: `tests/app/engine-ages.test.mjs` (4) + age-parity
    step in `tests/e2e/desktop.mjs` (`U1385I-1H`, `≤ 1e-9` and exact missing pattern, engine off and on). Checks (Windows): `npm test`
    (691/691), `npm run typecheck`, `tools/build_standalone.py` (2.98 MB), `tests/e2e/desktop.mjs` off/on. `tests/e2e/smoke.mjs` stopped at
    unrelated `navigation-preview.mjs` (4/257,928 px off by 1 on Chrome 158 ANGLE RTX 4070 D3D11; verified in GitHub CI). Not measured
    locally: macOS, Linux (checked via GitHub CI on push).
- [x] **M8.5.8a - Core requests wait in the page** (done 27 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (27 Nov 2026; most capable / medium sub-agent, every line reviewed by the director):* pure module `app/js/corejobs.js`
    (`createCoreJobGate`: first in, first out, `limit` holders, an aborted waiter leaves the queue with an `AbortError`, a release frees one
    place once); `engineages.js` option `gate`, held from after the snapshots through both uploads, the run and its retries, released in a
    `finally`; one gate (limit 2) wired in `app.js`. **Before** (desktop step, 20 generated cores, engine on, unchanged code): 2 ready,
    18 `error BUSY`. **After:** engine on 20 ready, engine off 20 in JavaScript; ages within 1e-9 and 159 missing rows identical in both.
    Tests: `tests/app/corejobs.test.mjs` (4), `engine-ages.test.mjs` (+2, fail with the gate removed), `tests/e2e/desktop.mjs` step
    `manyCoreAges(20)`. Checks (Windows): `npm test` 708/708, typecheck, `build_standalone.py`, `desktop.mjs` engine on and off, ruff.
    `app.js` 4,602 → 4,602 lines.
  - *Goal:* with the engine experiment on, a project with many cores never gets `BUSY` because the page sent too many core-scope jobs at
    once: core jobs wait in the page, at most 2 in flight, so section analyses keep room in the engine's queue; results do not change.
  - *Read first:* contract §9.4; `app/js/engineages.js` (`request`, `runCoreAges`, `restartAndRetry`, `releaseAll`); `app/js/engineclient.js::run`;
    `desktop/engine-ipc.js` (`MAX_RUNS_PER_PAGE`); `engine/server.py::WaitingJobs`; `app/js/app.js` (where `createEngineAges` is wired);
    `tests/app/engine-ages.test.mjs`.
  - *Change:* new pure module `app/js/corejobs.js` (a first-in, first-out gate: `acquire(signal)` resolves to a release function, at most
    `limit` holders; a waiter aborted before its turn leaves the queue); `engineages.js` holds the gate around `ensureTable` and `run`
    (option `gate`, none by default); one gate created in `app.js` (wiring only) for every core-scope engine module; `ORDER` in
    `tools/build_standalone.py`, `tsconfig.strict.json`, ARCHITECTURE §3.2, TECHNICAL_DOCUMENTATION §1.4; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* engine queue sizes, `MAX_RUNS_PER_PAGE`, section analyses, the ages computed.
  - *Model:* most capable, effort medium (concurrency, cancellation and publication that every later core path reuses).
  - *Steps:* (1) Evidence first: a desktop step that builds a project of 20 generated cores (depth-only data and an age model each, made by
    the test, no file committed), engine on, and records each core's age state; record the result before the change in *As built*.
    (2) The gate and its Node tests. (3) `engineages.js` uses it. (4) The desktop step must now end with every core ready.
  - *Tests:* Node: never more than `limit` holders; order kept; an aborted waiter never runs and frees its place; a superseded or failed job
    releases; `engine-ages.test.mjs` with 20 cores and a fake engine that answers `BUSY` beyond 5 waiting jobs: all 20 ready. Desktop: the 20
    cores ready, ages equal to engine off within 1e-9 and the missing pattern exact. `npm test`, `npm run typecheck`, `python
    tools/build_standalone.py`, `tests/e2e/desktop.mjs` engine on and off.
  - *Done when:* development gate; *As built* records the before/after evidence and the lines of `app.js`.
- [x] **M8.5.8b - Contract and reference fixtures of `core.depths/1`** (done 27 Nov 2026, development gate).
  - *As built (27 Nov 2026; fast / medium sub-agent, sampled review by the director):* contract §9.10 (and a §9.9 placeholder reserved for
    M8.5.10); `tools/make_core_depths_fixtures.mjs` (seeded, `--check`, `--out`, calls the real `invertModel`/`toAxis`) writes 11 cases
    (3.0 MB; the 100,000-age case as binary `f64le`/`u8`) to `tests/fixtures/core_depths/`: models of 2 and 1,000 rows, reversals, equal
    ages (span 0), range; queries at knots, midpoints, ends, just outside, missing and random. The card's rule text matched the code (stable
    sort since ES2019, bisection giving the last index ≤ the query and n − 2 at the largest age); `NaN` ages are the caller's to send as
    missing. `tests/app/core-depths-fixtures.test.mjs` (4: determinism, `--out`, `Object.is` against `toAxis`, an independent scan of the
    rule). Checks (Windows): `npm test` 712/712, typecheck. `app.js` unchanged.
  - *Goal:* the contract describes `core.depths/1`, the depth of each age through the inverted age model (`log.js::invertModel` and
    `toAxis(v, 'age', 'depth', …)`, used by `coredata.js::collectCoreParts` for age-axis records), and fixtures made by today's JavaScript fix
    its results.
  - *Read first:* contract §4 "Tables", §9.8; TECHNICAL_DOCUMENTATION §15.2, §17.1; `log.js` (`invertModel`, `toAxis`); `core.js::interpAge`;
    `coredata.js::collectCoreParts`; `tools/make_core_ages_fixtures.mjs` (pattern).
  - *Change:* contract §9.10 (new; §9.9 stays reserved for `multiproxy.samples/1`, card M8.5.10); `tools/make_core_depths_fixtures.mjs`;
    `tests/fixtures/core_depths/`; `tests/app/core-depths-fixtures.test.mjs`.
  - *Do not touch:* `log.js`, `core.js`, `coredata.js`.
  - *Model:* fast, effort medium.
  - *Steps:* (1) Contract: scope `core`, priority `interactive`; `settings` `{version:1}`; `age_model` exactly as §9.8 (the same resident
    table that `core.ages/1` uses; range columns accepted and not used); table `query` (one column `age`, missing allowed); output table
    `depths` (column `depth`), summary `{rows, outside}`, dimension `rows`. Rules stated exactly: the inverse is the (age, depth) pairs
    sorted by age with a stable sort (equal ages keep depth order); a slot is missing where the age is missing or outside [first, last
    inverse age]; otherwise `lo` = the last index whose inverse age ≤ the query, at most n − 2, `hi` = `lo` + 1, `span` = age[hi] − age[lo],
    and depth = `span` ? depth[lo] + ((a − age[lo]) / span) × (depth[hi] − depth[lo]) : depth[lo], in this order of operations. Tolerance
    Z4. Refusals as §9.8, plus `query.columns.name` without `age`. (2) Fixtures (seeded, `--check`, `--out`): models of 2 and 1,000 rows,
    with reversals (the inverse is then not a function: the fixtures record what JavaScript gives), with equal neighbouring ages (span 0),
    with a range; queries at every knot age, at both ends, just outside, missing, and 100,000 random ages.
  - *Tests:* the generator gives the same bytes twice; the Node test re-checks every fixture with `toAxis`.
  - *Done when:* contract entry and fixtures committed; development gate.
- [x] **M8.5.8c - Method `core.depths/1`** (done 27 Nov 2026, development gate).
  - *As built (27 Nov 2026; fast / medium sub-agent, sampled review by the director):* `kernels/ages.py::interpolate_depth` (stable
    argsort by age, `searchsorted(side='right') - 1` clipped to [0, n − 2], `interpAge`'s operation order, span 0 gives depth[lo];
    `interpolate_age` unchanged); `methods/core_depths.py` (reuses `core_ages._model`/`_settings`; an overflowing interpolation is refused
    `UNSUPPORTED_INPUT`, `age_model`); registered and advertised (`registry.py`, `specs.py`, `engine.js`, `engine-ipc.js`). All 11 fixtures
    bit-identical (float64 bit patterns; 0 mismatches over 111,690 present depths), also through the real coordinator and worker; the kernel
    bit-identical to a transcription of `interpAge` on 40 seeded models with repeated ages. `tests/test_core_depths.py` (75). Checks
    (Windows): pytest 1120/9 skipped, `npm test` 712/712, ruff, `desktop.mjs` engine off and on. `app.js` unchanged.
  - *Goal:* the engine computes `core.depths/1` equal to the fixtures within Z4, through `method.run`.
  - *Read first:* contract §9.10; ARCHITECTURE §5.1 steps 3-5; `methods/core_ages.py`, `methods/validation.py::table`, `methods/registry.py`,
    `engine/specs.py`, `kernels/ages.py`.
  - *Change:* `kernels/ages.py`: a new function with the lookup and operation order of `core.js::interpAge` for non-decreasing knots (the
    existing `interpolate_age` unchanged); `methods/core_depths.py`; `registry.py`, `specs.py`, `desktop/engine.js` (`ADVERTISED_METHODS`),
    the mirror in `engine-ipc.js`; `tests/test_core_depths.py`; TECHNICAL_DOCUMENTATION §15.2 (implementation line) and §1.4; ARCHITECTURE §2
    and the kernels row of §3.1.
  - *Do not touch:* `interpolate_age` and its tests; `core_ages.py`; `log.js`.
  - *Model:* fast, effort medium.
  - *Tests:* every fixture (bit-identical values when Z4 (a), else its tolerance; missing pattern and summary exact); the new kernel against a
    plain-Python transcription of `interpAge` on seeded random models with repeated ages; refusals naming the field; transport through the
    real coordinator and worker, with cancel and superseding. `pytest`, `ruff`, `npm test`.
  - *Done when:* development gate.
- [x] **M8.5.8d - Contract and reference fixtures of `core.age_model/1` and `core.bacon/1`** (done 27 Nov 2026, development gate).
  - *As built (27 Nov 2026; most capable / medium sub-agent, every line reviewed by the director):* contract §9.11 (text input as Z6,
    whitespace set by code point, `StringToNumber` grammar, both readers' rules as the code has them, `toPrecision(8)` ties away from zero,
    refusals); `tools/make_age_model_fixtures.mjs` writes 66 files (2.2 MiB) to `tests/fixtures/age_model/`: 41 age-model texts, 24 Bacon
    tables (numbers and the text lines the program writes) and `js-numbers.json` (`Number()` and `toPrecision(8)` for the engine's port);
    every file one line of printable ASCII JSON, so git cannot alter an input. Quirks found and recorded as they are: an absent and an empty
    range cell are different rows (`5,10` / `5,10,` give `dupDepth`); first prefix match chooses the column (`age_min` before `age`); a first
    line holding `Infinity` is a header; a lone `\r` and U+2028 do not end a line; in Bacon tables an empty cell reads 0 and a decimal comma
    splits cells; metres are multiplied by the double 0.01. `core.bacon/1` summary `{rows}`. Open point moved to M8.5.8m (overflow).
    `tests/app/age-model-fixtures.test.mjs` (6). Checks (Windows): `npm test` 718/718, typecheck. `app.js` unchanged.
  - *Goal:* the contract describes the age-model text reader (`core.js::parseAgeModelDetailed`) and the Bacon table conversion (the numbers
    of `core.js::baconToAgeText`), and fixtures made by today's JavaScript fix their results.
  - *Read first:* contract §3 (buffer dtypes, metadata limits), §4 "Tables", §9.2, §9.8; TECHNICAL_DOCUMENTATION §5; `core.js`
    (`parseAgeModelDetailed`, `baconToAgeText`, `UNIT_TO_CM`); `app.js` (`setAge`, the `ageFile` and `ageCenter` handlers, `makeCore`),
    only to see what is sent and what is saved.
  - *Change:* contract §9.11 (new); `tools/make_age_model_fixtures.mjs`; `tests/fixtures/age_model/`; `tests/app/age-model-fixtures.test.mjs`.
  - *Do not touch:* `core.js`, `app.js`.
  - *Model:* most capable, effort medium (text from project and imported files is hostile; the Bacon output becomes the saved `age.text`).
  - *Steps:* (1) `core.age_model/1`: scope `core`, `interactive`; input `text` as Z6; `settings` `{version:1}`. State exactly: lines split
    on `\r?\n`; the ECMAScript whitespace and line-terminator set used by `trim` and `\s` (listed by code point); `#` lines; cell splitting
    (with `;` or tab: all whitespace inside a cell removed and its first comma made a point; else commas; else whitespace); header detection
    and column choice by the regular expressions of the code; numbers read by ECMAScript `StringToNumber` (`0x`, `0b`, `0o`, `Infinity`,
    ASCII digits only; no `_`, `nan` or `inf`; an empty cell is missing); sort by (depth, age); identical rows merged (missing range cells
    equal) from the end; a depth with two different rows → issue `dupDepth`; fewer than 2 rows → no model; the range rule; `range_ignored`,
    `bacon` and `reversals`. Output table `model` (`depth`, `age`, and `age_min`, `age_max` when the range is kept; 0 rows when there is no
    model); summary `{rows, reversals, range_ignored, bacon, issue, issue_depth}` (`issue_depth`, the depth the interface names, is the only
    cell value in the summary). `core.bacon/1`: input `table_text` as Z6; `settings` `{version:1, center: "median"|"mean", depth_unit:
    "mm"|"cm"|"m", age_divisor: 1|1000|1000000}`; header and rows as the code (quotes removed, lower case, split on `[,;\t ]+`; the centre
    column falls back to `median`, then `mean`); a row is kept when its four cells are finite; depth × (1 / cm per unit), the ages ÷ divisor,
    each rounded as ECMAScript `toPrecision(8)` (Z7); output table `rows` (`depth`, `age`, `age_min`, `age_max`, file order); fewer than 2
    rows or a missing column → 0 rows (the program then reads the file as plain age text, as today). Tolerance: exact (Y4), missing pattern
    and summary exact. Refusals naming the field (invalid UTF-8, an empty or oversized text, unknown settings). (2) Fixtures (seeded,
    `--check`, `--out`): headers in English and Spanish, no header, `;` and tab with decimal commas, Unicode spaces (U+00A0, U+FEFF, U+2028),
    CRLF, comments, `0x1A`, `Infinity`, `1e3`, `.5`, `5.`, repeated identical rows, a depth with two ages, a range kept and ignored (named and
    unnamed), minimum and maximum swapped, reversals, one row; generated Bacon tables (no real core's data) with median and mean, each unit
    and divisor, a value whose 8-digit rounding is a tie (123456785), a row with `NA`, a table without the centre column; a 10,000-line text
    and a 10,000-row Bacon table for M8.5.8i.
  - *Tests:* the generator gives the same bytes twice; the Node test re-checks every fixture with `core.js`.
  - *Done when:* contract entry and fixtures committed; development gate.
- [x] **M8.5.8e - Methods `core.age_model/1` and `core.bacon/1`** (done 27 Nov 2026, development gate).
  - *As built (27 Nov 2026; most capable / medium sub-agent, every production line reviewed by the director):* `kernels/jstext.py`
    (standard library: ECMAScript whitespace and `trim`, A-Z lower-casing, `StringToNumber` checked against its grammar before `float()`,
    `toPrecision(8)` with `decimal` `ROUND_HALF_UP` on the exact value, linear splitters); `methods/core_age_model.py` (streaming reader,
    cancellation every 4,096 lines) and `methods/core_bacon.py`; registered, advertised and mirrored. All 41 age and 24 Bacon fixtures and
    `js-numbers.json` (289 strings, 925 `toPrecision` triples) bit-identical; property tests against transcriptions of the JavaScript.
    Hostile input (Windows): invalid UTF-8 and 4 MiB + 1 byte refused; one 4 MiB line read in at most 5.3 s, 4 MiB of NUL 0.12 s, 100,000
    header-like lines 0.36 s (deadline 120 s); peak traced memory ≤ 44 MiB. Gap found and closed: an output beyond the §4 table limits
    (more than 233,016 rows with four columns) is now `LIMIT_EXCEEDED` naming `text`/`table_text` instead of `INTERNAL`; Bacon settings
    order written in §9.11. Tests: `tests/test_jstext.py`, `tests/test_core_age_model.py` (259). Checks (Windows): pytest 1382/9 skipped,
    `npm test` 718/718, typecheck, ruff, `desktop.mjs` engine off and on (before the limit follow-up). `app.js` unchanged.
  - *Goal:* the engine computes both methods equal to the fixtures, exactly, through `method.run`.
  - *Read first:* contract §9.11 and §3 (metadata limits); ARCHITECTURE §5.1 steps 3-5; `methods/core_ages.py`, `methods/validation.py`,
    `engine/specs.py`.
  - *Change:* new `kernels/jstext.py` (standard library only: ECMAScript `StringToNumber`, its whitespace set and `trim`, `toPrecision`
    rounding with `decimal`); `methods/core_age_model.py`, `methods/core_bacon.py`; `registry.py`, `specs.py` (inputs `text` and `table_text`,
    `u8`, rank 1), `ADVERTISED_METHODS`, the mirror; tests; TECHNICAL_DOCUMENTATION §5 (implementation line) and §1.4; ARCHITECTURE §2 and §3.1.
  - *Do not touch:* `depth.py::depth_to_age` and its tests; `core.js`.
  - *Model:* most capable, effort medium (a parser of hostile text in the engine).
  - *Tests:* every fixture exactly; `jstext` against a table of strings and their ECMAScript `Number()` and `toPrecision(8)` results written
    by the fixture tool; hostile input: invalid UTF-8, 4 MiB + 1 byte, one 4 MiB line, NUL bytes, 100,000 header-like lines, each refused or
    parsed within the interactive deadline (time recorded); transport with cancel and superseding. `pytest`, `ruff`, `npm test`.
  - *Done when:* development gate.
- [x] **M8.5.8f - Formula language: fixes and bounds in JavaScript** (done 28 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (28 Nov 2026; most capable / medium sub-agent, every production line reviewed by the director):* `sheet.js`: own-property
    lookups of functions and columns, a lone `.` → `badChar`, argument kinds → `argKind` (also `corr(a, 3)` and `round(x, 101)`, which
    gave a silent missing result or a browser error), any other thrown error → `invalid` (shared `evaluate` wrapper, also for free cells),
    text result cells → missing; `FORMULA_LIMITS` (Z10: 4,096 bytes, 1,024 tokens, depth 64, 64 arguments, 256 columns per core through
    `checkComputedCount`, `movavg` rows × (2⌊n/2⌋+1) ≤ 10⁸) with keys `tooLong`, `tooManyTokens`, `tooDeep`, `tooManyArgs`, `tooManyCols`,
    `tooCostly`; `cleanSheetColumns` (Z13) wired at load with message `load.sheetDropped` (`core: null` is dropped; only `name`,
    `formula`, `core`, `interp` kept). Regression corpus made before any change (73 column formulas on 3 generated cores, 19 free cells;
    `tests/fixtures/formula-corpus.json`) passes exactly before and after; 11 quirk/bound tests failed before the fix. TECHNICAL §17.3
    states the rules, bounds and kept behaviours. Checks (Windows): `npm test` 732/732, typecheck, `build_standalone.py`, `smoke.mjs`.
    `app.js` 4,602 → 4,602 lines. Not in the card's files, recorded: `COL("constructor")` in the free sheet resolves through
    `datatab.js::cellResults` by a prototype lookup (no code runs; reads as missing).
  - *Goal:* before fixtures are made, `sheet.js` behaves as the contract of M8.5.8g will say: the quirks of Z9 give named errors or missing
    values, the bounds of Z10 apply, saved computed columns are checked on load (Z13); well-formed formulas give exactly the results they
    give today.
  - *Read first:* TECHNICAL_DOCUMENTATION §17.3-§17.4; `app/js/sheet.js`; `app.js::applyComputedColumns` and the project load that reads
    `S.sheet`; the `fx.*` keys in `i18n.js`; `datatab.js` (where a typed formula is checked with `parseFormula`); `tests/app/sheet.test.mjs`.
  - *Change:* `sheet.js` (own-property lookups of functions and columns; a lone `.` → `badChar`; argument kinds → `argKind`; any other thrown
    error → `invalid`; non-numeric result cells → missing; the bounds of Z10 with their keys); a pure `sheet.js::cleanSheetColumns(value) →
    {columns, dropped}` and one wiring line at load in `app.js`; `i18n.js` (new keys, Spanish and English); TECHNICAL_DOCUMENTATION §17.3 (the
    rules and bounds; `log` is the natural logarithm; `mean` uses its first argument; `movavg` averages 2⌊n/2⌋+1 rows); tests.
  - *Do not touch:* results of well-formed formulas; `evalCells` except through the shared evaluator; `applyCellEdits`; `fillLinear`.
  - *Model:* most capable, effort medium (it changes what some user formulas give, and the text comes from project files).
  - *Steps:* (1) A regression corpus first: about 60 well-formed formulas over generated cores with missing values, their results stored
    before any change; it passes before and after. (2) One failing test per quirk and bound, then its fix. (3) The load check. (4) Documents.
  - *Tests:* the corpus (exact); each quirk and bound (fails before, passes after); `cleanSheetColumns` with `__proto__`, non-text and
    oversized fields; `npm test`, `npm run typecheck`, `python tools/build_standalone.py`, `tests/e2e/smoke.mjs`.
  - *Done when:* development gate; the director writes the CHANGELOG "For users" entry.
- [x] **M8.5.8g - Contract and reference fixtures of `core.columns/1`** (done 28 Nov 2026, development gate; one open point for the maintainer).
  - *As built (28 Nov 2026; most capable / high sub-agent, contract reviewed in full by the director):* contract §9.12 (settings, `data`
    table and output as Z12; what the page decides itself: `tooManyCols`, `tooLong`, the core filter, names from `formulaRefs`; evaluation
    environment and `fillLinear`; lexical rules and EBNF; every function with its tolerance class (Z11); 18 error keys; refusals including
    `LIMIT_EXCEEDED` when formulas × rows × 9 > 8 MiB (at most 9 formulas at 100,000 rows); rules that differ from Python's defaults;
    differences between today's page and the contract). `tools/make_core_columns_fixtures.mjs` (real `sheet.js`, a transcription of
    `applyComputedColumns`) writes 66 files (6.9 MB) to `tests/fixtures/core_columns/`: 23 hand-written cases, 2,000 random formulas over 40
    random cores, a 100,000-row case. Quirks recorded as the code has them: in five places the parser reads only a token's text (`2 "^" 3`
    = 8); `movavg` with a negative `n` uses `slice` wrap-around; `round(-0.4)` = −0; scalar results are not filtered for finiteness.
    TECHNICAL §17.3 corrected (`median` uses its first argument; overflow can leave ±Infinity/NaN cells). Bugs found outside the card moved
    into M8.5.8j, M8.5.8l and M8.5.8n ("Also" items). `tests/app/core-columns-fixtures.test.mjs` (6). Checks (Windows): `npm test` 738/738,
    typecheck. The summary of 256 errors could not fit in 8 KiB: decided 28 Nov 2026, errors travel as packed result buffers (M8.5.8h).
  - *Goal:* the contract describes the formula language of computed columns and the method that evaluates a core's computed columns in
    order; fixtures made by `sheet.js` (as fixed by M8.5.8f) fix their results.
  - *Read first:* contract §3 (metadata limits), §4 "Tables", §9; TECHNICAL_DOCUMENTATION §17.1, §17.3; `sheet.js` (`tokenize`, `parseFormula`,
    `evalAst`, `FUN`, `evalColumn`, `formulaRefs`, `fillLinear`); `app.js::applyComputedColumns` (order, the `core` filter, `interp`, the
    error path).
  - *Change:* contract §9.12 (new); `tools/make_core_columns_fixtures.mjs`; `tests/fixtures/core_columns/`; `tests/app/core-columns-fixtures.test.mjs`.
  - *Do not touch:* `sheet.js`, `app.js`.
  - *Model:* most capable, effort high (grammar and semantics of an evaluator of hostile text; parity rules).
  - *Steps:* (1) Contract: scope `core`, `interactive`; inputs and outputs as Z12; `settings` `{version:1, formulas: [{name, formula,
    interp}], columns: [{name}]}` (formulas in evaluation order, at most 256; the names of `c0…`). The grammar as EBNF (tokens, the
    whitespace set, numbers, `[names]`, strings, identifiers with `.` and `$`, precedence: comparison < `+ −` < `× ÷` < unary minus < `^`
    (right-associative), a minus in a primary binding to `^`); every function with its scalar and column behaviour, missing values,
    division by 0, sums in row order, sample standard deviation, `median`, `movavg` windows, `round` ties away from zero on the exact
    binary value, `if`, `corr` (at least 3 pairs), two-column `min`/`max`; each result visible to later formulas by its name; `depth` and
    `age`; `interp` (`fillLinear`, its order of operations) on the named columns, earlier computed ones included; scalars broadcast; the
    error keys with their arguments; a failed formula leaves its column absent for later formulas (`noCol`); the bounds of Z10. Tolerances
    Z11. (2) Fixtures: every operator and function with scalars, columns, missing values, zero divisors, `round` ties, negative bases of
    `^`, comparisons, chains of formulas, `interp` on and off across gaps, an age-only core, a column named `depth`, each error key, each
    bound at and beyond its limit; a seeded generator of about 2,000 random well-formed formulas over random cores; one 100,000-row case.
  - *Tests:* the generator gives the same bytes twice; the Node test re-checks every fixture with `sheet.js`.
  - *Done when:* contract entry and fixtures committed; development gate.
- [x] **M8.5.8h - Method `core.columns/1`** (done 28 Nov 2026, development gate).
  - *As built (28 Nov 2026; most capable / high sub-agent, resumed once after a usage limit; director reviewed the method in full and the
    evaluator's security-relevant parts, the arithmetic helpers being covered by the fixture parity):* `kernels/formula.py` (hand-written
    tokenizer without `re`; recursive-descent parser with an explicit depth counter and an operator stack; evaluation with an explicit
    work stack; fixed `FUNCTIONS` dictionary looked up only with `in`; ECMAScript number helpers; vectorised `round` bit-identical to the
    exact rule); `methods/core_columns.py` (closed settings, strict `data.columns`, output limit, `interp`, publication, packed errors
    `error_key` u8, `error_arg_offsets` u32le, `error_arg_bytes` u8, summary `{rows, errors}`; contract §9.12 updated). Fixtures: 0
    mismatches (203,240 exact, 2,612 within 2 ulp, 154,544 within 1e-12 relative, 53 fragile exact, 84,231 missing slots and 103 errors
    exact), also with the bundled runtime's NumPy 2.2.6. Bounds accepted at and refused beyond each limit; 10,000 nested parentheses give
    `tooDeep` without `RecursionError`; `__class__`, `__import__`, `eval`… are plain names. Worst accepted formulas on 466,033 rows: up to
    29 s (deadline 120 s); gaps found → decision Z18 and card M8.5.8h2. `tests/test_architecture.py` checks that `formula.py` names no
    `eval`, `exec`, `compile`, `__import__`, `getattr`. Tests: `tests/test_core_columns.py` (140). Checks (Windows): pytest 1,525/9
    skipped, `npm test` 738/738, typecheck, ruff, `desktop.mjs` engine off and on. `app.js` unchanged.
- [x] **M8.5.8h2 - Cost bounds of the formula language** (done 28 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (28 Nov 2026; most capable / medium sub-agent, the JavaScript and the Python cost code reviewed by the director):* contract
    §9.12 "Cost": one budget of 10⁸ cell operations per formula, charged before each operation (binary operator R or 1, unary minus R or
    1, a function the cells of its arguments, `movavg` its real additions in closed form for every n), and at most 64 intermediate columns
    alive (released when consumed); both give `tooCostly` with the operator or function as argument (`fx.tooCostly` reworded, `{n}` and
    `{m}`). Same rules in `sheet.js` (`movavgAdditions`, `chargeCost`, `settleColumns`) and `kernels/formula.py` (`movavg_additions`,
    `_Cost`). A `movavg` whose n far exceeds the rows is now accepted when its real cost fits. Fixtures: only bound cases changed (3
    `movavg` values, 2 live-column cases, new `bounds-cost`); engine 0 mismatches on 63 fixtures; the M8.5.8f corpus unchanged. Worst
    accepted formula on 466,033 rows: 21.2 s (engine); the M8.5.8h worst case is now refused. Checks (Windows): `npm test` 741/741,
    typecheck, pytest 1,534/9 skipped, ruff, `build_standalone.py`, `desktop.mjs` engine off and on. `app.js` 4,602 lines.
  - *Goal:* the three gaps of Z18 are closed in `sheet.js` and `kernels/formula.py` alike: `movavg` with any n, one cost budget per
    formula, a bound on live intermediate columns; each gives `tooCostly`; well-formed formulas within the budgets give the same results.
  - *Read first:* decision Z18; contract §9.12 (bounds, `movavg`); `sheet.js` (`FORMULA_LIMITS`, `FUN.movavg`, `evalAst`);
    `kernels/formula.py` (`_movavg`, `evaluate`); `tools/make_core_columns_fixtures.mjs`; `tests/fixtures/formula-corpus.json`.
  - *Change:* `sheet.js`, `kernels/formula.py`, contract §9.12, TECHNICAL §17.3, fixtures regenerated (only the bound cases may change),
    tests in both languages.
  - *Model:* most capable, effort medium (bounds of a hostile-input evaluator in two implementations that must agree).
  - *Tests:* each new bound at its limit accepted and beyond it refused in both implementations; the M8.5.8f corpus unchanged; all
    `core_columns` fixtures still matched by the engine; the worst accepted formula on the largest table timed again.
  - *Done when:* development gate.
  - *Goal:* the engine evaluates computed columns equal to the fixtures within Z11, through `method.run`, with a restricted evaluator:
    never `eval`, `exec`, `compile`, `getattr` or any lookup of Python objects by a name taken from the formula.
  - *Read first:* contract §9.12; ARCHITECTURE §3.1 and §5.1 steps 3-5; `methods/core_ages.py`, `methods/validation.py`, `engine/specs.py`.
  - *Change:* new `kernels/formula.py` (tokenizer; recursive-descent parser with an explicit depth counter; an AST of plain tuples;
    evaluator over NumPy arrays with row-order sums; a fixed table of the contract's functions; `fillLinear`); `methods/core_columns.py`;
    `registry.py`, `specs.py`, `ADVERTISED_METHODS`, the mirror; tests; a check in `tests/test_architecture.py` that `kernels/formula.py`
    names none of `eval`, `exec`, `compile`, `__import__`, `getattr`; TECHNICAL_DOCUMENTATION §17.3 (implementation line) and §1.4;
    ARCHITECTURE §2 and §3.1.
  - *Do not touch:* `sheet.js`; other methods.
  - *Model:* most capable, effort high (hostile input evaluated in the engine; many interacting semantics).
  - *Tests:* every fixture and the random corpus within Z11 (exact groups exact); each bound at its limit accepted and beyond it refused with
    its key; 10,000 nested parentheses refused without `RecursionError`; names such as `__class__`, `__proto__`, `constructor` are plain
    names (`noCol`, `unkFn`); the worst accepted formula finishes within the interactive deadline (time recorded); transport with cancel and
    superseding. `pytest`, `ruff`, `npm test`.
  - *Done when:* development gate.
- [x] **M8.5.8i - Timing of the new paths of slice (a)** (done 28 Nov 2026, development gate; **`core.columns/1` at 100,000 rows failed
  Z14**, M8.5.8n waits for the maintainer).
  - *As built (28 Nov 2026; fast / medium sub-agent, sampled review by the director):* `tools/measure_engine_analysis.mjs` gains the phases
    `depths`, `agemodel`, `bacon`, `columns`, `chain` (only when named in `--only`); one fresh process per run, 1 warm-up + 6 alternating
    pairs, scenarios first / unchanged / one_changed, stages reported separately; texts (`u8`) uploaded through the bridge (no program
    change). Result `docs/validation/M8.5.8i-slice-a-windows.json` (commit 568f16b; Ryzen 7 7700X, 31.1 GiB, Electron 45.2.2, runtime
    3.12.16). Z14 p95 (maximum of 6): depths 100,000 ≤ 95.6 ms (target 150) pass; age text 10,000 ≤ 113.7 ms (150) pass; Bacon 10,000
    ≤ 164.4 ms (300) pass; chain after one value changes 293.0 ms (300) pass by 7 ms; **columns 100,000 fails**: first 176.3 ms and
    one_changed 185.1 ms (unchanged 143.1 ms) against 150. Of its ~168 ms median, ~41 ms is the table upload, ~62 ms the engine and
    ~60 ms outside it (settings upload, IPC, result download and decode); narrowest next correction: profile and shorten the download and
    decode of the packed result (card M8.5.8i2). Parity: 0 mismatches on every sample; the chain's engine ages differ from JavaScript in
    the last bit in 4,602 slots, within §9.8's 1e-9. JavaScript medians (not gating): columns 100,000 67-71 ms. Windows only.
- [x] **M8.5.8i2 - Faster round trip of `core.columns/1`** (done 28 Nov 2026, development gate; **Z14 met**).
  - *As built (28 Nov 2026; most capable / medium sub-agent, every changed line of `engineclient.js` reviewed by the director):*
    `app/js/engineclient.js` only, no engine or format change: (1) `run` decodes table cells as typed-array views read once by
    `readTableResult` (the boxed copy was 22-25 ms of 4.5 MB); (2) `download` keeps two 1 MiB ranges in flight; (3) uploads keep at most
    two chunks of the client in flight (`CHUNKS_IN_FLIGHT`, `putDerived` included), each buffer's chunks in offset order, the commit sent
    behind the last chunk (refused by the engine if a chunk was), `uploadTable` sends its three buffers together and releases all on
    failure. Contract §3 and TECHNICAL describe it. Profile before: upload 37-42 ms (engine commit ~20 ms, the first open of a fresh file
    on Windows), download 16-20, unpack 22-25, engine 62-93. `docs/validation/M8.5.8i2-columns-windows.json`: columns 100,000 p95 first
    110.2 / unchanged 82.7 / one_changed 114.2 ms (150) **pass**; chain one_changed 183.0 (300) pass; 0 parity mismatches; run-to-run spread
    on this host large (an earlier full run 134.7 / 140.2). `core.ages/1` re-run (`M8.5.8i2-ages-windows.json`): all 12 cases pass Y9,
    gen_100000 first 85.2 ms (was 120.1). Tests: 4 in `tests/app/engine-run.test.mjs` (3 fail against the old client). Checks (Windows):
    `npm test` 745/745, typecheck, pytest 1,534/9 skipped, ruff, `build_standalone.py`, `desktop.mjs` engine off and on. `app.js` 4,602 lines.
    Possible later gains recorded, not done: cache `fill_linear` per column in one evaluation (~2.6 ms), reuse the settings token (~4 ms).
  - *Goal:* `core.columns/1` at 100,000 rows with the 5 formulas of M8.5.8i meets Z14 (p95 ≤ 150 ms first and one_changed) without
    changing any result; the chain keeps its margin.
  - *Read first:* the *As built* of M8.5.8i and M8.5.6b; `docs/validation/M8.5.8i-slice-a-windows.json`; `app/js/engineclient.js` (run,
    result download and decode); `desktop/engine-ipc.js`; `src/sedcoretool/engine/server.py` and `worker.py` (result packing).
  - *Steps:* (1) profile the ~60 ms outside the engine (settings upload, IPC, download, decode) and the 41 ms upload; (2) the narrowest
    change that removes the largest share (for example decoding packed `f64le` columns without boxed copies, fewer IPC round trips);
    (3) re-measure with the same tool and cases.
  - *Model:* most capable, effort medium (protocol and transfer code shared by every method).
  - *Tests:* existing engine transport tests; parity of every sample; `npm test`, `pytest`, `desktop.mjs` engine on and off.
  - *Done when:* the new measurement passes Z14 for columns 100,000, or the measurement and the next correction are recorded for the
    maintainer.
  - *Goal:* the end-to-end times of `core.depths/1`, `core.age_model/1`, `core.bacon/1`, `core.columns/1` and of the chain `core.ages/1` →
    `core.columns/1` are measured against Z14 before any of their interface cards (lesson of M8.3).
  - *Read first:* contract §7; `tools/measure_engine_analysis.mjs` (phase `ages`); the *As built* of M8.5.6 and M8.5.6b.
  - *Change:* `tools/measure_engine_analysis.mjs` (phases `depths`, `agemodel`, `bacon`, `columns`, `chain`); `docs/validation/M8.5.8i-slice-a-windows.json`;
    the card's *As built*.
  - *Do not touch:* the program's behaviour.
  - *Model:* fast, effort medium.
  - *Steps:* cases: 1,000, 10,000 and 100,000 ages on a 200-knot model with reversals; a 100-line and the 10,000-line age text; the
    10,000-row Bacon table; 1,000, 10,000 and 100,000 rows with the 5 formulas of Z14 and `interp` on; the chain at 100,000 rows. First
    request, the same again, one value changed; one warm-up and six alternating runs (§7); stages reported separately; JavaScript times with
    the engine off reported (the matched formula reported, not gating); parity checked on every sample.
  - *Done when:* the result is recorded with its host (development gate; macOS and Linux not measured); a failed target records the
    measurement and the narrowest next correction, and that path's interface card waits for the maintainer.
- [x] **M8.5.8j - Computed columns and cell edits out of `app.js`** (done 28 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (28 Nov 2026; most capable / medium sub-agent; two commits; the fix reviewed line by line by the director):* (move) pure
    module `app/js/computedcolumns.js` with `applyCellEdits(c)` verbatim and `applyComputedColumns(c, columns, errorText)` (the sheet
    columns and `fxText` passed in); `app.js` imports them directly (a same-named wrapper would clash in the single-file build); `ORDER`,
    `tsconfig.strict.json`, ARCHITECTURE §3.2, TECHNICAL §1.4, §17.2-§17.3; `tests/app/computedcolumns.test.mjs` (9). `app.js` 4,602 →
    4,573 lines, `APP_JS_CEILING` 4573. (fix) the `onPublish` of `createEngineAges` calls `refreshCoreData(c)`: a fresh merge, so a
    formula no longer sees the previous run's column and an edit keeps its true original `o`; no loop (the ages request finds its settled
    job by its inputs). 4 tests in `engine-ages.test.mjs`, 3 failing before the fix (tests 2-4 use a copy of the wiring; test 1 reads
    `app.js`). Checks (Windows, after each part): `npm test` 759/759 then 763/763, typecheck, `build_standalone.py`, `desktop.mjs` engine
    off and on (20 cores ready), `smoke.mjs`.
  - *Also (found in M8.5.8g, added 28 Nov 2026; a fix after the move, its own commit):* with the engine experiment on, `engineAges`'
    `onPublish` calls `applyCellEdits` and `applyComputedColumns` again on a core whose `proxies` already hold the previous run's computed
    columns and edited cells: a name used before its formula, or after its formula failed, finds the previous run's column instead of
    `noCol`, and each edit's original value (`o`) is overwritten by the edited one (contract §9.12, "Differences" 2). Publish from a fresh
    merge (`afterMerge`) instead; Node tests that fail before the fix (stale column, edit original kept). Because it touches saved cell
    edits, this part is reviewed line by line and the card's tier becomes most capable, effort medium.
  - *Read first:* ARCHITECTURE §5.2; `app.js` (`applyCellEdits`, `applyComputedColumns`, `refreshCoreData`, the `onPublish` of
    `createEngineAges`); `coredata.js::mergeCoreData` (`afterMerge`); TECHNICAL_DOCUMENTATION §17.2-§17.3.
  - *Change:* new `app/js/computedcolumns.js` (the sheet columns and the error-text function passed in; no import of `i18n.js`); one-line
    wrappers in `app.js`; `ORDER`; `tsconfig.strict.json`; `APP_JS_CEILING`; ARCHITECTURE §3.2; TECHNICAL_DOCUMENTATION §1.4;
    `tests/app/computedcolumns.test.mjs`.
  - *Do not touch:* behaviour (except the "Also" fix above); saved fields; `sheet.js`.
  - *Model:* most capable, effort medium (raised 28 Nov 2026 for the "Also" fix; the move alone would be fast, medium).
  - *Tests:* Node: edits applied before formulas; formulas in order, a later one using an earlier one; an error keeps the others; `interp`
    on and off; the `core` filter (`all`, an identifier); `npm test`, `npm run typecheck`, `python tools/build_standalone.py`, `tests/e2e/smoke.mjs`.
  - *Done when:* `app.js` is shorter and the checks pass; development gate.
- [x] **M8.5.8k - The age-model workflow out of `app.js`** (done 29 Nov 2026, development gate).
  - *As built (29 Nov 2026; fast / medium sub-agent, resumed once after a usage limit; sampled review by the director):* pure module
    `app/js/agemodel.js` (`describeAgeModel(parsed, units)` → `{model, parts, warn}`, the status pieces as i18n keys and values;
    `baconAgeText(raw, options, labels)` → `{text, count}` or `null`, the translated header passed in); `setAge` and the `ageFile`/`ageCenter`
    handlers call it (DOM, `fmt`, `t` stay in `app.js`). `tests/app/agemodel.test.mjs` (10; the Bacon text byte-equal to the former text
    for median, mean and metres). Checks (Windows): `npm test` 773/773, typecheck, `build_standalone.py`, `smoke.mjs`. `app.js` 4,573 →
    4,572 lines (`APP_JS_CEILING` 4572).
  - *Goal:* the non-DOM logic of `setAge` (the status of a parsed model: key, values, warning) and of the `ageFile` and `ageCenter` handlers
    (a Bacon table turned into the age-box text with its comment header) moves to a pure module without changing behaviour, so that
    M8.5.8m changes only where the model and the Bacon numbers come from.
  - *Read first:* ARCHITECTURE §5.2; `app.js` (`setAge`, `renderAgeCenter`, the `ageFile` and `ageCenter` handlers, `makeCore`, `activateCore`).
  - *Change:* new `app/js/agemodel.js` (`describeAgeModel(parsed)`, `baconAgeText(raw, options, labels)`); wrappers in `app.js` (the DOM stays);
    `ORDER`; `tsconfig.strict.json`; `APP_JS_CEILING`; ARCHITECTURE §3.2; TECHNICAL_DOCUMENTATION §1.4; `tests/app/agemodel.test.mjs`.
  - *Do not touch:* behaviour; saved fields; `core.js`.
  - *Model:* fast, effort medium.
  - *Tests:* Node: status for a model, reversals, a pasted Bacon table, an ignored range, a repeated depth, no model; the Bacon text byte-equal
    to today's for median and mean; `npm test`, `npm run typecheck`, `python tools/build_standalone.py`, `tests/e2e/smoke.mjs`.
  - *Done when:* `app.js` is shorter and the checks pass; development gate.
- [x] **M8.5.8l - Record depths from the engine** (done 29 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (29 Nov 2026; most capable / medium sub-agent; director reviewed the changes to `coredata.js`, `app.js`, `datatab.js`,
    `multiproxy.js` and the structure of the new module):* pure module `app/js/enginedepths.js` (`createEngineDepths`: per-core
    `depthAnalysis` pending/ready/error, one `core.depths/1` per core with all its age-axis series concatenated, cached by inputs,
    superseded by revision, through `coreJobGate`, `INVALID_BUFFER` retry and one automatic restart, no JavaScript fallback; the model
    shares the resident `age_model` table with `core.ages/1`; `coreEngineNotice`/`coreEnginePending` combine ages and depths for the Data
    tab banner and the CSV waits in `datatab.js` and `multiproxy.js`, files outside the card's list). `coredata.js`: hooks
    `resolveDepths`/`clearDepths`; while pending those series are absent; `setOwnColumn` makes every column name, `__proto__` included,
    an own property (test failing before). Publication through a fresh merge (M8.5.8j), no loop. `tests/app/engine-depths.test.mjs` (7),
    a `desktop.mjs` step (engine on equal to off bit for bit). Checks (Windows): `npm test` 780/780, typecheck, `build_standalone.py`,
    `desktop.mjs` engine off and on. `app.js` 4,572 → 4,572 lines. The same `__proto__` pattern elsewhere → Q24 "Also".
  - *Also (found in M8.5.8g, added 28 Nov 2026):* `coredata.js` sets `c.proxies[name]` for an imported column named `__proto__`, which
    replaces the prototype of the core's `proxies` object (no code runs; later lookups are corrupted). Build `proxies` so that every name,
    `__proto__` included, is an own property (or refuse that name visibly); a Node test that fails before the fix.
  - *Goal:* with the engine experiment on, `coredata.js::collectCoreParts` takes the depths of age-axis record series from `core.depths/1`
    (one request per core with all its age-axis series, through the M8.5.8a gate, cached by inputs, superseded by the core's revision);
    while pending, those series are absent from the merged table and the core shows the pending state; a failure is visible; with the flag
    off nothing changes; drawing sites keep `toAxis` (Z3).
  - *Read first:* `coredata.js`; `engineages.js` (the pattern); `tablesnapshot.js`; contract §9.4, §9.10; `datatab.js` (the pending banner).
  - *Change:* new pure module `app/js/enginedepths.js` (code shared with `engineages.js` may move into one tested helper, with no change of
    `engineages.js` behaviour); a hook in `coredata.js::mergeCoreData` beside `resolveAges`; wiring in `app.js`; `i18n.js` if a message is
    new; `ORDER`, `tsconfig.strict.json`, ARCHITECTURE §3.2, TECHNICAL_DOCUMENTATION §1.4 and §17.1; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* `log.js::toAxis`, `columns.js`, `figures.js`, `geo.js`; saved fields.
  - *Model:* most capable, effort medium (asynchronous publication into the merged data that every analysis reads).
  - *Tests:* Node: pending, ready, error, superseded, unchanged inputs not sent again, restart once; desktop: a core with an age-axis record,
    merged table engine on equal to off within Z4. `npm test`, typecheck, standalone build, `tests/e2e/desktop.mjs` on and off.
  - *Done when:* development gate; `app.js` lines before and after recorded.
- [x] **M8.5.8m - Age model and Bacon tables from the engine** (done 29 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (29 Nov 2026; most capable / medium sub-agent; director reviewed the save/load path, the `app.js` wiring and the engine
    refusal):* pure module `app/js/engineagemodel.js` (per-core `ageModelAnalysis`, a text equal to the last one not resent, superseding,
    `coreJobGate`, retries, Z5: the last published model kept while pending, none at opening; `bacon()` for `core.bacon/1`; no JavaScript
    fallback); `engineclient.js::runWithText` (text inputs as `u8`, 4 MiB, released on every exit); `agemodel.js` (`baconRowsText`,
    `baconBoxText`, `savedAgeFields` for Z8, engine status parts); `app.js` split `setAge`/`showAge`; `multiproxy.js::addImported` uses
    `readCoreAgeModel`; `enginedepths.js` notices include the age-model state (outside the card's list). `core_bacon.py` refuses a
    non-finite conversion (`UNSUPPORTED_INPUT`, `table_text`; maintainer, 29 Nov 2026); contract §9.11. Tests:
    `tests/app/engine-agemodel.test.mjs` (35: all 41 age fixtures and 23 Bacon fixtures through the page path, the overflow refused),
    2 in `engine-run.test.mjs`, pytest refusal, a `desktop.mjs` step (typed model, Bacon median then mean, saved text byte-identical after a
    restart). Checks (Windows): `npm test` 817/817, typecheck, `build_standalone.py`, pytest 1,534/9 skipped, ruff, `desktop.mjs` engine
    off and on (with `verifyInterruptedSaves`). `app.js` 4,572 → 4,572 lines. Two bugs found → M8.5.8p "Also".
  - *Open (from M8.5.8d, decide before this card):* a Bacon depth beyond about 1.8e307 mm overflows; JavaScript writes `Infinity` or
    `-Infinity` into the saved text (the age-model reader then drops that row), while `core.bacon/1` returns a missing slot without the
    sign (contract §9.11, fixture `bacon-depth-overflow-mm`). The saved text can then not be byte-identical for that hostile input only.
    **Decided 29 Nov 2026 by the maintainer:** `core.bacon/1` refuses such a table visibly (a converted value that is not finite) and the
    interface shows the refusal; nothing is written. The JavaScript keeps writing `Infinity` (a quirk for card M8.5.8p).
  - *Goal:* with the engine experiment on, a core's `ageModel.model` comes from `core.age_model/1` (age box, project opening, imported cores
    of `multiproxy.js::addImported`) and an opened Bacon table from `core.bacon/1`; the pending rule of Z5; the text written from a Bacon
    table is byte-identical to today's, so the saved `age.text` does not change (Z7); the load rule of Z8; a failure is visible; with the
    flag off nothing changes.
  - *Read first:* `agemodel.js` (M8.5.8k); `engineages.js`; `app.js` (`setAge`, `makeCore`, the handlers); `multiproxy.js::addImported`;
    contract §9.4, §9.11.
  - *Change:* new pure module `app/js/engineagemodel.js`; `agemodel.js`; wiring in `app.js` and `multiproxy.js`; `i18n.js`; `ORDER`,
    `tsconfig.strict.json`, ARCHITECTURE §3.2, TECHNICAL_DOCUMENTATION §1.4 and §5; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* `geo.js` (it parses `ageText` itself; slice d, card M8.5.10); `core.js`; the format of the saved text.
  - *Model:* most capable, effort medium (it writes the saved age-model text and changes when a core has a model).
  - *Tests:* Node: keystrokes superseding each other, the last published model kept while pending, an error, the Bacon text equal to
    `baconToAgeText` on every M8.5.8d fixture; desktop: type a model, open a generated Bacon table (median, then mean), save, reopen: the saved
    project text byte-identical engine on and off, ages equal within 1e-9. `npm test`, typecheck, standalone build, `tests/e2e/desktop.mjs`
    on and off, `tests/e2e/interrupted-saves.mjs`.
  - *Done when:* development gate; `app.js` lines before and after recorded.
- [x] **M8.5.8n - Computed columns from the engine** (done 30 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (30 Nov 2026; most capable / medium sub-agent; director reviewed `computedcolumns.js`, `datatab.js` and the `app.js` wiring):*
    pure module `app/js/enginecolumns.js` (`columnsRequest` = the page request of §9.12, now also used by the fixture generator;
    `decodeColumnErrors`; `createEngineColumns`: per-core `columnsAnalysis`, cache by settings and cells, waits for the core's age model,
    record depths and, when a formula names `age`, row ages; publication through a fresh merge; failures shown with Retry; no fallback).
    `computedcolumns.js`: engine path for cores with rows; a core without rows is evaluated in JavaScript on zero rows (empty columns, errors
    shown; no request can be sent); computed columns written as own properties. Both modes: own-name lookups for `interp` and free-sheet
    `COL()` (`noCol`), non-numeric cells of saved columns read as missing. Tests: `tests/app/engine-columns.test.mjs` (14; all non-binary
    fixtures through the page path), a `desktop.mjs` step (5 formulas, one failing; values within Z11, same error texts, Data-tab CSV equal).
    Checks (Windows): `npm test` 832/832, typecheck, `build_standalone.py`, fixtures `--check`, `desktop.mjs` engine off and on. `app.js`
    4,572 → 4,572 lines. Findings → Q24 and M8.5.8p "Also".
  - *Also (found in M8.5.8f, added 28 Nov 2026):* in the free sheet `COL("constructor")` (and other prototype names) resolves through
    `datatab.js::cellResults` by a prototype lookup of `c.proxies[name]` (no code runs; reads as missing). Look the name up as an own
    property and give `noCol`, as column formulas do since M8.5.8f; a test that fails before the fix.
  - *Also (found in M8.5.8g, added 28 Nov 2026; contract §9.12 "Differences" 1, 4, 5, 6):* (1) with `interp` on, `applyComputedColumns`
    looks referenced names up with `c.proxies[r]`, so `[constructor]`, `[toString]`… make `fillLinear` throw and its browser text is saved in
    `col.error`; the JavaScript path must give `noCol` as the method does (a test that fails before the fix). (4) A core column holding NaN,
    ±Infinity or a non-number is sent missing but is an anchor for JavaScript's `fillLinear`: check whether the program can produce such a
    cell and make both paths agree. (5) A core without rows cannot be sent: decide and test what the page shows. (6) `badChar` on a
    character outside the BMP: the page shows the whole character.
  - *Goal:* with the engine experiment on, `computedcolumns.js` requests `core.columns/1` for each core (after the core's ages and record
    depths are published when a formula names `age` or uses them), publishes by the rule of §9.4, writes each column's `error` text with
    `fxText` from the summary's key and argument, and the Data tab, exports and Multiproxy wait while it is pending (as M8.5.8 did for
    ages); a failure is visible; with the flag off nothing changes.
  - *Read first:* `computedcolumns.js` (M8.5.8j); `engineages.js`; `datatab.js`; `multiproxy.js` (where samples read `proxies`); contract §9.4, §9.12.
  - *Change:* new pure module `app/js/enginecolumns.js`; `computedcolumns.js`; wiring in `app.js`; `datatab.js`, `multiproxy.js` (waits);
    `i18n.js`; `ORDER`, `tsconfig.strict.json`, ARCHITECTURE §3.2, TECHNICAL_DOCUMENTATION §1.4 and §17.3; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* `sheet.js` semantics; `evalCells`; saved fields other than the recomputed `error` text.
  - *Model:* most capable, effort medium (asynchronous publication into data that Multiproxy and exports read).
  - *Tests:* Node: pending, ready, error, a chain waiting for ages, superseded edits; desktop: a core with 5 formulas (one failing), values
    engine on equal to off within Z11 and the same error texts; the Data-tab CSV equal. `npm test`, typecheck, standalone build,
    `tests/e2e/desktop.mjs` on and off.
  - *Done when:* development gate; `app.js` lines before and after recorded.
- [x] **M8.5.8o - Public functions of slice (a)** (done 30 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (30 Nov 2026; most capable / medium sub-agent; director reviewed both modules):* `sedcoretool.records` (`AgeModel` frozen,
    validated, read-only arrays; `parse_age_model` on `read_age_model`; `bacon_age_model` on `read_bacon`, writing and re-reading the box
    text as the page does, `age_unit` "a", "ka", "Ma" or "yr BP" = years (not the program's /1000 bug of M8.5.8p "Also" (1)); `ages_at`
    and `depths_at` on the kernels with the methods' overflow refusal) and `sedcoretool.formulas` (`Formula`, `computed_columns` on
    `core_columns.evaluate_formulas`); not in `__all__`; architecture test covers them. Tests: `tests/test_records.py` (107: every age,
    Bacon, core_ages and core_depths fixture), `tests/test_formulas.py` (77: 62 of 63 core_columns fixtures within Z11; `column-named-depth`
    cannot be expressed in one DataFrame). TECHNICAL §1.4 and §25.2, README, ARCHITECTURE §3.1. Checks (Windows): pytest 1,720/9 skipped,
    ruff; Python 3.10 syntax checked.
  - *Goal:* the functions of Z17 exist, are documented and tested, and call the kernels and methods (no second copy of a formula); nothing
    existing changes.
  - *Read first:* ARCHITECTURE §3.1 (public API layer); `depth.py`; `kernels/ages.py`, `kernels/jstext.py`, `kernels/formula.py`; contract
    §9.8, §9.10-§9.12; TECHNICAL_DOCUMENTATION §25.
  - *Change:* new `src/sedcoretool/records.py` and `src/sedcoretool/formulas.py`; tests; TECHNICAL_DOCUMENTATION §25 and §1.4; README (Python
    section).
  - *Do not touch:* `depth_to_age` and the other public functions; `sedcoretool.__all__`; the command line.
  - *Model:* most capable, effort medium (a public interface is permanent).
  - *Tests:* each function equals its method on the fixtures; argument errors (`ValueError`, `TypeError`) with their messages; the
    architecture test; every existing test unchanged. `pytest`, `ruff`.
  - *Done when:* development gate.
- [ ] **M8.5.8p - Correct the JavaScript quirks ported in slice (a)** (asked by the maintainer on 28 Nov 2026). Parent card. *Design done
  30 Nov 2026* (most capable, high): decisions P1-P23 ([A3](#decisions-for-card-m858p-a3)), **waiting for the maintainer**; implementation
  cards M8.5.8p1-p4 below, in that order.
  - *Goal:* the quirks that slice (a) recorded and ported exactly, and the bugs found since, are corrected in both implementations (the
    JavaScript stays the default until the engine is), each by a decision of the maintainer, with fixtures regenerated and the CHANGELOG
    "For users" entry.
  - *Known quirks and bugs* (contract §9.11, §9.12; each verified at `c3d8a8d`): age-model text → P2-P6; Bacon tables → P7-P9; formulas →
    P13-P20. The "Also" items added on 29-30 Nov 2026: (1) the «yr BP» Bacon divisor → P10 (with P11, P12); (2)
    `multiproxy.js::addImported` merging with the previous age model → P23; (3) a computed column's `error` shared by every core → P22;
    (4) `badChar` outside the BMP with the engine off → P21.
  - *Steps:* (1) design block A3 (done); (2) M8.5.8p1-p4, each changing the JavaScript and the Python together where both exist,
    regenerating fixtures and listing the changed results.
  - *Model:* most capable, effort high for the design block; each implementation card states its own.
  - *Done when:* P1-P23 are answered and M8.5.8p1-p4 are done; development gate.
- [x] **M8.5.8p1 - Age-model text and Bacon tables read by the decided rules** (done 30 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (30 Nov 2026; fast / medium sub-agent, sampled review by the director):* `core.js` (shared `LINE_END`, `splitCells`,
    `cellNumber`, name expressions) and `log.js::parseTable` (lines only, P2 (c)); `jstext.py` (`iter_lines` at CRLF, LF and a lone CR;
    `lower_ascii` also Í/Á); `core_age_model.py` (header P4-P6, P3), `core_bacon.py` (P7, P8). P2-P9 each with a hand-written JavaScript
    and Python test (`tests/app/age-model-rules.test.mjs` 11, `tests/test_age_model_rules.py` 9; all failed before, except Python P9, which
    already refused). Fixtures: 11 changed (`age-absent-vs-empty-range-cell`, `age-crlf`, `age-header-age-min-first`, `age-header-infinity`,
    `age-header-same-column`, `age-header-spanish`, `bacon-comment-first-line`, `bacon-decimal-comma-splits`, `bacon-empty-cell-is-zero`,
    `bacon-depth-overflow-mm` → refused, one description), 8 new; 74 files. Contract §9.11, TECHNICAL §5 and §16. Checks (Windows):
    `npm test` 845/845, typecheck, `build_standalone.py`, pytest 1,745/9 skipped, ruff, fixtures `--check`. `app.js` 4,572 lines.
  - *Goal:* `parseAgeModelDetailed`/`core.age_model/1` and `baconToAgeText`/`core.bacon/1` follow P2-P9 in JavaScript and Python, the
    record reader splits lines as P2 decides, the fixtures are regenerated, and every changed result is listed.
  - *Read first:* decisions P1-P9; contract §9.11; `core.js` (`parseAgeModelDetailed`, `baconToAgeText`); `agemodel.js` (`baconAgeText`,
    `baconBoxText`) and the `ageFile` handler and `baconText` in `app.js` (how a refusal is shown, for P9); `log.js::parseTable` (its line
    split only); `methods/core_age_model.py` (`iter_cells`, `_header`, `read_age_model`, `_same_cells`, `_model`); `methods/core_bacon.py`
    (`read_bacon`, `run`); `kernels/jstext.py` (`iter_lines`, `lower_ascii`); `tools/make_age_model_fixtures.mjs` and
    `tests/fixtures/age_model/README.md`; TECHNICAL_DOCUMENTATION §5.
  - *Change:* `core.js`; `log.js` (line split only, P2 (c)); `agemodel.js` (only if P9 needs it); `core_age_model.py`, `core_bacon.py`,
    `jstext.py`; the generator's cases and descriptions ("Quirk:" texts become the rule) and the regenerated fixtures; tests
    (`tests/app/age-model-fixtures.test.mjs`, `tests/app/agemodel.test.mjs`, the record-reader tests, `tests/test_core_age_model.py`,
    `tests/test_jstext.py`, `tests/test_records.py`); contract §9.11 (lines, header, rows, Bacon lines and cells, lower case, the overflow);
    TECHNICAL_DOCUMENTATION §5 and §16 (record lines); `records.py` docstrings (no code change).
  - *Do not touch:* `interpAge`, `core.ages/1`, `core.depths/1`; the `toPrecision(8)` rounding and the page's text template of Z7; the saved
    fields; age units (card M8.5.8p2); `app.js` beyond wiring.
  - *Model:* fast, effort medium (bounded rules checked by exact fixtures and hand-written expectations; no saved format changes).
  - *Steps:* (1) P2: lines end at `\r\n`, `\n` or a lone `\r` in both readers of `core.js`, in `jstext.py::iter_lines` and (if (c)) in
    `log.js::parseTable`. (2) P3: a short line's range cell is NaN in JavaScript; Python drops the absent bookkeeping. (3) P4: a header
    needs a cell whose `Number()` is NaN. (4) P5: range columns first, then age, then depth, then the fallbacks, as P5 states; in Python
    the header pass collects every match before choosing. (5) P6: the added names and the lower-casing of `Í` and `Á` in both. (6) P7:
    Bacon header and rows split with the age-model cell function (JavaScript: one shared `split`; Python: `iter_cells`); an empty cell
    is not a number. (7) P8: `#` lines skipped. (8) P9: `baconToAgeText` throws `{code: 'UNSUPPORTED_INPUT', field: 'table_text'}` when a
    converted value is not finite; the page shows it with `age.baconRefused` and writes nothing, as for the engine. (9) Regenerate the
    fixtures; add cases: a lone-CR text and a lone-CR Bacon table, Clam's header, `Age, Tiefe`, `age min` with a space, `MÍN`/`mín`,
    a Bacon table with decimal commas, a `#` first line, a leading separator. (10) Documents.
  - *Tests:* for each of P2-P9 a JavaScript and a Python test with inputs and expected results written by hand, each failing before the
    change; every age-model fixture in both implementations (Y4 exact); `node tools/make_age_model_fixtures.mjs --check`; `npm test`,
    typecheck, `python tools/build_standalone.py`, `pytest`, `ruff`.
  - *Done when:* development gate; *As built* lists each changed fixture (old → new) and the changed results for the director's
    CHANGELOG ("For users": P2, P5, P6, P7; rare: P3, P8); `app.js` lines before and after.
- [x] **M8.5.8p2 - The age unit «yr BP» counted in years** (done 30 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (30 Nov 2026; most capable / medium sub-agent; director reviewed the load repair and its wiring):* `core.js::AGE_YEARS` with
    `'yr BP': 1` as the one table of age units (`RECORD_UNITS`, `recordUnitOption`, `ageAxisDisplay`; `columns.js::AGE_TO_KA` removed);
    `agemodel.js::baconBoxText` divides «yr BP» by 1 (engine `age_divisor` 1); `reconvertAge` re-converts a stored Bacon table on a unit
    or centre change (P11); `repairYrBpBacon` (P12): a loaded «yr BP» core whose text is exactly the old ÷1000 conversion of its stored
    table (data lines and both comment lines, in any interface language) is converted again in years, applied only if the project and
    the text are unchanged meanwhile, named in a message (`age.yrBpRepaired`) and saved with the project; edited texts untouched;
    idempotent. `i18n.js` `tIn`/`languages`. Tests: `tests/app/age-unit-yrbp.test.mjs` (8, failing before), `desktop.mjs` P11 and P12
    steps (engine off and on, with `verifyInterruptedSaves`). Contract §9.11, TECHNICAL §5, §16, §1.4. Checks (Windows): `npm test`
    853/853, typecheck, `build_standalone.py`, pytest 1,745/9 skipped, ruff, fixtures `--check`. `app.js` 4,572 lines.
  - *Goal:* `yr BP` is years in every conversion of the program; an age-unit change converts a stored Bacon table again; projects saved
    with the ÷1000 conversion are repaired on load as P12 decides.
  - *Read first:* decisions P10-P12; `core.js` (`AGE_YEARS`, `unitFactor`, `baconToAgeText`); `agemodel.js` (`baconBoxText`,
    `savedAgeFields`); `columns.js` (`AGE_TO_KA`, `logStyleOf`, `addRecordFromTable`, `recordAxisUnit`, the record unit select);
    `app.js` (`setAge`, `baconText`, the `ageUnits` and `ageCenter` listeners, where a loaded core gets `savedAgeFields` and
    `readCoreAgeModel`); `engineagemodel.js::bacon`; `methods/core_bacon.py` (`AGE_UNITS`); contract §9.11 (`core.bacon/1` inputs);
    TECHNICAL_DOCUMENTATION §5 and §16.
  - *Change:* `core.js` (`AGE_YEARS`); `agemodel.js` (the divisor from `AGE_YEARS`; a pure function that decides, from the saved text and
    the old conversion's rows, whether a core is an unedited ÷1000 conversion); `columns.js`; wiring in `app.js` (the unit listener; the
    repair after load); `i18n.js` (the message naming repaired cores, Spanish and English); tests; contract §9.11 (the page sends
    `age_divisor` 1 for `a` and `yr BP`); TECHNICAL_DOCUMENTATION §5.
  - *Do not touch:* the saved unit text `yr BP` and the stored `age.bacon`; `core.bacon/1` (settings and column units); the compatibility
    identifiers of AGENTS §3 item 4; any age text that is not an unedited ÷1000 conversion.
  - *Model:* most capable, effort medium (rewrites saved age text on load; a mistake changes users' ages).
  - *Steps:* (1) `AGE_YEARS` gains `'yr BP': 1`; `columns.js::AGE_TO_KA` is derived from it; the record dialog preselects `a` for a core
    in yr BP. (2) `baconBoxText` takes the divisor from `AGE_YEARS`. (3) P11: with a stored Bacon table, the `ageUnits` listener converts
    it again through `baconText`, as the centre listener does. (4) P12 (c): after loading, for each core in yr BP with a stored table, the
    table is converted with divisor 1000 (the same `convert` path: `baconToAgeText`, or `core.bacon/1` with the engine on); when the data
    lines (the lines after the `#` lines) of the saved text equal that conversion's lines exactly, the table is converted with divisor 1
    and the box text replaced; one message names the repaired cores; a refusal changes nothing and is shown. (5) Documents.
  - *Tests:* Node: `baconBoxText` with `yr BP` gives years (fails before); `unitFactor('ka', 'yr BP', 'age')` = 1000 (fails before);
    `logStyleOf` converts from yr BP; the repair replaces an unedited ÷1000 text, leaves an edited one, a `ka` core and a core without a
    table, and works through a fake engine `convert`; an age-unit change re-converts a stored table; `npm test`, typecheck, standalone
    build, `tests/e2e/desktop.mjs` engine off and on; `pytest -k bacon` (unchanged).
  - *Done when:* development gate; the changed results listed for the CHANGELOG ("For users": P10, P11, P12); `app.js` lines before and
    after.
- [x] **M8.5.8p3 - The formula language corrected** (done 30 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (30 Nov 2026; fast / medium sub-agent, sampled review by the director):* `sheet.js` and `kernels/formula.py` together:
    P13 only operator tokens act as operators; P14 `mean`, `average`, `std`, `stdev`, `median` pool every argument; P15 `round` digits and
    `movavg` n must be present finite numbers (n ≥ 1), the negative-n cost branch removed; P17 a non-finite number is missing at every
    step; P18 a scalar `if` condition that is not a present number gives missing; P21 `badChar` reports the whole code point; P16, P19,
    P20 kept and pinned by tests. `fx.argKind` text reworded. Fixtures regenerated (11 of `core_columns`, each change listed in the
    sub-agent's report and explained by a decision; engine 0 mismatches within Z11); corpus: only `mean(a, b)` on three cores (e.g.
    8.59 → 4.795). Contract §9.12, TECHNICAL §17.3-§17.4. Checks (Windows): `npm test` 861/861, typecheck, `build_standalone.py`,
    pytest 1,752/9 skipped, ruff, fixtures `--check`. `app.js` 4,572 lines.
  - *Goal:* `sheet.js` and `kernels/formula.py` follow P13-P21 (the free sheet shares the JavaScript changes, Z15), the core_columns
    fixtures are regenerated, the corpus changes only where a decision changes it, and every changed result is listed.
  - *Read first:* decisions P13-P21; contract §9.12 (lexical rules, syntax and its five token-text places, values, functions, "Cost",
    "Rules that differ from Python's defaults", "Differences" 3 and 6); `sheet.js` (`tokenize`, `parseFormula`, `FUN`, `movavgAdditions`,
    `roundDigits`, `zip`, `map1`, `evalColumn`, `evalCells`); `kernels/formula.py` (`tokenize`, the parser, `_truthy`, `_if`, `_movavg`,
    `movavg_additions`, `_round`, `_mean_function`, `_std_function`, `_median`, `_zip`, `_map1`, `_column`, `evaluate`);
    `tools/make_core_columns_fixtures.mjs` and its README; `tests/app/formula-corpus.test.mjs`; TECHNICAL_DOCUMENTATION §17.3, §17.4.
  - *Change:* `sheet.js`; `kernels/formula.py` (and `methods/core_columns.py` only if a rule needs it); the generator's cases and the
    regenerated fixtures; the corpus entries a decision changes; tests (`tests/app/sheet.test.mjs`, `tests/app/core-columns-fixtures.test.mjs`,
    `tests/test_core_columns.py` including `test_precedence_associativity_and_the_token_text_quirks`, `tests/test_formulas.py`); contract
    §9.12; TECHNICAL_DOCUMENTATION §17.3, §17.4 and §25 (the note on `sedcoretool.formulas`); `formulas.py` docstring (no code change).
  - *Do not touch:* the bounds of Z10 and Z18 other than the removed negative-n branch; the error keys and their codes (no new key);
    `fillLinear`; the page's request (`enginecolumns.js`); the Z11 tolerances.
  - *Model:* fast, effort medium (bounded rules checked by exact fixtures, Z11 and hand-written expectations).
  - *Steps:* (1) P13: the five places test the token kind. (2) P14: `mean`, `average`, `std`, `stdev`, `median` pool every argument.
    (3) P15: n and d checked as present numbers (`argKind`), n ≥ 1; the cost rule and `movavgAdditions`/`movavg_additions` lose the
    negative branch. (4) P17: every scalar result and produced cell that is not finite becomes missing. (5) P18: a missing, text or absent
    scalar condition gives missing. (6) P21: `tokenize` reports the whole code point. (7) P16, P19, P20 as decided (if kept, only the
    contract's "quirk" wording becomes the rule). (8) Regenerate the fixtures; add cases for each change, including a non-BMP `badChar`
    (the generator's lone-surrogate guard stays). (9) Documents.
  - *Tests:* for each changed decision a JavaScript and a Python test with inputs and expected results written by hand, each failing
    before the change; every core_columns fixture within Z11; `node tools/make_core_columns_fixtures.mjs --check`; the corpus test;
    `npm test`, typecheck, standalone build, `pytest`, `ruff`.
  - *Done when:* development gate; *As built* lists each changed fixture and corpus entry (old → new) and the changed results for the
    CHANGELOG ("For users": P14, P18; P13, P15, P17 only for malformed or overflowing formulas).
- [x] **M8.5.8p4 - Formula errors per core and imports merged with their own age model** (done 30 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (30 Nov 2026; most capable / medium sub-agent; director reviewed the import flow):* P22: errors live in `core.formulaErrors`
    at run time (`computedcolumns.js::formulaErrorOf`, `formulaErrorCores`), never saved (an old saved `error` is dropped on load); the
    formula form lists the failing cores (5, then "and n more"); equal with the engine on and off. P23: pure import planning in `geo.js`
    (`planCoreImport`, `mergeCoreImport`, `importAgeModel`, `engineImportAgeModel`; file outside the card's list, `mergeMixedImports`
    unchanged); `multiproxy.js::addImported` async, nothing written until the merge is known, engine refusal or interruption leaves the core
    unchanged with a message; the import dialog imports core after core. Tests: 4 + 2 P22, `tests/app/import-age-model.test.mjs` (9),
    `desktop.mjs` parity of per-core errors and no saved `error`; all failing before where behaviour changed. Checks (Windows): `npm test`
    876/876, typecheck, `build_standalone.py`, `desktop.mjs` engine off and on, `smoke.mjs`. `app.js` 4,572 lines.
  - *Goal:* the Data tab shows each core's formula error, the project file no longer holds the error text, and an import that brings an
    age text merges with that text's model in both modes.
  - *Read first:* decisions P22, P23; `computedcolumns.js` (`applyComputedColumns`, `applyEngineColumns`); `datatab.js` (where `fcol.error`
    and the column-header error are shown); `enginecolumns.js` (outcome errors); `app.js` (the project's `sheet` on save, the caller of
    `applyComputedColumns`, `readCoreAgeModel`); `multiproxy.js` (`addImported`, its demo and import callers); `geo.js::mergeMixedImports`;
    `engineagemodel.js` (`request`, `all`); TECHNICAL_DOCUMENTATION §16 (age-only tables) and §17.3.
  - *Change:* `computedcolumns.js` (errors kept per core, at run time); `datatab.js`; wiring in `app.js` (the saved `sheet` without
    `error`); `multiproxy.js` (`addImported` and its callers asynchronous); `i18n.js` (the per-core list, Spanish and English); tests;
    TECHNICAL_DOCUMENTATION §16 and §17.3.
  - *Do not touch:* `sheet.js`; `mergeMixedImports`' algorithm; the format of `core.imp`; `cleanSheetColumns` (it already ignores
    `error`); the engine methods.
  - *Model:* most capable, effort medium (an asynchronous import writes `core.imp`, which is saved; errors move out of the saved sheet).
  - *Steps:* (1) P22: each core keeps the errors of its formulas (JavaScript and engine paths, the pending engine state keeping the last
    ones); the form lists the failing cores; the saved `sheet.columns` entries omit `error`. (2) P23: `addImported` uses the imported
    text's model (JavaScript: `parseAgeModel` of it before merging; engine: request it, await `engineAgeModel.all([core])`, reject the
    core visibly on failure); callers await it. (3) Documents.
  - *Tests:* Node: a formula failing in one core and succeeding in a later one shows the failing core (fails before: the error is
    cleared); two cores with different errors both listed; the saved project has no `error`; an import with an age text merges with the
    new model (fails before) in JavaScript and through a fake engine, and an engine failure rejects that core; `npm test`, typecheck,
    standalone build, `tests/e2e/desktop.mjs` engine off and on.
  - *Done when:* development gate; the changed results listed for the CHANGELOG ("For users": P22, P23); `app.js` lines before and after.
- [x] **M8.5.9 - Milestone gate of slice (a).** **Met 30 Nov 2026** on `be9c3db`: `tests` (`46479256209`) and *Desktop builds*
  (`46479256156`, with the desktop end-to-end test engine off and on and the package check) green on Windows, macOS and Linux. Before it come cards M8.5.8a-M8.5.8o (written by design card A2, 27 Nov 2026; decisions
  Z1-Z17) and M8.5.8p1-p4 (design A3, decisions P1-P23). The record reader is not part of slice (a) (Z16).
  - *Goal:* the milestone gate on one commit, with the desktop end-to-end steps of every slice (a) path (`core.ages/1`, `core.depths/1`,
    `core.age_model/1`, `core.bacon/1`, `core.columns/1`, the many-core step of M8.5.8a), engine on and off.
  - *Model:* fast, effort low (reading CI results).
  - *Done when:* `tests` and *Desktop builds* are green on Windows, macOS and Linux on one commit, or each failure is recorded with its
    message and a decision of the maintainer.
- Cards M8.5.9a-M8.5.15 of slice (d) were rewritten by design card A4 (30 Nov 2026) under the rule of 28 Nov 2026; the earlier text of
  M8.5.10-M8.5.15 (exact ports, decisions Y3, Y4, Y11) is in the history of this file at `bd08d51`. Every card waits for the decisions it
  names ([A4](#decisions-for-slice-d-a4)) and, by Y1, for the gate of slice (a) (met). Contract sections: §9.9 samples, §9.13 labels, §9.14
  classifier models, training, core test and prediction, §9.15 map grid, §9.16 plot fits.
- [ ] **M8.5.9a - JavaScript bugs before slice (d)** (waits for W2, W8, W13, W23).
  - *Goal:* a project file can no longer hang Multiproxy through its sample settings, the grid has a bound in JavaScript, and the core test
    no longer scales with the tested and reserved cores or trains on reserved cores' labels; the engine methods of the later cards follow
    the same rules.
  - *Read first:* W8, W13, W23; `multiproxy.js` (`defaultGeo`, `normalizeGeo`, `geoComputeSamples`, `geoTestCore`, `syncCurrent`,
    `labelsFor`, `holdoutIds`, the lines of `trainClassifier` that fit the transform, the `geoStep` and `geoMaxGap` handlers); `geo.js`
    (`buildSamples`, `fitSampleTransform`, `transformSample`); `mlsettings.js` and the `load.mlReset` toast; TECHNICAL_DOCUMENTATION §18.2,
    §18.9, §18.10.
  - *Change:* `geo.js` (a pure `sampleSettingsOnLoad(settings) -> {value, reset}`; the grid count and its refusal in `buildSamples`);
    `multiproxy.js` (the load rules in `normalizeGeo`, the message, the core test); `i18n.js` (`geo.tooManySamples`, Spanish and English);
    `tests/app/geo-settings.test.mjs` (new); TECHNICAL_DOCUMENTATION §18.2, §18.9.
  - *Do not touch:* the results of valid settings; the classifiers, labels and cross-validation; saved fields other than normalising W8's
    malformed values; `app.js` beyond wiring.
  - *Model:* most capable, effort medium (load rules of saved settings; an evaluation that leaks).
  - *Steps:* (1) `sampleSettingsOnLoad`: `step`, `maxGap`, `axis`, `scaling`, `missing` by W8 (`resample` comes with M8.5.13a);
    `normalizeGeo` applies it and adds each reset to the existing toast. (2) `buildSamples` counts the grid points of every core before
    building any and, above 1,000,000, returns no samples and a reason that `geoComputeSamples` shows. (3) `geoTestCore`: each fit uses a
    transform fitted on its training rows (as `trainClassifier`) and the labels of reserved cores are hidden whatever the training state.
    (4) Documents.
  - *Tests:* Node: `step` 0, −1, NaN and `"a"` from a file become 1 with a reset entry, `maxGap` `"x"` and −1 become `null` (fail before:
    the values pass through); 1,000,000 grid points accepted, 1,000,001 refused with the reason; a core test whose only other labelled core
    is reserved uses the blocks scheme and none of the reserved labels (fails before); changing a value of the tested core leaves the
    training inputs of the "others" scheme unchanged (fails before). `npm test`, `npm run typecheck`, `python tools/build_standalone.py`,
    `tests/e2e/smoke.mjs`.
  - *Done when:* development gate; *As built* lists the changed results for the CHANGELOG ("For users": W23; W13 for malformed files) and
    the lines of `app.js` before and after.
- [ ] **M8.5.10 - Contract and reference fixtures of `multiproxy.samples/1`** (waits for W1, W2, W4, W6, W11-W15).
  - *Goal:* contract §9.9 specifies the method completely, with its table "Differences from the JavaScript"; fixtures made by `geo.js` fix
    the expected samples wherever the rules are kept, and cases written by hand fix the decided differences.
  - *Read first:* W1-W15; contract §4 "Tables", §7, §9 (§9.12 as the model of a complete contract); TECHNICAL_DOCUMENTATION §18.1-§18.2;
    `geo.js` (`buildSamples`, `resample`, `featureSeries`, `coreAges`, `coreConverter`, `intervalsOnAxis`, `createIntervalLookup`,
    `colStats`, `layerFeatureNames`); `core.js` (`seriesGap`, `interpAge`, `minOf`, `maxOf`); `multiproxy.js::geoComputeSamples` (what it
    passes); `tools/make_core_columns_fixtures.mjs` and its README (generator pattern, `--check`, `pageRequest`, binary fixtures).
  - *Change:* contract §9.9; `tools/make_multiproxy_samples_fixtures.mjs` (its `pageRequest` is the request the page will send, moved into
    `app/js/enginesamples.js` by M8.5.13 as `columnsRequest` was); `tests/fixtures/multiproxy_samples/` with a README; a Node test that
    re-checks the kept-rule fixtures against `geo.js`.
  - *Do not touch:* `geo.js`, `multiproxy.js` (corrected by M8.5.9a).
  - *Model:* most capable, effort medium (the specification that four later methods build on; many interacting rules).
  - *Steps:* (1) Contract: scope `project`, priority `interactive`; `settings` (`version` 1, `axis` depth or age, `step`, `max_gap` or
    `null`, `scaling` global, core or none, `missing` drop or mean, the variables, ratios as pairs of variable positions, which variables
    take a logarithm, the number of categories per layer; names only here); family `core<k>` (columns `depth` and `age` as the merged core
    table holds them, W14, then one positional column per variable that the variables and ratios need; an absent column is an absent
    variable); optional table `intervals` (`core`, `layer`, `cat`, `axis` 0 depth or 1 age, `from`, `to`; non-automatic intervals in source
    order); outputs `samples` and `stats` (W15), dimensions `samples`, `variables`, `categories`; rules: the grid (W11), interpolation in the
    operation order of `resample` and `interpAge`, the automatic gap of `seriesGap`, a ratio missing when its divisor is 0 or missing, `log10`
    only for v > 0, means and population standard deviations summed in row order with 0 replaced by 1, interval ends converted with clamping
    and dropped when missing or of zero width, what a missing end does in `createIntervalLookup`, non-finite values (W12); bounds and
    refusals (W6, W13); tolerances (W1); the differences table (W11, W12). (2) Fixtures on `examples/geochem_demo/` (15 cores) with the
    defaults and each option varied, and cases written by hand: a gap wider than `max_gap` with an exact observation at its edge, a core
    with one valid position, a step whose grid ties at the 11th decimal (1/2048), an age-only core, a variable absent from one core, a zero
    divisor, intervals partly and wholly outside the data, `missing: mean` with a core that lacks a variable, the last grid point next to the
    maximum after many steps (W11), an overflowing ratio (W12), a grid at the bound and one point beyond (W13); large cases as binary
    `f64le`/`u8` files.
  - *Tests:* the generator gives the same bytes twice (`--check`); the Node test re-checks every kept-rule fixture against `geo.js`; the W11
    and W12 cases have expected values written by hand.
  - *Done when:* contract and fixtures committed; development gate.
- [ ] **M8.5.11 - Method `multiproxy.samples/1`** (after M8.5.10).
  - *Goal:* the engine computes `multiproxy.samples/1` equal to the fixtures within §9.9, through `method.run` with a family of per-core
    tables; its kernel is the one every later multiproxy method uses (W4).
  - *Read first:* contract §9.9; ARCHITECTURE §5.1 steps 3-5; `methods/validation.py::table`; `methods/core_columns.py` (refusals, the
    size check before computing); `kernels/ages.py`; `engine/specs.py`, `engine/registry.py`; `desktop/engine-ipc.js` (`METHODS`).
  - *Change:* `src/sedcoretool/kernels/samples.py` (grid, resampling with the automatic gap, ratios, logarithms, statistics, category
    columns; vectorised, keeping only the operation orders §9.9 declares exact); `methods/multiproxy_samples.py`; registry, specs,
    `ADVERTISED_METHODS`, the mirror; tests; TECHNICAL_DOCUMENTATION §18.2 (implementation line) and §1.4; ARCHITECTURE §2.
  - *Do not touch:* `geo.js`; the behaviour of `kernels/ages.py`; other methods.
  - *Model:* most capable, effort medium (the first production method of project scope with a family; hostile input).
  - *Steps:* (1) The kernel with W11 and W12. (2) Parsing, bounds and the output-size check before computing (W6). (3) The worker's memo of
    the last samples (W4), bounded and dropped first. (4) Registration.
  - *Tests:* every fixture within §9.9; each refusal names its field; the grid bound at its limit and beyond; an output beyond §4 refused
    before computing (`LIMIT_EXCEEDED`, never `INTERNAL`); the memo used for equal inputs and not for changed ones; transport with 15 and 128
    cores, cancel and superseding. `pytest`, `ruff`, `npm test` (the mirror).
  - *Done when:* development gate.
- [ ] **M8.5.12 - Timing and capacity of `multiproxy.samples/1`** (after M8.5.11; waits for Y8, W7, W15).
  - *Goal:* the end-to-end time of `multiproxy.samples/1` against W7, the resident tables against Y8 and the output size against W15,
    measured before any interface card (lesson of M8.3).
  - *Read first:* the *As built* of M8.5.8i and M8.5.8i2; contract §3 (budgets; the M8.4.10 paragraph), §7, §9.7, §9.9;
    `tools/measure_engine_analysis.mjs` (phases `columns` and `chain`).
  - *Change:* `tools/measure_engine_analysis.mjs` (phase `samples`; a seeded generator of projects); `docs/validation/M8.5.12-samples-windows.json`;
    the card's *As built*.
  - *Do not touch:* the program's behaviour.
  - *Model:* fast, effort medium (a scripted measurement).
  - *Steps:* cases: the demo; the generated project of 20 cores × 1,000 rows × 10 variables; a capacity case of 50 cores × 1,000 rows × 30
    variables (its tables' charge, whether its output fits §4, and the size at which it stops). Scenarios first, step changed (no table sent
    again), one core changed (one table sent again), nothing changed; one warm-up and six alternating runs; stages reported separately;
    the JavaScript `buildSamples` times reported (not gating); parity checked on every sample; process-tree memory with the §7 sampler.
  - *Done when:* recorded with its host (development gate; macOS and Linux not measured); a failed target, or a plausible project that does
    not fit, stops M8.5.13 until the maintainer decides (W15 (c) or Y8 (b)).
- [ ] **M8.5.13 - Samples from the engine in Multiproxy** (after M8.5.12 is accepted; waits for W2, W14, W15).
  - *Also (found in M8.5.8p4, added 30 Nov 2026):* `multiproxy.js::addImported` never updates the Age tab's text box when the imported core is
    the open one (it changes `core.ageModel.text` only); refresh the box and its status, with a test that fails before the fix.
  - *Also (W14):* `coreAges`' callers in `figures.js` and `app.js` follow the engine rule (no JavaScript ages while the core's engine ages
    are pending; the pending state shown), with a test that fails before.
  - *Goal:* with the engine experiment on, `geoComputeSamples` requests `multiproxy.samples/1` (interactive, the project as target), waits
    while any core's engine results are pending (W14), publishes by the rule of §9.4, and a pure adapter rebuilds today's sample objects
    (`core`, `x`, `depth`, `age`, `raw`, `t`, `zc`, `f`) from `samples` and `stats` (W15), so that the JavaScript labels, classifiers and maps
    keep working on the engine's samples; every caller shows the pending and error states; nothing is computed in JavaScript meanwhile;
    with the flag off nothing changes.
  - *Read first:* `multiproxy.js` (`geoComputeSamples` and its callers: `renderGeo`, `buildGeoLog`, `geoTrain`, `geoTestCore`,
    `renderGeoMap`, `figureEventShading`, the classification CSV); `enginecolumns.js` and `engineages.js` (the pattern);
    `enginedepths.js::coreEnginePending`; `tablesnapshot.js`; `residentstore.js`; contract §9.4, §9.9.
  - *Change:* new pure module `app/js/enginesamples.js` (`samplesRequest`, `rebuildSamples`, `createEngineSamples`); `multiproxy.js`;
    `figures.js`, `app.js` (the "Also" items); `i18n.js`; `ORDER` in `tools/build_standalone.py`; `tsconfig.strict.json`; ARCHITECTURE §3.2;
    TECHNICAL_DOCUMENTATION §1.4 and §18.2; the generator imports `samplesRequest`; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* `geo.js`; the JavaScript classifiers, labels and maps; saved fields.
  - *Model:* most capable, effort medium (asynchronous publication into the data that training, maps and exports read).
  - *Steps:* (1) The module: request, resident core tables sent again only when they change, revision and superseding, pending, ready,
    error, one automatic restart, no JavaScript fallback. (2) The adapter. (3) Waiting for the cores' engine results; the callers' pending
    and error states. (4) The "Also" items. (5) Documents.
  - *Tests:* Node: the adapter gives `zc` and `f` bit-identical to `buildSamples` on every non-binary kept-rule fixture; pending, ready,
    error, superseded, unchanged inputs not sent again; samples wait while a core's ages are pending (fails before: `coreAges` computes
    them); desktop: the demo with the engine on equals the engine off within §9.9, and a random forest trained on the engine's samples gives
    the labels of the one trained on JavaScript samples (a differing label is shown to the maintainer with its sample, never accepted by the
    card, Y4). `npm test`, typecheck, standalone build, `tests/e2e/desktop.mjs` engine off and on.
  - *Done when:* development gate; the lines of `app.js` before and after.
- [ ] **M8.5.13a - Interval averaging** (waits for W8, W16).
  - *Goal:* the samples method and the Multiproxy settings offer `interpolate`, `interval_mean` and `auto` (W16) with the engine on; the
    optional saved field `geo.settings.resample` is read and written; with the engine off the choice is unavailable and a project that holds
    it says that its samples are interpolated; the maintainer has seen the demo's comparison before `auto` becomes the default for new
    projects.
  - *Read first:* W8, W16, Y5; contract §9.9; `kernels/samples.py`; `core.js::seriesSampler` (`mean(lo, hi)`) and `seriesGap` (median
    spacing); `multiproxy.js` (`defaultGeo`, `normalizeGeo`, the settings form); `enginesamples.js`; TECHNICAL_DOCUMENTATION §18.2.
  - *Change:* `kernels/samples.py`; `methods/multiproxy_samples.py` (`settings.resample`); contract §9.9 (rules and the differences table:
    kind 3, a new method checked against hand-computed windows); hand-written fixtures; `multiproxy.js` (the select, the notice, the load rule
    and the default of new projects); `enginesamples.js`; `i18n.js`; TECHNICAL_DOCUMENTATION §18.2; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* the results of `interpolate`; `geo.js::buildSamples` (Python only, W2); other saved fields.
  - *Model:* most capable, effort medium (a new saved field; it changes the results of new projects).
  - *Steps:* (1) Kernel: window means with the empty-window rule; `auto` per core and variable by the series' median spacing. (2) Contract
    and fixtures. (3) Interface and saved field (absent = `interpolate`; malformed → default). (4) The demo's comparison (accuracy and
    balanced accuracy leaving one core out with the JavaScript random forest on the engine's samples, `interpolate` against `auto`, and one
    record drawn both ways) recorded in *As built* and shown to the maintainer; new projects get `auto` only after his answer, otherwise
    they keep `interpolate` and the card records that.
  - *Tests:* windows by hand (two samples in a window, none, a sample exactly at g − step/2 included and at g + step/2 excluded); `auto`
    choosing per series; an absent field reads as `interpolate` and an old project's samples are unchanged; a malformed value reset; engine
    off: the notice shown and the samples interpolated; `pytest`, `ruff`, `npm test`, typecheck, standalone build, `tests/e2e/desktop.mjs`
    engine off and on.
  - *Done when:* development gate; the comparison and the maintainer's answer recorded; CHANGELOG "For users" (W16).
- [ ] **M8.5.13b - Contract, fixtures and method `multiproxy.labels/1`** (waits for W4, W6, W17).
  - *Goal:* contract §9.13 specifies the labels of every layer (interval label and first matching rule), fixtures made by `geo.js::labelSamples`
    fix them, and the engine computes them exactly.
  - *Read first:* W17; contract §9.9; TECHNICAL_DOCUMENTATION §18.3; `geo.js` (`labelSamples`, `ruleMatches`, `intervalsOnAxis`,
    `createIntervalLookup`); `multiproxy.js` (`labelsFor`, `geoRT.ruleLabels`); `kernels/samples.py`; the M8.5.10 generator.
  - *Change:* contract §9.13; `tools/make_multiproxy_labels_fixtures.mjs`; `tests/fixtures/multiproxy_labels/`; `kernels/labels.py`;
    `methods/multiproxy_labels.py`; registry, specs, `ADVERTISED_METHODS`, the mirror; tests; TECHNICAL_DOCUMENTATION §18.3 (implementation
    line) and §1.4.
  - *Do not touch:* `geo.js`, `multiproxy.js`.
  - *Model:* fast, effort medium (bounded rules checked by exact fixtures).
  - *Steps:* (1) Contract: W4's inputs; the rules in `settings` (layer, category, enabled, conditions as variable position, operator and a
    finite value); outputs per layer `iv<l>` and `rule<l>` (category index or missing); summary: per rule the conditions naming an absent
    variable. (2) Fixtures on the demo (its example rule) and hand cases: overlapping intervals of two categories (source order wins), an
    interval in the other axis, a rule on a 0/1 column, a `z` rule on a missing raw value, a disabled rule, a rule naming an absent variable.
    (3) The kernel and method.
  - *Tests:* every fixture exact; bounds at and beyond W6's limits; transport with cancel and superseding. `node
    tools/make_multiproxy_labels_fixtures.mjs --check`, `pytest`, `ruff`, `npm test`.
  - *Done when:* development gate.
- [ ] **M8.5.13c - Classifier kernels** (waits for W5, W18, W19, W20, W21).
  - *Goal:* NumPy implementations of the random forest, kNN, naive Bayes, k-means and the network (TECHNICAL §18.4-§18.5) with PCG64,
    their models as documented arrays that round-trip through tables and are validated as hostile input (contract §9.14 "Model tables"),
    checked against scikit-learn in tests; no engine method yet.
  - *Read first:* W5, W18-W21; TECHNICAL_DOCUMENTATION §18.4-§18.6; `geo.js` (`rfFit`, `rfProba`, `knnFit`, `knnProba`, `nbFit`, `nbProba`,
    `kmeansFit`, `kmeansProba`, `mlpFitSteps`, `mlpProba`, `predictLabel`, `METHODS`); `mlsettings.js` (parameter ranges); `pyproject.toml`;
    `.github/workflows/` (how `tests` installs the package); DEVELOPMENT §3.
  - *Change:* `src/sedcoretool/kernels/classifiers.py` (or a `kernels/learn/` package, one module per method if a file grows beyond a
    reviewable size); `pyproject.toml` (`dev` extra: scikit-learn and SciPy, versions stated); the CI install only if it does not already use
    `.[dev]`; contract §9.14 (model tables, generator and its version, cost bounds); tests; TECHNICAL_DOCUMENTATION §18.4 (implementation
    line) and §1.4; ARCHITECTURE §2.
  - *Do not touch:* `geo.js`, `learn.js`; `desktop/runtime-lock.json` (W5 (a): nothing new in the runtime).
  - *Model:* most capable, effort high (new implementations whose results change; a documented model format read back from the page).
  - *Steps:* (1) Write the reference bands (random forest and k-means against scikit-learn, the network's accuracy on the demo) in the test
    file before the first run; the *As built* says so. (2) Each method with W20's class order and W21. (3) Model tables, round trip,
    validation (shapes, finite values, child indices inside the tree and without cycles, probabilities in [0, 1]). (4) Cost bounds (W6).
  - *Tests:* kNN and naive Bayes probabilities equal scikit-learn's (configured alike) within 1e-12 relative; a random forest of one tree
    without bootstrap on a hand-made set equals a tree computed by hand; random forest and k-means within their bands; the network's
    finite-difference gradient within 1e-6 relative, the same model twice for a seed, accuracy band; ties and class order by hand (W20); a
    constant column in naive Bayes (W21); hostile model tables refused; a job beyond the cost bound refused before fitting. `pytest`, `ruff`.
  - *Done when:* development gate.
- [ ] **M8.5.14 - Batch lane** (contract §9.4 stage 2; waits for Y10).
  - *Goal:* batch methods run on a second long-lived worker, started on demand and stopped after 30 s idle, at a lower operating-system
    priority with native thread pools capped at 1; interactive jobs never wait for them; batch methods send progress events and are stopped
    after 60 s without one (the part of §9.4 that card M8.5.2 left for the first batch method); process-tree memory measured against §7.
  - *Read first:* contract §9.4, §8.4 (the progress and stall of `pyramid.build`), §7 (memory, responsiveness and cancellation);
    `engine/server.py` (`WaitingJobs`, `start_next`, `poll`, `job.cancel`), `engine/worker.py`, `engine/method_worker.py`, `engine/specs.py`;
    `desktop/engine.js` (the 20 min batch backstop of M8.5.3); `tools/measure_engine_lifecycle.mjs`.
  - *Change:* `server.py`, `worker.py`, `method_worker.py` (a progress function given to batch methods); `specs.py`; a test-only probe batch
    method; `desktop/engine.js` (the backstop revisited); contract §9.4; ARCHITECTURE; tests; `docs/validation/M8.5.14-batch-windows.json`.
  - *Do not touch:* interactive methods and their deadlines; `section.analyze`.
  - *Model:* most capable, effort high (process lifecycle on three systems).
  - *Steps:* (1) The second worker and its lifecycle. (2) Priority and thread caps (standard library: Windows creation flags, `nice` +10).
    (3) Progress events (at most 10 per second) and the 60 s stall. (4) Memory measured with a demo-sized probe job.
  - *Tests:* an interactive probe starts and finishes while a batch probe runs; the batch worker starts on demand and stops after 30 s idle;
    progress at most 10 per second; a stalled batch probe is stopped and reported; cancellation acknowledged within 250 ms; killing the batch
    worker mid-job gives a visible error and leaves interactive work untouched. `pytest tests/test_engine*.py`, `ruff`, `npm test`,
    `tests/e2e/desktop.mjs` engine on.
  - *Done when:* development gate; memory recorded (Windows; macOS and Linux at the milestone gate).
- [ ] **M8.5.14a - Contract of training, the core test and prediction** (waits for W2, W4, W6, W18-W24, Y6).
  - *Goal:* contract §9.14 specifies `multiproxy.train/1` (batch: fit and cross-validation of one classifier on one target layer),
    `multiproxy.core_test/1` (batch) and `multiproxy.predict/1` (interactive), with their differences table and reference cases.
  - *Read first:* W18-W24, Y6; contract §9.4, §9.9, §9.13, §9.14 (model tables); TECHNICAL_DOCUMENTATION §18.4-§18.10; `multiproxy.js`
    (`clfCols`, `trainClassifier`, `predictRun`, `modelIdx`, `clfX`, `geoTestCore`, `holdoutIds`); `geo.js` (`crossValidateSteps`,
    `fitSampleTransform`, `transformSample`).
  - *Change:* contract §9.14; `tests/fixtures/multiproxy_train/` (cases written by hand, and kNN and naive Bayes cases generated from `geo.js`,
    which has no random stream) with a README and its generator.
  - *Do not touch:* `geo.js`, `multiproxy.js`.
  - *Model:* most capable, effort high (several interacting methods; evaluation without leakage; reserved cores).
  - *Steps:* (1) Inputs: W4's, plus the classifier in `settings` (method, parameters, seed, target layer, the columns by position, rules on
    or off, minimum probability, reserved cores by position) and, for prediction, the model tables. (2) Outputs: model tables (W19),
    predictions of every current sample (category index and probability), cross-validation tables (confusion matrix, per class, per fold with
    used or skipped and its reason, W24), Y6's metrics, summary counts; progress stages. (3) Rules: scheme (leave one core out with two or
    more labelled cores, otherwise five blocks with the gap), scaling refitted in each fold with the population standard deviation (W22),
    only interval labels scored, reserved cores never trained on, k-means without cross-validation, the core test as W23. (4) Cost bounds,
    refusals, the differences table. (5) Hand cases: three cores, kNN with k = 1, leave one core out, every metric computed by hand; a fold
    skipped; Y6 on hand-built sequences (a run of one class, an alternating indicator, a boundary shifted by one sample).
  - *Tests:* the generator's `--check`; the hand cases checked against `geo.js` where its rules are kept.
  - *Done when:* contract and fixtures committed; development gate.
- [ ] **M8.5.14b - Methods `multiproxy.train/1`, `multiproxy.core_test/1` and `multiproxy.predict/1`** (after M8.5.13c, M8.5.14, M8.5.14a).
  - *Goal:* the engine trains, evaluates and predicts as §9.14 says, on the batch lane for training and the core test.
  - *Read first:* contract §9.4, §9.14; `kernels/classifiers.py`, `kernels/samples.py`, `kernels/labels.py`; `method_worker.py` (progress).
  - *Change:* `kernels/evaluation.py` (folds, scaling per fold, metrics, Y6); `methods/multiproxy_train.py`, `multiproxy_core_test.py`,
    `multiproxy_predict.py`; registry, specs, `ADVERTISED_METHODS`, the mirror; tests; TECHNICAL_DOCUMENTATION §18.7-§18.9 (implementation
    lines) and §1.4.
  - *Do not touch:* `geo.js`; the kernels' results (bugs found go to the card's report).
  - *Model:* most capable, effort high (evaluation without leakage; batch lifecycle; hostile model tables).
  - *Steps:* (1) Evaluation kernel. (2) The three methods. (3) The demo's comparison: accuracy and balanced accuracy leaving one core out for
    each method, JavaScript against Python, in *As built*, shown to the maintainer (W18).
  - *Tests:* every hand case exact; kNN and naive Bayes fixtures with exact labels and probabilities within 1e-12 relative; a property test
    that the values of a fold's test core never change its training transform or model; reserved cores never trained on; skipped folds
    reported; progress, cancellation and the stall; predictions with a hostile model table refused; cost bounds. `pytest`, `ruff`, `npm test`.
  - *Done when:* development gate.
- [ ] **M8.5.14c - Contract, fixtures and method `multiproxy.map_grid/1`** (waits for W6, W25).
  - *Goal:* contract §9.15 specifies the gridding of map values (W25), fixtures made by `interp.js::interpolate` fix it within the declared
    tolerances, and the engine computes it.
  - *Read first:* W25; TECHNICAL_DOCUMENTATION §19.5; `interp.js` (`interpolate`, `solve`, `delaunay`, `variogram`, `fitVariogram`,
    `convexHull`, `inPoly`); `geo.js::makeProjection`; `multiproxy.js::valueLayer`.
  - *Change:* contract §9.15; `tools/make_map_grid_fixtures.mjs`; `tests/fixtures/map_grid/`; `kernels/gridding.py`;
    `methods/multiproxy_map_grid.py`; registry, specs, `ADVERTISED_METHODS`, the mirror; tests; TECHNICAL_DOCUMENTATION §19.5
    (implementation line) and §1.4.
  - *Do not touch:* `interp.js`; the land mask, contours and colours (W10).
  - *Model:* most capable, effort medium (linear algebra with declared tolerances; hostile input).
  - *Steps:* (1) Contract: table `points` (`lon`, `lat`, `value`), `settings` (bbox, nx, ny, method and its options), output table `grid`
    (nx × ny cells, missing outside), summary (`merged`, `fallback`, the variogram's model, nugget, sill, range and bins). (2) Fixtures: every
    method with the hull on and off, co-located cores, a singular system (fallback), fewer than 3 points, a manual variogram. (3) Kernel and
    method.
  - *Tests:* every fixture within W25's tolerances; the hull property test for triangulation; bounds; transport. `node
    tools/make_map_grid_fixtures.mjs --check`, `pytest`, `ruff`, `npm test`.
  - *Done when:* development gate.
- [ ] **M8.5.14d - Contract, fixtures and method `plot.fits/1`** (waits for W6, W26).
  - *Goal:* contract §9.16 specifies the fits and statistics of plot series; fixtures made by `plot.js` fix the kept rules and hand and
    NumPy references fix the polynomial (W26); the engine computes them.
  - *Read first:* W26; TECHNICAL_DOCUMENTATION §17.5; `plot.js` (`xyPairs`, `plotStats`, `pearson`, `polyfit`, `fitCurve`, `buildXYPlot`,
    `buildStratPlot`).
  - *Change:* contract §9.16; `tools/make_plot_fits_fixtures.mjs`; `tests/fixtures/plot_fits/`; `kernels/fits.py`; `methods/plot_fits.py`;
    registry, specs, `ADVERTISED_METHODS`, the mirror; tests; TECHNICAL_DOCUMENTATION §17.5 (implementation line) and §1.4.
  - *Do not touch:* `plot.js`; the equation text.
  - *Model:* fast, effort medium (bounded formulas checked by fixtures and references).
  - *Steps:* (1) Contract: family `series<k>` (`x`, `y`), `settings` (per series: kind, degree, window), outputs: a table of statistics and
    coefficients per series and a table of moving-average points. (2) Fixtures: statistics, Pearson's r, linear, exponential, power,
    logarithmic, moving average from `plot.js`; polynomials of degree 2-6 against hand-computed values and `numpy.polyfit`, including ages
    in years with degree 6 (the JavaScript's error recorded in the differences table). (3) Kernel and method.
  - *Tests:* every fixture (kept rules within 1e-12 relative; polynomials within 1e-9 of the references); bounds; transport. `pytest`,
    `ruff`, `npm test`.
  - *Done when:* development gate.
- [ ] **M8.5.14e - Timing of labels, prediction, training, the map grid and fits** (after M8.5.13b-M8.5.14d; waits for W7, Y8, W19).
  - *Goal:* every new path of slice (d) measured against W7, and the resident model tables against Y8 and W19, before their interface cards.
  - *Read first:* the *As built* of M8.5.12; contract §7, §9.4, §9.7; `tools/measure_engine_analysis.mjs`.
  - *Change:* `tools/measure_engine_analysis.mjs` (phases `labels`, `predict`, `train`, `mapgrid`, `fits`);
    `docs/validation/M8.5.14e-slice-d-windows.json`; *As built*.
  - *Do not touch:* the program's behaviour.
  - *Model:* fast, effort medium (a scripted measurement).
  - *Steps:* W7's cases and scenarios; training with interactive samples requests running beside it (Y10); the size of a random forest's
    model tables on the demo and on M8.5.12's generated project; JavaScript times reported; parity on every sample where §9.13-§9.16 declare it.
  - *Done when:* recorded; a failed target stops that path's interface card until the maintainer decides (for training: W5 (c)).
- [ ] **M8.5.14f - Labels from the engine in Multiproxy** (after M8.5.14e accepts `multiproxy.labels/1`).
  - *Goal:* with the engine experiment on, `labelsFor` and `geoRT.ruleLabels` come from `multiproxy.labels/1`, published by §9.4, the rule
    notices of W17 shown; with the flag off nothing changes.
  - *Read first:* `multiproxy.js` (`labelsFor`, `geoComputeSamples`, the rule editor, `coreBands`); `enginesamples.js`; contract §9.13.
  - *Change:* `enginesamples.js` (or a module `enginelabels.js` sharing its request); `multiproxy.js`; `i18n.js`; ARCHITECTURE §3.2 and
    TECHNICAL_DOCUMENTATION §1.4 if a module is added; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* `geo.js`; saved rules and intervals.
  - *Model:* most capable, effort medium (asynchronous publication of training labels).
  - *Tests:* Node: pending, ready, error, superseded by a rule edit; desktop: the demo's labels equal engine on and off. `npm test`,
    typecheck, standalone build, `tests/e2e/desktop.mjs` engine off and on.
  - *Done when:* development gate; the lines of `app.js` before and after.
- [ ] **M8.5.14g - Training, cross-validation, the core test and predictions from the engine** (after M8.5.14e accepts them).
  - *Goal:* with the engine experiment on, training runs `multiproxy.train/1` per classifier and target on the batch lane with the existing
    progress bar and Cancel, the core test runs `multiproxy.core_test/1`, the model tables stay resident in the page's memory and
    `predictRun` uses `multiproxy.predict/1` whenever the samples change; the cross-validation report shows W24's and Y6's fields; with the
    flag off nothing changes (Y6's fields shown as unavailable).
  - *Read first:* `multiproxy.js` (`geoTrain`, `trainClassifier`, `predictRun`, `syncCurrent`, `geoTestCore`, `renderGeoModel`,
    `renderClassifiers`, the final test); `enginesamples.js`; contract §9.4, §9.14.
  - *Change:* new pure module `app/js/engineclassifiers.js`; `multiproxy.js`; `i18n.js`; `ORDER`, `tsconfig.strict.json`, ARCHITECTURE §3.2,
    TECHNICAL_DOCUMENTATION §1.4 and §18.7-§18.10; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* `geo.js`; saved classifiers (`geo.classifiers`), the final-test log (`S.finalTests`) and its fields.
  - *Model:* most capable, effort medium (batch jobs, cancellation and models held by the page).
  - *Tests:* Node: progress and Cancel (the previous models kept), a superseded training, predictions after a core is added, a refused
    model; desktop: train the demo engine on and off, the cross-validation report shown, the accuracies of both modes recorded (W18; not
    required equal). `npm test`, typecheck, standalone build, `tests/e2e/desktop.mjs` engine off and on.
  - *Done when:* development gate; CHANGELOG "For users" (W18, W20-W22, W24); the lines of `app.js` before and after.
- [ ] **M8.5.14h - Map grids from the engine** (after M8.5.14e accepts `multiproxy.map_grid/1`).
  - *Goal:* with the engine experiment on, `valueLayer` takes its grid from `multiproxy.map_grid/1` (the points of `mapSummary`, W10); the map
    is drawn without the interpolated layer while it is pending; the land mask, contours and colours stay in JavaScript; with the flag off
    nothing changes.
  - *Read first:* `multiproxy.js` (`renderGeoMap`, `valueLayer`, `interpUI`); the across-project map in `app.js` that calls `valueLayer`;
    contract §9.15.
  - *Change:* new pure module `app/js/enginemaps.js`; `multiproxy.js`; `app.js` wiring; `i18n.js`; `ORDER`, `tsconfig.strict.json`,
    ARCHITECTURE §3.2, TECHNICAL_DOCUMENTATION §1.4 and §19.5; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* `interp.js`; map style, backgrounds and saved map settings.
  - *Model:* fast, effort medium (display of a result that is not saved).
  - *Tests:* Node: pending, ready, error, a zoom superseding the previous grid; desktop: the demo's value map engine on equals off within W25.
    `npm test`, typecheck, standalone build, `tests/e2e/desktop.mjs` engine off and on.
  - *Done when:* development gate; the lines of `app.js` before and after.
- [ ] **M8.5.14i - Plot fits and statistics from the engine** (after M8.5.14e accepts `plot.fits/1`).
  - *Goal:* with the engine experiment on, the fits and statistics of the Data tab's plots and of the figures come from `plot.fits/1`; a plot
    is drawn without its fit while it is pending; the equation text is written in JavaScript from the coefficients; with the flag off nothing
    changes.
  - *Read first:* `plot.js` (`buildXYPlot`, `buildStratPlot`, `drawFit`); its callers in `datatab.js` and `figures.js`; contract §9.16.
  - *Change:* new pure module `app/js/enginefits.js`; `plot.js` (fits passed in instead of computed, when given); callers; `i18n.js`;
    `ORDER`, `tsconfig.strict.json`, ARCHITECTURE §3.2, TECHNICAL_DOCUMENTATION §1.4 and §17.5; tests; a `tests/e2e/desktop.mjs` step.
  - *Do not touch:* plot drawing and saved plot settings.
  - *Model:* fast, effort medium (display of a result that is not saved).
  - *Tests:* Node: a plot with a pending, ready and failed fit; desktop: a polynomial and an exponential fit, engine on and off, within §9.16
    (the polynomial on ages in years differs as the differences table says). `npm test`, typecheck, standalone build, `tests/e2e/desktop.mjs`
    engine off and on.
  - *Done when:* development gate; CHANGELOG "For users" (W26).
- [ ] **M8.5.14j - Public functions of slice (d)** (waits for W9).
  - *Goal:* the functions of W9 exist, are documented and tested, and call the kernels and methods (no second copy of a formula); nothing
    existing changes.
  - *Read first:* ARCHITECTURE §3.1 (public API layer); `records.py` and `formulas.py` (card M8.5.8o, the pattern); the kernels of slice (d);
    contract §9.9, §9.13-§9.16; TECHNICAL_DOCUMENTATION §25.
  - *Change:* new `src/sedcoretool/multiproxy.py`, `maps.py`, `fits.py`; tests; TECHNICAL_DOCUMENTATION §25 and §1.4; README (Python section).
  - *Do not touch:* existing public functions; `sedcoretool.__all__`; the command line.
  - *Model:* most capable, effort medium (a public interface is permanent).
  - *Tests:* each function equals its method on the fixtures; argument errors (`ValueError`, `TypeError`) with their messages; the
    architecture test; every existing test unchanged. `pytest`, `ruff`.
  - *Done when:* development gate.
- [ ] **M8.5.15 - Milestone gate of slice (d).** Before it come cards M8.5.9a-M8.5.14j (design card A4, decisions W1-W26).
  - *Goal:* the milestone gate on one commit, with the desktop end-to-end steps of every slice (d) path (`multiproxy.samples/1` with each
    `resample` value, `multiproxy.labels/1`, training, the core test and prediction on the batch lane, `multiproxy.map_grid/1`,
    `plot.fits/1`), engine on and off.
  - *Model:* fast, effort low (reading CI results).
  - *Done when:* `tests` and *Desktop builds* are green on Windows, macOS and Linux on one commit, or each failure is recorded with its
    message and a decision of the maintainer. This is not the release gate (contract §7 on clean machines).

## Council cards (audit of 19 November 2026)

Written from the council audit (status block). Each card names its model; the science cards change results only where a decision says so.

- [ ] **S1 - Unreviewed traces and the published numbers** (decision K, approved 19 Nov 2026). Default `countCandidates` and `includePred` off for new projects
      (existing projects keep their stored settings); the results table, the core column and every export show the share of the counted
      area that nobody reviewed, per interval and in total; the provenance lines of the CSV say both settings. *Model:* most capable, effort
      medium (changes default results). *Tests:* Node: a project with reviewed and unreviewed traces gives the unreviewed share exactly; an
      old project's stored settings are kept; Python parity of the counting with both settings. *Second council:* the breakdown
      (reviewed / predicted / unreviewed) is shown and exported whatever decision K says; only the change of defaults waits for K.
- [ ] **S2 - Detection in physical units and resolution in the provenance** (decision L, approved 19 Nov 2026). `minArea`, the adaptive window radius and the
      contrast ring of the descriptors in millimetres (converted with each section's px/cm); the smallest resolvable trace diameter shown per
      section; a warning when it exceeds a user-set target; each section's working resolution (px/cm) and factor `k` in the exported provenance.
      First a measurement: bioturbation percentage against px/cm (k = 1-6) on the public U1385 images and on a tiled section, reported before
      the change. *Model:* most capable, effort high (scientific defaults; results change). Before M8.4.19.
- [ ] **S3 - The adaptive threshold at high coverage.** Synthetic images with known coverage 0-100 % (burrows of several sizes, fills of
      several contrasts) measure the bias of the default detection; the result goes into TECHNICAL_DOCUMENTATION §8 and §32; a manual flag
      "homogenised interval" gives ii 6 and BI 6 regardless of the percentage, stored with the manual indices. *Model:* most capable, effort
      medium. *Tests:* the synthetic series as a fixed fixture with its measured bias recorded.
- [ ] **S4 - Uncertainty of a percentage.** A per-interval uncertainty for the bioturbation percentage (block resampling of columns of the
      core face, with the Delesse principle stated), written once in Python (engine) and shown and exported by the page; advice on interval
      thickness for large ichnotaxa. Belongs to M6 (M6.2) but may be brought forward. *Model:* most capable, effort high (new method).
- [ ] **S5 - Evaluation and resampling when the methods move to Python** (recorded in the M8.5 summary): classifier evaluation without
      leakage (fold-internal standardisation, grouping by core, nested selection), multiproxy resampling by interval averaging, effective n,
      event-level metrics; age-model ensembles in M6.5. No separate implementation before then; until then TECHNICAL_DOCUMENTATION §12.4 and
      §18 state the optimism.
- [ ] **S6 - Validation protocol on real cores** (M5.2, dated now). A design session with the maintainer writes the protocol: public cores
      (IODP U1385 first), two or more observers making expert masks, automatic against manual against visual BI/ii (error in percentage
      points, weighted kappa per interval), sensitivity to detection parameters and resolution, the classifier on reserved cores; and the U-Net
      training data rule (unannotated areas marked "ignore", to be checked in the export code). The measurements follow when the masks exist.
      *Model:* most capable, effort high (design). Can start at once; independent of M8.
- [ ] **U1 - One status layer in every mode.** One busy and progress region (`role=status`, above the start screen), visible in every mode,
      with Cancel where the operation allows it, the starting button disabled while it runs, and a list of notices that keeps warnings and
      errors until read (today one toast, replaced by the next, 3-12 s). *Second council:* one long-task component replaces `busy()`
      (progress, Escape to cancel, no second start while one runs; heavy work off the page's thread where it can be, as the filters' worker
      already is), used by detection, a change of resolution, "Apply to all sections" and PNG export; the multiproxy progress bar is the model.
      *Model:* most capable, effort medium (error visibility of saving and backups). After M8.4.30.
- [ ] **U2 - Destructive actions.** One accessible confirmation dialog that names what is lost (with counts) and defaults to the safe button,
      used for: deleting a project (which also deletes its masks on disk), records, manual data columns, "Apply to all sections"; the import of
      a project that already exists offers Replace, Keep both and Cancel (today OK replaces and Cancel imports a copy); a recoverable deletion
      (a trash or "undo the last deletion") for projects, records and columns. *Second council:* also "Apply to all sections" (which
      overwrites enhancement and detection), a change of resolution of all sections and rotation (both discard the undo history today) and
      deleting a column of the data sheet; undo by domain (a command and its inverse) for data cells, interval layers and figure settings, so
      that most actions need no dialog. *Model:* most capable, effort high (editing that could lose user work). After M8.4.30.
- [ ] **U3 - Keyboard, focus and the accessibility claim.** The start screen as a real modal layer (workspace inert, focus moved and
      restored); the selected tab highlighted in the start-screen and model-dialog tab bars (`.htabs .btn[aria-selected=true]`, checked
      missing); control borders and the dark error colour at their contrast targets; a name for the image canvas; tab roles in multiproxy and
      figures; the guided tour as a dialog; an automated accessibility check (axe) in the browser test; TECHNICAL_DOCUMENTATION §29 rewritten
      to state only what is measured; a colour-blind-safe default palette for classes or patterns. *Model:* fast tier, effort medium.
- [ ] **U4 - One definition per interface text.** `i18n.js` built from 192 layers has 85 keys defined twice (the last wins): one definition
      per key; a Node test that fails on a duplicate key or on a key missing in Spanish or English; stale texts corrected ("Pixels per bin",
      ".corantool.json", the brand tooltip, the Spanish-only backup file name); the shortcut list generated from the table that maps keys to
      tools. *Model:* fast tier, effort medium.
- [ ] **U5 - Styles out of the page.** The 680-line stylesheet of `index.html` into its own file with named colour tokens, without the
      duplicate declarations, `!important` utility classes `u1`-`u29` and literal colours; no visual change (screenshots compared in the browser
      test). Then a task-based usability test with three to five sedimentologists (import, detect, edit, classify, export; time and errors),
      run by the maintainer, before any redesign. *Model:* fast tier, effort low for the move.
- [ ] **D2 - Documents agree with the code.** TECHNICAL_DOCUMENTATION §3.2 says the no-data rule uses `N · width`; the code uses the
      interval's actual rows (`(r1 − r0) · width`): correct the text; a last interval of fewer than half `N` rows is flagged in the results and
      exports; §4 labels the BI 0 and ii 5-6 limits as operational conventions; ARCHITECTURE no longer calls the tile store "planned" where it is
      built (with M8.4.30, which updates the `app.js` size). *Model:* fast tier, effort low (the flag of the last interval is a small code change
      with a test).

### Cards of the second council (19 November 2026)

- [x] **Q1 - Deleting an ichnotaxon (P0)** (done 19 Nov 2026; record: [history](roadmap-history.md#q1---deleting-an-ichnotaxon-p0)).
- [x] **Q2 - The import panel and the readers** (done 20 Nov 2026; record: [history](roadmap-history.md#q2---the-import-panel-and-the-readers)).
- [x] **Q3 - Units** (done 20 Nov 2026; record: [history](roadmap-history.md#q3---units)).
- [x] **Q4 - Exports keep the data** (done 20 Nov 2026; record: [history](roadmap-history.md#q4---exports-keep-the-data)).
- [ ] **Q5 - Long series.** A loop-based `extent()` in `core.js` instead of `Math.min(...array)` and `Math.max(...array)` (about 30 places;
      behaviour-preserving, exact equality, a test with 10^6 values); plots and core-column curves decimated per pixel (minimum and maximum)
      on screen, full resolution on export; the project's data record saved in parts with their own revision, so that a column width does
      not rewrite every table (a reproducible save benchmark first, AGENTS §4). *Model:* most capable, effort medium.
      *Part 1 done (20 Nov 2026, development gate):* `minOf`/`maxOf` in `core.js` replace the 68 spread calls (`Math.min(...x)`,
      `Math.max(c, ...x)`) in 11 modules, exact by construction (`Math.min` applied pairwise); `tests/app/extent.test.mjs`. Checks: npm 493,
      typecheck, standalone build, `desktop.mjs` engine off and on (Windows). *Part 2 done for the Data-tab plots (20 Nov 2026):* `plot.js::decimatePerPixel` (first, lowest, highest
      and last point per pixel column), on screen only; SVG and PNG exports build the plot again with every point; tests in
      `tests/app/plot.test.mjs`; npm 495, typecheck, standalone build, `desktop.mjs` (Windows). The Data-tab plot is not exercised by an
      end-to-end test. *Remaining:* the record curves of the core column (`log.js`, column `rec`) are not thinned, because the figure tabs
      save and export the same SVG that the screen shows: thinning them needs a screen-only build of figures (design question, to settle
      with card P2's publication mode); part 3, the data record saved in parts, after its save benchmark.
- [ ] **Q6 - Tests that find what examples miss.** Property-based tests (a test-only dependency, AGENTS §3 item 9: fast-check for Node,
      Hypothesis for Python) for `parseTable`, `parseAgeModel`, `interpAge` against `interpolate_age`, `binRows` against `bin_edges`; a corpus
      of 10-15 real laboratory files (scanner XRF, MSCL, IODP LIMS, Bacon output; public or anonymised); project files saved by old versions
      (v1-v5) opened in a test; a corrupt `sources.json` set aside as `.corrupt-<date>` instead of being overwritten (`tile-ipc.js`).
      *Model:* fast tier, effort medium.
- [ ] **Q7 - Splice overlaps in both implementations.** The `overlap` option of the Python export (`keep`, `upper`, `error`) as a shared
      definition in `core.js`, used by the core column and its CSV, with a parity test; today JavaScript keeps every overlapping interval.
      *Model:* fast tier, effort medium (results of overlapping sections change only when the user picks another option).
- [ ] **F1 - Figures for publication.** *Replaced on 20 Nov 2026 by cards P1-P5 (publication layout, below), designed from the journals' artwork rules at the maintainer's request.* A pure `figsize.js`: journal widths in millimetres (about 84, 129, 174 mm and A4), font sizes in
      points with a warning below 6 pt, PNG with a chosen resolution (300 or 600 dpi) and its `pHYs` chunk, overlays in PNG instead of JPEG,
      an "original resolution" option; a PDF export designed so that it does not tie figures to Electron (ARCHITECTURE §3.3), fonts embedded
      or text as paths for the final export; Okabe-Ito as the default categorical palette and a note against `rainbow`. *Model:* most capable,
      effort medium. After M8.4.30.
- **Publication layout of figures (cards P1-P5).** The maintainer asked on 20 November 2026 that figures can be chosen to come out "with
  publication structure", laid out for an A4 scientific journal page. Design, journal comparison with sources, presets, interface and
  architecture: [design-publication-figures.md](design-publication-figures.md). **Decisions approved by the maintainer on 20 Nov 2026
  ("apruebo S, T"), as recommended:** **S** the font of publication figures (*amended by the maintainer on 20 Nov 2026:* the user chooses the font among common ones, at least
  Arial, Helvetica, Calibri and Times New Roman. The figure names the chosen font; a font installed on the computer is used for PNG/PDF, and when it
  is missing a bundled metric-compatible font with a free licence stands in, with the same text widths (Liberation Sans for Arial and Helvetica,
  Carlito for Calibri, Liberation Serif for Times New Roman; a few MB in the program), and the checks list says that it stood in. Arial, Helvetica and
  Calibri themselves cannot be bundled (their licences forbid it). The first recommendation, one bundled font only, is replaced); **T**
  the new optional saved fields `fig.publish` and `fig.plate` (a saved-format change, AGENTS §3 item 5; older versions ignore them; approved,
  with save-and-reopen tests in P2 and P5; the font is a bundled dependency recorded by the card that adds it). Order:
  P1 at any time (pure, no saved field); P2-P5 after M8.4.30 and U1-U3, which move the dialogs and messages they use.
- [x] **P1 - Physical sizes, presets and PNG resolution** (done 20 Nov 2026; record: [history](roadmap-history.md#p1---physical-sizes-presets-and-png-resolution)).
- [ ] **P2 - Publication mode: page frame, true-size preview and checks** (decision T). The switch Screen | Publication behind the flag
      `figPublication`: journal preset, width, a white A4 page with column guides, the checks list. New controller `figpublish.js`. *Do not
      touch:* screen-mode output (byte-identical SVG). *Model:* most capable, effort medium (new saved field). *Tests:* the exported SVG root
      has `width="170mm"` and the matching viewBox; after "fit for print" every text measures ≥ 7 pt at 170 mm; a 900 px sections panel at
      170 mm is reported below 300 ppi; screen SVG unchanged; `fig.publish` survives saving and reopening; served and standalone builds, flag
      off and on.
- [ ] **P3 - Print typography in the builders.** `log.js` (column, distribution), `plot.js`, `locmap.js`, `geo.js` maps and `figures.js` take
      a `print` style in pt; their fixed sizes become relative to the body size; one builder per commit. *Do not touch:* measurements, CSV,
      screen defaults. *Model:* fast tier, effort medium. *Tests:* with `print.body = 8` no `font-size` below 7; `fitWidths` keeps the order
      and sums to the target within 0.01 pt; screen output byte-identical. *Done when:* every figure type passes P2's text check at 84 and
      170 mm with the default preset.
- [ ] **P4 - PDF, TIFF and provenance** (after decision S). Desktop PDF through an offscreen window and `printToPDF` (no new dependency;
      origin-checked IPC with a size cap; the web build says it needs the desktop program); a TIFF writer with resolution tags; provenance in
      every export (shared with F2); embedded images at their original resolution, as PNG. *Model:* most capable, effort high (IPC with
      external input, packaging on three systems, a font asset). *Tests:* PDF MediaBox width 481.89 pt ± 0.5 (tolerance stated now because
      Chromium rounds page sizes), every `/Font` embedded (`FontFile2`/`FontFile3`), a label's text extractable; TIFF tags 256 = 4016,
      282/283 = 600/1, 296 = 2, decoding back to the same RGB in Node; SVG `<metadata>` with preset, width, DPI and version; an oversized SVG
      refused visibly. *Done when:* the desktop end-to-end passes on three systems (milestone gate).
- [ ] **P5 - Plates: several figures as the panels of one** (decision T). A "Plate" tab placing figure tabs in a grid with labels in the
      preset's style, shared depth axes where they align and one caption; pure `figlayout.js`. *Model:* most capable, effort high (saved
      format and layout contract). *Tests:* cells inside the frame with gaps ≥ 3 mm; unique ids after `scopeIds`; labels `A` for GSA, `(a)`
      for Copernicus; the plate survives saving and reopening, a deleted child tab reported. *Done when:* a location map + core column +
      distribution plate exports at 170 × 225 mm with every check green.
- [ ] **F2 - Provenance of every export.** `provenanceLines(kind, settings)` per kind of export: the multiproxy settings (step, gap limit,
      logarithms, scaling, missing values, classifier, seed), map interpolation, enhancement and `noDataPad`, SHA-256 of the age-model text
      and of each record file; a `<metadata>` block in every SVG; a reference epoch for ages (`ageRef`: BP 1950, b2k, CE) in the age model,
      its labels and exports. Long settings may go to a sibling `*_provenance.json` referenced by its hash. *Model:* fast tier, effort medium.
- [ ] **F3 - Stratigraphic conventions (later; after M8.5 slice d).** Lithology patterns (FGDC 2006) for interval categories, a grain-size
      column, a secondary non-linear age axis beside depth, a track of dated levels with their errors, BI and ii per described layer as well as
      per interval; a moving average with a window in axis units that stops at gaps (`plot.js`). Presentation in JavaScript; any new
      calculation in Python (AGENTS §4). *Model:* most capable, effort high (design).
- [x] **A1 - Engine methods of core or project scope** (done (design) 22 Nov 2026): [contract §9](roadmap-engine-contract.md#9-methods-of-section-core-and-project-scope-methodrun-card-a1);
      cards M8.5.1-M8.5.15 and decisions Y1-Y11 under [M8.5](#m85-cards).
- [ ] **U6 - Detection over several cores.** A "Detect in…" dialog with cores and sections to tick, processed one after another within the
      memory budget of §22.3, cancellable (U1); the section selector shows each section's state (detected, traces to review, depth range).
      *Model:* fast tier, effort medium. After U1.
- [ ] **Q8 - Data-sheet edits and small divergences.** Cell edits keyed by depth (`applyCellEdits`): edits left without a row after a new
      import are counted and listed, duplicated depths are reported on import and an edit names its row unambiguously; the age model treats a
      non-finite value the same in Python and JavaScript (today Python raises and JavaScript skips; shared-definition rule); a text cell that
      starts with "-" is exported without a leading apostrophe when it is a number written as text, and the rule for formula-like cells is
      documented. *Model:* fast tier, effort medium. *Tests:* Node and Python per case.
- [ ] **A2 - What the program runs is kept apart from what it saves.** *Brought forward on 20 Nov 2026 at the maintainer's request:* the
      retries of a refused rename and removal (`desktop/tile-ipc.js`: `renameRetrying` on EPERM, EBUSY, EACCES, ENOTEMPTY with pauses of
      50-1600 ms; `fs.rmSync` with `maxRetries`; `sweepDeleted` no longer stops at a folder it cannot remove yet), with a Node test (two
      refusals then the rename; a lasting refusal reported and the folder left as it was). The repeated failure of the folder-deletion step of
      `tiled-sections.mjs` was not caused by locks: the test checked for a `.deleting-*` folder between the rename and the end of the removal
      (seen in one of three diagnostic runs); it now waits, within the same 10 s, until both are finished. The rest of A2 remains. Runtime caches (`_lc`, `_lb`, `_counts`, `_maskSync`, `_maskLoader`,
      `_statsRunner`, `_unet`, `_tiledRecord`, `_savedRecord`) move out of the section record into a `WeakMap` per section, so that a
      serialiser can never write them; `settleTiledSections` waits for a promise from `MaskSync` instead of checking every 50 ms; one seeded
      random generator instead of two (`learn.js` and `geo.js`, with the existing seeds giving the same sequences); renames in the main process
      retry a transient `EPERM`/`EBUSY` on Windows (antivirus, cloud folders) before failing. *Model:* most capable, effort medium (saving).
      After M8.4.30.
- [ ] **A3 - Heavy work off the page's thread.** A job runner in a worker for the calculations that today block the page (multiproxy
      classifiers, map interpolation, `buildSamples`, detection where it can be moved), cancellable, giving progress to U1's component; only
      until each calculation moves to the engine (M8.5), then removed with it. *Model:* most capable, effort medium. After U1.
- [ ] **F4 - Figures reproducible by script (later; with M8.5 slice d and M6.6).** The publication figures (core column, multiproxy,
      sections, maps) produced from a project file or from exported data plus a style file by the Python package, with the same layout rules
      as the program, so that a figure in a paper can be rebuilt without the interface. *Model:* most capable, effort high (design).
- [ ] **U3 addition (second council):** labels of scope on settings (section, core, project), completed steps of the left panel folded, expert
      settings under "More options", the summaries of multiproxy's step headers copied to the other panels, a shortcut sheet opened with `?`,
      depths validated as typed with a message (today an invalid bottom reverts without explanation), buttons that a tiled section refuses
      disabled with the reason instead of refusing after the click.

### Cards of the third council (21 November 2026)

Runtime frontend + backend audit (status block). Part C / desktop-security / engine cards (`M8.4.38`–`M8.4.40`) sit above under part C;
web/frontend security, UI correctness and architecture cards sit here.

- [x] **Q9 - Sanitize `innerHTML` injection surfaces across project, data, ML and multiproxy views (P0 security)** (done 21 Nov 2026, development gate; record: [history](roadmap-history.md#q9---sanitize-innerhtml-injection-surfaces-across-project-data-ml-and-multiproxy-views-p0-security)).

- [x] **Q11 - A hostile or old ML setting stops the classifier** (done 26 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (26 Nov 2026; Sonnet sub-agent at medium effort, reviewed by director):* pure `app/js/mlsettings.js` with `GEO_PARAMS` (moved
    from `multiproxy.js`), `ICHNO_ML_PARAMS` (the training form's fields and ranges), `sanitizeIchnoMl(raw, defaults)` and
    `sanitizeGeoClassifier(c, fallbackMethod)`. Rule: numbers must be finite and within [form minimum, 10 x form maximum], not rounded (values
    typed past the form's maximum keep their results); selects must be one of the options; booleans must be booleans; unknown methods fall
    back to `knn` (ichnotaxa) or `rf` (multiproxy); invalid fields return to their defaults and one toast `load.mlReset` names them. Wired
    in `loadProject` (`app/js/app.js`, same lines, 4,602 -> 4,602) and `normalizeGeo` (`multiproxy.js`, also the old single-model
    `settings.method`/`params`). Tests: `tests/app/mlsettings.test.mjs` (8, failed before the module existed; fits every supervised method
    after sanitizing hostile parameters); `html-injection.mjs` now uses hostile `ml.method`, `ml.k` and multiproxy `method`. Windows:
    `npm test` 701/701, `npm run typecheck`, `build_standalone.py`, `smoke.mjs`, `desktop.mjs` passed. Not checked: macOS, Linux.

- [x] **Q12 - A placeholder section cannot rebuild its working image after eviction** (done 25 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (25 Nov 2026; `flash` sub-agent, reviewed by director):* added pure `pixelSourceKind(s)` in `app/js/pixelbudget.js` returning `'grey'` for `s?.tiled?.missing || s?.placeholder || s?.frozen === 'engine'`, `'tiled'` for `s?.tiled`, and `'decode'` otherwise; wired `ensurePixels(s)` in `app/js/app.js` to dispatch on `pixelSourceKind(s)` without touching `s.placeholder` (`app/js/app.js` unchanged at 4,602 lines). Added unit tests in `tests/app/pixelbudget.test.mjs` covering all 5 `pixelSourceKind` cases plus evicting and reloading a frozen placeholder section under `createPixelBudget` / `createPixelLoader`. Verified on Windows: `pixelbudget.test.mjs` (7/7), `npm test` (693/693), `npm run typecheck`, `tools/build_standalone.py`.

- [x] **Q14 - `tiled-sections.mjs` failed in the M8.4.42/M8.4.43 blocks** (done 22 Nov 2026: a test wait fixed and the top bar no longer grows; [CHANGELOG](../CHANGELOG.md#unreleased); record: [history](roadmap-history.md#q14---tiled-sectionsmjs-fails-in-the-m8443-split-block-on-all-three-systems)).

- [x] **Q16 - The view canvas is taller than its visible pane and depends on the window's first size** (done 26 Nov 2026, development gate;
  [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (26 Nov 2026; director, diagnosis by an Opus sub-agent at medium effort, reviewed):* `.viewport` in `app/index.html` gained
    `grid-template-rows: minmax(0, 1fr)`, so `#view` and `#profile` take the pane's height instead of sizing the implicit row by their content.
    New `tests/e2e/canvas-viewport.mjs` (in `smoke.mjs`) opens at 884 x 561 and resizes through five window sizes, asserting canvas box and
    pixel height equal to the pane and no overflow; before the fix it failed (`1754 !== 857` at 1600 x 1000). The new heights exposed a
    `navigation-preview.mjs` mismatch (1 value, 1 level, canvas 550 x 657, ANGLE D3D11): the legacy renderer was not stable between frames
    because `drawNav` drew its depth ticks at `y + 0.5` (two half-covered rows) under the translucent view box; the tick now sits on whole
    rows (`yy - 0.5`); the test is unchanged (exact equality). Measured self-mismatch of the legacy frame at canvas heights 557/625/657:
    6/5/5 of 6 before, 0/6 after; `verifyNavigationPreview` passed starting at window heights 700-1080. `app/js/app.js` 4,602 -> 4,602 lines.
    Windows: `npm test` 693/693, `npm run typecheck`, `build_standalone.py`, `smoke.mjs`, `desktop.mjs` passed. Not checked: macOS, Linux;
    the view box is still drawn at fractional y (no mismatch seen).
  - *Follow-up (26 Nov 2026):* *Desktop builds* of `1d1eb5a` failed in `tiled-sections.mjs` on all three systems ("labels are identical"): the
    tiled wand grows over the visible area only (`tiledtools.js`), and the script's region (rows 3000-4400) had fitted the old, too-tall canvas.
    The region now ends within the rows the view shows (`Math.min(4400, 3000 + view.height)`); exact equality unchanged (1653 label runs).

- [ ] **Q17 - Spurious "masks unsent" notices when three or more tiled sections send at once** (found by Q14, 22 Nov 2026; most capable,
  effort medium: concurrency of the engine bridge). `desktop/engine.js` refuses a third concurrent binary request (`mask.put`,
  `buffer.chunk`) with `BUSY`, for example at the first save after opening a project with several tiled sections; the round is retried and
  succeeds, but the user sees "masks unsent" then "masks sent" and the retry backs off. `lastError` is never cleared after a success.
  *Change:* queue binary requests (or let the page limit its concurrent sends) instead of refusing them, and clear `lastError` on success;
  *Done when:* a test with four tiled sections saving at once shows no refusal and no notice.

- [x] **Q15 - `tiled-sections.mjs` failures that occur only on macOS and Linux** (asked by the maintainer, 22 Nov 2026; after Q14; most
  capable, effort medium: diagnosis across systems, through GitHub logs). From `89d080b` to `4676908` *Desktop builds* passed on Windows and
  failed in `tiled-sections.mjs` on macOS at "reopened, no redraw by hand: drawn pixel = source pixel" and on Linux (run `44951549785`, not
  diagnosed). *Read first:* the failing logs (`gh run view <id> --log-failed`), the reopened-viewer step of `tests/e2e/tiled-sections.mjs`,
  `.github/workflows/` (the *Desktop builds* job). *Change:* find the cause from the logs; fix the program if it draws wrongly there, or the
  test if it depends on Windows-only timing or colour handling, stating which and why (never widen a tolerance or a wait, AGENTS §3.7).
  *Done when:* after Q14, *Desktop builds* is green on Windows, macOS and Linux on one commit, or each remaining failure is recorded with its
  message and a decision of the maintainer.
  *Progress (22 Nov 2026; Opus sub-agent, medium, reviewed):* cause found, a race in the test: `selectSection` gives a section with no
  remembered view its first view (`fitView`) one animation frame later; on GitHub's macOS machine no frame ran before the probe set its view,
  so the fitted view (232 %, screenshot of run `44969532221`) replaced the probe's (200 %) and the probes read black objects. Reproduced on
  Windows by forcing the pending fit. Fix in `tests/e2e/tiled-sections.mjs`: two animation frames after `selectSection`; `checkProbe` asserts
  the probe's view is still on screen when the pixels are read. Checks (Windows): `check_all --desktop --tiled` all passed. Q16 is unrelated.
  *Result:* run `44977813249` on `1d166e7`: the macOS step now passes; Windows, macOS and Linux green (macOS after a re-run, see Q19).
- [x] **Q20 - The start-failure test of the engine client classifies before the exit event** (done 25 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (25 Nov 2026; `flash` sub-agent, reviewed by director):* in `tests/app/engine.test.mjs`, `clientFixture` now awaits `Promise.race([client.exited, timeout(2000)])` before classifying `exitedFirst` (checking `timedOut` first, and tracking `sawStdout` so a process that closes stdout and exits without a handshake is always classified as `'the process exited before its handshake'` regardless of stdout-vs-`exit` event ordering). Added a `malformed` fixture case confirming `'the handshake was refused or malformed'` when the child stays alive after writing a non-handshake line. `app/js/app.js` unchanged (4,602 lines). Verified on Windows: `node --test tests/app/engine.test.mjs` (25 passed, 1 skipped pyvips, 0 failed).

- [x] **Q21 - Figure core photos flicker in an infinite eviction loop when sections exceed `pxBudget`** (done 23 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (23 Nov 2026; `flash` sub-agent, reviewed by director):* extracted `app/js/pixelbudget.js` (`// @ts-check`, added to `tsconfig.strict.json`,
    `ORDER` in `tools/build_standalone.py`, ARCHITECTURE §3.2 and TECHNICAL_DOCUMENTATION §1.4) separating full working-pixel LRU eviction
    (`orig`, `orig16`, `enh`, `_unet`) from a dedicated 256 MiB reduced-canvas cache LRU (`_fc`, `_lc`, `_lb`) plus a wave-guarded loader
    (`createPixelLoader`, `loadedInWave`), keeping M8.4.39 teardown on `resetState`/`secDel` and caching `'pending'` placeholders in `sectionModeCanvas`.
    `app.js` 4,607 → 4,602 lines (-5); `APP_JS_CEILING` lowered to `4602`. Tests: `tests/app/pixelbudget.test.mjs` (5). Checks (Windows):
    `npm test` (678 passed, 1 skipped), `npm run typecheck`, `tools/build_standalone.py` (2.95 MB, no clashes). Not measured: macOS, Linux.

- [x] **Q22 - Core image missing or blank in *Multiproxy log of a core* (`geolog`)** (done 23 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (23 Nov 2026; `flash` sub-agent, reviewed by director):* added pure `coreAgeRelation(core)` in `app/js/coredata.js` (aligns
    section-unit age models to `core.units` when disjoint, and builds a sorted/deduplicated `{depth, age}` relation from imported `core.depth`/`core.age`
    pairs when no textual model exists); wired `columns.js::compositeData` and `multiproxy.js::buildGeoLog` (including Multiproxy → Logs for any core with
    sections, not only `S.curCore`); cleared stale `image:*` entries from `colHide` on `[data-fgeo-track]` and in `figview.js::figureViewOf`, and passed
    `imageView: F.geoView ? colView('figure') : null` in `figures.js`. `app.js` 4,602 → 4,602 lines (untouched). Tests: `tests/app/geolog-image.test.mjs`
    (5) + extended `tests/e2e/multiproxy-figure.mjs`. Checks (Windows): `npm test` (683 passed, 1 skipped), `npm run typecheck`,
    `tools/build_standalone.py`, `tests/e2e/smoke.mjs`. Not measured: macOS, Linux.

- [x] **Q23 - Zero-presence taxon line removal, photo/proxies in *Ichnotaxa distribution*, and compact distribution view in other figures** (done 23 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (23 Nov 2026; `flash` sub-agent, reviewed by director):* added `positiveRuns` and `horizontalAxisScale` in `app/js/log.js`
    so `kite`, `line` and `area` modes emit polygons/polylines only for positive sub-runs (`> 0`, no coloured strokes over 0-presence intervals)
    in both `taxonColumnSVG` and `buildRangeSVG`; added opt-in core photo (`#figRangeImage`, `figureImageHTML`) and geochemical proxies /
    records (`[data-range-rec]`, `rangeRecordNames`, `rangeSelectedRecords`, `axesFormHTML`) to *Ichnotaxa distribution* (`rangeSVG` & `buildRangeSVG`,
    default off); added `taxa.compact` (`data-taxa="compact"`, default off) in `taxaOptions`, `taxaFormHTML` and `buildLogSVG` for narrow
    ichnotaxon columns with `-60°` rotated italic headers across *Whole interpreted core*, *Core log* and *Multiproxy log of a core*; added ES/EN
    strings in `app/js/i18n.js`. `app.js` 4,602 → 4,602 lines (untouched). Tests: `tests/app/range-and-taxa.test.mjs`. Checks (Windows):
    `npm test`, `npm run typecheck`, `tools/build_standalone.py`, `tests/e2e/smoke.mjs`, `tools/sync_version.py --check`. Not measured: macOS, Linux.

- [ ] **Q19 - `tiled-sections.mjs` "window: labels" fails intermittently on macOS** (found by M8.4.11, 22 Nov 2026; most capable, effort
  medium: it may be a lost edit, not only a test race). First attempt of run `44977813249` on `1d166e7`: the section reopened with a window
  lacked one overlap run (`2+5`, row 3165, columns 58-70) that the cut section had after the same script; the re-run passed. *Read first:*
  the log (`gh run view 44977813249 --attempt 1 --log-failed`), the window step of `tests/e2e/tiled-sections.mjs` (assert "window: labels").
  *Change:* find whether the program loses or misplaces a stroke, or the script races; fix the cause (AGENTS §3.7). *Done when:* the cause
  is stated with evidence and the step passes on macOS.

- [x] **Q18 - "Go to the trace" can land elsewhere in a section not yet shown** (done 25 Nov 2026, development gate; [CHANGELOG](../CHANGELOG.md#unreleased)).
  - *As built (25 Nov 2026; `flash` sub-agent, reviewed by director):* in `app/js/app.js` `selectSection`, snapshotted `S.view` before scheduling `requestAnimationFrame` and skipped the delayed `fitView()` if `sec() !== s` or `S.view` (`x`, `y`, `zoom`) changed meanwhile; exposed `centerOn` on `window.ichantool`. `app/js/app.js` unchanged at 4,602 lines (`<= 4,602` ceiling). Added `tests/e2e/goto-trace.mjs` (`verifyGotoTrace`, wired into `tests/e2e/smoke.mjs`), which failed before the fix (`S.view.y` overwritten from `3543.08` to `-5.94`) and passed after, confirming both `centerOn` preservation after 6 frames and plain unseen-section `fitView`. Verified on Windows: `verifyGotoTrace` in headless Chrome, `npm test` (691/691), `npm run typecheck`, `tools/build_standalone.py`.

- [x] **Q10 - Data-tab edit precision, virtualized table cap, engine-refresh/CSV races & SVG PNG Blob export.** (done 22 Nov 2026,
  development gate)
  - *Goal:* fix verified runtime, UX and data-accuracy defects across the Data tab, Core log, Figures and pointer interactions.
  - *Read first:* `app/js/datatab.js` (`108, 176, 222-224, 266, 325, 346, 365`); `app/js/columns.js` (`53, 555, 618`); `app/js/app.js`
    (`1257, 1662, 1812, 1820, 4521`); `app/js/figures.js` (`124, 724, 965`); `app/js/multiproxy.js` (`1300`); `app/js/panels.js` (`44, 75`).
  - *Change:*
    1. `datatab.js`: capture `orig` from the raw numeric value in `c.proxies[col][i]` instead of the 6-decimal formatted `td.dataset.before`;
       remove the `dataLimit = 400` cap when virtualized `dataViewportOn` is active and cache `tableModel()` across scroll frames; store
       `data-core` and `data-col` separately so column names containing `|` delete cleanly.
    2. `app.js` & `columns.js`: stop `engineRefresh` (`app.js:1257`) from calling `setMode(mode)` while editing in `data`/`fig`/`geo` (refresh
       only the results/log/figure safely); await `analyzeSections(S.sections)` before exporting `logCSVBtn` (`columns.js:555`); guard
       `recList` deletion (`columns.js:618`) against `findIndex === -1`.
    3. `figures.js`, `datatab.js`, `multiproxy.js`: guard `autoPick(..., 'typical')` against null `o.feat`; replace `data:image/svg+xml` +
       `encodeURIComponent(svg)` PNG export with Blob `ObjectURL` (revoked in `finally`).
    4. `panels.js`, `app.js`: add `pointercancel` cleanup wherever `pointerup` clears drag state/listeners.
  - *Do not touch:* scientific formulas, CSV format (Q4), virtualized-table default flag.
  - *Model:* fast tier, effort medium (bounded fixes with focused unit and smoke tests).
  - *Tests:* Node tests for small-value (`1.23e-8`) edit + restore, column name with `|`, `autoPick` with null `feat`, `recList` missing-id guard;
    smoke/e2e test scrolling a 10,000-row virtualized table without clicking "Show more" and exporting a large PNG via Blob URL.
  - *Done when:* all new tests plus `npm test`, `npm run typecheck` and `tests/e2e/smoke.mjs` pass; development gate.
  - *As built:* new pure module `app/js/dataedit.js` (`originalCellValue`, `removeById`, `deleteManualColumn`; `dataedit.test.mjs`, 3).
    `datatab.js`: the original of an edit is the stored number; with the viewport on, every row is shown (no 400 cap, no "Show more") and
    `tableModel` is memoized per render; manual-column delete carries core and column separately. `panels.js`: `onPointerEnd` (up and
    cancel) and `withSvgImage` (Blob URL, revoked in `finally`), used by datatab, figures, multiproxy, panels and app. `app.js`:
    `engineRefresh` skips `setMode` while a field is edited in data/fig/geo. `columns.js`: the log CSV awaits `analyzeSections`; the record
    delete ignores a missing id. `autoPick` with null `feat` was already safe (no change). `table-viewport.mjs` (smoke) now asserts no cap,
    a 10,000-row scroll and a Blob-URL PNG. Checks (Windows): `check_all --desktop --smoke` passed (pytest 1024/9 skipped, `npm test`
    667/667, typecheck, ruff, e2e desktop off/on, smoke). `app.js` 4,647 lines before and after.

- [ ] **Q24 - Guard project load, cell edits, free-sheet formulas, tick loops and pyramid readers against hostile inputs** (council audit, 28 Nov 2026).
  - *Goal:* close verified prototype-pollution, renderer-hang/OOM and pyramid-decompression-bomb defects on untrusted projects, tables and cached pyramid files.
  - *Also (found in M8.5.8l, added 29 Nov 2026):* the same `__proto__` assignment remains in `geo.js::coreFromRows` (`proxies[headers[c]] = …`
    for an imported header), `computedcolumns.js::applyComputedColumns` (`c.proxies[col.name]`, `c.src[col.name]` for a computed column
    named `__proto__` typed in the interface; project load already drops it, Z13) and the code building `P` in `multiproxy.js::addImported`;
    use `coredata.js::setOwnColumn` (or the same rule) with a test each that fails before the fix.
  - *Also (found in M8.5.8n, added 30 Nov 2026):* `datatab.js` (`dsSave` handler, `ncAdd` in `renderDataCols`) accepts a computed-column
    name of `__proto__` or longer than 256 UTF-8 bytes; `cleanSheetColumns` drops it on reload and, with the engine on, `core.columns/1`
    refuses the whole request. Refuse such a name when it is typed, with the Z13 rule; a test that fails before the fix.
  - *Read first:* `app/js/computedcolumns.js` (`applyCellEdits`, `applyComputedColumns`); `app/js/app.js` (`loadProject`, `renderTrain`); `app/js/datatab.js` (`cellResults`); `app/js/coredata.js` (`mergeCoreData`); `app/js/geo.js` (`coreFromRows`, `buildSamples`, `mapSummary`); `app/js/multiproxy.js` (`normalizeGeo`, `addImported`); `app/js/learn.js` (`Classifier.fit`); `app/js/sheet.js` (`evalCells`); `app/js/locmap.js` (`lmMultiples`, `buildLocMapSVG`); `app/js/log.js` (`niceTicks`, `mergedStyle`); `app/js/plot.js` (`ticksOf`); `src/sedcoretool/store/tiles.py`; `src/sedcoretool/store/format.py` (`read_description`); `desktop/tile-reader.js`; `desktop/trainer.js` (`Trainer.install`).
  - *Change:*
    1. Prototype pollution & `Object.prototype` collisions: use `Object.hasOwn` on `c.proxies`/`c.edits` lookups (`computedcolumns.js`, `datatab.js`), strip/reject `__proto__`/`constructor`/`prototype` when sanitizing loaded project objects before `Object.assign(S.settings, ...)` (`app.js`), and use `Map` or `Object.create(null)` for dynamic column/class/label dictionaries (`coredata.js`, `geo.js`, `multiproxy.js`, `learn.js`).
    2. Free-sheet DoS: sanitize `S.sheet.cells` on project load (`cleanSheetCells`), bound cell-range expansion in `sheet.js::evalCells` while charging the formula cost budget, and add an explicit recursion-depth cap in `value()`.
    3. Tick/grid loops: validate `geo.settings.step` (`> 0`, finite), `yDiv`, and `fig.loc.gridStep` at load/normalization, and add iteration caps plus float progress checks (`next <= cur`) in `buildSamples`, `lmMultiples`, `niceTicks`, and `ticksOf`.
    4. Pixel pyramid readers: reject symlinks and oversized files via `lstat` before reading `pyramid.json`, `.tiles.sha256`, and tile blobs, and bound decompression output to the expected tile size (`zlib.decompressobj().decompress(raw, expected + 1)` + `.eof`/`unused_data` in `store/tiles.py`; `{ maxOutputLength: expected }` in `desktop/tile-reader.js`).
    5. Minor hardening: create the staging folder in `desktop/trainer.js::Trainer.install` with `fs.mkdtempSync`; escape `TR.last.evaluation.cores` and `p.device` with `esc(...)` in `app/js/app.js::renderTrain`.
  - *Do not touch:* scientific formulas on valid inputs, saved project compatibility (AGENTS §3.4), `app.js` ceiling.
  - *Model:* most capable, effort high (security against hostile input).
  - *Tests:* Node and Python regression tests for `__proto__` in `c.edits`/`p.settings`, `A1:ZZZZ999999` and deep chains in `evalCells`, hostile `step`/`gridStep`/`yDiv`/large-coordinate ticks, zlib-bomb and symlink refusal in `tiles.py` and `tile-reader.js`, and HTML escaping in `renderTrain`.
  - *Done when:* all new regression tests fail before the fix and pass after, with `pytest`, `npm test`, and `npm run typecheck` green; development gate.

- [ ] **Q25 - Tiled-section sync, backup, restore, undo and project-deletion integrity races** (council audit, 28 Nov 2026).
  - *Goal:* eliminate verified data-loss, corrupt-backup-acceptance and store/IndexedDB desynchronisation races in tiled sections and project lifecycle.
  - *Read first:* `app/js/tiledsync.js` (`MaskSync.settled`, `checkedTables`, `round`); `app/js/tiledtools.js` (`startTiledStroke`, `moveTiledStroke`, `finishTiledStroke`, `commitTiledOp`); `app/js/tiledbackup.js` (`writeChecked`, `backupVersion`, `backupSource`); `app/js/tiledproject.js` (`restoreTiledOf`, `settleTiledSections`); `app/js/app.js` (`replayEditHistory`, `sectionRecord`, `saveOnce`, `flushSave`, `desktopClose`, `saveFailDialog`, `onProjectListClick`, `restoreFiles`, `#classList`/`#addClass`, `acceptSuggestions`, `objCls.onchange`, `learnNow`, `#resAll`); `app/js/tiledstate.js` (`storeProject`); `app/js/storage.js` (`putProject`, `deleteProject`); `src/sedcoretool/store/masks.py` (`write_blob`, `retain`, `info`); `src/sedcoretool/store/format.py` (`write_json_atomically`).
  - *Change:*
    1. `MaskSync`: prevent `round()` from committing post-stroke tiles with pre-stroke tables (snapshot dirty tiles before building tables or re-check `changed()` before `commit` and retry on mismatch); make `settled` return `false` whenever `changed().length > 0` or a tiled stroke is active; call `maskSync(q).request(['objects'])` on class renames/additions.
    2. Backup & restore: delete the written file (`dir.removeEntry(name)`) in `tiledbackup.js::writeChecked` and `backupSource` whenever read-back length/SHA-256 verification fails; in `tiledproject.js::restoreTiledOf`, verify referenced blobs or run `restoreVersion()` whenever `readFile` is available instead of skipping on `maskInfo()` alone.
    3. Project deletion, replacement & close: in `onProjectListClick` `'del'` when `id === S.id`, call `resetState()` and await `saves.running` before `deleteProject(id)`; in `restoreFiles()` when replacing `p.id === S.id`, stop tiled workers before overwriting `storeProject(p.id)`/IndexedDB and validate the restored record; await `backupNow()`/`backupPromise` in `desktopClose()`; avoid stale `_tiledRecord` in `backupNow()`/`saveFailDialog`.
    4. Grouped tiled undo & guards: preserve `op.group || ''` in `commitTiledOp()`; inspect all steps in the topmost group for `tiles.missing()` in `replayEditHistory()` before popping; guard `acceptSuggestions`, `objCls.onchange`, `learnNow`, and `#resAll` with `!s.frozen`.
    5. Store durability & ID collisions: check `blob_path(sha256).is_file()` in `MaskStore.write_blob()` before skipping on RAM cache hit; sweep `*.tmp` in `manifests/` and `blobs/*/` during `retain()`; add `fsync` + transient-lock retry to `format.write_json_atomically()`; avoid collisions in `storeProject(id)` when normalized/truncated and escape `|` in `storage.js` section keys (keeping legacy reads intact).
  - *Do not touch:* mask-store on-disk format, compatibility identifiers (AGENTS §3.4), D2 placeholder preservation.
  - *Model:* most capable, effort high (saving, backup, recovery and editing that could lose user work).
  - *Tests:* unit/integration tests for each race: mid-stroke `MaskSync.round()`, `BACKUP_MISMATCH` cleanup + retry, damaged-blob restore, `deleteProject` vs `saveOnce`, grouped tiled undo with evicted lower-step tile, class rename on settled tiled section, and `MaskStore.write_blob` after external blob deletion.
  - *Done when:* all new regression tests plus `pytest`, `npm test`, `npm run typecheck`, and `tests/e2e/tiled-sections.mjs` pass; development gate.

- [ ] **Q26 - Engine kernel edge cases and client concurrency/retry fixes** (council audit, 28 Nov 2026).
  - *Goal:* fix two Python kernel crashes/hangs on edge inputs, a shared-`AbortSignal` upload deadlock in `engineclient.js`/`engineages.js`, a byte-counter leak in `tiledcounts.js`, and a missing `RESIDENT_LOST` retry in `engineanalysis.js`.
  - *Read first:* `src/sedcoretool/kernels/counting.py` (`object_row_counts`); `src/sedcoretool/kernels/binning.py` (`bin_edges`); `app/js/engineclient.js` (`ensurePixels`, `ensureTable`, `analyze`); `app/js/engineages.js` (`request`, `runCoreAges`); `app/js/tiledcounts.js` (`TiledRowCounts.setArea`, `drop`, `commit`); `app/js/engineanalysis.js` (`analyseWithResidentInputs`).
  - *Change:*
    1. `counting.py`: compute `neg_mask = window & (block < 0)` and gate both the `has_stacks` check and `k.max() >= stacks` on `neg_mask.any()` / `k.size > 0` so excluded overlap pixels never raise `ValueError`.
    2. `binning.py`: short-circuit `bin_edges` before casting to `int64` when `bin_edge(1, bin_px) >= n` (or evaluate the `>= n` bound in `float64`) so `bin_px >= 2**63` does not overflow to `INT64_MIN` and loop until `MemoryError`.
    3. `engineclient.js` & `engineages.js`: never return another caller's abortable `running.promise` directly from `ensurePixels`/`ensureTable` (wait for completion and re-check cache/re-upload while this caller's `signal` is active), and in `engineages.js` suppress error publication on `AbortError` only when `job.controller.signal.aborted` is true.
    4. `tiledcounts.js`: subtract `pending.bytes` from `this.bytes` before `this.fresh.delete(tile)` in `setArea()`.
    5. `engineanalysis.js`: retry `attempt === 0` on `code === 'RESIDENT_LOST'` across all modes (`reuse`, `derive`, `full`).
  - *Do not touch:* scientific formulas on normal inputs, engine wire protocol.
  - *Model:* most capable, effort medium (scientific kernels and engine concurrency).
  - *Tests:* Python tests for all-excluded negative-label block in `object_row_counts` and `bin_edges(100, 1e19)`; Node tests for superseding `engineAges.request` mid-upload, `TiledRowCounts.setArea` byte accounting on `fresh` tiles, and `RESIDENT_LOST` retry in `'full'`/`'derive'` modes.
  - *Done when:* all new tests plus `pytest`, `npm test`, and `npm run typecheck` pass; development gate.

- [ ] **Q27 - ZIP64 large-package directory cap and local extra-field check** (council audit, 28 Nov 2026).
  - *Goal:* ensure large tiled `.sedcoretool` ZIP64 packages exported by the program can always be reopened, and support external deflated ZIP64 archives where only uncompressed size overflows 32 bits.
  - *Read first:* `app/js/zip.js` (`ZIP_DIRECTORY_LIMIT`, `unzipBlob`).
  - *Change:* raise `ZIP_DIRECTORY_LIMIT` to cover large multi-section tiled packages (bounded proportionally to `MAX_POSITIONS`), and parse local ZIP64 extra-field sizes whenever `localSize === MAX32 || localCsize === MAX32` (not only when both equal `MAX32`).
  - *Do not touch:* ZIP64 writer format, path-traversal and CRC32 checks.
  - *Model:* most capable, effort medium (permanent archive format).
  - *Tests:* Node tests in `tests/app/zip.test.mjs` covering a synthetic deflated ZIP64 member where only uncompressed size is `0xFFFFFFFF` and the updated directory-size boundary.
  - *Done when:* `npm test` and `npm run typecheck` pass; development gate.

- [ ] **Q28 - Desktop packaging LGPL notices, runtime pruning and standalone/CI hardening** (council audit, 28 Nov 2026).
  - *Goal:* ship the required LGPL license text for `libvips` with desktop packages, keep the bundled Linux/macOS runtimes lean, prevent silent standalone-HTML regressions, and close CI/version-script gaps.
  - *Read first:* `THIRD_PARTY_NOTICES.md`; `desktop/scripts/prepare.js`; `desktop/scripts/build.js`; `desktop/scripts/check-package.js`; `tools/prepare_engine_runtime.py` (`UNUSED_INTERPRETER_PATHS`); `tools/build_standalone.py`; `tests/test_standalone_modules.py`; `tools/sync_version.py`; `tools/integrate_version.py`; `tools/typecheck.mjs`; `.github/workflows/desktop.yml`; `.github/workflows/tests.yml`; `eslint.config.js`.
  - *Change:*
    1. Update `THIRD_PARTY_NOTICES.md` (add `pyvips`, `pyvips-binary`/`libvips`, `cffi`; remove pruned `pip`), bundle `THIRD_PARTY_NOTICES.md` and the LGPL license text into desktop packages (`prepare.js`/`build.js`), and verify them in `check-package.js`.
    2. Update `UNUSED_INTERPRETER_PATHS` in `tools/prepare_engine_runtime.py` from `tcl8.6`/`tk8.6` to CPython 3.12.16's `tcl9`/`tcl9.0`/`tk9.0`/`itcl4.3.8`/`thread3.0.6`, `python/share/terminfo` (~2,846 files on Linux), and `python/share/man`.
    3. Harden `tools/build_standalone.py` (`ORDER` completeness check against `app/js/*.js`, destructuring names in `TOP_DECL`, explicit rejection of `export default`/`export *`/`import * as`) and add a startup smoke check booting the built `dist/SedCoreTool_V*.html` bundle.
    4. Add `SEDCORETOOL_REQUIRE_PYVIPS: '1'` to `desktop.yml`'s `test` job, derive `strictFiles` in `tools/typecheck.mjs` from `tsconfig.strict.json`, align `sync_version.py`/`integrate_version.py` version regexes to `V\d+(?:\.\d+)*` (scoping `RELEASE_NOTES.md` replacement to heading/filenames), and evaluate extending ESLint/typecheck to `desktop/` and `tools/`.
  - *Do not touch:* runtime lockfile hashes unless re-preparing runtimes, `app.js` ceiling.
  - *Model:* most capable, effort medium (packaging on three systems and release integrity).
  - *Tests:* `tests/test_standalone_modules.py` + standalone HTML boot test, `check_engine_runtime.py`, `desktop/scripts/check-package.js`, `tools/sync_version.py --check`, `npm test`, `pytest`.
  - *Done when:* all checks pass on Windows and the next *Desktop builds* CI run passes on Windows, macOS and Linux with notices verified; development gate (packaging verified on CI at milestone gate).

- [ ] **Q29 - Architecture test completeness, test blind spots, i18n copy and documentation refresh** (council audit, 28 Nov 2026).
  - *Goal:* close architecture-enforcement and test-coverage blind spots, fix core-age error wording in the Data tab, and update stale "planned / not yet" statements across project docs.
  - *Read first:* `tests/test_architecture.py`; `tests/app/architecture.test.mjs`; `tests/app/desktop-hardening.test.mjs`; `desktop/preload.js`; `src/sedcoretool/plotting.py`; `app/js/datatab.js`; `app/js/i18n.js`; `docs/ARCHITECTURE.md`; `docs/TECHNICAL_DOCUMENTATION.md`; `docs/roadmap-engine-contract.md`; `tests/e2e/desktop.mjs`.
  - *Change:*
    1. `tests/test_architecture.py`: add `identity.py` to `STORE_STANDARD_LIBRARY_ONLY` and forbid `sedcoretool.engine` imports in `src/sedcoretool/__init__.py`.
    2. `docs/ARCHITECTURE.md §3.2` & `tests/app/architecture.test.mjs`: classify `tiff.js`, `vision.js`, `tiledsource.js`, `i18n.js`, and `worker.js`, assert that every `app/js/*.js` file appears in the §3.2 table, and match both quote styles and multiple imports per line.
    3. Tests: remove the silent `try/catch -> t.skip` on engine handshake failure in `tests/app/desktop-hardening.test.mjs` (`line 313`), add a unit test for `desktop/preload.js` channel forwarding, add a functional test for `src/sedcoretool/plotting.py`, and update the stale assertion label in `tests/e2e/desktop.mjs` (`line 171`).
    4. i18n & docs: make `engine.error.*` phrasing in `app/js/i18n.js` (or dedicated core-age keys in `datatab.js`) accurate for core age-model errors instead of referring to section edits; refresh stale "planned / not yet" labels and missing source-map entries in `docs/ARCHITECTURE.md`, `docs/TECHNICAL_DOCUMENTATION.md`, and `docs/roadmap-engine-contract.md`.
  - *Do not touch:* scientific behaviour, normative engine contract limits/schemas.
  - *Model:* fast, effort low (bounded test, i18n and documentation cleanup).
  - *Tests:* `pytest tests/test_architecture.py`, `npm test`, `npm run typecheck`, `tools/sync_version.py --check`.
  - *Done when:* all updated and new tests pass and documentation reflects current built state; development gate.

- [ ] **A4 - Modular decomposition of remaining `app.js` workflows (post-M8.4.19).**
  - *Goal:* reduce `app.js` from 4,664 lines to wiring only by extracting the remaining cohesive controller workflows into dedicated modules, one
    per commit, lowering `APP_JS_CEILING` in `tests/app/architecture.test.mjs` with each step.
  - *Read first:* `docs/ARCHITECTURE.md §3`; `tests/app/architecture.test.mjs`; `tools/build_standalone.py` (`ORDER`); `app/js/app.js`.
  - *Change:* extract (1) `mlpanel.js` (classifiers, evaluation, vision embeddings, trainer dialog), (2) `projectio.js` (library, save/backup/
    package, comments, home, all-projects, multi-project), (3) `viewtools.js` (canvas rendering, pointer tools, crop, overlays), updating `ORDER`
    in `tools/build_standalone.py`, `docs/ARCHITECTURE.md` and `docs/TECHNICAL_DOCUMENTATION.md §1.4`.
  - *Do not touch:* scientific behaviour, saved project format, DOM IDs, test hooks on `window.ichantool`.
  - *Model:* fast tier, effort medium (behaviour-preserving moves, verified one module per commit).
  - *Tests:* `npm test` (including `architecture.test.mjs` with lowered ceiling), `npm run typecheck`, standalone build, `tests/e2e/smoke.mjs`
    and `tests/e2e/desktop.mjs`.
  - *Done when:* `app.js` is under 1,500 lines and only wires modules, with all suites green; development gate.

## Small maintenance cards

Independent of M8; each can be done in under an hour when the maintainer asks.

- [ ] **H1 - The desktop end-to-end test prepares its own files.** `tests/e2e/desktop.mjs` depends on
      `desktop/web` containing the sample data, which `npm run dist` removes (it failed for that reason on
      12 November 2026). Make the test run `desktop/scripts/prepare.js --with-examples` itself, or fail at once
      with a clear message when the sample is missing. Done when the test passes right after `npm run dist`.
- [ ] **H2 - Check the failed requests for optional sample files in packaged builds.** The packaged program logs
      `net::ERR_UNEXPECTED` for `app://corantool/app/data/idealized_core_0-500cm.jpg`,
      `app/data/land-50m.json` and `examples/data/idealized_core_0-500cm.jpg` at start-up. Find out whether these
      are the intended probes for absent optional files (then answer them with a clean 404) or a wrong path for
      the coastline file. Done when the cause is written here and, if it is a defect, fixed with a test.
- [ ] **H4 - Remove stale engine scratch folders.** When the Electron main process dies abruptly (killed, crash,
      power loss) nobody deletes the engine's private folder `sedcoretool-engine-*` in the system temporary
      directory; twelve were found on 12 November 2026, created at the times of killed launches and of the desktop
      end-to-end test. An orderly or forced stop of the engine alone does clean up (measured in M8.2.3). A stale
      folder can hold staged buffers (up to the 1 GiB scratch limit).
  - Read first: `desktop/engine.js` (`cleanupScratch`, `EngineClient.start`); `tests/app/engine.test.mjs`.
  - Change: at engine start, delete folders that match the exact scratch name pattern, sit directly in the system
    temporary directory, and are older than the running program; never touch anything else. Add a Node test with
    a stale folder, a fresh folder of another live session and a look-alike name that must survive.
  - Done when: the test passes and the desktop end-to-end test leaves no `sedcoretool-engine-*` folder behind.
    The end-to-end test's own `sedcoretool-desktop-test-*` profiles should be removed by the test as well.
- [x] **H5 - The `e2e` job of the GitHub workflow was red from 10 November 2026 to 14 November 2026; fixed on the work branch** (record: [history](roadmap-history.md#h5---the-e2e-job-of-the-github-workflow-was-red-from-10-november-2026-to-14-november-2026-fixed-on-the-work-branch)).
- [x] **H6 - A working resolution that does not fit in memory made the window go blank** (record: [history](roadmap-history.md#h6---a-working-resolution-that-does-not-fit-in-memory-made-the-window-go-blank)).
- [x] **H7 - A 16-bit image above about 28 megapixels made the page die while it was decoded** (record: [history](roadmap-history.md#h7---a-16-bit-image-above-about-28-megapixels-made-the-page-die-while-it-was-decoded)).
- [x] **H8 - Shorten the roadmap** (record: [history](roadmap-history.md#h8---shorten-the-roadmap)).
- [x] **H9 - One command for the full checks, with a short report** (record: [history](roadmap-history.md#h9---one-command-for-the-full-checks-with-a-short-report)).
- [ ] **H3 - Move raw benchmark reports out of the repository.** `docs/benchmarks/*.json` weighs about 10 MB.
      Needs the maintainer's decision on where the raw files go; the `.md` summaries stay.

## Later milestones

Not scheduled. Details, acceptance criteria and the backlog are in [roadmap-future.md](roadmap-future.md).

| Area | Tasks |
|---|---|
| Editing and recovery | M1.2.2 remaining desktop hangs |
| Large images | M2.3.1–M2.3.5 (required for 1.0; scheduled as part C of M8.4, cards M8.4.12-M8.4.19) |
| Analysis and U-Net | M3.1.6, M3.1.7, M3.2.4, M3.2.5, M3.3.2, M3.3.4 |
| Optional acceleration | M4.1.1 Rust kernel, M4.1.2 GPU |
| Release readiness | M5.1, M5.2, M5.4, M5.5 |
| Advanced statistics | M6.1–M6.6 |
| Radiographs | M7.1–M7.4 |
| Interface shell | M9.1 |
| Validation, publication, backlog | scientific validation on real cores, paper, DOI, PyPI, further ideas |
