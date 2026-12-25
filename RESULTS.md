# Swarm Refactory: overnight results (2026-12-24/25)

Status: **in progress**. Runs are still going; this file is updated as batches finish.
Design: `PROPOSAL.md`. Raw runs: `runs/<name>/` (events.jsonl, summary.json, final artifact).
Tools: `swarm compare ... --at $X` (best at matched dollars), `scripts/analyze.py` (which
mechanism produced each gain), `scripts/reeval.py` (re-run final artifacts under equal conditions).

All runs use claude-opus-5-5 on Vertex (adaptive thinking, effort high for build/strategize/frame/
consolidate, medium for research/review). Arms are compute-matched in dollars:

| arm | shape |
|---|---|
| swarm | 3 islands × 2 slots, global layer (framings, per-epoch consolidation, ring migration of lessons + one elite, slot allocation, stall resets) |
| flat | 1 island × 6 slots, same task loop (research/strategize/review/build), no global layer |
| bon | 6 slots of independent "build from scratch" tasks, no shared state (best-of-N) |
| single | 1 island × 1 slot, same task loop as flat |
| islands *(ablation)* | 3 framed islands × 2 slots, no epoch layer (isolated) |
| swarm-nomig *(ablation)* | swarm, but migration carries lessons only, not the elite artifact |

## e1: C2 autocorrelation constant ($25 per arm)

Score = C2 / 0.96359 (best known). Seed program: 0.6919.

Best recorded score at matched spend (`runs/e1-c2.final-parallel.compare.txt`):

| arm | spent | candidates | @$2.5 | @$6.25 | @$12.5 | @$25 | eff. lineages (top 10) |
|---|---|---|---|---|---|---|---|
| swarm | 24.66 | 92 | 0.9548 | 0.9779 | 0.9779 | **0.9834** | 2.4 |
| flat | 24.69 | 98 | 0.9709 | 0.9770 | 0.9770 | 0.9817 | 1.0 |
| bon | 24.64 | 117 | 0.9705 | 0.9705 | 0.9731 | 0.9806 | 6.3 |
| single | (running; wall-clock slow) | | 0.9747 | | | | |

**The grader is noisy.** Candidate programs are time-bounded optimizers, so their score depends on
machine load and RNG. Re-running each final artifact 4× under the same (quieter) conditions
(`runs/e1-c2.reeval.txt`):

| arm | re-evaluated final, mean ± sd |
|---|---|
| swarm | **0.98548 ± 0.00099** |
| flat | 0.98226 ± 0.00004 |
| bon | 0.98251 ± 0.00000 |

The swarm's lead (~0.003) survives re-evaluation and is ~3× its own run-to-run sd, but this is
one replicate; e5/e6 add a second.

**Where the swarm's gain came from** (`scripts/analyze.py runs/e1-c2-swarm`): the last three
global records were all *crossovers with a migrant*. Island 0's best (0.9809, a "new" build) was
sent to island 1 by ring migration at epoch 2; island 1 crossed it with its own lineage and
produced 0.9816 → 0.9819 → 0.9834. Of 6 migrant crossovers, 4 raised the island's best.

| swarm mode | builds | raised island best | $ spent | $ per island improvement |
|---|---|---|---|---|
| new | 57 | 16 | 13.95 | 0.87 |
| refine | 22 | 4 | 5.06 | 1.27 |
| crossover | 13 | 5 | 2.92 | **0.58** |

Flat, by contrast, is a pure hill-climb: 74 of 98 builds were refines and its best sits at the end
of a 6-step refine chain from one "new" build. Bon found 3 records in 117 samples ($8.21 per
improvement). The swarm's mode bandit chose "new" 57/92 times, so crossover — its most efficient
mode here — was under-explored.

**Overhead of the hierarchy is small.** Swarm spend by task kind: build $22.20 (90%), strategize
$1.05, review $0.85, consolidate $0.40, research $0.14, frame $0.02. Everything that is not a build
is ~10% of spend. Compare re:factory v1, which cost 7–13× a plain agent. Build cost is dominated
by output tokens (721k out ≈ $14.4) and cache writes (1.2M ≈ $6); cache reads are 4.3M tokens.

**Startup tax.** The parallel arms launch 6 builds at once, so they spend ~$2 before the first
candidate lands; at $2.5 the swarm's three islands had each produced only one or two candidates
(0.9548) while flat had already refined the seed. The single agent reaches 0.9747 for $1 but is
~6× slower in wall clock.

## e3: Java build, hard holdout ($20 per arm)

*(running)*

## e2: Heilbronn triangles ($10 per arm, stop at 0.9999)

*(queued)*

## e4: Circle packing, n=26 ($10 per arm, stop at 0.9999)

*(queued)*

## e5/e6: C2 ablation and replicate ($25 per arm)

*(queued)*

## Operational notes

- Mid-stream `APIConnectionError` (connection reset by Vertex) killed 5/4/2 tasks in the e1
  swarm/flat/bon arms (build and review/strategize tasks). The LLM wrapper now retries mid-stream
  failures (5 attempts, exponential backoff); e3 onward use it.
- The machine was heavily loaded (load average 70–180 on 16 cores from unrelated processes) during
  e1. BLAS threads are pinned to 1 inside the sandbox. Because the C2 grader is time-bounded, load
  changes scores — hence re-evaluating finals together.
- Models on Vertex project `YOUR_GCP_PROJECT`: opus-5-5, sonnet-5-5, sonnet-5, opus-4-8, haiku-5-5
  work. Opus/Sonnet 5.6 and Opus 5 return 404; Fable 5.x has zero quota (429); Mythos 5.2 needs a
  data-sharing setting (403). No project settings or quotas were changed.
