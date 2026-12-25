# 01 — re:factory v1 ("remote-factory"): dossier for the swarm redesign

Source: `github.com/boston-harness-group/remote-factory` at `3a74443e` (2026-09-28, 1,308 commits, Apr–Sep 2026), plus four idea notes in the Obsidian vault (Outer Loop, Design Mode v2, re:factory Overwatch, Factory Ledger). All paths below are repo-relative unless they start with `~`. Read-only survey: no code was run apart from read-only `git show` / `gh issue view` and a small aggregation script over the `benchmark-data` branch.

**Warning about docs drift.** `docs/architecture.md`, `docs/self-improvement.md`, `factory/workflow/README.md` and parts of `ceo.md` still describe the Improve/Research/Meta modes and the 7-role Reviewer/Evaluator roster. Seventeen workflow modes, including `improve`, `research`, `meta`, `parallel_improve` and `evolve`, were **deleted on 2026-08-24** (commit `17fd85be`, PR #1346/#1376). Only `design`, `create` and `spec-generate` remain as built-in modes, plus the contributed workflows (`definitions.py:1361-1409`). Where docs and code disagree, this dossier follows the code.

---

## TL;DR

- **What it is.** re:factory is a harness that runs Claude Code subprocesses through a fixed lifecycle: detect → research → plan → (user gate) → build → parallel QA → gate → archive. One Opus **CEO** process directs about 10 predefined specialist roles. Every mode is a typed Pydantic DAG (`AgentNode / FnNode / GateNode / ForkNode / JoinNode / SubgraphForkNode / SelectionNode / DataNode / LLMNode`). Above that sits an **outer loop**: a MAP-Elites search over those DAGs ("SwarmEngine"), which scores each candidate by running a full inner cycle on benchmark instances.
- **Agents never talk to each other. They hand off through files.** All coordination goes through fixed paths under `.factory/`: `strategy/current.md`, `reviews/<role>-latest.md`, `reviews/ceo-verdict-<role>.md`. Each node declares those paths in `reads`/`writes`, and a single CEO context reads each output and writes a PROCEED/REDIRECT/ABORT verdict. Control is centralized and mostly sequential.
- **Parallelism is shallow and bounded.** A fork of 3 researchers, a fork of 3 QA agents, and design-v2's "Directors" that choose N=3–7 researchers, M=2–5 strategists and K=2–5 adversarial testers and launch them with `&`/`wait` in a shell. Worktree fan-out with best-score selection exists in the executor (`SubgraphForkNode` + `SelectionNode`), but no registered workflow uses it since the August debloat.
- **The outer loop is implemented but small and sequential.**
  - Population defaults to 4 and tournament size to 3.
  - The 4D grid described in the docs is in practice a 9-tuple key that includes prompt/edge/param hash buckets.
  - There are 8 mutation operators with 70% reflection-guided selection, a novelty filter, a structural-hash fitness cache, plateau / diversity-collapse stopping, and a holdout audit only at the end.
  - **Islands, parallel evaluation, crossover and per-generation holdout are not implemented on `main`.** `evaluate_batch()` exists but nothing calls it.
- **The evidence is sobering.**
  - In the CI benchmark history (3,570 runs on fixed instances), the factory solver never clearly beat plain Claude Code. In June 2026 it cost **7–13× more** per instance ($9–11.50 vs $0.77–1.66) and ran 2–7× longer.
  - Both reach parity on reliability by August.
  - The outer loop's first real run (issue #1272): 5.5 h for 8 evaluations, and the seed already scored 1.0 on training. Holdout 0.485 vs train 0.785 (38% overfit gap). Designer variants scored 0. Topology-only mutation was "pruning, not improving".
  - The documented E2E finding is that **a single builder wins on parsimony and cost** for tasks it can solve.
- **For the swarm design.** The reusable parts are:
  - the typed graph IR with `reads`/`writes` contracts and artifact post-checks;
  - external, deterministic verifiers (pytest / Harbor / exit code);
  - worktree and container isolation;
  - structural hashing and novelty filtering;
  - the `Task` train/val split.

  The parts that break first at 100–10,000 agents are:
  - the single CEO context and its synchronous review gate;
  - fixed-name shared files and symlinked shared state;
  - git/PR as the merge point;
  - per-candidate evaluation costing minutes and dollars, cached as one noisy sample.

---

## 1. What the system is

re:factory turns "improve this software with LLM agents" into a measured, auditable process. Its own spec (SPEC.md:16-20) describes it as running "autonomous coding-agent subprocesses through a repeatable experiment lifecycle — hypothesize, implement, evaluate, keep-or-revert, archive". It does not train models. "Self-improvement" means evolving markdown playbooks and workflow-graph JSON. Its stated design philosophy (SPEC.md:49) shapes everything else: push every trust decision to a checkable artifact (exit code, score delta, `must_contain` string), and keep all state that matters in plain files under `.factory/` or `~/.factory/`, because agents are separate processes and in-memory state is lost when a subprocess exits.

**Layers and how they relate:**

| Layer | Where | Role |
|---|---|---|
| 1. CLI | `factory/cli/_main.py` (~60 `cmd_*` handlers) | Deterministic tools that make no judgments: state detection, eval, guards, `begin`/`finalize`, worktrees, registry, events. |
| 2. Workflow graph engine | `factory/workflow/` (`primitives.py`, `definitions.py`, `executor.py`, `skill_export.py`, `package.py`) | Every mode is a `Workflow` DAG. **One graph, two execution surfaces:** (a) headless `WorkflowExecutor`, an async graph walker (`executor.py:85`); (b) a `SKILL.md` prose playbook generated from the graph, which the interactive CEO reads and follows (`runner.py:227-236`). |
| 2b. Package layer | `factory/workflow/package.py` | `Package` with `Port`, `StateContract`, `OptKnob` (prompt/model/threshold/topology, optionally `expandable`) and `MemoryDeclaration` (kv/vector/graph/log). Composition operators: `Sequential/Parallel/Conditional/Loop`. These compile to flat `Workflow` IR with `knob_values/bounds/specs`. Registry and "Architect agent" phases are not started (docs/design/package-ecosystem.md:5-21). |
| 3. CEO agent | `factory/agents/prompts/ceo.md` (545 lines) + the mode's `SKILL.md` | A single Opus Claude Code session, timeout 3600s (`primitives.py:60`). It detects state, chooses the mode, spawns specialists via `factory agent <role>`, reviews every output, writes verdicts, and calls `begin`/`finalize`. It is forbidden to do specialist work (Sacred Rule 8) and the native `Agent` tool is disabled (`ceo.md:33-41`). |
| 4. Specialists | `factory/agents/prompts/*.md`, `agents.yml` | Each specialist is a fresh `claude` subprocess per invocation. Prompts are resolved three-tier (project → user → default) and an ACE playbook is appended (`runner.py:54`, SPEC.md:234). |
| Outer loop | `factory/outer_loop/` (`engine.py` "SwarmEngine") | Evolves the layer-2 DAGs themselves against benchmarks. Each candidate is registered as an ephemeral mode `evolve-gen{N}-{id8}` and run through `InnerLoop.step()` in a worktree. |
| Supervisor (partial) | `factory/refactory.py`, `prompts/refactory.md` | A persistent "re:factory" session above the CEO. It dispatches CEOs via `factory tmux`, manages compaction hooks, and curates playbooks. It is not in any graph. |

The layers relate as follows. CLI tools are the effectors. Graphs are the plans. The CEO is the interpreter in interactive mode; the executor is the interpreter in headless mode. The outer loop treats graphs as genomes, and the inner loop (one CEO or executor run) as the fitness function.

---

## 2. Agent roster and hand-offs

### 2.1 Core specialists (`AgentRole` enum, `primitives.py:27-37`; models and timeouts `primitives.py:50-63`)

| Role | Model / timeout | Does | Reads | Writes |
|---|---|---|---|---|
| **CEO** | opus / 3600s | Orchestrates, judges every gate, makes keep/revert decisions, manages GitHub issues and PRs. | Everything under `.factory/reviews`, `strategy`, diffs | `reviews/ceo-verdict-<role>.md`; `begin`/`finalize` → `experiments/NNN/`, `results.tsv` |
| **Researcher** | sonnet / 600s (has WebSearch/WebFetch) | Local study, graph exploration, web research. Checks `archive/sources/` before searching. | `strategy/study-combined.md`, `archive/` | `strategy/research-<id>.md` (post-check ≥50B) |
| **Strategist** | opus / 600s | Turns research into a phased plan, or into FEEC-ranked hypotheses. Must clear backlog items first. | `research-*.md`, `backlog.md` | `strategy/current.md` (must contain `### Phase 1`, `### Architecture`; `definitions.py:380-408`) |
| **Builder** | opus / 1200s (7200s in benchmarks) | Implements one phase or hypothesis on a worktree branch, then opens a draft PR. | `current.md`, `ceo-verdict-strategist.md`, GitHub issue | git commits, PR; stdout → `reviews/builder-latest.md` (post-check ≥500B and contains "commit") |
| **Health Checker** | opus / 600s | Runs evals and tests and reports the score delta. | `builder-latest.md`, `current.md` | `reviews/health-check.md` |
| **Code Reviewer** | opus / 900s | 7-category checklist: correctness, security, edges, tests, style, scope, guardrails. | same | `reviews/code-review.md` |
| **Adversarial Tester** | opus / 1800s | Runs the feature as a skeptical user and must show evidence. | same | `reviews/adversarial-qa.md` |
| **Archivist** | haiku / 300s, non-blocking | Writes archive markdown and JSON sidecars, runs `factory report-update`, MemPalace, Obsidian. | verdicts | `.factory/archive/**`, `performance_report.json` |
| **Refiner** | opus | Sorts post-cycle change requests into tiers T1/T2/T3. | — | scoping doc |
| **Failure Analyst** | opus | Root-causes run failures. Used in the deleted research mode and conceptually in the outer loop. | run artifacts | analysis |
| Others (`agents.yml`) | opus | `profiler` (user model), `spec_annotator`/`spec_patcher` (SPEC.md generation), `refactory` (supervisor). | | |

The Reviewer and Evaluator roles that docs still mention were merged into one QA agent (PR #625) and then split into the three parallel QA agents above (`definitions.py:173-234`).

### 2.2 design-v2 "Directors" (`factory/workflow/contributed/design_v2/workflow.py`)

Design-v2 is described as "inference-time scaling": parallel generation → synthesis → gate. Directors are `AgentNode`s with `role=CEO` (timeout 3600). Each director decides on a fan-out width, writes a JSON plan, then **itself** launches the workers using `factory agent <role> ... &` followed by `wait`, and then reviews their output.

- **Research Director** (`:127-144`, prompt `prompts.py:5-62`). Picks N=3–7 orthogonal directions with *tailored* prompts and writes `research-plan.json`. Spawns N researchers that write `research-<slug>.md`, then re-invokes any whose output is thin.
- **Strategy Director** (`:148-166`, `prompts.py:64-151`). Picks M=2–5 perspectives; one must be testing/verification with acceptance criteria. Extracts `intent_items` and checks that every one is covered. Spawns M strategists that write `strategy-<slug>.md`.
- **Synthesize Strategy** (Strategist) → `current.md` with an Intent Coverage table. **Design Doc** (Strategist) → a human-readable design doc that goes to a **user gate** (`:281-309`).
- **QA Director** (`:220-238`, `prompts.py:281+`). Picks K=2–5 adversarial approaches and runs them in parallel with the health checker and code reviewer. `synthesize_qa` (an FnNode) globs `adversarial-*-latest.md` and marks a finding HIGH confidence when two or more testers report it (`:242-262`).
- **Overwatch** (`:324-356`). A final audit of "completeness and honesty" against the user's stated intent, checking for evidence of each claim. It can RELOOP to the builder.
- **User Intent Ledger.** `.factory/strategy/user-intent.md` is an append-only record of every user ask and every piece of gate feedback.

**Swarm relevance.** The Directors are already a two-level hierarchy: a coordinator dynamically creates a homogeneous pool with tailored prompts and then aggregates. That is the closest existing analogue to a "local leader + workers" swarm cell. Width is still capped at 7 and is decided by an LLM.

### 2.3 Outer-loop agents (not graph nodes)

- `DesignerAgent` (`outer_loop/designer.py`). Designs minimal, thorough and custom workflows from scratch.
- `OuterLoopReflector` (`outer_loop/reflector.py:54-127`). Compares the top-K and bottom-K candidates by their `CycleRecord`s. Optionally calls an LLM. Emits typed mutation suggestions.
- `default_prompt_rewriter` (`mutations.py:605-645`, a one-turn Opus call).
- `default_knob_expander` (`mutations.py:765`, Opus). Proposes new knob values when the bounds are exhausted.

### 2.4 How hand-offs work

1. **Graph edges** set the order. A `GateNode` emits `PROCEED / RELOOP(target, max 3) / HALT`. An edge may carry a verdict label, or a gate's own named outcome (`primitives.py:306-330`).
2. **Files are the only data plane.** `reads`/`writes` are literal relative paths. The validator requires that every file a node reads was written by a predecessor (`workflow/README.md:33`). `post_checks` (`ArtifactCheck`: `must_exist`, `min_size`, `must_contain`) turn soft output requirements into hard node failures (SPEC.md:184).
3. **The CEO relays everything.** After every agent, the CEO reads `<role>-latest.md`, writes `ceo-verdict-<role>.md` with "Instructions for next step", and passes that text into the next agent's `--task` (`ceo.md:156-187`). There is no agent-to-agent messaging, blackboard or pub/sub. The only "message bus" is a user→CEO queue (`factory/messages.py`, ≤20 pending messages) that gets injected into the CEO's task each cycle.
4. **Telemetry.** `events.jsonl` receives `agent.started/completed/failed/timeout`, written by `invoke_agent`. The QA-execution precheck depends on those events (SPEC.md:317-320).

---

## 3. Control model

### 3.1 Who decides what runs next

- **Interactive (default):** the CEO LLM. It follows the generated `SKILL.md` step by step. The skill text says "Wait for the preceding agent to finish… Do NOT run agents in parallel across this gate" (`workflow-design-v2/SKILL.md`). Agent calls are **synchronous by mandate** (`ceo.md:73-137`). There are two exceptions: parallel researchers via `&`+`wait` inside one Bash call, and fire-and-forget archivists.
- **Headless:** `WorkflowExecutor` walks the DAG in code. Gate verdicts come from an agent (an LLM parsing the verdict, failing closed since #1354), an fn (stdout/exit code), or a user (`input()`, unless `--auto-approve`).
- **Mode routing:** `detect_state()` returns one of 5 states (SPEC.md:139-158). Explicit `--mode` overrides it. Post-completion chaining between modes was removed (PR #1436) because headless runs kept drifting into other modes.
- **Crash and early-exit control:** `ceo_completion.py` re-spawns a CEO that exits early, up to 5 times per cycle, and treats state older than 24h as stale (SPEC.md:201). Two consecutive agent-spawn failures raise `ConsecutiveAgentFailureError` (`runner.py:18`).

### 3.2 Gates

| Gate | Mechanism | Bound |
|---|---|---|
| CEO review gate (after every agent) | PROCEED / REDIRECT / ABORT, written to a file | REDIRECT ≤2 per agent (`ceo.md:174`) |
| Graph `GateNode` (agent/fn/user) | PROCEED / RELOOP(target) / HALT | RELOOP `max_iterations` = 3, then HALT (SPEC.md:184) |
| **User gates** | `gate_strategy` in design, design-v2 and create; prior-plans gate; eval-profile review (`EVALS_PENDING_REVIEW`) | Blocking unless `--auto-approve` |
| Precheck (`factory/precheck.py:302`) | Score direction + threshold, scope glob, fixed surfaces, anti-pattern (Jaccard ≥0.6 vs reverted hypotheses), hard constraints, proof QA ran. A single failure fails the whole precheck, and the CEO cannot override it. | — |
| Sacred Rules 1–9 | No test deletion, scope, no secrets, no lowering threshold, no skipping eval/archival/QA, **no PR merges**, CEO does no specialist work (`ceo.md:378-390`) | Humans merge every kept PR |

**The keep/revert ratchet as currently wired.** The numeric ratchet ("keep if composite eval does not regress and meets threshold") was the heart of the deleted Improve mode. In the surviving `build`/`design` graph, `gate_precheck` is called with `--score-before 0 --score-after 0` (`definitions.py:500-505`), and **both** its PROCEED and HALT edges lead to `archivist_build` (`definitions.py:553-554`). In practice, keep/revert in design and create is now decided by LLM gates (CEO + QA + Overwatch) plus human PR review, not by a score delta. The CEO prompt still tells the CEO to call `factory begin/finalize` with ceo:keep/revert notes, and that is the signal ACE learns from. In the benchmark workflows, an external verifier is the real ratchet (pytest / Harbor, `gate_verify` with RELOOP ×3).

### 3.3 Parallelism today

| Mechanism | Where | Notes |
|---|---|---|
| `ForkNode`/`JoinNode` | `executor.py:489-544` (`asyncio.gather`) | All branches run concurrently in the **same** checkout and write distinct filenames. JoinNode is a full barrier, and one failed branch halts the whole run. Current uses: 3 researchers (`definitions.py:249-306`) and 3 QA agents (`:173-234`). |
| Shell `&` + `wait` | CEO prompt and Director prompts | This is how the interactive CEO really fans out. `--review-tag` gives each parallel invocation a distinct `<role>-<tag>-latest.md` (`runner.py:524-555`). Prone to failure: issue #1512 (agents polling Claude Code's internal task files and looping forever), and #1514 was reverted. |
| `SubgraphForkNode` + `SelectionNode` | `executor.py:561-690`, `1032-1170` | N copies of a subgraph, each in a git worktree from the same base commit, throttled by a Semaphore. `best_score` reads each worktree's `.factory/last_eval.json`, `git merge`s **one** winner, and finalizes the rest as `superseded`. **No registered workflow uses this anymore**; `parallel_improve` was deleted. |
| `DataNode` | `executor.py:693-1010`, `primitives.py:218-249` | Per-item subgraph execution with `parallelism` (Semaphore) and per-item worktrees when parallelism > 1. Has train/val/test split, shuffle, and `max_items` = 500. Used by Task-driven benchmark workflows. |
| Parallel hypotheses (CEO prompt) | `ceo.md:394-408` | "1–2 sequential; 3–5 parallel builders, sequential review; 5+ in waves of 3–5". `ParallelConfig.parallel_hypotheses` ∈ [1, 8] (SPEC.md:115). |
| Isolation | `factory/worktree.py`, `factory contained` | Each CEO run gets a worktree. **Shared state is symlinked back to the main checkout**: `results.tsv`, `experiments/`, `archive/`, `events.jsonl`, `.store.lock`, `performance_report.json` (`worktree.py:33-44`). Per-worktree virtualenvs since #1368. Podman locally, or OpenShift pods via `factory contained --target k8s` ("not a security sandbox"). |

### 3.4 Shared state and memory

| Store | Scope | Contents and semantics |
|---|---|---|
| `.factory/` | per project | `config.json` (parsed from `factory.md`), `eval_profile.json`, `results.tsv` (append-only, FileLock on `begin`/`finalize`, SPEC.md:260), `events.jsonl` (append-only, **no lock**; consumers must not assume total order, SPEC.md:375), `experiments/NNN/{hypothesis,eval_before/after,changes.diff,verdict}`, `strategy/` (fixed names: `current.md`, `backlog.md`, `research-*.md`, `user-intent.md`), `reviews/` (`<role>-latest.md` is overwritten on each call), `archive/`, `outer_loop/`. |
| `~/.factory/` | per user, global | `playbooks/<role>.md` (ACE output, injected into **every** agent of that role across all projects), `registry.json` (all managed projects), `config.toml` with credential profiles, `benchmarks/*.toml`. |
| ACE playbook | global per role | Deterministic Reflect → Curate → Inject, with no LLM call (SPEC.md:310-313). DO/DON'T bullets carry `helpful`/`harmful` counters. Curation order: prune net-negative, dedupe at SequenceMatcher 0.75, cap at 15 bullets (`ace/curator.py:20,69`). The input is ceo:keep/revert notes in `results.tsv` and `performance_report.json`. |
| Cross-project insights | global | `factory/insights.py`: keep rate by hypothesis category (13 categories). Winning ≥80%, losing <50%, with ≥3 experiments. Feeds FEEC ranking. |
| Research index | per project | `factory/research_index.py`: extracts URLs, issue refs and arXiv IDs from experiments into `citations.json`. Feeds the `research_grounding` growth dimension. |
| MemPalace | global (`~/.mempalace/palace`) | Optional KG + vector long-term memory, imported only through `mempalace/helpers.py` and degrading gracefully. The archivist and the study step use it. |
| Code KG | per repo | `graph.json` from `graphifyy` (NetworkX node-link). The study subgraph explores it. |
| **Ledger** | — | **Design only** (vault note, 2026-09-03). Proposes a content-addressable object store, per-run isolated manifests, provenance DAG, identity-hash caching and replay/resume. Its motivating facts: 944 hard-coded `.factory` references, the symlink/copy/fresh-dir "three-way hack", unlocked `events.jsonl`/`archive`, and no resume. |

---

## 4. Evaluation and selection machinery

### 4.1 Inner loop (per project)

- **Composite eval** (`factory/eval/runner.py`):
  - 6 hygiene dimensions: tests, lint, types, coverage, architecture/guards, config.
  - 5–6 growth dimensions: capability_surface, experiment_diversity, observability, research_grounding, factory_effectiveness, spec_compliance (`eval/growth.py`).
  - Optional user-defined project dimensions.
  - Weights: 50/50 hygiene/growth, or 30/20/50 when project dimensions exist (SPEC.md:242).
  - The eval script under `eval/` is an immutable fixed surface (SPEC.md:253).
- **FEEC** (`factory/strategy.py`) ranks hypotheses Fix > Exploit > Explore > Combine by keyword matching. Stuck detection forces a category rotation after 3 or more reverts in the same category. Experiment history is compressed in 3 tiers.
- **`InnerLoop`** (`factory/inner_loop.py:124`) is a model-like wrapper: `step()` runs a mode once and returns a `CycleRecord`. `CycleAnalyzer` reconstructs that record purely from `.factory/` artifacts.
- **Execution strategies** for evaluation (#1533): `executor` (default), or `ceo-skill` / `ceo-tool`. The code warns that the CEO strategies cost **5–10× more per evaluation** (`inner_loop.py:455-462`).

### 4.2 Outer loop (`factory/outer_loop/`). Status as of `main`

- **Pipeline:** `calibrate → evaluate → reflect → evolve → gate_converge (RELOOP) → promote`. It runs as an FnNode graph driven by an outer CEO (`workflow/contributed/outer_loop/workflow.py`), or in-process via `SwarmEngine.run()` (`engine.py:509`).
- **Seeding** (`engine.py:144`): the seed workflow, plus (N−1−designer_count) random mutations, plus 2 designer variants (minimal, thorough). Each passes the novelty filter (graph-edit distance ≥3).
- **Fitness:**
  - Inner-loop path: `score = pytest pass rate − 0.01 × node_count`, floored at 0 (`evaluator.py:321-476`).
  - Generic path: `0.6·benchmark + 0.2·hygiene + 0.1·(1−cost/10) + 0.1·(1−nodes/20)` (`evaluator.py:478-487`).
  - The post-mortem showed that in the generic path, hygiene and cost were always 0, so it reduced to `0.6·bench + const`.
- **MAP-Elites archive** (`population.py:109-260`).
  - Docs and config name 4 axes (depth × fork_degree × agent_count × gate_count, `models.py:97`).
  - The real cell key is the full 9-tuple from `compute_features()` (`similarity.py:77-146`): those 4 plus hash buckets for edges (8), params (16), prompts (32) and knobs (16), plus `has_data_node`.
  - So nearly every prompt edit lands in a new cell, and elitism is close to "keep everything".
  - `diversity_metric()` uses only the 5 structural axes (`population.py:103-106, 218-239`).
- **Selection:** tournament from the archive, size 3. It switches automatically to rank-weighted once the archive has ≥8 occupied cells (`population.py:148-185`). There is no crossover.
- **Mutation:**
  - 8 operators with default weights (`mutations.py:59-79`): NODE_INSERT .15, NODE_REMOVE .10, EDGE_REDIRECT .15, PARALLELIZE .10, SERIALIZE .05, PARAM_MUTATE .10, PROMPT_MUTATE .10, KNOB_MUTATE .25.
  - 70% of picks follow reflection suggestions and 30% are random (`mutations.py:957`).
  - `on_plateau` raises the mutation rate by 0.2, capped at 0.8.
  - Frozen nodes and DataNodes are protected from mutation.
- **Reflection:** contrastive top-K vs bottom-K over `CycleRecord`s, with an optional LLM stage. It produces failure/success patterns and typed suggestions. Per the docs, it returns empty patterns when scores are uniform (docs/outer-loop.md:182).
- **Caches:** `FitnessCache` is keyed by (structural_hash, instance set) (`evaluator.py:30-50`). `CycleRecordCache` is keyed by content hash. **A single stochastic evaluation is cached forever. There is no re-sampling and no variance estimate.**
- **Stopping:** plateau (3 generations with <1% gain), diversity below 0.2× the initial value, early stop after 3 unchanged generations, target score reached, or budget spent (`engine.py:449-466`).
- **Train/val:**
  - `SwarmConfig` rejects overlap between training and holdout instances (`models.py:119-129`).
  - Since #1540, `Task.instances(split="train")` firewalls evolution from val (`engine.py:286-309`, `task.py:411-446`).
  - Holdout is evaluated **once, at the end**, through `OverfitDetector`, which flags a train–holdout gap above 15% (`overfit.py:18`, `engine.py:541`).
- **Isolation:** one git worktree per candidate evaluation, `/tmp/.eval-worktrees/wt-evolve-gen0--<id>`.

| Capability | Status |
|---|---|
| MAP-Elites, tournament, 8 operators, LLM prompt rewriting, knob expansion, reflection, novelty filter, fitness cache, plateau/diversity stop, train/val firewall, end-of-run holdout, ephemeral modes + promote | **Implemented** |
| Parallel candidate evaluation | **Not wired.** `evaluate_batch(parallelism)` exists (`evaluator.py:451`) but is unused. Both `engine.py:313-326` and `cli/outer_loop.py:484-490` loop sequentially. The post-mortem fix branch `fix/outer-loop-v1-postmortem` (ThreadPool, per-generation holdout, calibrated subsets) is **unmerged**. |
| Islands + ring migration, bandit model selection, meta-evolution of operators, graph crossover, cost axis in MAP-Elites, rotating/progressive subsets, per-generation holdout, multi-seed evaluation | **Designed only** (vault Outer Loop note; the string "island" does not appear anywhere in the code) |
| Bi-level graph × prompt optimisation (SkillOpt) | SkillOpt was **extracted to a separate package** (commit `5a1bf573`); only `skillopt/yaml_surface.py` remains |

### 4.3 ACE (playbook evolution) in practice

The live user playbook `~/.factory/playbooks/ceo.md` was last updated 2026-04-30 and has 15 bullets. **All but one have `helpful=0`.** Most read like hand-written lessons ("Vertex not ANTHROPIC_API_KEY", "actually RUN the pipeline"). The one rule with real evidence is "archive at every checkpoint" (`helpful=28 harmful=6`). The registry on this machine lists 4 projects and 16 experiments. ACE is a sound idea, but in practice its signal has been too thin to matter.

---

## 5. Evidence: what worked, what didn't

### 5.1 Benchmarks. CI history on `origin/benchmark-data:results.jsonl`

There are 3,570 rows from 2026-06-21 to 2026-09-02. These are **per-commit regression runs on one fixed instance per benchmark** (for example, swebench is always `sympy__sympy-20590`), comparing `solver=factory` (benchmark workflow running in Harbor containers) against `solver=claude-code`. They measure pipeline reliability and cost, not capability.

| Benchmark | factory resolved | claude-code resolved | factory mean cost / dur | claude-code mean cost / dur |
|---|---|---|---|---|
| featurebench (n≈285) | 69.8% (Jun 14% → Aug 95%) | 79.2% (Jun 41% → Aug 93%) | **$11.50** (Jun) / 1185s | $1.60 / 520s |
| swebench (n=287) | 79.8% (Jun 55% → Aug 98%) | 99.0% | **$10.31** (Jun) / 663s | $0.59 / 157s |
| terminalbench | 82.0% | 99.3% | — / 642s | $0.64 / 98s |
| legacybench | 87.6% (Jul 66% → Aug 99%) | 97.1% | — / 1632s | $1.02 / 283s |
| programbench | 2.1% (score 0.039) | 0.7% (score 0.093) | **$9.01** / 1996s | $1.36 / 403s |
| tomswe | 98.7% | 98.1% | — / 202s | $0.51 / 178s |
| devopsgym, harborindex | 0% (all infra failures) | 0% | — | — |

Factory cost was only recorded in June 2026, so "—" means not logged. There was one full TerminalBench run with the factory solver on 2026-07-17: **60/88 = 68%** resolved, with no same-day claude-code baseline.

Reading of the data:
- The multi-agent factory has never clearly beaten single-agent Claude Code.
- When cost was tracked, it was 7–13× more expensive.
- It is 2–7× slower in wall-clock time.
- The two reach reliability parity only after months of hardening.
- The contributed benchmark workflows themselves were **simplified to a 4-node study → builder → gate_verify → merge pipeline** with "no .factory infrastructure (no eval, no experiments, no deep-QA)" (`contributed/featurebench/workflow.py:1-15`). In other words, the full specialist roster is not what gets benchmarked.

### 5.2 Outer loop

- **Documented E2E findings** (docs/outer-loop.md:176-184, CLAUDE.md:91):
  - All topologies solve easy tasks, so parsimony favours a single builder.
  - Convergence takes about 3 generations.
  - Reflection is empty when scores are uniform.
  - Cost per run: builder-only ~$1.10, builder+refiner ~$2.50, 3-node chains $3+.
  - "Value emerges on harder problems" is a hypothesis, not a demonstrated result.
- **v1 post-mortem** (issue #1272, open):
  - Setup: 3 train and 2 holdout pydantic instances, population 4, budget 20.
  - It ran **~5.5 h for 8 evaluations** with 36 agent invocations.
  - The 4-node seed scored 1.0, so there was no gradient to climb.
  - The 1-node mutation, the 3-node minimal design and the 10-node thorough design all scored **0.0**. Their prompts did not reference the task file: "diversity is fake".
  - The best result was the seed minus a node.
  - Holdout **0.485** vs train **0.785**: a **38% overfit gap**.
  - The researcher could google answers through web search.
  - Composite fitness was degenerate.
  - The issue's lessons: topology-only evolution is "pruning, not improving"; ~90% of effectiveness comes from prompts; calibrate to instances where the seed scores 0.3–0.7; sequential evaluation is impractical; block web tools in evaluation.

### 5.3 Engineering and process lessons (git log, notes)

- **Debloat.**
  - 17 modes (~3,300 lines) deleted (`17fd85be`).
  - Bob/Codex/OpenCode runners removed (`58733a3a`).
  - SkillOpt extracted.
  - Reviewer and Evaluator merged into QA (#625).
  - deep-QA reduced from 7 nodes/9 edges to 4/3.
  - The "Factory Debloat" note gives the reasons: the archivist ran 6+ times per cycle *blocking*; "all agents synchronous" is "the single biggest source of wall-clock slowness"; baseline evals were re-run on unchanged code.
- **Goodhart on the composite.**
  - The growth dimensions are suspect: `research_grounding` depends circularly on the archivist; `experiment_diversity` penalises focused work.
  - The CEO playbook records cycles spent "adding structlog to 5 modules while the pipeline never ran". The rule reads: "the experiment model biases toward code-only hypotheses".
  - Hence the hard gate requiring at least one growth hypothesis, and the operational "must actually run" rules.
- **LLM-as-control-plane is fragile.** Problems needed constant prompt patches:
  - the CEO parallelising across gates (`5852701f`);
  - infinite polling loops (#1512, whose fix was reverted in #1518);
  - mode creep (#1436);
  - premature exits (hence the completion guard and up to 5 respawns);
  - "Step 2g" references to deleted modes still present in `ceo.md`.
- **What held up:** typed graph + validation; artifact post-checks; fn gates; external verifiers; worktree isolation; the user-intent ledger; HIGH confidence from ≥2 independent testers.
- **Test suite:** grew from 878 to 1,144 tests between v0.1.0 and v0.2.0 (CHANGELOG). Outer loop: 218 → 276 tests on the post-mortem branch.

---

## 6. Swarm seams

### 6.1 Where homogeneous agents would naturally plug in

1. **Every fan-out site is already "N interchangeable workers + a synthesizer".** The research fork, the strategy fork and the adversarial-QA fork all produce homogeneous agents that differ only in their prompt. design-v2 Directors are a *local coordinator* pattern; the synthesizers (`synthesize_strategy`, `qa_synthesis.py` with ≥2-agreement = HIGH) are *aggregators*. A swarm generalises this into: role = prompt + tool permissions, assigned at runtime, not an enum. Concretely, `AgentRole` (`primitives.py:27`) is a closed enum and `DEFAULT_AGENT_POOL` ties role to model.
2. **Builder ensembles.** `SubgraphForkNode` + `SelectionNode` already implement "K builders in worktrees, select by score, merge one winner" (`executor.py:561-1170`). This is the natural seam for many homogeneous builders, and it is currently dormant.
3. **The outer loop population is a swarm over workflows.** Each individual is a workflow genome evaluated by a sub-run. Islands, migration, a cost axis and bandit model selection are all designed. Homogeneous agents could act as the evaluators and mutators: one agent per individual or per island.
4. **re:factory Overwatch as global observer.** The vault design is a persistent sonnet process that is not on the critical path. It reads `events.jsonl` and reviews, writes playbooks, interventions and archive, and owns compaction. This maps to a *global/slow* layer above many *local/fast* agents, a "pheromone writer" that updates shared playbooks.
5. **ACE playbooks as shared culture.** Global DO/DON'T rules with helpful/harmful counters are a stigmergic channel that already reaches every agent of a role. They would need per-cohort scoping and more data to be meaningful.
6. **DataNode / Task.** Per-item parallel subgraph execution with train/val splits is the natural "map" primitive over benchmark instances or work items.
7. **Ledger (if built).** Content-addressed artifacts with a provenance DAG and identity-hash caching are exactly the substrate many agents would need to share results without overwriting fixed filenames.

### 6.2 Assumptions that break at 100–10,000 agents

| Assumption | Where | Why it breaks |
|---|---|---|
| **One CEO context reviews every output** | `ceo.md:156-187`, Sacred Rule 8 | The CEO is an O(N) serial LLM bottleneck and its context saturates; it already needs up to 5 respawns and compaction hooks. Review must become hierarchical, sampled, or replaced by verifiers and peer review. |
| **Synchronous `invoke_agent`, shell `&`/`wait`** | `ceo.md:73-137`, `runner.py:240` | The fan-out mechanism is prompt-encoded and fragile (#1512). JoinNode barriers are all-or-nothing (`executor.py:544`): one straggler or failure halts the run. |
| **Fixed-name shared files** | `reviews/<role>-latest.md`, `strategy/current.md`, `research-<slug>.md` | Last writer wins, distinguished only by review tags. There is no provenance or versioning. The Ledger note counts 944 hard-coded `.factory` references. |
| **Symlinked shared state across worktrees** | `worktree.py:33-44` | `results.tsv`, `events.jsonl`, `archive/` and the single `.store.lock` are shared by every run. `events.jsonl` and `archive/` have no lock (Ledger note). One FileLock serialises experiment-ID allocation. |
| **Git + PR as the merge point; humans merge** | Sacred Rule 6, `SelectionNode` merges one winner | 10k agents mean merge conflicts, `gh` API rate limits and an impossible human review load. Integration needs a different substrate (patch queues, CRDT/blackboard, staged consensus). |
| **Sequential gates incl. user gates** | `gate_strategy` (user), REDIRECT ≤2, RELOOP ≤3 | Gates assume one pipeline in flight. A swarm needs asynchronous, per-cell gating and an escalation policy rather than a blocking human prompt. |
| **Evaluation is a full inner cycle, run sequentially** | `engine.py:313`, `cli/outer_loop.py:484` | Each evaluation costs $1–11.50 and 10–30 min; the CEO strategies cost 5–10× more. The v1 rate was 8 evaluations in 5.5 h. A 10k-agent population needs cheap proxies, successive halving and true parallel runners (k8s `contained` exists). |
| **One noisy sample, cached forever** | `FitnessCache` (`evaluator.py:30-50`) | Selection pressure on noise. A swarm needs repeated or shared evaluations and confidence intervals, plus calibrated mid-difficulty instance pools (the #1272 lesson). |
| **Archive keyed by hash buckets** | `similarity.py:139-146`, `population.py:123-135` | The cell count blows up with prompt hashes, which defeats quality–diversity. Descriptors need to be behavioural (cost, solved-set, strategy), not hashes. |
| **Global per-role playbooks, 15-bullet cap, keyword reflection** | `~/.factory/playbooks`, `ace/curator.py:69` | With many agents, rules from one niche contaminate all of them. Counters attribute outcomes to rules only weakly. Rules need scoping (island/cohort) and causal credit assignment. |
| **One `claude` CLI subprocess per agent, credentials shared** | `runners/claude.py`, `contained/credentials.py` | Process, filesystem, rate-limit and quota contention. The containers are "not a security sandbox". |
| **Heterogeneous specialists are assumed to help** | the whole roster | The evidence (§5) shows the single builder matches or beats the full pipeline at a fraction of the cost. A swarm design should start from homogeneous builders plus verifiers and *earn* specialisation, rather than presuppose it. |

### 6.3 What to carry forward

- Typed graph IR with `reads`/`writes`, post-checks and fn gates.
- `Package` / `OptKnob` as the search-space description.
- External verifier as the ratchet; immutable evaluation surfaces; leakage guards. Also block web tools during evaluation.
- Train/val firewall with holdout reporting.
- Novelty filter and structural hash.
- Worktree and k8s isolation.
- User-intent ledger plus Overwatch-style audit of claims against evidence.
- Multi-tester agreement as a confidence signal.
- The Ledger's run-isolated, content-addressed artifact model as the shared-memory substrate.
