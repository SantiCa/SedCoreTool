# Contributor and AI-assistant guide

This file is the **only source of working rules**, shared unchanged by human contributors and every AI assistant.
`CLAUDE.md` and `GEMINI.md` contain only an import of this file; if your client does not expand imports, open
`AGENTS.md` yourself. It holds rules that rarely change. The current state lives in the roadmap, the structure in
the architecture document and the commands in the development guide (§2).

Owner and maintainer: Santiago Casanova-Arenillas. **Reply to the owner in Spanish.** Everything committed to the
repository (code, comments, documents, commit messages) is written in English.

## 1. Every session, in this order

1. **Read the state:** [docs/roadmap.md § Status and handoff](docs/roadmap.md#status-and-handoff). It names the
   branch, the last verified commit, checks still due and the next task card.
2. **Check the checkout:** `git status --short --branch`. On a clean tree, stay on the branch the status names. A
   dirty tree may be someone else's work: do not stash, reset, clean, discard or switch branches; ask.
   Then `git fetch origin` and `git log --oneline HEAD..origin/master`: if it lists anything, somebody changed
   `master` on GitHub (a merged pull request). Merge it into the work branch before anything else
   (`git merge origin/master`, a normal merge), run the checks and say so in the report (§5.1).
3. **Run pending checks first** if the status says "checks pending" (§5.4).
4. **Find the task card** for what the maintainer asked (§6). No card and the request is not trivial: write the
   card first, or ask.
5. **Read only what the card lists** under "Read first". You rarely need whole documents. Find a card in
   `docs/roadmap.md` by searching for its identifier and read only that card; do not open the whole roadmap.
6. **Make the change** following §3 and §4. Run focused checks as you go.
7. **Document in the same commit** (§5.2), **commit on the branch** with explicitly named files and **push the
   branch** when a card or a verified checkpoint is finished (§5.1).
8. **Update the roadmap status** (commit, checks run, next step, open questions). Rewrite the block rather than
   append to it, and keep it to about 30 lines: branch, last verified commit, checks due, the GitHub result of
   the last pushed commits, next card, decisions waiting and standing reminders. Check logs, audit findings and
   progress narratives go into the cards' *As built* or `docs/roadmap-history.md`, never into the status.
9. **Report to the maintainer in Spanish** (§7).
10. **The session directs; a fresh sub-agent writes each card** (decided by the maintainer on 22 November 2026; reinforced
    on 9 December 2026 as strict orchestrator mode). The main session acts as architect and director: it reads the state,
    chooses and briefs cards, reviews, checks, commits, pushes and reports, and delegates bounded implementation, tests and
    documentation to smaller sub-agents (`flash` / `flash_lite`, or `pro` only for critical cards) according to the card's
    `Model:` field (§6 *Director mode*), so that the director's context grows only by briefs, reports and diffs. The
    director does a task itself only when delegating it would cost more tokens than doing it (a handful of edits it
    already understands, reading a CI result, recording the roadmap). The session continues with the next card
    without starting a new conversation; the repository must still allow a new session to pick up at any point (§7).

## 2. The project and its documents

SedCoreTool quantifies bioturbation and ichnotaxa in sediment-core images and combines them with other down-core
records.

| Part | Path | Language |
|---|---|---|
| The program: interface, editing, saving, and today's calculations | `app/` (web application), `desktop/` (Electron shell and packaging) | JavaScript, no build step |
| The Python package `sedcoretool` (API and command line) | `src/sedcoretool/` (`src/ichantool/` is a compatibility alias) | Python ≥ 3.10 |
| The scientific engine process, experimental and off by default | `src/sedcoretool/engine/`, started by `desktop/engine.js` with a bundled runtime | Python 3.12 |
| Reference version 2.1 (2019) | `legacy/` | never modify |

**Direction (decided by the maintainer, 12 November 2026):** each scientific method is implemented once, in
Python, and runs in a local engine process; the Electron/JavaScript interface requests and displays results. The
migration is milestone M8 and is **not finished**: the interface still calculates in JavaScript.

| Question | Document |
|---|---|
| What is the next task, what is its state, what was decided? | [docs/roadmap.md](docs/roadmap.md) |
| Where does code go, which layer may import which, how do I add a method or split a module? | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Which command builds, runs, tests, packages or measures? What does this error mean? | [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) |
| What exactly does a method compute (formulas, defaults, formats)? Which file holds what? | [docs/TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md) (§1.4 source map) |
| Engine protocol, method inputs and results, acceptance gates | [docs/roadmap-engine-contract.md](docs/roadmap-engine-contract.md) |
| Later milestones and ideas not scheduled yet | [docs/roadmap-future.md](docs/roadmap-future.md) |
| How and when was a finished task delivered? | [docs/roadmap-history.md](docs/roadmap-history.md) (read only when a card asks) |
| What changed in each version | [CHANGELOG.md](CHANGELOG.md) |
| What the software is for and how to use it | [README.md](README.md) |
| Text of the GitHub Release · security policy · software paper | `desktop/RELEASE_NOTES.md` · [SECURITY.md](SECURITY.md) · `paper/` |

Do not repeat content between documents; link. Keep the tone factual: a document states what is true now, what
was measured and what was not.

## 3. Hard limits

Never do any of these without an explicit request from the maintainer in the current conversation.

1. **Change `master` in any way, tag, publish or create a version number.** This includes pushing `master`,
   committing on it and merging a pull request with the button on GitHub. The only thing that is pushed without
   asking is the work branch (§5.1). Never force-push.
2. **Modify `legacy/`.**
3. **Commit unpublished or private data.** The repository holds only public example data.
4. **Rename compatibility identifiers:** browser storage keys `ichantool.*` and `corantool.*`, the IndexedDB
   database `ichantool`, the desktop origin `app://corantool`, `window.corantoolDesktop`, the `ichantool` Python
   alias. Keep reading project files written as `IchAnTool` or `CorAnTool` and `.corantool` packages. Users would
   lose their projects.
5. **Break a public interface** (Python functions, command-line options, file formats, saved-project fields).
   An approved breaking change needs a documented migration path and regression tests for supported inputs.
6. **Enable the engine experiment by default, let it search for a system Python, download dependencies at run
   time, or fall back silently to another scientific implementation.** A failure must be visible.
7. **Make a failing check pass by weakening it:** no relaxed tolerances, widened deadlines, skipped or deleted
   tests, or reduced integrity checks. Record the failure with its measurement and ask.
8. **Start work that was not asked for:** unrelated refactors, audits, dependency upgrades, backlog items,
   sub-agents (except delegating an authorised card under §6 *Director mode*) or automations.
9. **Add a dependency** without stating the capability it adds, the smallest alternative considered and its cost
   for offline and desktop distribution.

## 4. Rules for code

- **Structure.** Follow the layers and import rules of [docs/ARCHITECTURE.md §3](docs/ARCHITECTURE.md#3-layers-and-dependency-rules).
  New scientific methods are written once, in Python; the interface requests and displays their results. Existing
  JavaScript calculations change only to fix or preserve current behaviour until their M8 slice replaces them.
  `app.js` only shrinks: a card that needs more than wiring in `app.js` puts the logic in a module (a pure module, or a controller module
  for DOM and state work) and, if its card does not say so, stops and asks; every card's *As built* records the lines of `app.js` before and
  after (audit of 19 November 2026: part C had added 991 lines). Keep the engine protocol, method contracts and result formats free of Electron and
  renderer details; Electron-specific code stays in `desktop/`. Data that may outlive the interface (the planned
  tile store of large images, method inputs and results) uses documented formats that do not depend on the browser,
  IndexedDB or Electron, so that the interface or the language of a kernel can be replaced later
  ([ARCHITECTURE §3.4 and D10-D12](docs/ARCHITECTURE.md#34-tile-store-for-large-images-planned-part-c-of-m84)).
- **Modularity and review cost.** The maintainer requires a modular, understandable and easily editable program.
  One module, one responsibility, explicit inputs and outputs. A reviewer must be able to find a behaviour and
  understand its contract without reading the whole application. Prefer small, independently verifiable diffs.
- **Clean code.** Names from the domain that reveal intent and carry units. Functions with one level of
  abstraction and visible side effects. The simplest design that supports the behaviour. Comments explain why,
  not what. Validate at boundaries and keep useful error context.
- **Shared definitions.** While both implementations exist, interval limits, percentages, indices and depth
  mapping must be identical in Python and in `app/js/core.js`; U-Net tiling likewise (`unet/tiling.py`,
  `app/js/unet.js`), except a difference accepted under "Migrating a method to Python" below. The regression test against `legacy/v2.1_console/example_output.csv` must keep passing.
- **Migrating a method to Python** (decided by the maintainer on 28 November 2026). The JavaScript is a reference, not the
  specification: a method may be written better or more efficiently in Python. Every difference from the JavaScript is one of three
  kinds, stated in the method's contract: (1) *numerical noise* (summation order, platform maths libraries) within a tolerance declared
  before comparing, accepted without asking; (2) *a quirk or bug of the JavaScript* that the Python method does not copy, listed in the
  design block of its slice and decided there with the other decisions; (3) *a different or better algorithm*, checked against an
  independent reference (hand-computed values, the literature or an established library) and approved by the maintainer. Until the
  engine becomes the default, the JavaScript path keeps its behaviour; before that switch, every accepted difference is listed for the
  maintainer and those users will see go into the changelog. Work already ported exactly (slice (a), up to card M8.5.8i2) stays as it is;
  its JavaScript quirks are corrected later by their own card (M8.5.8p), in both implementations. Before 1.0 (nothing is published as final yet) saved formats and
  public interfaces may change when a design block decides it, provided older project files still open (their readers stay) and the
  compatibility identifiers of §3 item 4 are not renamed.
  **Policy of 9 December 2026 (decided by the maintainer):**
  1. **Use established scientific Python libraries** (`scipy`, `scikit-learn`, and other well-tested scientific packages as needed, properly cited in documentation and the software paper) instead of hand-rolling algorithms in pure NumPy. Added runtime libraries are hash-locked in `desktop/runtime-lock.json` and recorded in `THIRD_PARTY_NOTICES.md` (§3.9).
  2. **One card per functional block:** deliver a short contract, Python kernel/method, interface wiring and `pytest`/Node tests together in one card; avoid separate `.mjs` binary fixture generators and per-method pre-UI timing cards (measure timing and cross-platform CI once per slice).
  3. **Parallel backlog frozen until M8 closes:** non-blocking backlog cards (`S1–S6`, `U1–U6`, `P2–P5`, `F2–F4`, `Q5–Q8`, `A2–A4`, `H1–H4`, `Q27`, `Q29`) wait until M8 finishes; only critical security, data-integrity and packaging cards (`Q24`, `Q25`, `Q26`, `Q28`) run before `M8.6`.
- **Pure JavaScript modules** (listed in ARCHITECTURE §3.2) must not use the DOM, so Node can test them. A new
  module is added to `ORDER` in `tools/build_standalone.py`; top-level names must not clash across modules.
- **Tests with every behaviour change.** For scientific code: compare with reference results on representative
  inputs and edge cases; exact equality where the quantity is discrete; any tolerance is stated and justified
  **before** comparing. A requested scientific change is tested against its new expected results and unaffected
  outputs must stay equivalent. Use property-based tests for critical invariants where they fit. Document-only
  edits need no new tests.
- **Safe input and output.** Treat files and messages as corrupt, oversized or hostile until validated; bound
  resource use. Project saves use transactions (IndexedDB) or a temporary file with atomic replacement. Verify that
  a failed write preserves the last good save.
- **Performance claims** need a reproducible benchmark that records inputs, environment and measured quantities.
- **Incremental delivery.** Split broad changes into small, independently testable deliveries. Put a major change
  behind a flag that is off by default, keep the current path as the default until the new one passes its
  criteria, and record the flag in the roadmap's flag table (ARCHITECTURE §5.3).
- **Interface text** goes in `app/js/i18n.js`, in Spanish and English.

## 5. Delivering a change

Session work happens on a branch; a version is created only when the maintainer asks.

1. **Work branch.** Continue the branch named in the roadmap status, or create `work/<YYYY-MM-DD>` from `master`.
   Commit with descriptive messages and explicitly selected files. Do not change the version number on the branch.
   - **Push the work branch after every finished card or verified checkpoint** (decided by the maintainer on
     16 November 2026). The push is the copy of the work outside this computer and it starts the GitHub checks on
     Windows, macOS and Linux; read their result and record it.
   - **`master` only receives versions** (item 5). Nobody commits on it, and pull requests are not merged with the
     button on GitHub.
   - **`master` is always contained in the work branch.** If it is not (§1 step 2), merge `master` into the work
     branch with a normal merge; never the other way round, and never with a strategy that discards one side.
     This is what keeps a change made on `master` from being lost when the next version is integrated.
   - **Dependency upgrades proposed by Dependabot** are pull requests against `master`. They stay open until the
     maintainer asks for one; its change is then made on the work branch (item 9 of §3 applies), checked like any
     other change, and reaches `master` with the next version.
2. **Documents in the same commit as the change.** Each fact is written once, in the one place it belongs, and
   linked from the others:
   - `CHANGELOG.md`, under `## Unreleased`: a short bullet (one or two sentences) under **"For users"** when what
     a user sees, does or gets changes (say what changed for them, not how the work was organised), or under
     **"Internal"** for tools, tests, refactors and documents, naming the card. Functions, limits, test names and
     the checks run go in the card's *As built*, not in the changelog.
   - `docs/TECHNICAL_DOCUMENTATION.md` when an algorithm, formula, default, file format or validation result
     changes. Formulas there must match the code exactly. It describes current behaviour: no history, no notes to
     reviewers.
   - `docs/ARCHITECTURE.md` when a layer, boundary or planned part changes state; the technical manual's source
     map (§1.4) when a file is added, removed or changes role.
   - `README.md` when what users see or do changes.
3. **Checks during the session:** quick, focused checks for what changed. Not the full suite after every request.
4. **End of session:** run the full checks once, one after another (commands in
   [docs/DEVELOPMENT.md §3](docs/DEVELOPMENT.md#3-checks)), and record result and commit in the roadmap status. If
   the session ends first, record **checks pending** with branch and commit; the next session runs them first. Do
   not repeat them on an unchanged, verified state.
5. **New version, only when the maintainer asks:** next number `V0.<n>` after the top versioned entry of
   `CHANGELOG.md`. Set `DELIVERY` in `app/js/app.js`, run `python tools/sync_version.py`, rename `## Unreleased`
   to `## V0.<n> — YYYY-MM-DD`, make sure the full checks pass on the final state (and, when the version closes a
   milestone, that its milestone gate passed on that state; §6), push the branch, wait for the GitHub checks on
   that commit, and integrate with `python tools/integrate_version.py --summary "<summary>" --push`
   ([DEVELOPMENT §8](docs/DEVELOPMENT.md#8-versions-ci-and-releases)). The tool refuses unless the tree is clean,
   `master` is contained in the branch and the GitHub checks passed on that commit; then it makes the one commit
   `V0.<n>: <summary>` on `master` with exactly the files of the branch and merges `master` back into the branch.
   Do not integrate by hand. Version 1.0 is reserved for when the owner declares the program complete.
6. **Releases** (tags, GitHub Release, DOI) are decided only by the owner; see DEVELOPMENT §8.

## 6. Working on a task

**Task cards.** Work in the roadmap is described by cards with this shape:

```
#### <ID> - <title>            state: Ready | In progress | Blocked | Done
Goal:         one or two sentences: what will be true afterwards.
Read first:   the few files, functions and document sections needed, by name (line numbers go stale as soon as
              another card edits the file). Nothing else is required reading.
Change:       files to create or modify.
Do not touch: files and behaviours that must stay as they are.
Model:        most capable | fast, effort low | medium | high (one reason). See "Which model" below.
Steps:        ordered, each small enough to verify on its own.
Tests:        the tests to add and the commands that must pass.
Done when:    observable acceptance criteria.
```

- **Two roles.** *Designing* (deciding structure, contracts, acceptance criteria; writing or changing cards) and
  *implementing* (carrying out one card exactly). A design session is run with the most capable model available or
  by the maintainer. An implementing session, with any model, does not redesign: if the card is wrong, incomplete or
  blocked, stop, write the problem under the card ("Blocked: …") and in the status, and report it. A design session
  that writes cards collects **every decision those cards will need** and asks them together, with a recommendation
  each, so the maintainer answers once instead of in the middle of each card. **Broad audits** (several reviewers
  reading the whole code, as in the council audits of November 2026) are among the most expensive work and always add
  cards: they are held at the milestone gate that closes a milestone (for example M8.4.19), not between its cards,
  unless the maintainer asks for one.
- **Which model** (decided by the maintainer on 16 November 2026; the same rule for every assistant: Claude,
  ChatGPT/Codex, Gemini or another). Before starting a card, tell the maintainer in one line which tier and which
  effort the card's `Model:` field asks for and why; if the session runs on another tier or effort, say so and wait
  for the maintainer to switch or to say "continue". The maintainer chooses; the assistant recommends.
  - **Most capable tier** (the strongest reasoning model the provider offers, for example Claude Opus, the top
    GPT reasoning model, Gemini Pro): design sessions; cards where a mistake is costly or hard to undo: permanent
    file formats, saving, backup and recovery, editing that could lose user work, security against hostile input,
    packaging on three systems, a new dependency.
  - **Fast tier** (for example Claude Sonnet, a smaller GPT model, Gemini Flash): detailed, bounded cards checked by
    exact tests or measurements, documentation, small fixes, long repetitive runs.
  - **Effort** (how long the model reasons before answering: `/effort` or the model menu in Claude Code, "reasoning
    effort" in ChatGPT/Codex, "thinking" level or budget in Gemini): **high** for design sessions and for the costly
    cards above (the highest available, such as Claude's `max`, only for a design session with many interacting
    decisions); **medium** for detailed implementing cards; **low** for documentation, small fixes, running a gate
    or a measurement that is already scripted.
  - A card without a `Model:` field defaults to the most capable tier with high effort for design work, and to the
    fast tier with medium effort for an implementing card that only measures or documents.
- **Director mode and sub-agent delegation** (decided by the maintainer on 21 November 2026). This rule is the same for
  every assistant and client (Claude Code, ChatGPT/Codex, Gemini/Antigravity, Cursor, Copilot or any other) and is
  written in terms of tiers, not products. When the main session runs on the **most capable tier** and its client can
  start sub-agents, the session acts as **director** and **prefers delegating to smaller, faster sub-agents whenever the
  task allows it, to save tokens and quota** on the most capable model. Without asking again, it delegates any authorised
  `fast`-tier card, and the bounded sub-tasks of a larger card, to a sub-agent pinned to the smallest tier **and the
  lowest effort** that fit (effort levels as defined under *Which model*):
  - **Smallest tier, effort low** (for example Claude Haiku, Gemini Flash-Lite, the smallest GPT model): read-only
    search and inventories that only locate code, trivial edits, high-volume or repetitive lookups, running scripted
    checks and reporting their result.
  - **Fast tier, effort low:** documentation, running a scripted measurement or gate.
  - **Fast tier, effort medium:** bounded implementation following an exact brief, mechanical edits across many
    sites, writing repetitive tests, read-only inventories that must classify what they find (for example whether a
    value can come from an imported file).
  - **Most capable tier** as a sub-agent: only when a delegated sub-task needs it, at the effort the card's `Model:`
    field asks for.
  - **Setting the model and effort.** State both in every delegation and set them with the client's own mechanism
    (for example the `model` and `effort` of Claude Code's sub-agent tool, `Model` of Antigravity's `invoke_subagent`,
    the model and reasoning effort of a Codex sub-agent). If the client cannot pin a sub-agent's model or effort, say
    so once and use the closest option it offers (a smaller model rather than a larger one with less effort). If it
    cannot start sub-agents at all, the session does the work itself; nothing else in these rules changes.
  - **Delegate only when it pays.** A sub-agent needs a complete brief and its result needs a review. Delegate when
    the brief and the review clearly cost less than doing the work (as a guide: ten or more similar edits, a long
    read-only search, a long scripted run); a handful of edits the director already understands are done directly.
  - **Critical cards** (`most capable` in the `Model:` field: security, saving, formats, packaging, dependencies): the
    decisions and the review stay with the director, who reviews every changed line before committing. The work
    itself goes either to the director, delegating only read-only exploration and mechanical edits that follow an
    exact list, or whole to a fresh sub-agent of the **most capable tier at the card's effort**, which meets the card's
    `Model:` field; the director's brief then states the policy and the acceptance tests the sub-agent must write.
  - **Review in proportion to the risk** (decided by the maintainer on 21 November 2026). On a critical card the
    director reviews every changed line. On a `fast`-tier card the director checks which files changed, that each new
    test failed before the fix and passes after, the check results, and samples the diff; a fresh sub-agent of the
    fast tier may first review the diff against the card and list only what looks wrong, so the director reads those
    parts closely. A finding in a sampled review sends the whole diff to a line-by-line review.
  - **One fresh sub-agent per card in a run.** In an authorised run (below), the director gives each card to a new
    sub-agent of the card's tier and effort, with a self-contained brief made from the card and the decisions that
    apply. The sub-agent starts without the conversation's history, as a new session would, and the director's own
    context grows only by the briefs, reports and diffs. This is the default way of working (§1 step 10).
  - **Prepare the next card while one is being written.** While a sub-agent writes card N, the director reads what
    card N+1 needs and writes its brief, without editing the checkout; card N+1 starts as soon as card N is committed.
  - **Limits and fallback.** If the session's tier or effort is lower than what a critical card asks for and cannot be
    raised through a sub-agent, state the gap in one line and wait for the maintainer to switch or say "continue".
    **One editor at a time** holds strictly: never run two sub-agents that write on the shared checkout at the same
    time (read-only sub-agents may run in parallel; one writer runs while the director waits). A sub-agent gets a
    self-contained brief (it does not see the conversation), never redesigns a card, obeys every §3 hard limit and
    does not commit or push. The director owns the brief, the diff review, the checks, committing and pushing on the
    work branch, the roadmap and changelog, and the report to the maintainer in Spanish.
- **One card at a time,** in roadmap order, and only the card the maintainer authorised. Finish or hand over
  before starting another. If a request combines independent workstreams, split it into cards and do the first.
- **Authorised runs** (decided by the maintainer on 21 November 2026). The maintainer may authorise several cards at
  once ("do order U: M8.4.39, M8.4.40, M8.4.37"). The session then does them one after another, each committed,
  pushed and reported in the short form of §7, without asking between cards. It stops only for *Stop and ask* below,
  a §3 hard limit, or a decision the maintainer has not taken. The run (its cards, and which are done) is written in
  the roadmap status, so another session can continue it.
- **Interpret a broad request by intent:** choose the smallest concrete scope that satisfies it, state the
  assumption, continue. Ask only when the goal or a consequential choice cannot be inferred.
- **Stop and ask when:** an acceptance criterion cannot be met; a hard limit (§3) is in the way; the change would
  alter scientific results, a saved-project format or a public interface; a new dependency seems necessary; you
  would have to edit files outside the card; or a test you did not write fails and a focused diagnosis does not
  explain it.
- **Three acceptance levels.** The *development gate* lets work continue to the next card: the card's tests and the
  session checks pass on the maintainer's workstation and the feature stays behind its flag. The *milestone gate*
  closes every milestone (for example M8.3 before the first card of M8.4) and every slice of M8.5: the GitHub
  workflows `tests` and *Desktop builds* (both run on every push of a `work/**` branch) pass on Windows, macOS and
  Linux on the same commit, including the desktop end-to-end test with the engine experiment on and off
  and the package check; each failure is fixed, or recorded with its message and a decision of the maintainer,
  before the next milestone starts. The *release gate* is required before a flag is switched on by default or a
  version is published to users: every supported platform, clean machines, and the performance and recovery gates
  of the engine contract §7. A card states which gate it claims. Never report a release gate as met from
  development or milestone evidence.
- **One editor at a time** on the shared checkout, even for different files. All assistants work in this same
  local folder, so handoffs are commits on the work branch (pushed, §5.1) plus the roadmap status; `master` is
  not touched unless asked.
  - **Exception: two cards in parallel, only with the maintainer's explicit permission for that pair.** The two cards
    must touch disjoint files (for example an interface card and an engine card). Each runs in its own `git worktree`
    on its own branch made from the work branch; the sub-agents do not edit `CHANGELOG.md` or the roadmap. The director
    merges each branch into the work branch with a normal merge, writes the documents, and runs the full checks one
    after another on the merged state (the engine tests have timing deadlines). Then the worktrees and branches are removed.

## 7. Handoff and reporting

- At every reviewable checkpoint the work is committed and the roadmap status names the branch, the commit, the
  checks run and the next step. A new session must be able to continue from the repository alone, without any
  chat history.
- When a card is done: mark it, link its changelog entry, move its long record to `docs/roadmap-history.md` and
  leave one line in the roadmap. Then the director continues with the next card (§1 step 10).
- **Report to the maintainer in Spanish, briefly, in a fixed form of about 8 lines:** the result; how it was checked
  (which checks, on which platform); branch and commit (or version number when one was created); which components it
  touches; what is genuinely pending, including checks not run and things not measured; the next card and the tier
  and effort it asks for. More detail only when the maintainer asks for it.
- **Be exact about evidence.** Say what was tested, on which platform, and what was not. A configured CI job is not
  a job that ran. A planned part is never described as available.
