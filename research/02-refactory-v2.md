# 02 — Refactory v2: dossier for the swarm design

Source: `github.com/boston-harness-group/refactory` at `34b42cca12` (2026-12-24, v0.6.1 + unreleased), plus the
user's live-run findings in `~/refactory-briefs/`. Paths are relative to the repo root unless they
start with `~`. Read-only survey: nothing was run.

## TL;DR

- **What it is.** Refactory v2 is a Python *mode language* for agent harnesses, plus an outer loop
  that improves them.
  - A mode is a class. Its `declare()` (knobs) and `build()` (a graph of
    `op`/`agent`/`gate`/`fork`/`join`/`data` nodes) are the harness's only source of truth. The
    graph is compiled output.
  - It runs on a debug Python *walker*, or is lowered to an IR and run on **DSH** (DeepSeek's
    Node agent harness, built from Cordis plugins). There, a TypeScript **workflow spine** owns
    the cursor and gates, and one **CEO** agent session drives it with `wf_*` tools.
  - The outer loop is PyTorch-shaped (Mode = `nn.Module`, Knob = Parameter, Evaluator = loss). It
    searches the graph *as data* and writes the winner back as the smallest code diff.
- **The shipped product is a fixed pipeline of specialists, not a swarm.**
  - Design mode has about 50 nodes, 12 of them agents: sizer, explorer, research director,
    perspectives, strategy, design, reloop classifier, corrections, builder, code reviewer, QA
    director, overwatch judge.
  - Python gates plus one human gate decide routing. At most about 3 agents run at once.
- **Since v1 the trend has been *less* fan-out.**
  - v1's design-v2 Directors spawned N/M/K parallel agents. v2 cut that back for cost and noise:
    the research director stopped spawning subagents (#879), a review round went from 7 agent
    calls to 3, and the verifier was dropped (0 unique catches in 51 runs).
  - The bill moved to single long sessions. The research director alone burns about 17M tokens
    per run on a big repo: about 100 turns, 270k peak context, 97% cache reads. Cost grows with
    the square of the turn count.
- **Concurrency today is small and capped.**
  - Outer loop: 4 candidates in parallel (threads); model proposals are *sequential*.
  - Spine: 6 fork peers at once (`maxConcurrentNodes`); 64 items per data node; one active data
    pass per run.
  - DSH: 8 subagents per tree, rejected (not queued) beyond that.
  - Each agent is its own `python worker_node` → `dsh --profile headless` process tree.
- **Swarm seams.** The natural plug-in point is the outer loop: `Package.strategies` /
  `Package.optimizers` together with `Run.evaluate_many`, `ValidationGate`, `FinalEvaluation`,
  budgets, the strategy trace, and the `islands`/`map_elites`/`pareto` pickers.
  - Islands has **no migration**: it is a hash partition of one pool.
  - Inside a harness, the `data` node is the only scalable fan-out.
  - V16 (disjoint fork branches, no shared facts) rules out a shared blackboard.
  - An unused, uncapped "director expansion" (`wf_expand`) survives in the spine from v1.
- **What breaks at 100–10,000 agents:**
  - the single owner, CEO turn and Node event loop (synchronous `spawnSync` budget checks, and
    checkpoint re-hashing at every item);
  - per-node sessions whose context keeps growing;
  - file-based state (`events.jsonl` with unlocked appends, flock'd budget JSON, `facts.json`,
    `journal.jsonl`);
  - per-worker polling at 10 Hz, plus a `ps -A` every 2 s;
  - one process tree and session store per agent;
  - one worktree or clone per writer;
  - gates that route on a single verdict;
  - small val splits with strict-improvement selection;
  - human approval gates.

---

## 1. What it is, and what changed from v1

Refactory ("refactory-dsh", v0.6.1, about 17k commits since 2026-06-10) calls itself "a language
for building agent harnesses, and an outer loop that improves them" (`README.md:5`).
- A **package** holds **modes**. A mode declares typed, bounded, optionally frozen **knobs**
  (`declare()`) and returns a `Graph` from a pure `build()`.
- A **Task** supplies items, splits and a scorer. A `data` node runs a subgraph once per item.
- `default_pack` ships three meta-modes (`docs/architecture.md:643-657`):
  - **design** builds software on a branch and opens a PR;
  - **create** writes a new harness package from a sentence;
  - **edit** revises one.
- **`refactory optimize`** proposes typed edits to a *scored* mode, validates each before it
  costs anything, and selects on train/val. It audits the winner on test, and `refactory adopt`
  writes it back as code.

**Core idea.** "A harness's code is its only source of truth" (`AGENTS.md:6-12`).
- `build()` must be pure, so `build() → state → build()` is an identity.
- `score()` and `invariants()` are methods outside the state, so no proposal can reach them
  (`docs/contributing.md:116-131`).
- Every change is a code change, including create/edit operators and setting changes. Never edit
  a state dict or a graph.
- The rule moved twice. From 2026-12-03 to 12-08 every search edit was a code patch; that was
  dropped because the loop then depended on patching arbitrary author code and on keeping two
  planners in agreement.
- The current form is **"search on graph data, write the winner back as code"**
  (`docs/code-edits.md:1-80`, `refactory_dsh/writeback.py`):
  - candidates are states, edited with `nn.edits.apply`;
  - adopt diffs the seed state against the winner state and patches a copy of `mode.py`. Tier 1
    edits a line in place, tier 2 adds a statement, and a flattened render is the fallback;
  - adopt verifies the result round-trips to the winner state.

**v1 → v2.** v1 is re:factory / remote-factory (`v1/`, restored in #1041, not imported).

| | v1 | v2 |
|---|---|---|
| Who decides | A Claude Code **CEO** follows a SKILL.md and spawns specialists (Researcher, Strategist, Builder, Reviewer/Health, Adversarial Tester, Evaluator, Archivist, Failure Analyst), each a `claude -p` subprocess (`v1/factory/runners/claude.py:180-199`) | The **graph** decides. The spine owns cursor, gates and recovery. The CEO's coding tools are denied (`docs/concepts.md:61-72`, `docs/ceo-guide.md`) |
| Runtime | Async Python `WorkflowExecutor` | DSH (Node/Cordis). The walker is kept for debugging, with parity tests |
| IR | 10+ node types (`SubgraphForkNode`, `SelectionNode`, `LLMNode`…) | A 6-type subset copied from v1 at `e7eb24906a` (`docs/archive/strategy-v1-v2-reconciliation.md:9-21`) |
| Outer loop | MAP-Elites "evolutionary swarm": `SwarmConfig` with population 4, tournament 3, `designer_count` 2, axes depth/fork_degree/agent_count/gate_count (`v1/factory/outer_loop/models.py:84-117`). Candidates were evaluated serially in practice | `state_dict` search, validator, edit algebra, pluggable strategies and pickers, concurrent evaluation |
| Fan-out | design-v2 Directors spawned N(3-7)/M(2-5)/K(2-5) parallel agents (`v1/README.md:97-114`). `SubgraphForkNode` ran hypotheses in parallel worktrees | Mostly sequential specialists |
| Backends | Claude Code | DSH (any pi-ai provider), Codex, Claude Code, OpenShell (experimental) |

**Why it looks like this** (`docs/architecture.md:1129-1175`): each feature answers a failure.
Initial populations drowned knob edits (so `init` sweeps). The optimizer was blind to what the
run learned (so there is an explicit "gradient"). Some knobs were never consumed (V7). Repair
passes hid broken mutations (the validator refuses, never repairs). Failed runs were counted as
wins.

## 2. Building blocks

**State and nodes.** State is `{version, graph, knobs, ports, memory}`, serialized canonically
(`docs/architecture.md:60-78`). The node kinds (`docs/concepts.md:48-58`):
- `op`: a Python callable. A *code* op is ≤ 4096 bytes in a restricted sandbox.
- `agent`: a tool-using model session with templates, `tool_policy` (`none`/`refused`/tools),
  `workspace` (`scratch`/`clone`), `timeout_s` and `retry`. Its system prompt is automatically a
  searchable knob, `<id>__system_prompt`.
- `gate`: the evaluator is `fn`, code/verdict, `agent` (the CEO picks the label) or `user` (the
  model's verdict is ignored). Gates carry `max_iterations` and `on_exhausted`.
- `fork`/`join`: parallel branches.
- `data`: a subgraph per Task item, with `parallelism` up to `MAX_PARALLELISM = 64`
  (`nn/graph.py:406`).

**Edges and validation.**
- A non-gate node has at most one out-edge. A gate has two or more labelled edges (`proceed`,
  `reloop`, custom).
- The **validator** (`nn/validate.py`, V0–V21 plus mode `I:` invariants) runs before any budget is
  spent and refuses rather than repairs (`docs/architecture.md:80-121`).
- Rules that matter for swarms:
  - **V10**: every cycle passes a gate that owns its retry budget.
  - **V12/V13**: no data node inside a fork.
  - **V16**: fork branches are disjoint, share no facts or files, and reloop only inside
    themselves.
  - **V17**: grader-derived data stays on the grader side.

**Edit algebra** (`nn/edits.py`, `nn/core_ops/`).
- 15 ops: 7 primitives plus macros such as `insert_*`, `wrap`, `bypass`, `duplicate`, `split`,
  `reorder`, `loop` and `parallel`.
- Presets: `broad`, `conservative`, `knob_only`.
- 12 core operators are shown to the proposer: `insert`, `remove`, `parallelize`, `serialize`,
  `branch`, `rewire`, `loop`, `route`, `split`, `merge`, `fallback`, `map`
  (`core_ops/_common.py:61`).
- Caps: `MAX_BRANCHES = 8`, `MAX_ROUTES = 6`, and a map of 4 elements by default, at most 8
  (`:74-110`).
- A proposal may combine up to 4 edits. `refactory graph-op` applies one operator as a code change.

**Judges and gates in authoring modes.** "The reviews report; judges decide"
(`docs/hardening.md:1261-1300`, `refactory_dsh/judges.py`).
- A judge is an agent that writes JSON, and a Python gate reads that JSON. This replaced prose
  `BLOCKING` parsing, which wasted whole 3-hour rounds.
- Today there is **one judge** (`overwatch`) over two reviewers plus the binding check.
- Every finding id (`R1`, `Q1`…) must be accounted for. A missing one triggers a judge-only
  reread (`docs/hardening.md:3842-3888`).
- Later rounds use a *delta* judge prompt, under half the size of the full one.
- Repair continues only while at least one open finding id closes (`CHANGELOG.md:100,155`). Small
  fixes resume the builder's session ("fix tier", `docs/hardening.md:3798-3840`).

**Create / edit / design** share two pieces:
- A **front end** (`refactory_dsh/front_end.py:112-248`): research → (perspectives) → strategy →
  design → claims check → design review → **human gate**.
- A **build loop** (`refactory_dsh/build_loop.py:848-1213`): emit → materialise → self-check →
  fork{code_reviewer ∥ qa_director ∥ check} → gate_check → synthesize → correction audit →
  judge → deliver.

Where each delivers:
- **Design** delivers a branch or PR from a worktree.
- **Create** and **edit** build in a per-run scratch repo, then install atomically into
  `.factory/packages/`.
- Both authoring modes are **unscored** on purpose, so the outer loop refuses them
  (`docs/architecture.md:849-855`).

**Outer loop.**
- **Three registered seams** (`docs/architecture.md:177-215`, `refactory_dsh/outerloop.py:1-30`):
  - `Optimizer` proposes and cannot run anything.
  - `OuterLoop` owns control flow. It overrides `select_parents`, `propose`, `batch_size`,
    `accepts`, `update`, `should_stop` and `on_epoch_end`; `run()` is
    `init → strategy → report` (`outerloop.py:817-1040`).
  - `Evaluator`: `walker` in-process, or `dsh`, which boots one process per candidate with
    `dsh_timeout_s` 900.
- **Loop steps**, named like training: `init, forward` (the only step that spends budget),
  `loss_step, backward, optimizer_step, step, scheduler, report`. The loop is itself a searchable
  mode, `loop_mode/loop` (`docs/architecture.md:297-327,617-641`).
- **`Run`**, the harness a strategy writes against (`outerloop.py:108-815`):
  - `attempt`: apply and validate, microseconds, no budget.
  - `evaluate` / `evaluate_many`: a thread pool. The batch's budget is reserved atomically, and
    each request is a candidate × part × items × seed (`:290-575`).
  - `part_item_scores`: per-item val scores keyed by an HMAC of the item id.
  - Budget readers: `budget_left`, `rollouts_left`.
  - Persistence: `keep`, `save_strategy_state`.
- **Parent pickers** (`optim/policies.py`), which can be paired with any proposer through
  `optim/compose.PickedParent`:
  - `archive` (SRF scs);
  - `evolutionary` (evox, a tournament);
  - **`islands`** (openevolve): round-robin over `sha256(id) % 3` islands. "Lineages never
    cross"; there is no migration (`:216-260`);
  - `hill_climb` (karpathy);
  - `map_elites`: one champion per `pipeline_shape` niche;
  - `pareto`: GEPA's per-item frontier.
- **Proposers.** `random` and `autoresearch`, the model proposer.
  - The request carries every train trace in full, a ledger of every change so far, and a
    memory note, sized to the model's window and at most 400k characters
    (`docs/outer-loop.md:800-1400`, `CHANGELOG.md:148`).
  - `--batch-size N` makes **N sequential calls** (`docs/outer-loop.md:1150-1173`).
- **Strategies** (`refactory_dsh/strategies.py`), 12 of SRF's 13 modes ported
  (`docs/architecture.md:265-295`):
  - `default`, `best_of_n`;
  - `reflective` (SRF gepa);
  - `reflective_sampler` (ShinkaEvolve);
  - `adaptive_meta` (AdaEvolve);
  - `tree_search` (AIDE);
  - `staged_curriculum` (AI-Scientist v2);
  - `research_then_optimize` (autoresearch);
  - `autoscientists`: fork N = 3 then a knob merge (`:736-800`);
  - from packages: **GEPA** (a faithful port of gepa 0.1.4) and **SkillOpt** (microsoft/SkillOpt).
- **Selection** (`docs/outer-loop.md:38-80`):
  - `checkpoint`;
  - `single`;
  - `pool` (the top 8 by val);
  - `paired`: McNemar or sign-flip with Holm-Bonferroni at α 0.10. It needs about an 18% swing
    on 17 items.
- **`ValidationGate`** accepts only a *strictly* higher val score, and caches val by candidate id.
  **`FinalEvaluation`** scores seed, best and final on test, concurrently.
- **Overfit guard.** Refuse when (winner val − test) − max(seed gap, 0) > 0.15
  (`loop/config.py:66`). The **integrity judge** spends one model call per proposal on "would
  this help if the data or grader were built differently?"
- **Budgets.** One flock-protected ledger, `.refactory/resource-usage.json`, checked at usage
  boundaries (an in-flight request can overshoot), with a validation reserve held back
  (`budgets.py`, `docs/budget-strategy.md`).
- **Trace and durability.** `strategy_trace.py` writes replayable JSONL of decisions and model
  calls. A run is a directory, and `journal.jsonl` is "the only durable state", replayed on
  resume (`docs/contributing.md:164-176`).
- **Rule for new methods** (`docs/methods.md`, `AGENTS.md:19-27`): compose the core blocks and
  register them through `Package.optimizers`/`strategies`. A duplicated helper is a review
  finding. A faithful port pins its decision trace with a fixed-seed test.
- **Measured** (README, DeepSeek v4-pro): circle packing 0.96 → 2.6175 (99.3% of the best known)
  in 17 evaluations; Banking77 held-out test 75–78% → 84–84.6%.

## 3. The runtime

**DSH** is DeepSeek's open agent harness (`@deepseek-ai/dsh` 0.2.2-rc.5,
`github.com/deepseek-ai/deepseek-harness`). It is composed entirely from **Cordis** plugins:
- append-only sessions, tools, agents, sandbox, approvals;
- model adapters through pi-ai: DeepSeek, Anthropic, OpenAI, Vertex, compatible endpoints;
- subagents. `spawn` and `fork` run in-process, capped by **`maxActiveSubagents` = 8 per tree,
  which rejects rather than queues**.

A run is a profile (`headless`, `graph`, the GUI's `ceo` preset) plus `cordis.patch.yml` rows
plus `--patch` overlays. Refactory adds `packages/`:
- `workflow/workflow-spine`: the cursor, gates and `wf_*` tools (`src/spine.ts`, `src/index.ts`,
  `src/execute.ts`);
- `bundle/graph`: the CLI graph runner;
- `bundle/refactory*`, `client/ui-refactory`: the GUI;
- `refactory/tool-refactory`, `refactory-console`: the CEO's help and docs tool.

Three pnpm patches remain: the Claude Code and Codex subagents, and pi-ai for Claude on Vertex.

**How `refactory run … --mode design` executes.**
1. The Python driver (`interactive.prepare`) creates the run directory and writes
   `run-config.json`. It lowers the mode (`lowering.py` → `ir.py`) to `<mode>.graph.json`, plus a
   declarations file, because the IR has no field for facts.
2. The driver starts DSH on the `graph` profile (`packages/bundle/graph/cordis.patch.yml`:
   `maxConcurrentNodes: 6`, `commandTimeoutMs: 3600000`). stdin is inherited for gate answers.
   stdout is redirected to `run-summary.json` (`interactive.py:626-639`).
3. The **graph runner** (`packages/bundle/graph/src/index.ts`) "boots one CEO Agent over the spine,
   drives it to quiescence". If the graph is `automatic` and no chat is wanted, it calls
   `configured.advance()` with **no CEO and no model calls** (`:413-454`). Automatic means every
   node is a command or a dispatched agent, and there is at most one fork and one join
   (`workflow-spine/src/index.ts:2575-2594`). Design has user gates and several forks, so it
   gets a CEO.
4. **The whole run is one CEO turn.**
   - On the CLI, one `wf_next` call **drains every automatic node** and returns only at a node
     that needs the model or a person, a failure, a pause or `done`. In run B it blocked about
     35 minutes, through research.
   - The GUI (`interactiveOpen`) runs one dispatch boundary per call
     (`workflow-spine/src/index.ts:1836-1870`, `drain` at `:1866-2318`).
   - `wf_verdict` routes a gate. On a `user` gate it asks a person (terminal, panel or `steer`)
     and blocks; one question can be pending per run.
   - `wf_edit` and `wf_redo` retry a node with an amended prompt. `wf_steer` relays a note.
   - `wf_expand` adds N agent children from a director's output, with **no cap on N**
     (`spine.ts:1478-1540`). It is inherited from v1, and refactory's lowering never emits it.
   - The CEO loses `bash`/`write`/`edit`/`web` (`ceoDeny`). Its subagents are held to
     `subagentAllow`.
5. **On the default route, each agent node is a separate process tree, not a CEO subagent.**
   - `workers.lower_workflow` writes a spec to `.refactory/worker-specs/` and sets
     `dispatch_command = python -m refactory_dsh.worker_node <spec>`
     (`refactory_dsh/workers.py:911-1080`). The spine runs that as a deterministic command
     (`spine.ts:783-787`).
   - `worker_node.execute` renders the prompt, applies run confinement and the delivery bracket,
     then launches `dsh --profile headless --patch … --json [--session-id]`: a full Cordis boot
     with its own session store, `.refactory/workers/<id>.dsh/`, and a receipt.
   - Resume copies the whole session store. Codex and Claude Code run through
     `worker_bridge.mjs` and the SDKs.
   - Without a worker route, agents fall back to CEO subagents: no workspace, no per-node model,
     `timeout_s` not enforced.
   - Ops run as `python -m refactory_dsh.run`. Data passes run as `python -m refactory_dsh.items
     list|prepare|begin|end|finish` (`items.py:1-33`).

**Run state** (files, written by one owner process held by `invocation.lock` and
`supervisor.lock`). At the run root:
- `facts.json`: one flat namespace, flock'd, with a copy per pass;
- `intent-ledger.md`.

Under `.refactory/`:
- `events.jsonl`: unlocked O_APPEND. It holds spine `graph_state` records (with embedded
  `item_records`), warnings, controls, and one `usage` line **per model request** with a
  cumulative `tokens` and a per-call `tokens_delta`;
- `spine-checkpoint.json` and `spine-status.json`: graph, cursor, `running_nodes`, file
  fingerprints, `owner_pid`. They are rewritten, and every declared path is re-hashed, at each
  status record, including every item begin and end;
- `workers/*`: receipts, patches, activity files, session stores;
- `resource-usage.json`: the budget ledger;
- `agent-delivery/<id>/`: exact prompts;
- `graph-controls/`.

A detached supervisor respawns the owner up to 3 times.

**Steering and control.**
- `refactory steer --note … --kind info|correction|constraint` appends to the ledger.
  `steering.for_run` folds the ledger into **every** agent prompt *at dispatch*
  (`docs/architecture.md:939-967`, `agent_delivery.py:712-720`), so a node already running never
  sees a new note.
- Free-text `steer` goes through one tool-less model call (`reply.py`).
- `--verdict gate=proceed [--note]` answers a gate. The answer is bound to a hash of the gate's
  inputs and used once. A note given with `proceed` becomes a correction.
- Graph controls (pause/resume/stop/skip/rerun) apply at boundaries. **A concurrent data pass is
  one boundary** (`docs/live-control.md:249-300`).

**Worktrees and sandboxing.**
- **Design** works in `~/.refactory/worktrees/…` on branch `refactory/run-<id>`, with isolated
  hooks. It adds a base-check worktree, a check copy, and a `git clone --shared` workspace per
  node. Idle worktrees go after 24 h and branches after 14 days (`docs/models.md:150,193`).
- **Create** uses a scratch repo per run.
- **The shield** (`run_shield.sh`, `run_confine.py`): every agent shell command and all
  model-written code run under bubblewrap or Landlock (Linux), with per-command namespaces and
  `pasta` for network, or under Seatbelt (macOS: writes and network only, no credential cover
  yet). Key paths read empty, credential variables are dropped, writes are confined to the run,
  and the network is off unless declared. Confined item passes get cold caches.
- Workers default to `--permission-mode skip`.

**Models.** Any pi-ai provider: the README uses DeepSeek V4-pro / V4.1-Flash, and the user's
runs use `google-vertex/claude-opus-5-5`. `refactory.workers.json` sets routing, where node
routes beat role routes, which beat the run route. Backends are `dsh`, `codex`, `claude_code`
and `openshell`. Limits: a completion 1800 s, inactivity 600 s, a 4 h backstop.

**Concurrency today.**

| Where | Mechanism | Cap |
|---|---|---|
| Outer loop: candidates | `evaluate_many` thread pool | `max_concurrent_evaluations = 4` (`loop/config.py:473`) |
| Outer loop: items | Shared queue, longest-first. Walker: AIMD `AdaptiveGate` on 429/529 and latency. Spine: fixed file-slot semaphore (`.refactory/item-slots`), no AIMD | `max_items_in_flight` = max data-node parallelism |
| Outer loop: proposals | Model proposer | **Sequential** |
| Run: fork peers | `Promise.all` per boundary | `maxConcurrentNodes = 6` (walker `MAX_WORKERS = 6`, `nn/fork.py:20`); uncapped inside a concurrent item |
| Run: data items | In-flight counter | `parallelism` ≤ 64; **one active pass per spine** (`spine.ts:1048`) |
| Run: CEO subagents | DSH | 8 per tree, rejected beyond that |
| Design in practice | 1-branch forks (sizer, explorer), 3-branch review fork | **About 3 agents at once.** Research and design are single sessions |

**Scaling costs the code already shows:**
- A process tree per agent: bash → Python `worker_node` → Node `dsh` (→ Claude Code CLI), plus 2–6
  Python launches per item. That is 30–50 ms per exec on macOS (`spawn_count.py:1-10`) before
  interpreter boot.
- Per-agent polling: each worker loop wakes at 10 Hz and takes two flocks on the shared budget
  JSON (`model.py:2276-2310`, `budgets.py:182-195`). It also runs `ps -A` every 2 s
  (`model.py:163-195`). The system-wide cost is about O(N²).
- The spine's single Node event loop blocks on `spawnSync` budget checks before and after every
  command (`execute.ts:58-71`), and on checkpoint hashing.
- A shared DSH session store once reached 52k sessions and 3.7 GB per helper. Stores are now one
  per process (`docs/models.md:308-327`).

## 4. Predefined roles, and who decides what runs next

The design mode graph (`refactory_dsh/design.py:413-790`, `front_end.py`, `build_loop.py`). An
asterisk marks an agent node.

1. **Entry.** `prepare` → `route_refine_design` (a gate: a refine skips straight to `design`).
2. **Code map.** `build_code_graph` (a detached graphify build) → `await_code_graph` → fork
   **`explore_code`*** (optional, read-only, 600 s) → `record_graph_context`.
3. **Sizing.** `clear_sizing` → fork **`size_change`*** (optional, read-only, no subagents) →
   `presize_scale`.
4. **Research.**
   - `prepare_research` → **`research_director`***. It writes `research/*.md`,
     `research-plan.json` and the pitfalls.
   - `record_findings` → `gate_research` → `record_pitfalls` → `gate_pitfalls` →
     `classify_scale` → `widen_research` (reloop once at full scope) → `route_strategy`
     (`scoped` | `proceed`).
5. **Strategy.** **`write_perspectives`*** (2–5 perspectives, written directly) →
   `record_perspectives` → **`synthesize_strategy`***.
6. **Design.** **`design`*** (writes `design.md`, 30–65 KB in the user's runs, and can probe the
   code with `--command`) → `check_design_claims` (an op that verifies file:line quotes) →
   `gate_design_review`.
7. **Human approval.**
   - **`gate_strategy`** is a *user* gate, and it comes after design.
   - On reloop: **`classify_reloop`*** (no tools) → `scope_reloop` (document | approach |
     research).
8. **Corrections.** `pick_corrections` → **`apply_corrections`*** → `show_corrections`.
9. **Build.** **`emit`*** (the builder, in a clone of the last attempt) → `materialise` →
   `prepare_check` (self-check and fix-ups).
10. **Review.** `fork_qa` {**`code_reviewer`***, **`qa_director`***, `check`} → `join_qa` →
    `gate_check`.
11. **Judge.** `synthesize_qa` → `audit_corrections` → **`overwatch`*** → `read_overwatch` →
    `gate_judges`.
12. **Deliver.** `report` → `deliver` → `delivery_gate` → `done`.

"Build" in the brief is `emit`, and "QA" is `qa_director`. Create and edit reuse this front end
and build loop. Create adds a strategy review, package checks (smoke, adversarial, platform
cases, input probe, reach scan) and an install.

**Who decides what runs next:**
- **Edges and gates.** Gates are Python functions over facts and JSON verdicts, plus one person.
  The spine owns the cursor.
- **The CEO** only advances, retries with amended prompts, relays notes, and calls `wf_verdict`.
  It may not invent a user verdict or skip a check (`docs/ceo-guide.md`).
- **Scale** decides which nodes exist on the path. It is deterministic, from the sizer's and the
  research director's cited footprints, never from the brief: "scoped" means at most 2 existing
  functions, nothing new, and no shared engine changed. Scoped runs skip perspectives. The rule
  was added after 39 of 40 runs were misclassed scoped (`docs/hardening.md:3176-3206`).

**Agents now rarely delegate.** Only the strategy director's role text still says "Spawn one
subagent per perspective" (`design.py:238-250`; create's merged plan). #879 (2026-12-07, a
304-file PR with no reviews) changed the research director's text:
- from "Spawn one subagent per question";
- to "Answer each question yourself by reading the code" (`design.py:230`).

The same PR folded `pitfalls_researcher` into the research director.

## 5. Evidence: what works and what doesn't

**From the user's live runs.** Runs A, B and C, 2026-12-24, `claude-opus-5-5`
(`~/refactory-briefs/refactory-findings.md`).

**Token cost sits in single long sessions.** At strategy → design, about 25 minutes in:

| Run | Total | research_director | Peak context | Cache reads |
|---|---|---|---|---|
| A | 25.5M | 17.2M (102 calls) | 275k | 96% |
| B | 25.3M | 17.0M (97 calls) | 269k | 96% |
| C (empty repo) | 3.9M | 1.6M (28 calls) | 92k | 87% |

- Big-repo research costs 11× empty-repo research. Useful output was about 80k tokens.
- `design` costs another 5–9M tokens, before any code exists. A's sizer used 1.75M.
- The user's own proposed levers: compaction or a turn cap; **fan out to sub-agents that return
  summaries**; lean on `graph-context.md`; size research by the sizer's verdict.

**Gates.**
- The strategy gate comes after design, which confuses watchers.
- Live gates were invisible because DSH stdout goes to a file (`interactive.py:638-639`). This is
  a regression from #879.
- `proceed` plus a correction note is far cheaper than `reloop`, which re-runs design at 4–9M
  tokens.

**Steering works but is coarse.**
- Constraints reached later nodes; one became its own perspective.
- Notes sent mid-node were missed.
- A synthesizer "over-read the brief" and overrode a correct pitfall. Caught at the gate.
- **Cross-run conflicts are invisible to every run.** A's shield denies localhost, which C's proxy
  needs. Only a human reading both strategies caught it.
- Research found real issues: a stale AGENTS.md rule, a key leak, check blind spots.

**Ops.** Ctrl-C leaves an orphan graphify process. Parallel runs can collide on the default
workdir, which is derived from the mode name. 23 shield tests fail on macOS.

**From the docs and CHANGELOG.**
- **Homogeneous fan-out did not pay for itself** (`docs/hardening.md:3719-3888`):
  - the verifier: 20 dismissed findings, 0 unique catches in 51 runs;
  - the early asks judge: nothing found in 15 runs;
  - the health checker duplicated the code reviewer;
  - the coverage re-run cost 7–14 minutes per round and yielded only advisories;
  - the response: 7 → 3 agent calls per round and one judge.
- **Full re-rounds were the time sink.** 20–45 minutes per small fix, hence session resume and
  the fix tier.
- **Design was slow.** 81–87 minutes against a target of 35–40, hence "one design pass"
  (`docs/hardening.md:3493-3510`).
- **Misclassified scale is expensive.** One structural run failed to converge at about $765.
- **Outer loop.**
  - Results depend on the proposer model.
  - With 4 val items one item is 25 points.
  - The overfit guard caught a 0.75 → 1.0 val "win" that scored 0.75 on test (README §4).
  - Small-context proposers were silently truncated until requests were sized.
- **Known gaps** (`docs/known-gaps.md`):
  - no macOS credential shield;
  - optimize and adopt run model-written code outside the wall;
  - **a model-built package can write into other runs' worktrees**;
  - chains and edit are previews;
  - DSH has no stable release.

## 6. Swarm seams

### 6.1 Where a swarm plugs in

| Seam | Fit | Reuse | Missing |
|---|---|---|---|
| **A. Outer-loop method** (`Package.strategies`/`optimizers`): homogeneous proposer-agents over *harness variants*; islands with migration; global/local two-level | **Best fit.** It was built for populations (#32 handed the evaluated population to proposers) | `Run.attempt` (free validation), `evaluate_many` (atomic budget, shared item queue, AIMD), `ValidationGate`, `FinalEvaluation`, `part_item_scores` (frontiers, novelty), `pipeline_shape` niches, `TraceRecorder`, journal and resume, integrity judge, write-back | Migration between islands; parallel proposal calls; per-island incumbents (one gate incumbent per run); family-wise error control at scale; structural crossover (only autoscientists' knob merge and GEPA's merge exist) |
| **B. In-harness node/operator**: N homogeneous workers + aggregator | Partial. `data` passes are the only scalable fan-out (≤ 64, one pass at a time) | Per-item isolation, retry and "missing" semantics; JSON judges; code/verdict gates for aggregation; `state.memory` namespaces (run/project/global, `memory.py`) as a possible blackboard; the dormant `wf_expand` | V16 forbids shared facts or files; caps of 8 branches, map ≤ 8, peers ≤ 6; no vote or quorum gate; a new IR type needs lowering, spine and parity work ("do not add a second runtime") |
| **C. Runtime**: many workers pulling from a queue instead of one CEO cursor | Against the grain | Receipts, per-process stores, `node_retry`, AIMD, budget ledger, supervisor, ledger, boundary controls | A distributed cursor and state store; cheap worker start; no per-agent polling; DSH stability |

Suggested order: **A** first, a swarm as an outer-loop method; then **B**, a data-node-style
fan-out with summary returns, to remove the research director's quadratic single session. Do
**C** only if the first two show it is needed.

### 6.2 Reuse as-is

- **Registration and pickers.** `Package.optimizers`/`strategies` need no core edit; runs record
  the package version, and resume refuses a mismatch. The picker contract
  `ParentSelector.select(ctx, n, parents)` receives `val_scores`/`val_item_scores`
  (`docs/methods.md:30-45`).
- **Scheduling.** `evaluate_many` + `max_items_in_flight` + `AdaptiveGate` is close to the
  rate-limit-aware scheduler a swarm needs (AIMD would have to move to the spine path).
- **Two-level selection.** `ValidationGate` and `FinalEvaluation` serve as the *global* level;
  `train_minibatch`/`EvalRequest.items` give cheap *local* signals.
- **Routing and durability.** `node_routes`/`role_routes` allow cheap members with strong
  judges. The trace and journal give replay and resume.

### 6.3 What breaks at 100–10,000 agents

1. **Single owner, CEO turn and event loop.** One CEO turn walks one cursor. Dispatch is
   serialized by synchronous `spawnSync` budget checks and checkpoint hashing. Controls and
   steering apply only at boundaries.
2. **Growing per-node context.** The research director's cost already grows with the square of
   its turns. Proposer requests carry every train trace. Delta prompts and resume are ad hoc.
3. **File state.**
   - `events.jsonl` gets a line per model request from every worker, plus `graph_state` records
     that embed `item_records`: O(items²) for sequential passes.
   - The flock'd `resource-usage.json` is polled at 10 Hz by every worker.
   - `facts.json` is one flat namespace.
   - `journal.jsonl` is replayed on resume.
4. **Processes and polling.** One Node DSH boot per agent, Python wrappers per op and item, and a
   `ps -A` every 2 s per worker: about O(N²).
5. **Disk.** Per agent: a receipt, patch, session store (copied on resume), transcript and cold
   caches. Per writer: a worktree or clone. Cross-run writes are a known gap.
6. **Gates.** A gate routes on one verdict, and reloop budgets are per cycle (V10). There is no
   vote, quorum or ranking primitive. "One judge" was chosen because parallel homogeneous
   reviewers were redundant.
7. **Eval noise.** Every candidate is a full harness run on train plus val. Val sets are 4–17
   items and acceptance is strict improvement, so false keeps grow with population size; the
   0.15 overfit guard trips. A swarm needs larger or rotating val sets, sequential tests, and an
   error budget.
8. **Budgets.** The token cap is checked after usage, so N in-flight requests can overshoot by N.
   External workers refuse token-capped launches.
9. **People.** `gate_strategy` needs a person (or `--approve`, or a delegation). Cross-run
   conflicts need a global view that no run has.
10. **DSH.** It is an rc. Subagent admission rejects rather than queues. Delegation is
    background-only since 0.2.2.

### 6.4 Open questions

- Swarm over what? Harness variants (outer loop), work items (inner fan-out), or both (local
  islands breeding variants, global selection on val)?
- What replaces the strict `ValidationGate` when thousands of candidates share a small val set?
- How do members share knowledge without breaking V16? Declared `memory` namespaces, or summaries
  through joins?
- How do homogeneous members avoid the redundancy that killed the verifier and the parallel
  reviewers? Diversity by seed, prompt, or `pipeline_shape` niche?
- Does a swarm run need a CEO at all, given the spine's automatic, CEO-less path?
