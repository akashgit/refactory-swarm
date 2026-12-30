# Swarm Refactory: proposal (v0, 2026-12-24)

The proposal as written on the first day, with revisions appended as evidence came in. Current
results: `RESULTS.md`.

## 1. Thesis

Refactory today is an orchestration of predefined specialists (researcher, strategist, designer,
builder, QA) in a fixed graph. The swarm version keeps the *work* of those stages but changes who does
it and how it is arranged:

1. **Stages become tasks, not agents.** Research, strategize, build, review (and, for software,
   design) are task types. Every agent is the same program and can take any task. Which task runs
   next is decided by a scheduler from measured productivity, the way Co-Scientist's supervisor
   reweights its workers, rather than by a fixed graph.
2. **Two levels.** Local *islands* do the work; a thin *global* layer does selection, knowledge
   transfer and compute allocation. This mirrors what actually worked at scale (OpenAI's
   Navier–Stokes run: groups that talk internally, a consolidator that carries insights between
   groups, humans reallocating effort) and what the evolutionary literature finds (sparse
   migration beats both isolation and full visibility).
3. **Homogeneous code, heterogeneous state.** Copies of one model are correlated (30 debating
   copies ≈ 1.2 effective agents). Diversity is engineered through state: each island gets a
   different framing of the problem, its own board and inspiration set, and only curated news
   from other islands.
4. **Selection is the bottleneck, so the verifier is first-class.** Agents see a local grader.
   The global layer holds a held-out grader the agents never see, and selects on it.
5. **Every result is compute-matched.** The swarm is always compared at equal dollars with
   best-of-N, a single agent running the same task loop, and a flat swarm without islands.

## 2. Architecture

```
                         ┌──────────────────── GLOBAL LAYER ─────────────────────┐
                         │ framer      : K different framings of the problem      │
                         │ archive     : best per island + overall, lineage       │
                         │ consolidator: distills lessons per island (LLM)        │
                         │ migration   : ring; lessons + one elite per epoch      │
                         │ allocator   : moves slots toward improving islands     │
                         │ reset       : stalled island → new framing, reseeded   │
                         │ holdout gate: hidden grader, final selection           │
                         └───────┬──────────────┬──────────────┬─────────────────┘
                                 │ packets      │              │
                   ┌─────────────▼───┐ ┌────────▼────────┐ ┌───▼─────────────┐
                   │ ISLAND 0        │ │ ISLAND 1        │ │ ISLAND K-1      │
                   │ framing         │ │ framing         │ │ framing         │
                   │ board: notes,   │ │ ...             │ │ ...             │
                   │  strategies,    │ │                 │ │                 │
                   │  candidates,    │ │                 │ │                 │
                   │  reviews        │ │                 │ │                 │
                   │ scheduler (code)│ │                 │ │                 │
                   │ local grader    │ │                 │ │                 │
                   │ slots: agents ──┼─┼─ same program, bounded sessions ───┤
                   └─────────────────┘ └─────────────────┘ └─────────────────┘
```

### Task types (the Refactory stages)

| Task | Input (a slice of the island board) | Output | Tools |
|---|---|---|---|
| research | problem brief, framing, existing notes | insight notes (known results, pitfalls, techniques) | none (single call) |
| strategize | brief, framing, notes, tried strategies and outcomes, lessons from other islands | one strategy card that differs from what is on the board | none |
| build | brief, framing, a strategy card *or* parent candidate(s) + their reviews, notes | a candidate artifact | `evaluate` (local grader, counted), `run_python` / `bash` scratch, `submit` |
| review | a top candidate, its code and grader feedback | diagnosis + concrete next steps | none |
| consolidate (global) | every island's elites, strategies, reviews | per-island lessons + a "state of the search" note | none |
| frame (global) | brief | K distinct angles of attack, one per island | none |

Each task is a **fresh, bounded session**. No agent accumulates a growing context (the v2 research
director's quadratic 17M-token session is the failure this avoids). Continuity lives in the board.

### Local scheduler (code, not an LLM)

Per free slot: research if the island has none; strategize if fewer than two open strategies;
review a top candidate that has no review; otherwise build. Build mode is chosen by a bandit over
{new lineage from a strategy, refine an elite with its review, crossover of two lineages}, rewarded
by improvement per dollar. A code scheduler is cheap, deterministic and can verify (it reads grader
scores), which is what the hierarchy evidence asks of a supervisor.

### Global layer

- **Epoch** = a fixed number of completed builds per island (default 4). Migration interval is the
  most sensitive island-model hyperparameter, so it is a knob.
- **Consolidation**: one LLM call per epoch reads all islands and writes per-island lessons.
- **Migration**: ring topology. Island *i* receives island *i−1*'s lessons and best candidate (as an
  inspiration entry, never overwriting its own lineage).
- **Allocation**: a slot moves from an island with no improvement for two epochs to the island with
  the best recent improvement (minimum one slot each).
- **Reset**: an island stalled for R epochs (default 3), and not holding the global best, is wiped
  and restarted with a fresh framing that avoids approaches already tried.
- **Holdout gate**: each epoch, island bests are scored on the hidden grader; the final answer is
  the best on it.

### Runtime

- Python asyncio; one process; Claude on Vertex through the Anthropic SDK; one concurrency
  semaphore; agent loop owned by us (append-only messages, prompt caching).
- State: `runs/<id>/events.jsonl` (single writer), content-addressed `objects/`, `summary.json`.
- Budget: dollars and candidate counts, checked before each task and charged after each call.
- Sandboxed evaluation in subprocesses with timeouts.

This is deliberately *not* built on the DSH runtime: v2 boots one DSH process per agent, caps
subagents at 8 and walks one CEO cursor, which cannot host a swarm. Where v2 building blocks matter
(budgets, validation gate, final evaluation), the same ideas are re-expressed here in a few dozen
lines; porting back into Refactory as a `Package.strategies` method is step 5 below.

## 3. Problems for the first experiments

1. **Math discovery tasks** (Jia et al. 2026, arXiv 2612.36303; scorers and best-known values copied from
   `refactory_packages/discovery_math`): Heilbronn (13 points, convex), C2 autocorrelation, circle
   packing (26). Circle packing is near ceiling for a good harness, so it is a sanity check; Heilbronn
   and C2 have headroom. Cheap numeric verifier, no holdout (the objective is the objective).
2. **Java build (generalized `java_build_pack`)**: write one `build.sh` that compiles and runs *any*
   small Java source tree (flat, Maven, Gradle, multi-module, resources, lib jars, service loaders,
   source encodings, JPMS, tests to exclude). 6 visible train trees; 12 hidden holdout trees with
   new twists. This is a software-engineering problem where research, strategy and review should
   matter, and the held-out grader measures generalization rather than fitting the visible trees.

## 4. Experiments

Same model (Claude Opus 5.5 on Vertex) and same dollar budget per arm:

| Arm | Description |
|---|---|
| `bon` | independent build tasks from the seed, no board, no sharing |
| `single` | one island, one slot, all task types, no global layer |
| `flat` | one island, S slots, full visibility, no global layer |
| `swarm` | K islands × k slots + global layer |

Metrics: best score (and holdout for Java) vs. dollars; candidates evaluated; effective lineages
(inverse Simpson index over lineage roots of the top candidates); per-task-type productivity;
takeover events; dollars per improvement.

## 5. Plan

1. Tonight: engine, task types, islands, global layer, baselines, both problems, first comparison
   runs at small budgets. Write up results in `RESULTS.md`.
2. Next: repeat runs (seeds) for variance; sweep migration interval and island count; add a second
   model family for diversity (the strongest lever in the literature).
3. Then: a weak-verifier phase (design documents judged by tournament, Co-Scientist style) to test
   the swarm where Refactory's research/design stages actually live.
4. Then: scale (hundreds of concurrent agents): a queue-based runtime with a content-addressed
   artifact store, cheaper models as workers under stronger judges.
5. Port the winning arrangement into Refactory v2 as an outer-loop method
   (`Package.strategies`), so it can search over harnesses as well as solutions.

## 6. Revisions after the first night (2026-12-25; evidence in `RESULTS.md`)

What the first runs changed, in order of confidence:

1. **Benchmarks must have headroom and a non-saturating verifier.** Heilbronn n=13 and circle
   packing n=26 are solved by the first sample, so they only rank arms by startup cost; Java build
   with visible examples is solved by one build task's own inner loop. C2 is the only problem so
   far where search structure matters. Next problems need demonstrated headroom over `single`
   before they are used to compare arms (e.g. larger-n packing variants, Erdős minimum overlap,
   uncertainty inequality, kissing configurations, or a software task whose hidden tests are
   meaningfully different from the visible ones).
2. **Do not ship artifacts between islands by default; ship lessons.** In the C2 ablation, the
   swarm with elite migration homogenized (two of three islands converged to one lineage), and
   both lessons-only migration and fully isolated islands did better. Default
   `migrate_elite=False`; keep artifact migration as an option to test at larger K, sparser
   rings, or only into stalled islands.
3. **Lineage-local iteration is where the gains are.** Every strong C2 result (single, nomig,
   islands) came from refine/crossover chains inside one island; best-of-N (no iteration) and
   flat (one shared pool) were consistently lowest. The scheduler should protect lineage depth:
   windowed mode bandit (branch `next`), crossover between an island's *own* lineages, and
   fewer, longer-lived islands rather than many slots on one pool.
4. **Parallelism buys wall clock, not quality per dollar** (single was the most dollar-efficient
   arm on C2 at 3× the wall time). The swarm's pitch should be "single-agent quality per dollar,
   in a fraction of the time, with diversity insurance", and it must be measured that way.
5. **Make the verifier a swarm task (adversary / QA).** Where the local grader saturates, add a
   task type that writes new test cases aimed at breaking the current elites, with ground truth
   known by construction (for Java: the adversary supplies the tree plus a reference build
   command; the item is accepted if the reference reproduces the claimed output and the current
   best fails it). Accepted items extend every island's local grader at the next epoch, and
   island elites are re-scored. This is Refactory's QA stage recast as a swarm task, and it
   attacks the "verifier is the bottleneck" result directly.
6. **Holdout-in-the-loop for generalization problems.** The global layer already scores island
   bests on the hidden validation split each epoch; use those pass counts for migrant choice,
   allocation and reset decisions, not only for the final pick. Final selection should consider
   every candidate tied at the top local score (branch `next`).
7. **Measurement hygiene.** Time-bounded graders are load-sensitive: compare finals only after
   re-running them together (`scripts/reeval_interleaved.py`); report n ≥ 3 replicates; report
   dollars-to-target and wall clock alongside best-at-budget.

## 7. Revisions after iteration 2 (2026-12-26; evidence in `RESULTS.md`, iteration 2)

1. **The pitch holds on C2.** Parallel lineage iteration beats a single agent at equal dollars
   (+0.0039, n=21 vs 9, p = 0.02) in about a quarter of the wall time. Best-of-N without iteration
   does not. Keep "parallel slots, each iterating on lineages from a shared board" as the core.
2. **Default to the simplest arrangement: one shared pool (flat).** Islands, framing, the epoch
   layer and migration showed no benefit at K=3 × 2 slots and $25. Keep islands as an option, and
   test them only where homogenization can actually bite: many more slots (≥ 24), longer runs, or a
   second model family. Do not pay for the global layer by default.
3. **The windowed mode bandit is neutral on outcome.** It shifts effort to crossover and deepens
   lineages, but flat with the cumulative bandit scores the same. Keep it, since it is harmless and
   arguably better behaved, but do not credit it for gains.
4. **Measure returns to budget next.** Single flattens after about $6 while the parallel arms keep
   climbing to $25. The value of a swarm should grow with budget, so run flat vs single at
   $50–100 (and flat at 12–24 slots) before any further structural work.
5. **Benchmarks: "unseen" is necessary but not sufficient.** The problem also needs a graded
   climb within budget: the first sample far from the best, and iteration beating independent
   samples. C1, C3 and Erdős are saturated, and the merit factor is a compute wall (floor =
   ceiling). C2 is still the only discriminating problem, so finding a second one is the main
   open item. Candidates are larger or variant autocorrelation-type objectives where the first
   build lands near 0.97, and a software task with hidden tests, which also exercises the
   adversary/QA idea in §6.5.
6. **Infrastructure rules.** Pin native thread pools in every process that scores candidates. Give
   each concurrent run its own CPU block. Re-evaluate finals together. Run heavy experiments on
   remote CPU cluster.
