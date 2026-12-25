# Swarm Refactory: overnight results (2026-12-24/25)

Status: **complete** for the first night (31 runs, ≈ $528 of model spend at list prices).
Design: `PROPOSAL.md` (§6 = revisions from these results). Raw runs: `runs/<name>/`
(events.jsonl, summary.json, final artifact). Prototype fixes: git branch `next`
(worktree `../refactory-swarm-next`).

Tools: `swarm compare ... --at $X` (best at matched dollars), `scripts/analyze.py` (which mechanism
produced each gain), `scripts/reeval_interleaved.py` (re-run finals together under equal machine
conditions), `scripts/holdout_all.py` (score every train-perfect candidate on hidden splits).

## TL;DR

1. **The system works end to end.** Homogeneous agents take Refactory's stages as tasks
   (research / strategize / review / build), on islands with a code scheduler, under a global
   layer (framing, consolidation, ring migration, allocation, resets, holdout gate). Everything
   that is not a build costs ~10% of spend; re:factory v1 cost 7–13× a plain agent.
2. **No swarm configuration significantly beat the baselines at $25 on C2** (the only problem
   with headroom). After re-running all finals together: full swarm 0.9820 (n=3) ≈ flat 0.9821
   (n=3) > best-of-N 0.9800 (n=3); single agent 0.9861 (n=1).
3. **Shipping code between islands looks harmful; shipping lessons does not.** Isolated islands
   (0.9853, n=2) and lessons-only migration (0.9851, n=2) trend +0.003 above the full swarm
   (exact permutation p = 0.11; 0.06 against best-of-N). The full swarm was never the best
   configuration in any batch. The mechanism is visible in the logs: elite migration makes
   islands converge on one lineage.
4. **Parallelism bought wall clock, not quality per dollar.** The single agent (same task loop,
   one slot) was the most dollar-efficient C2 arm, at ~3× the wall time (4.9 h vs ~1–1.5 h).
5. **Three of four problems could not discriminate between arms.** Heilbronn n=13 and circle
   packing n=26 are solved by the first sample (the cheapest arm wins). Java build is solved by
   one build task's own inner loop over the visible examples, and hidden-test generalization is
   identical across arms (0.70–0.78). Failure classes absent from the visible tests were missed
   by all 55 e3 candidates in every arm: the verifier is the bottleneck.
6. **Next** (PROPOSAL §6): problems with demonstrated headroom over `single`; lessons-only
   migration by default; protect lineage-local iteration; an adversary/QA task type that grows
   the verifier; ≥3 replicates with interleaved re-evaluation.

## Setup

All runs: claude-opus-5-5 on Vertex, adaptive thinking; effort high for build/strategize/frame/
consolidate and medium for research/review. Arms are compute-matched in dollars:

| arm | shape |
|---|---|
| swarm | 3 islands × 2 slots, global layer (framings, per-epoch consolidation, ring migration of lessons + one elite, slot allocation, stall resets) |
| flat | 1 island × 6 slots, same task loop (research/strategize/review/build), no global layer |
| bon | 6 slots of independent "build from scratch" tasks, no shared state (best-of-N) |
| single | 1 island × 1 slot, same task loop as flat |
| islands *(ablation)* | 3 framed islands × 2 slots, no epoch layer (isolated) |
| swarm-nomig *(ablation)* | swarm, but migration carries lessons only, not the elite artifact |

## C2 autocorrelation constant: final comparison ($25 per run)

Score = C2 / 0.96359 (best known). Seed program: 0.6919. Candidate programs are time-bounded
optimizers, so a recorded score depends on machine load at the time (load average swung between
20 and 180 overnight). The authoritative numbers below re-run every final program 3× in one
interleaved session (`runs/c2-all.reeval.txt`). The single agent was re-run in a second session
alongside three anchor runs, which reproduced their first-session values within 0.0003
(`runs/c2-single.reeval.txt`).

| config | n | re-evaluated final, mean ± sd over runs | individual runs |
|---|---|---|---|
| single | 1 | **0.9861** | 0.9861 |
| islands (isolated) | 2 | **0.9853 ± 0.0010** | 0.9860, 0.9846 |
| swarm-nomig | 2 | 0.9851 ± 0.0050 | 0.9886, 0.9816 |
| flat | 3 | 0.9821 ± 0.0038 | 0.9820, 0.9783, 0.9860 |
| swarm | 3 | 0.9820 ± 0.0025 | 0.9844, 0.9794, 0.9823 |
| bon | 3 | 0.9800 ± 0.0023 | 0.9825, 0.9796, 0.9780 |

Within each batch (runs that shared machine conditions):

| batch | swarm | flat | bon | islands | nomig | single |
|---|---|---|---|---|---|---|
| e1 | 0.9844 | 0.9820 | 0.9825 | | | **0.9861** |
| e5 (swarm/islands/nomig) and e6 (flat/bon) | 0.9794 | 0.9783 | 0.9796 | 0.9860 | **0.9886** | |
| e8 | 0.9823 | **0.9860** | 0.9780 | 0.9846 | 0.9816 | |

Exact one-sided permutation tests on run means: {islands, nomig} vs swarm +0.0032 (p = 0.11),
vs flat +0.0031 (p = 0.17), vs bon +0.0052 (p = 0.06); flat vs swarm +0.0001 (p = 0.5).
Nothing is significant at n = 2–3; the ordering is suggestive and consistent with the mechanism
in the logs below.

### What the logs show (`scripts/analyze.py`)

- **Elite migration homogenizes.** In e5's swarm, islands 0 and 1 held the same lineage after two
  migrations (both 0.9796 at epoch 3). In e1, the swarm's last three records were crossovers with
  one migrant, so islands 0 and 1 again ended on the same lineage. The full swarm's effective
  number of lineages in its top 10 was 2.4–2.9; the moves "worked" locally but spent two islands
  on one basin.
- **The strongest results came from lineage-local chains.** e5-nomig: four crossovers of
  island 2's own lineages (0.9837 → 0.9873 → 0.9878 → 0.9889 → 0.9891). Single: new → crossover →
  refine → refine (0.9747 → 0.9794 → 0.9857 → 0.9864). e8-flat, the best flat run: a 6-step
  refine/crossover chain. Best-of-N, with no iteration, has the lowest mean of all configurations.
- **The mode bandit locks in early.** The swarm chose "new" for 57 of 92 builds in e1, because the
  first builds on an island raise its best almost for free. A windowed bandit is on branch `next`.
- **Startup tax.** Parallel arms put 6 builds in flight at once and spend ~$2 before the first
  candidate lands. At $2.5, e1's swarm was at 0.9548 while single had 0.9747 (reached at $0.44).

### e1 in detail (first replicate; recorded scores)

| arm | spent | candidates | @$2.5 | @$6.25 | @$12.5 | @$25 | eff. lineages (top 10) | wall |
|---|---|---|---|---|---|---|---|---|
| swarm | 24.66 | 92 | 0.9548 | 0.9779 | 0.9779 | 0.9834 | 2.4 | 1.5 h |
| flat | 24.69 | 98 | 0.9709 | 0.9770 | 0.9770 | 0.9817 | 1.0 | 1.5 h |
| bon | 24.64 | 117 | 0.9705 | 0.9705 | 0.9731 | 0.9806 | 6.3 | 1.5 h |
| single | 24.11 | 63 | 0.9747 | 0.9785 | 0.9794 | 0.9864 (at $15.15) | 1.0 | 4.9 h |

Superseded: an e1-only re-evaluation made the swarm look 0.003 ahead of flat and bon, and the
"migrant crossovers produced every late record" analysis looked like evidence for migration.
The replicates and ablations below overturned both readings. It is kept here as a warning about
reading one run.

| e1 swarm mode | builds | raised island best | $ spent | $ per island improvement |
|---|---|---|---|---|
| new | 57 | 16 | 13.95 | 0.87 |
| refine | 22 | 4 | 5.06 | 1.27 |
| crossover | 13 | 5 | 2.92 | 0.58 |

### e5 / e6 / e8 (ablations and replicates; recorded scores)

`runs/c2-all.compare.txt` has every C2 run at $2.5 / $6.25 / $12.5 / $25.

| run | spent | @$6.25 | @$12.5 | @$25 | eff. lineages | how the best was made |
|---|---|---|---|---|---|---|
| e5 swarm | 24.99 | 0.9765 | 0.9777 | 0.9796 | 2.6 | crossover with a migrant |
| e5 islands | 24.85 | 0.9800 | 0.9857 | 0.9865 | 1.7 | refine of an own "new" build |
| e5 nomig | 26.26 | 0.9837 | 0.9878 | 0.9891 | 1.0 | 4-step chain of own-island crossovers |
| e6 flat | 24.99 | 0.9760 | 0.9764 | 0.9803 | 1.5 | "new" build |
| e6 bon | 24.84 | 0.9776 | 0.9776 | 0.9800 | 6.3 | one sample |
| e8 swarm | 25.48 | 0.9774 | 0.9782 | 0.9804 | 2.9 | new → refine → crossover |
| e8 flat | 25.06 | 0.9798 | 0.9848 | 0.9858 | 1.0 | 6-step refine/crossover chain |
| e8 bon | 24.72 | 0.9705 | 0.9750 | 0.9784 | 5.6 | one sample |
| e8 islands | 25.67 | 0.9710 | 0.9812 | 0.9846 | 1.9 | "new" build |
| e8 nomig | 24.77 | 0.9814 | 0.9814 | 0.9814 | 2.2 | "new" build; stalled after epoch 1 |

## Java build (e3, e7)

Agents write one `build.sh` that must build and run arbitrary Java project trees. Only javac and
java are on the box; there is no Maven or Gradle. The grader runs each tree and compares stdout.

### e3: hard holdout ($20 per arm)

The local grader has 6 train trees with detailed feedback. The hidden splits are 12 validation
and 12 test trees, each 6 original holdout trees plus 6 new hard ones: annotation processors,
Kotlin-DSL source sets, Maven profiles, exec:exec JVM args, resource filtering, multi-module JPMS,
a stale `target/`, and pom-vs-gradle conflicts. All 30 items were verified with reference builds.

| arm | spent | candidates | train | val (selected) | test (selected) |
|---|---|---|---|---|---|
| swarm | 19.18 | 16 | 1.0 | 0.667 | 0.833 |
| flat | 20.82 | 17 | 1.0 | 0.750 | 0.500 |
| bon | 19.42 | 22 | 1.0 | 0.833 | 0.833 |
| single | 19.42 | 18 | 1.0 | 0.833 | 0.417 |

The train grader saturates at about the first candidate, so the search has no gradient after
that. Final selection (top 5 by local score → best validation) then reduces to "the first 5
perfect candidates", and 12-tree validation does not predict 12-tree test (single: 0.83 → 0.42).
Scoring *every* distinct train-perfect candidate on all 24 hidden trees
(`runs/e3-java_build_hard.holdout_all.txt`):

| arm | train-perfect candidates | hidden-24 mean | hidden-24 max |
|---|---|---|---|
| swarm | 16 | 0.703 | 0.833 |
| flat | 17 | 0.716 | 0.833 |
| bon | 22 | 0.695 | 0.833 |

`jvm_args` and `resource_filtering` fail for **all 55 candidates in all arms**, and
`maven_profiles` fails for most. No amount of search structure finds a failure class that no
visible tree exposes.

### e7: half the hard trees moved into train ($20 per arm)

`java_build_mixed` has 12 train trees (6 original + 6 hard, including both universal e3
failures), 9 validation and 9 test.

| arm | spent | candidates | $ to first 12/12 train | val (selected) | test (selected) | hidden-18 mean over all train-perfect |
|---|---|---|---|---|---|---|
| swarm | 21.51 | 20 | 1.86 (first candidate) | 0.889 | 0.667 | 0.758 (11 cands) |
| flat | 19.11 | 19 | 5.72 | 0.778 | 0.556 | 0.711 (10 cands) |
| bon | 20.81 | 19 | 5.84 | 0.778 | 0.667 | 0.784 (9 cands) |

The grader still saturated, and the reason is structural. A build task can run the visible
examples in its scratch sandbox, so each build does its own inner search and submits once the
examples pass. Both former universal failures were solved as soon as they were visible.

For software tasks with visible tests, one agent's inner loop already does the search the outer
swarm was meant to do. A swarm can only add value on behaviour the visible tests don't cover, and
that needs a verifier which does cover it. Hence the proposed **adversary/QA task type**
(PROPOSAL §6.5): agents write new trees aimed at breaking the current best script, with expected
output known by construction, and accepted trees extend the local grader.

## Heilbronn n=13 (e2) and circle packing n=26 (e4): at ceiling ($10 per arm, stop at 0.9999)

| arm | Heilbronn: $ to target | Heilbronn final | circle packing: $ to target |
|---|---|---|---|
| bon | **0.93** | 1.0000103 | 0.49 |
| single | 1.19 | 1.0000103 | **0.24** (first candidate) |
| swarm | 3.05 | 1.0000103 | 1.84 |
| flat | 7.57 | 1.0000103 | 0.87 |

- **Heilbronn:** every arm ends on the same value, the known-best configuration polished slightly
  tighter with SLSQP and hardcoded. The agents say so themselves, and an exact-Fraction check
  agrees.
- **Circle packing:** every arm lands exactly on the best known sum of radii, 2.6359830849.

Both problems measure dollars-to-known-optimum, so the arm with the least fixed overhead wins.
Drop both as discriminating benchmarks; earlier refactory experiments had already found circle
packing at ceiling.

## Cost and overhead

Spend by task kind, e1 swarm:

| kind | cost | share |
|---|---|---|
| build | $22.20 | 90% |
| strategize | $1.05 | |
| review | $0.85 | |
| consolidate | $0.40 | |
| research | $0.14 | |
| frame | $0.02 | |

Build cost is mostly output tokens (721k ≈ $14.4) and cache writes (1.2M ≈ $6). Cache reads total
4.3M tokens (≈ $1.7). One $25 C2 run is about 90–120 builds.

| problem | total spend |
|---|---|
| C2 | ≈ $350 (14 runs) |
| Java | ≈ $140 |
| Heilbronn and circle packing | ≈ $30 |
| smoke tests | ≈ $8 |

## Operational notes

- **Connection resets:** mid-stream `APIConnectionError`s from Vertex killed 5/4/2/1 tasks in e1
  (swarm/flat/bon/single). The LLM wrapper now retries mid-stream failures with 5 attempts and
  exponential backoff. No later run lost a task to the API.
- **Open-file limit:** e6-bon lost 2 builds to `OSError: Too many open files in system`, a
  machine-wide file-table exhaustion while five arms ran at once.
- **Machine load:** unrelated processes kept the machine heavily loaded (load average 20–180 on
  16 cores). BLAS threads are pinned to 1 inside the sandbox. Because C2 is time-bounded, finals
  are compared only after re-running them together.
- **Budget overshoot:** builds already in flight when the cap is reached may overshoot it by up to
  ~5% (e5-nomig spent $26.26 of $25).
- **Models on Vertex project `YOUR_GCP_PROJECT`:**
  - working: opus-5-5, sonnet-5-5, sonnet-5, opus-4-8, haiku-5-5
  - 404: Opus/Sonnet 5.6 and Opus 5
  - 429, zero quota: Fable 5.x
  - 403, needs a data-sharing setting: Mythos 5.2

  No project settings or quotas were changed.
