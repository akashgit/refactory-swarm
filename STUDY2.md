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

- **Model: Claude Sonnet 5.5** (`claude-sonnet-5-5`) for every stage. Sonnet 5.6 is not served on
  the project's Vertex AI account (checked 2026-12-29).
- **Build effort `low`** (`--effort build=low`) in both arms. Other stages keep the framework
  defaults: research and review `medium`, strategize `high`. The reason is the pilot (below): at
  the default build effort (`high`) one build cost about $1.05.
- **Team of 4, not 6.** Our runs suggest a team needs several rounds of builds to pay off:
  - Haiku on equation discovery had about 4 rounds, and single won;
  - Haiku on van der Pol had about 6 rounds, a tie;
  - Opus on C2 had about 8 rounds, and the team won.

  At build effort `low` a Sonnet build costs about $0.11, so B = $3 buys about 27 builds: about
  7 rounds for a team of 4, and only about 4–5 for a team of 6.
- **Per-run budget B**, fixed by a pilot before the screen. The rule, fixed before the pilot:
  B = 20 × the team's measured cost per build, rounded up to $0.50, clamped to $3–$7. If B would
  exceed $7, stop and report.
- **Pilot and calibration (2026-12-29, `srbench`, before any screen run):**

  | run | build effort | spent | builds | $/build | final visible g | final test |
  |---|---|---|---|---|---|---|
  | team of 4 | high (default) | $5.35 | 5 | $1.07 | 0.36 | 0.283 |
  | single | high (default) | $4.33 | 5 | $0.87 | 0.52 | 0.431 |
  | team of 4 | medium | $2.89 | 9 | $0.32 | 0.39 | 0.338 |
  | team of 4 | low | $2.96 | 27 | $0.11 | 0.50 | 0.419 |

  - At the default effort the rule gave B ≈ $21, above the cap, so I stopped and reported.
  - With build effort `low` it gives 20 × $0.11 = $2.2, clamped to **B = $3**.
  - The user approved build effort `low` and B = $3 on 2026-12-29.
  - Zero parse failures, refusals or errors in all four runs.
  - The quality differences between rows are single runs and are not evidence. None of these runs
    count toward the screen or the study.

## Problems

Candidates, one per family (problem files in `benchmarks/`):

| candidate | family | task |
|---|---|---|
| `srbench` | equation discovery | 8 LSR-Synth systems from LLM-SRBench |
| `compress_text` | compression | lossless compressor for Python source, stdlib compressors banned |
| `graph_coloring` | graph search | fewest colours on generated graphs |
| `job_shop` | scheduling | job-shop makespan on generated instances |
| `vm_sort` | exact-cost performance | sorting program for a small VM; cost = instructions executed |
| `cifar10_numpy` | learning | CIFAR-10 classifier trained from scratch in numpy under a CPU cap |
| `lander` | continuous control | policy for a deterministic 2D lander with unobserved wind |
| `merge_puzzle` | discrete planning | policy for an original stochastic single-player puzzle |
| `logic_synth` | logic synthesis | smallest AND/OR/XOR circuits for given multi-output functions |

**Requirements for every candidate**, checked by its tests before the screen:
- **Exactly deterministic score.** Search tasks ban clocks and threads, so programs budget by
  iteration count. Harnesses fix the hash seed, seed unseeded randomness and pin BLAS to one thread.
- **Hidden validate and test splits** from held-out seeds or data.
- **Fast grading:** at most about 15 s per split on one core.
- **Strong `BEST`:** the score of our own reference solution. g > 1 is allowed.
- **Hard to game:** known cheats are rejected.

Changes from the first plan, all made before any screen data:
- The math-construction candidates (Erdős, Heilbronn) were dropped. Earlier Opus runs found them
  saturated (RESULTS.md).
- `job_shop` was added.
- `fmnist_numpy` was replaced by `cifar10_numpy`: our own references showed a ceiling within the
  compute cap.
- `msa` was replaced by `logic_synth`: a plain first attempt already closed 79–120% of the gap.
- `graph_coloring` and `logic_synth` look borderline on headroom from our own baselines; the
  screen decides.

**Grader integrity.** Red teams first got scores 200–3000× `BEST` on several graders: through
allowed stdlib modules, forged output files, `.pth` injection into the venv, list subclasses that
lie about their length, and scratch code reading hidden data from disk. Before the screen:
- **Import allowlist.** Every candidate program passes `kit.strict_use`, which also bans
  re-exported modules, private and introspection attributes, file I/O names, entropy-seeded
  generators and time limits. The BRIEF quotes the rules.
- **Harness output.** A harness's output counts only if the harness itself finishes. It is renamed
  to a secret name, and the process exits without running finalisers.
- **Process control.** Process groups are killed, and CPU, memory and file-size limits apply.
- **OS isolation on the grading machine.** Candidate programs and agents' scratch code run in Linux
  namespaces: no network, their own process table, a private /tmp, home and repo hidden, the venv
  read-only, and ASLR off. The pipeline refuses to start without this.
- **Validation.** Every grader validates output types, shapes and counts in the harness and again
  in the parent, and averages over the expected instance count.
- **Second red team.** A second, independent red team then attacked the hardened graders. It
  found code execution through string annotations (`functools.singledispatch`), dunder copying
  (`functools.update_wrapper`), unseeded generators via `numpy.random.mtrand` and `.mro()`, and CPU
  times reported from inside the candidate's process. All were fixed before the screen:
  - those routes, `type()`, metaclasses and unusual special methods are refused;
  - CPU limits are also checked against the kernel's count for the whole process tree.
- **Residual risks.** These are accepted and audited after the study by scanning every candidate
  program:
  - hard-coding answers for visible instances, which the hidden validate split guards against;
  - numpy raw-memory access through dynamically built names.

**Screen** (`scripts/analyze_screen2.py`). Rules fixed now; the model is Sonnet 5.5.
- **Stage 1:** one best-of-n run per candidate ($1.50, 4 agents). It passes if:
  - the median first attempt (valid builds) closes at most 70% of the gap between the seed and
    `BEST`; and
  - at least 50% of first attempts are valid.
- **Stage 2:** one team run and one single run at B, with build effort `low`, for each stage-1
  passer. Using both arms keeps selection neutral between them. It passes if:
  - the mean of the two finals' visible g is at least the median first attempt + 0.10; and
  - re-scored finals vary by at most 1% of the gap (sd over 3 hidden-test re-scorings divided by
    |BEST − seed test|).
- **Selection:** at most one problem per family, and at most 6 problems, taking the largest climbs.
- **If fewer than 5 problems qualify, the study is not run** and the result is reported as is.
  Bars are not relaxed.

## Runs

- Two arms: `team` (`--layout flat --agents 4`) and `single` (`--layout single`). Both use Sonnet
  5.5, `--effort build=low`, budget B = $3, seeds 200 upward (the same seeds in both arms), and
  `--max-wall 21600` as a safety stop only.
- **Runs per arm per problem:** n = min(16, ⌊$432 / (2 · K · B)⌋), where K is the number of
  qualifying problems. That is 12 for K = 6 and 14 for K = 5. The study's total is capped by the
  approved budget (below).
- Order: for each seed, for each problem, single then team. At most 32 runs at once. CPUs:
  4 per team run, 2 per single run, each pinned (`scripts/run_queue.py`).
- A run that exits with an error is retried once with the same seed. A run that fails twice is
  reported as missing, not replaced. The batch aborts if more than 3 runs fail twice.

## Outcome

- The outcome is the final answer's score on the problem's **hidden test split**.
- After all runs, every final is re-scored together, 3 interleaved repetitions on pinned CPU pairs
  (`scripts/rescore_batch.py`). Scores are deterministic, so the repetitions also check
  reproducibility.
- **Gap closure:** g = `gap_closure(test, seed test, BEST, SCALE)`. A run counts as the seed
  (g = 0) if it has no final, if its final is invalid on the test split, or if its 3 re-scorings are
  not all identical. Graders are exactly deterministic, so differing re-scorings mean the program
  used a clock or entropy source that the static checks missed.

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
4. **Power:** with n·K = 72 runs per arm (K = 6, n = 12; 70 for K = 5), the smallest effect
   detectable at 80% power is about 2.8·√(2/72) = 0.47 sd. For scale, Study 1 found 0.65 and Opus C2 about 0.7. The analysis code is
   checked on simulated data with planted and null effects (`tests/test_analyze_study2.py`).

**Secondary (descriptive, no tests):**
- a problem-level t-test on d_p;
- wall time;
- best visible score at matched spend (fractions of B) and at the team's median wall time;
- spend per run;
- builds per run;
- runs whose re-scored test differs from the in-run test;
- on `srbench`, Haiku (Study 1) vs Sonnet, described only;
- an audit of every candidate program for rule-evading code (e.g. numpy raw-memory protocols,
  dynamically built attribute names). A run whose final is found to cheat counts as the seed
  (g = 0) and is reported.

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
| pilot and effort calibration (spent) | $15.5 |
| screen: stage 1, 9 × $1.50 | about $14 |
| screen: stage 2, up to 9 × 2 × $3 | up to $54 |
| study at B = $3, K = 6, n = 12 (144 runs) | about $432 |
| margin for in-flight overshoot | about $30 |
| **total** | **about $546 of $595** |

## Deviations

Changes made after this file was first drafted, all before any screen or study run:
- **Build effort `low` and B = $3**, instead of the default effort and the expected B = $5. This
  follows the pilot gate (see "Model, team size and budget per run"), and the user approved it. The
  B rule itself is unchanged.
- **The pilot runs no longer count as `srbench`'s stage-2 screen runs**, since they used a
  different effort.
- **Runs per arm** follow from B: 12 for K = 6 (was 8), 14 for K = 5 (was 10).
- **Candidate swaps:** `fmnist_numpy` → `cifar10_numpy`, `msa` → `logic_synth` (see "Problems").
- **Grader hardening and OS isolation** (see "Grader integrity").
