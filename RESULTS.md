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
| single | 24.11 | 63 | 0.9747 | 0.9785 | 0.9794 | **0.9864** (at $15.15) | 1.0 |

**The single agent is the most dollar-efficient arm on C2.** Running the same task loop one task
at a time, it beat every parallel arm at $12.5 and finished highest (0.9864, reached at $15.15),
via a refine/crossover/refine chain in one lineage. Its cost is wall clock: 4.85 h versus ~1.5 h
for the 6-slot arms. So on this problem parallelism buys *time*, not *quality per dollar*.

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

Agents write one `build.sh` that must build and run arbitrary Java project trees (no Maven/Gradle
on the box; javac/java only). Local grader: 6 train trees with detailed feedback. Hidden: 12
validation + 12 test trees (6 original holdout + 6 new hard trees each: annotation processors,
Kotlin-DSL source sets, Maven profiles, exec:exec JVM args, resource filtering, multi-module JPMS,
stale `target/`, pom-vs-gradle conflicts...).

| arm | spent | candidates | train | val (selected) | test (selected) |
|---|---|---|---|---|---|
| swarm | 19.18 | 16 | 1.0 | 0.667 | 0.833 |
| flat | 20.82 | 17 | 1.0 | 0.750 | 0.500 |
| bon | 19.42 | 22 | 1.0 | 0.833 | 0.833 |
| single | (running) | | 1.0 | | |

**This experiment is uninformative about the arms, for an instructive reason: the local grader
saturates.** Every arm scores 1.0 on train from roughly its first candidate, so from then on the
search has no gradient. The in-run final selection (top 5 by local score → best validation) then
reduces to "the first 5 perfect candidates", and 12-tree validation barely predicts 12-tree test
(flat: 0.75 → 0.50).

Scoring *every* distinct train-perfect candidate on all 24 hidden trees
(`runs/e3-java_build_hard.holdout_all.txt`):

| arm | train-perfect candidates | hidden-24 mean | hidden-24 max |
|---|---|---|---|
| swarm | 16 | 0.703 | 0.833 |
| flat | 17 | 0.716 | 0.833 |
| bon | 22 | 0.695 | 0.833 |

No arm generalizes better. `jvm_args` and `resource_filtering` fail for **all 55 candidates in
all arms**, and `maven_profiles` for most: failure classes that no train tree exposes are not
found by any amount of search structure. This is the "verifier is the bottleneck" result from
the literature, reproduced on our own problem. Two consequences for the design:

1. For generalization problems, the global layer's hidden grader should feed selection *during*
   the run (coarse pass counts as island fitness / migrant choice), not only the final pick —
   the weak-verifier phase in PROPOSAL §5.
2. The local grader must not saturate. e7 (`java_build_mixed`) moves 6 hard trees into train
   (12 train, 9 val, 9 test) so the search has something to climb.

## e2: Heilbronn triangles, n=13 ($10 per arm, stop at 0.9999)

Score = (min triangle area / hull area) / 0.0309369 (best known). Seed: 0.0104.

| arm | spent | candidates | $ to reach 0.9999 | final |
|---|---|---|---|---|
| bon | 2.46 | 9 | **0.93** | 1.0000103 |
| single | 1.27 | 3 | 1.19 | 1.0000103 |
| swarm | 4.55 | 16 | 3.05 | 1.0000103 |
| flat | 8.67 | 24 | 7.57 | 1.0000103 |

Every arm ends on the *same* value, 1.0000103 — the known-best configuration polished slightly
tighter with SLSQP and hardcoded (agents say so in their summaries; exact-Fraction check agrees).
So this problem measures dollars-to-known-optimum, and that favours the cheapest exploration
strategy: one bon sample hit it for $0.93; the single agent's third candidate hit it for $1.19.
The swarm pays its startup tax (frame + research + strategize on three islands, ~$2 before the
first build lands) and then hit it on island 1's first "new" build. Flat reached it by a 1-step
refine of a mediocre candidate after $7.57.

Reading: when the base model can essentially produce the answer in one shot, any structure is
overhead, and the honest baseline (bon / single) wins. This matches Flora et al.'s conditional
finding. Heilbronn n=13 should be dropped as a discriminating benchmark (as circle packing n=26
was in earlier refactory experiments).

## e4: Circle packing, n=26 ($10 per arm, stop at 0.9999)

| arm | spent | candidates | $ to reach 0.9999 |
|---|---|---|---|
| single | 0.27 | 1 | **0.24** (first candidate) |
| bon | 1.32 | 6 | 0.49 |
| flat | 1.98 | 7 | 0.87 |
| swarm | 3.10 | 9 | 1.84 |

All arms land exactly on the best known sum of radii, 2.6359830849 (none beats it). As in the
earlier refactory discovery experiments, this problem is at ceiling for current models: the first
build of a single agent solves it. The ordering is simply the order of fixed startup cost.

## e5/e6: C2 ablation and replicate ($25 per arm)

e5 ran three configurations side by side on a fresh replicate (recorded scores; the interleaved
re-evaluation of all C2 finals at the end of the night supersedes these):

| config | spent | @$6.25 | @$12.5 | @$25 | eff. lineages | how the best was made |
|---|---|---|---|---|---|---|
| swarm (e1, for reference) | 24.66 | 0.9779 | 0.9779 | 0.9834 | 2.4 | crossover with a migrant |
| swarm (e5 replicate) | 24.99 | 0.9765 | 0.9777 | 0.9796 | 2.6 | crossover with a migrant |
| islands (isolated, no global layer) | 24.85 | 0.9800 | 0.9857 | 0.9865 | 1.7 | refine of an own "new" build |
| swarm-nomig (lessons migrate, artifacts don't) | 26.26 | **0.9837** | **0.9878** | **0.9891** | 1.0 | 4-step chain of own-island crossovers |

**This contradicts the e1 reading.** In e1 the swarm's late records all came from migrant
crossovers, which looked like evidence that elite migration works. The ablation is the right
counterfactual, and in it both *removing the migrant artifact* and *removing the whole global
layer* did better than the full swarm. The e5 swarm shows the likely mechanism — homogenization:
after two migrations islands 0 and 1 hold the same lineage (both at 0.9796 at epoch 3), so two of
three islands are searching the same basin. Without artifacts, island 2 instead ran its own
crossover chain (0.9837 → 0.9873 → 0.9878 → 0.9889 → 0.9891) mixing its own lineages.

e6 replicated the baselines: flat 0.9817 → **0.9803**, bon 0.9806 → **0.9800** (recorded). Both
are tight across replicates and both sit below every configuration that keeps lineages apart
(islands 0.9865, swarm-nomig 0.9891, single 0.9864). Bon has no sharing at all but also no
iteration, so the pattern so far is: *iterate within a lineage; do not ship artifacts between
lineages*.

This is consistent with the literature's warning (Cao et al.: too much visibility collapses
diversity) — one elite per epoch over a 3-island ring is apparently already "too much" at this
scale. One replicate each, on a noisy grader: e8 adds a third replicate of all five configurations.

## e7: Java build with "non-saturating" train ($20 per arm)

`java_build_mixed`: 12 train trees (6 original + 6 hard, including the two that failed for every
e3 candidate), 9 validation, 9 test.

| arm | spent | candidates | $ to first train-perfect | val (selected) | test (selected) | hidden-18 mean over all train-perfect |
|---|---|---|---|---|---|---|
| swarm | 21.51 | 20 | **1.86** (first candidate) | 0.889 | 0.667 | 0.758 (11 cands) |
| flat | 19.11 | 19 | 5.72 | 0.778 | 0.556 | 0.711 (10 cands) |
| bon | 20.81 | 19 | 5.84 | 0.778 | 0.667 | 0.784 (9 cands) |

**The train grader still saturated — the swarm's very first candidate scored 12/12.** The reason
is structural: the examples are visible with expected outputs and the build task can run them in
its scratch sandbox, so each build does its own inner search and only submits when the examples
pass. The previously universal failures (`jvm_args`, `resource_filtering`) are solved as soon
as they are visible. Hidden-set generalization is again indistinguishable across arms (0.71–0.78).

Takeaway: for software tasks with visible tests, one agent's inner loop already does the search
that the outer swarm was meant to do. The swarm can only add value on what the visible tests do
not cover, which needs a verifier that covers it. That points to an *adversary / QA task type*
(the Refactory QA stage, as a swarm task): agents write new project trees designed to break the
current best build script, with expected output known by construction, and those trees join the
local grader. That turns the verifier bottleneck into something the swarm itself works on.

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
