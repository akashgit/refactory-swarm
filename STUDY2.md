# Study 2: is a team of agents worth it? (pre-registration)

Drafted 2026-12-29, before any Study 2 screen or study run. The problem list and the per-run budget
are filled in from the pilot and the screen, then this file is committed and pushed before the
first study run. Later changes are listed under "Deviations" with reasons.

## Why a second study

Study 1 (STUDY.md; RESULTS.md, top section) used Claude Haiku 5.5 on two problems:
- One agent beat a 6-agent team on equation discovery (d = +1.43) and tied on a speed-up
  (d = −0.12); overall D = +0.65 sd, p = 0.053, not established.
- Teams were about 5× faster in wall time.
- Islands and stage-allocation variants were all within about ±0.4 sd of flat.

Two problems cannot support a general claim. A weak model may also be unable to use what
teammates share. Study 2 therefore asks one question, with a more capable model and more problems.

## Question

**At equal dollars, does a team of 4 agents on one shared board (`flat`, 4 agents) end with better
hidden-test answers than one agent (`single`)?** The test is two-sided. Wall time is a secondary
outcome.

Layout (islands) and stage allocation are not re-tested. The budget can power only one contrast,
and Study 1 already bounds those effects at about ±0.4 sd on its two problems.

Every outcome maps to a recommendation for the repo:

| outcome | recommendation |
|---|---|
| team significantly better | use the team: better and faster |
| no detectable difference | use the team for speed, at quality equal within the reported interval |
| single significantly better | use one agent for quality; a team only when wall time matters |

## Model, team size and budget per run

- **Model: Claude Sonnet 5.5** (`claude-sonnet-5-5`) for every stage, at the framework's default
  effort. Sonnet 5.6 is not served on the project's Vertex AI account (checked 2026-12-29).
- **Team of 4, not 6.** Our runs suggest a team needs several rounds of builds to pay off:
  - Haiku on equation discovery had about 4 rounds, and single won;
  - Haiku on van der Pol had about 6 rounds, a tie;
  - Opus on C2 had about 8 rounds, and the team won.

  From Opus's measured cost per build, a Sonnet build should cost about $0.25. $5 then buys about
  20 builds, which is about 5 rounds for a team of 4 but only about 3 for a team of 6.
- **Per-run budget B**, fixed by a pilot before the screen. The pilot is one team run and one single
  run on `srbench` at $5 each. The rule: B = 20 × the team's measured cost per build, rounded up to
  $0.50, clamped to $3–$7. If B stays at $5, the pilot runs count as `srbench`'s stage-2 screen
  runs.

## Problems

Candidates, one per family (problem files in `benchmarks/`):

| candidate | family | task |
|---|---|---|
| `srbench` | equation discovery | 8 LSR-Synth systems from LLM-SRBench |
| `compress_text` | compression | lossless compressor for Python source, stdlib compressors banned |
| `graph_coloring` | graph search | fewest colours on generated graphs |
| `job_shop` | scheduling | job-shop makespan on generated instances |
| `vm_sort` | exact-cost performance | sorting program for a small VM; cost = instructions executed |
| `fmnist_numpy` | learning | Fashion-MNIST classifier trained from scratch under a compute cap |
| `lander` | continuous control | policy for a deterministic 2D lander with unobserved wind |
| `merge_puzzle` | discrete planning | policy for an original stochastic single-player puzzle |
| `msa` | bioinformatics | multiple alignment of simulated protein families |

**Requirements for every candidate**, checked by its tests before the screen:
- **Exactly deterministic score.** Search tasks ban clocks and threads, so programs budget by
  iteration count. Harnesses fix the hash seed, seed unseeded randomness and pin BLAS to one thread.
- **Hidden validate and test splits** from held-out seeds or data.
- **Fast grading:** at most about 15 s per split on one core.
- **Strong `BEST`:** the score of our own reference solution. g > 1 is allowed.
- **Hard to game:** known cheats are rejected.

Two changes from the first plan, made before any screen data:
- The math-construction candidates (Erdős, Heilbronn) were dropped. Earlier Opus runs found them
  saturated (RESULTS.md).
- `job_shop` was added.

**Screen** (`scripts/analyze_screen2.py`). Rules fixed now; the model is Sonnet 5.5.
- **Stage 1:** one best-of-n run per candidate ($1.50, 4 agents). It passes if:
  - the median first attempt (valid builds) closes at most 70% of the gap between the seed and
    `BEST`; and
  - at least 50% of first attempts are valid.
- **Stage 2:** one team run and one single run at B for each stage-1 passer. Using both arms keeps
  selection neutral between them. It passes if:
  - the mean of the two finals' visible g is at least the median first attempt + 0.10; and
  - re-scored finals vary by at most 1% of the gap (sd over 3 hidden-test re-scorings divided by
    |BEST − seed test|).
- **Selection:** at most one problem per family, and at most 6 problems, taking the largest climbs.
- **If fewer than 5 problems qualify, the study is not run** and the result is reported as is.
  Bars are not relaxed.

## Runs

- Two arms: `team` (`--layout flat --agents 4`) and `single` (`--layout single`). Both use Sonnet
  5.5, budget B, seeds 200 upward (the same seeds in both arms), and `--max-wall 21600` as a safety
  stop only.
- **Runs per arm per problem:** n = min(16, ⌊budget for runs / (2 · K · B)⌋), where K is the number
  of qualifying problems. At B = $5 that is 8 for K = 6 and 10 for K = 5. The study's total is
  capped by the approved budget (below).
- Order: for each seed, for each problem, single then team. At most 32 runs at once. CPUs:
  4 per team run, 2 per single run, each pinned (`scripts/run_queue.py`).
- A run that exits with an error is retried once with the same seed. A run that fails twice is
  reported as missing, not replaced. The batch aborts if more than 3 runs fail twice.

## Outcome

- The outcome is the final answer's score on the problem's **hidden test split**.
- After all runs, every final is re-scored together, 3 interleaved repetitions on pinned CPU pairs
  (`scripts/rescore_batch.py`). Scores are deterministic, so the repetitions also check
  reproducibility.
- **Gap closure:** g = `gap_closure(test, seed test, BEST, SCALE)`. A run with no final, or whose
  final is invalid on the test split, counts as the seed (g = 0).

## Analysis (`scripts/analyze_study2.py`)

1. **Per problem:** d_p = (mean g single − mean g team) / s_p, where s_p is the pooled within-arm sd
   of g on problem p.
2. **Overall:** D = mean of d_p over problems.
   - Test: stratified permutation (labels shuffled within each problem), two-sided, 20,000
     permutations.
   - 95% bootstrap interval: 5,000 resamples of runs within each problem and arm.
3. **Decision rules:**
   - **Established** if p < 0.05 and the interval excludes 0.
   - **General** if d_p has the sign of D on at least 75% of problems; otherwise
     **problem-dependent**.
   - If not established, the interval is reported as the bound on the quality difference, with
     the detectable size.
4. **Power:** with n·K ≈ 48 runs per arm, the smallest effect detectable at 80% power is about
   2.8·√(2/48) = 0.57 sd. For scale, Study 1 found 0.65 and Opus C2 about 0.7. The analysis code is
   checked on simulated data with planted and null effects (`tests/test_analyze_study2.py`).

**Secondary (descriptive, no tests):**
- a problem-level t-test on d_p;
- wall time;
- best visible score at matched spend (fractions of B) and at the team's median wall time;
- spend per run;
- builds per run;
- runs whose re-scored test differs from the in-run test;
- on `srbench`, Haiku (Study 1) vs Sonnet, described only.

## No peeking

- Every planned run completes before outcomes are analysed.
- During the batch only health is watched: crashes, errors, spend and the heartbeat.
- No run is added or removed based on its outcome.

## Execution and monitoring

- `scripts/pipeline.sh` runs each stage on the remote workspace without supervision:
  preflight → queue → re-score → analysis.
- On any exit it deletes the credential and writes `runs/<tag>.status`.
- A heartbeat file is rewritten every 30 s. `scripts/watch.sh` on the laptop reports finish, a stale
  heartbeat, a hung queue, or an unreachable host.
- The pipeline was rehearsed in mock mode before any spend: a normal run, a crashing job (retry and
  abort), a forced failure, a stop signal, and `kill -9`.

## Budget

Approved: cap raised from $1300 to $1750 on 2026-12-29, which leaves about $595 for Study 2.

| item | cost |
|---|---|
| pilot | about $10 |
| screen | about $85 |
| study at B = $5, K = 6, n = 8 | about $480 |
| margin | about $20 |

If B ends up above $5, n is reduced to fit, with a minimum of 6.

## Deviations

(none yet)
