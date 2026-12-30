# Swarm Refactory: results

- **Synthesis across all studies** (2026-12-29): next section. This is the current assessment. It
  supersedes the 2026-12-28 re-assessment and every earlier headline.
- **Study 2** (2026-12-29):
  - Pre-registered in docs/study2.md (frozen before the first study run) and confirmatory.
  - Sonnet 5.5, a team of 4 vs one agent at $3 per run, on 5 screened problems, 140 runs, $419.84.
  - No quality difference detected. The team is about 3.6× faster.
- **Study 1** (2026-12-29):
  - Pre-registered (docs/study1.md): Haiku, 2 problems, 160 runs, $126.63.
  - Exploratory: two problems cannot support general claims.
- **Benchmark screen** (2026-12-28): it chose Study 1's problems.
- **Re-assessment** (2026-12-28): superseded by the synthesis.
- **Adaptive allocation check** and **all configurations** (2026-12-28): 60 Haiku runs, ≈ $48.
- **Iteration 3** (2026-12-27): Haiku, flat vs single and best-of-n on C2 and C1, $41.69.
- **Iteration 2** (2026-12-25/26): 33 new C2 runs and 5 screened problems, ≈ $915 of model spend at
  list prices.
- **Night 1** (2026-12-24/25): 31 runs, ≈ $528.

# Synthesis: what all the studies show (2026-12-29)

No new runs: every number comes from the sections below.
- **Scale:** more than 500 runs, ≈ $1,650 of model spend, three models.
- **Rounds:**
  - Night 1 and iteration 2: Opus 5.5, $25 per run.
  - Iteration 3, all-configurations and the adaptive check: Haiku 5.5, $0.80 per run.
  - Study 1: Haiku, pre-registered.
  - Study 2: Sonnet 5.5, $3 per run, pre-registered and confirmatory.

## Team vs one agent: every comparison

d is team − single in run-to-run standard deviations; positive means the team was better.

| round | model, $ per run | problem | team | single | d | n team / single | p | note |
|---|---|---|---|---|---|---|---|---|
| Night 1 | Opus, $25 | C2 | 0.9821 | 0.9861 | – (n = 1) | 3 / 1 | – | confounded: the single run ran mostly alone, on a less loaded machine |
| Iteration 2 | Opus, $25 | C2 | 0.9880 | 0.9830 | **+1.1** | 6 / 9 | 0.03 (one-sided, uncorrected) | every parallel arm beat single on mean |
| Iteration 3 and later, pooled | Haiku, $0.80 | C2 | 0.9803 | 0.9767 | **+0.66** | 16 / 10 | 0.06 (uncorrected) | |
| Iteration 3 | Haiku, $0.80 | C1 | 0.9995 | 0.9993 | ≈ 0 | 12 / 6 | 0.20 | at the ceiling |
| Study 1 | Haiku, $0.80 | van der Pol speed-up | 1.247 | 1.225 | +0.12 | 16 / 16 | | pre-registered |
| Study 1 | Haiku, $0.80 | equation discovery | 0.408 | 0.530 | **−1.43** | 16 / 16 | | pre-registered |
| Study 2 | Sonnet, $3 | job_shop | 0.971 | 0.970 | +0.09 | 14 / 14 | | confirmatory |
| Study 2 | Sonnet, $3 | lander | 0.415 | 0.407 | +0.08 | 14 / 14 | | |
| Study 2 | Sonnet, $3 | logic_synth | 0.920 | 0.918 | +0.03 | 14 / 14 | | |
| Study 2 | Sonnet, $3 | merge_puzzle | 0.878 | 0.863 | +0.34 | 14 / 14 | | |
| Study 2 | Sonnet, $3 | vm_sort | 0.631 | 0.635 | −0.06 | 14 / 14 | | |

Study 2 combined: d = +0.10 (95% interval −0.26 to +0.44), p = 0.56.

What this says:
1. **Usually ahead, not always, and never established in general.**
   - The team was ahead in 8 of 11 comparisons, one of them C1's tie at the ceiling.
   - Each pre-registered study averaged differently. Study 1 (Haiku, two problems) leaned to
     single: D = +0.65 sd for single, p = 0.053, Holm p = 0.21. Study 2 (Sonnet, five problems)
     came out near zero.
   - Leaving out confounded night 1, three differences are large (|d| ≥ 0.6). Two favour the
     team, both on the same problem (C2, with Opus and with Haiku). One favours the single agent
     (equation discovery with Haiku).
   - Across five new problems with Sonnet, the confirmatory average is close to zero.
2. **"With Opus the team was better" is true for C2 in the controlled round.**
   - Iteration 2 used pinned CPUs and re-scored every final together. Flat beat single by +0.0050
     (d ≈ +1.1), and every parallel arm beat single on mean.
   - The single agent plateaued after about $6 of its $25, while the teams kept climbing.
   - C2 was the only Opus problem with headroom: Heilbronn, circle packing and Java build could not
     separate any arms. So there is no Opus evidence either way on other problems.
3. **Whether the team wins seems to depend on the problem, and possibly on budget depth.** This is
   a hypothesis, untested:
   - On C2, with both models, the single agent led early and the team overtook later.
   - On equation discovery with Haiku, the single agent led at every matched spend.
   - In Study 2 ($3 per run, 45–105 graded programs per run), matched-spend curves crossed with
     no consistent pattern.
4. **No legitimate pooled test exists.** Pooling these rounds formally would be post hoc: the
   designs, models, budgets and problems differ. Study 2 is the only confirmatory test of team
   vs single, and its answer is "no difference detected".

## Every other claim

| claim | evidence | status |
|---|---|---|
| A team finishes 3–5× sooner | Every round: Opus 1.0 vs 3.8 h; Haiku 0.7–0.8 vs 3.8–4.2 h; Study 1 0.4–0.7 vs 2–3 h; Study 2 3.2–4.1× | **supported** (a design property) |
| Iterating on shared work beats independent attempts (`best-of-n`) | Opus C2 p = 0.05, Haiku C2 p < 0.001, Haiku C1 p < 0.001, same direction every time | **supported** on C2/C1 with two models; not re-tested in Study 2 |
| Layout matters (flat vs islands vs swarm) | Opus iteration 2: all within 0.0024 (p > 0.29). Haiku all-configurations: within ±0.002. Study 1: islands −0.01 sd (−0.44 to +0.42) | **no difference detected** in three rounds; differences above ≈ 0.4 sd unlikely on those problems |
| Dynamic (adaptive) stage allocation helps | See below | **no gain detected** in three rounds; the mechanism was barely exercised |
| Fewer builds hurts (fixed shares, 55% build) | −0.0046, n = 4, p = 0.06, one of many tests | not established |
| Shipping code between islands hurts | Night 1, n = 2–3, p = 0.11, not reproduced | not established |
| Lower build effort is much cheaper (Sonnet) | $0.11 vs $1.05 per build; quality not worse in one run each | cost **solid**; quality descriptive |
| Cheap models can run the loop | Haiku at about 1/50 of Opus's cost per candidate | **supported** |

**Dynamic (adaptive) allocation, after the first result.** The policy rates each stage's need with
one model call, then shifts agents while the board is stalled or builds keep failing. It was tested
three times:
1. **All configurations** (C2, n = 4): +0.0027 over flat, p = 0.15. It "looked best".
2. **Follow-up check** (24 more runs): C2 +0.0001 (n = 10 vs 16, p = 0.49); C1 −0.0001 (p = 0.63).
   The early lead did not hold.
3. **Study 1** (pre-registered, van der Pol and equation discovery, 16 runs each): +0.11 sd vs flat
   (95% interval −0.31 to +0.53, Holm p = 1.0).

It was then left out of Study 2, so that the budget could power the team vs single comparison.

The deeper problem is that the policy barely adapts. Across all 53 adaptive runs on four
problems (49 flat-adaptive, 4 swarm-adaptive), the up-front ratings put build at 61–80% of tasks.
All 17 flat-adaptive runs on C1 and C2 gave the identical rating. Usually the rating was research 2,
strategy 2, build 3, review 2. On van der Pol it more often rated research 1. So it has never been
tested on problems whose stage needs truly differ, such as software tasks where research and
review should matter more. "No gain detected" here means "not yet given a real chance", not
"shown useless".

## Lessons that hold regardless

- **Benchmarks saturate fast.** Before the screened suite, 8 of 9 problems could not separate
  configurations. With Sonnet, 4 of 9 new candidates failed the headroom screen.
- **Graders get gamed.** Red teams beat our first graders by 200–3000×. Candidate code now runs
  isolated and under an import allowlist.
- **Measurement must be exactly repeatable.** Graders that use time limits drift with machine
  load; night 1's single-agent "win" is the likely example. Study 2's graders repeat exactly.

## What would settle the open questions (not run)

1. **Depth.** Does the team pull ahead at larger budgets, where a single agent plateaus? For
   example Sonnet at $10–25, or Opus, on problems where single plateaus, pre-registered.
2. **Software tasks**, Refactory's own target, with hidden tests. This is also where adaptive
   allocation would get a real test.
3. **Adaptive allocation** only on problems whose stage needs differ, and only after checking
   that its ratings actually differ between them.

# Study 2: team of 4 vs one agent, Claude Sonnet 5.5 (2026-12-29; pre-registered, confirmatory)

**Question** (docs/study2.md, frozen before the first study run): at equal dollars, does a team of 4
agents on one shared board (`flat`) end with better hidden-test answers than one agent (`single`)?

**Answer: no difference was detected, and the team was about 3.6× faster.** By the outcome table fixed in
advance, the recommendation is to use the team for speed, at quality equal within the interval
below.

## Setup

- **Model and budget:** Claude Sonnet 5.5 for every stage, with build effort `low`. $3 per run (B).
- **Problems:** the 5 that passed a pre-registered headroom screen out of 9 candidates. Each is
  from a different family, and each has hidden validate and test splits and exactly repeatable
  scores.
- **Runs:** 14 runs per arm per problem, seeds 200–213, 140 runs in total. All finished, with no
  retries and no failures. Spend was $419.84, about $3.00 per run in both arms.
- **Outcome:** gap closure g on the hidden test split, from the seed program (0) to our reference
  solution `BEST` (1).
  - Every final was re-scored 3 times on pinned CPUs. All 140 repeated exactly, none was invalid,
    and all matched the in-run test score.
  - The pre-registered audit of all 6,646 graded programs (`scripts/audit_programs.py`) flagged
    no final. Of all graded programs, 47 broke the import rules and had been rejected by the graders.
- **Integrity:** before the study, two red teams attacked the graders. Every hole they found was
  fixed, and candidate code ran isolated (docs/study2.md, "Grader integrity").

## Primary result

| problem | single g (mean ± sd) | team g (mean ± sd) | difference in g | d_p (single − team) |
|---|---|---|---|---|
| job_shop | 0.970 ± 0.017 | 0.971 ± 0.009 | −0.001 | −0.09 |
| lander | 0.407 ± 0.131 | 0.415 ± 0.079 | −0.009 | −0.08 |
| logic_synth | 0.918 ± 0.062 | 0.920 ± 0.044 | −0.002 | −0.03 |
| merge_puzzle | 0.863 ± 0.039 | 0.878 ± 0.047 | −0.015 | −0.34 |
| vm_sort | 0.635 ± 0.072 | 0.631 ± 0.076 | +0.005 | +0.06 |

n = 14 per cell.
- **D = −0.10 sd** (a negative sign favours the team).
  - 95% bootstrap interval: −0.44 to +0.26.
  - Stratified permutation test: p = 0.56.
  - **Not established.** The study could detect |D| ≥ 0.47 sd at 80% power.
- **Bound on the difference:** within 95% confidence, the team is not better by more than 0.44 sd
  and a single agent is not better by more than 0.26 sd. In raw terms, the arms differ by at most
  0.015 of the gap on every problem.
- **Direction:** the team's mean is higher on 4 of 5 problems, but every difference is small. The
  problem-level t-test agrees: t = −1.44, p = 0.22.

## Secondary results (descriptive)

| problem | wall time single / team (h) | speed-up | builds single / team | best visible score at the team's median wall time, single / team |
|---|---|---|---|---|
| job_shop | 0.61 / 0.18 | 3.4× | 39.6 / 34.5 | 0.890 / 0.892 |
| lander | 0.28 / 0.08 | 3.5× | 45.6 / 43.9 | 17.8 / 29.7 |
| logic_synth | 0.33 / 0.08 | 4.1× | 54.1 / 45.1 | 0.817 / 0.873 |
| merge_puzzle | 0.60 / 0.19 | 3.2× | 56.9 / 59.1 | 11382 / 11899 |
| vm_sort | 0.36 / 0.09 | 4.0× | 57.9 / 55.1 | 2.49 / 2.89 |

- **Speed.** The team finished 3.2–4.1× sooner on every problem. At the moment the team finished,
  the single agent had reached a lower visible score on all five.
- **Spend parity.** Both arms spent their $3, $2.98–$3.05 on average, and made a similar number of
  builds.
- **Matched spend.** At each fraction of the budget, the two arms' best visible scores were close,
  and neither led consistently. At 1/8 of the budget the single agent led on 3 of 5 problems; at
  the full budget the team led on 2.

## Before the study: pilot, effort and screen (details in docs/study2.md)

- **Pilot.** At Sonnet's default build effort (`high`), one build cost about $1.05. At `low` it cost
  $0.11, and the one calibration run at `low` scored no worse than the default-effort team run.
  The pre-registered budget rule
  therefore gave B = $3 at effort `low`, approved by the user before the screen.
- **Screen.** 27 runs, $67.39.
  - Qualified: vm_sort, job_shop, logic_synth, merge_puzzle and lander.
  - Failed on headroom: compress_text, graph_coloring and cifar10_numpy. Sonnet's first attempts
    already closed ≥ 0.80 of the gap.
  - Failed on climb: srbench improved by just under the required 0.10.
- **Graders.** Red teams first got scores 200–3000× `BEST` from 4 of the 9 candidate graders. That
  led to the OS isolation and import allowlist now in the framework.

## What it means, and its limits

- **Combined with earlier work:**
  - *Quality.* A team of 4 agents on one board matches one agent at equal dollars. Across 5 varied
    problems with Sonnet 5.5, the difference is at most a few tenths of a run-to-run sd.
  - *Speed.* The team reaches its result in about a quarter of the wall time.
  - *Best-of-n.* Iterating on shared work still beats independent attempts (earlier sections).
- **Study 1 does not replicate.** Study 1's lean toward a single agent (Haiku, D = +0.65, not
  significant) does not hold here: D = −0.10 with a tighter interval.
- **The default is now 4 agents** for single-board layouts, the size tested here.
- **Limits:**
  - one model, one budget ($3, with build effort `low`) and one team size;
  - numerical, search and policy problems, not software tasks;
  - two problems (job_shop, logic_synth) had arms near `BEST`, though g can exceed 1 and the arms
    did not cluster at a ceiling;
  - "not detected" is not "no effect". Differences smaller than about 0.44 sd in the team's favour
    or 0.26 sd in the single agent's remain possible.

# Study 1: team vs single, layout and stage allocation (2026-12-29; exploratory)

Pre-registered in docs/study1.md. Claude Haiku 5.5, $0.80 per run, 16 runs per arm on each of the two
problems that passed the screen. The outcome is the final answer's gap closure g on the hidden test
split. For the van der Pol speed-up, every final was re-timed together (3 interleaved
repetitions on pinned CPU pairs) and the mean is used. 160 runs, all completed with no errors,
$126.63. Analysis: `scripts/analyze_study.py` → `runs/st.analysis.txt`.

| problem | flat | single | islands | flat-think | flat-adaptive |
|---|---|---|---|---|---|
| van der Pol speed-up (g, mean ± sd) | 1.247 ± 0.136 | 1.225 ± 0.346 | 1.253 ± 0.130 | 1.246 ± 0.106 | 1.228 ± 0.107 |
| srbench (g, mean ± sd) | 0.408 ± 0.080 | 0.530 ± 0.121 | 0.404 ± 0.070 | 0.419 ± 0.063 | 0.436 ± 0.080 |

Contrasts against flat (D = mean over problems of the standardised difference; Holm across four):

| arm | D (sd units) | 95% CI | p | Holm p | per problem (vdP, srbench) |
|---|---|---|---|---|---|
| single | +0.65 | +0.11 to +1.49 | 0.053 | 0.21 | −0.12, +1.43 |
| islands | −0.01 | −0.44 to +0.42 | 0.97 | 1.00 | +0.03, −0.04 |
| flat-think | +0.06 | −0.33 to +0.46 | 0.74 | 1.00 | −0.01, +0.13 |
| flat-adaptive | +0.11 | −0.31 to +0.53 | 0.59 | 1.00 | −0.10, +0.32 |

What it shows, and what it does not:

- **Nothing is established.** With two problems the smallest detectable effect was 0.70 sd.
- **Single vs team.** One agent did clearly better on equation discovery (+0.12 g, d = +1.43)
  and about the same on the speed-up (d = −0.12). The single agent's best-so-far was ahead at
  every matched spend ($0.10 to $0.80) on both problems. Teams finished in 0.4–0.7 h; single
  agents took 2.0–3.0 h.
- **Layout and stage allocation.** Islands, think-heavy fixed shares and adaptive allocation
  all landed within about ±0.4 sd of flat. Effects of that size or smaller cannot be ruled out.
- **Measurement.** The controlled re-timing gave the same conclusions as the timings taken at
  the end of each run.
- **Process failure.** The first re-timing attempt failed: it pinned CPUs 0–11, which this
  container does not allow. The failure went unnoticed for about 9 hours. It was fixed and
  re-run (`scripts/study.sh`, `STUDY_SKIP_RUNS=1`). The runs themselves were unaffected.
- **Why a second study.** The single-agent advantage may depend on the model and on the
  budget (number of build rounds). With Opus on C2 the team won; with Haiku on equation
  discovery single won. Study 2 (docs/study2.md) uses Sonnet 5.5 on more problems, all with
  deterministic scores.

# Benchmark screen (2026-12-28)

Seven new candidate problems (`benchmarks/`), screened for headroom before the study
(`scripts/screen.sh`, `scripts/analyze_screen.py`, rule fixed in advance in docs/study1.md). Each
problem got one best-of-n run ($0.30, independent first attempts) and two flat runs ($0.80).
Model: Claude Haiku 5.5; 21 runs, $13.1. g is the gap closed between the seed and `BEST`
(log scale for speed-ups).

| problem | what it is | median first attempt g | flat finals g | climb | verdict |
|---|---|---|---|---|---|
| `srbench` | discover 8 equations from data (LLM-SRBench, LSR-Synth) | 0.33 | 0.55 | +0.22 | **qualifies** |
| `algotune_ode_stiff_vanderpol` | make a stiff ODE solve faster (AlgoTune) | 0.54 | 1.30 | +0.76 | **qualifies** |
| `algotune_ode_stiff_robertson` | same family, another ODE | 0.79 | 1.44 | +0.65 | out (first attempt > 0.7) |
| `ale_ahc039` | contest heuristic, AtCoder AHC039 | 0.87 | 1.02 | +0.15 | out (first attempt > 0.7) |
| `heurigym_pdptw` | vehicle routing with time windows | 0.99 | 1.00 | +0.01 | out (saturated) |
| `toml` | TOML 1.0 parser from scratch, hidden tests | 1.00 | 1.00 | 0.00 | out (first attempt perfect) |
| `commonmark` | CommonMark parser from scratch, hidden tests | none | none | n/a | out (no candidate ever) |

What the screen shows:

- **Haiku 5.5 is strong on well-known tasks.** One build wrote a complete 550-line TOML parser
  that passes every official test, hidden ones included. A first attempt at the routing problem
  reached 99% of the best known distances. Problems need either genuinely open-ended scores
  (speed-ups, equation discovery) or real novelty.
- **`BEST` can be far below what search reaches.** The speed-up finals (170×–670×) are well past
  the strong solutions measured when the tasks were wrapped (72×, 90×). Gap closure above 1 is
  fine for comparisons, but "best known" was not a ceiling.
- **Framework limit: one response must hold the whole program.** Every CommonMark build hit the
  64k-token output limit (thinking plus code) on its first turn, so no candidate was ever graded.
  Large artifacts need multi-turn assembly (write files in parts, then submit), which the build
  loop does not support yet.
- **Graders validated before use.** Reference implementations score as expected:
  - markdown-it-py passes 652/652 CommonMark examples;
  - tomllib scores 1.0 on toml-test;
  - the routing verifier matches HeuriGym's own on 150 plans;
  - the AHC039 generator reproduces the official inputs byte for byte;
  - the true equations score 0.998 on srbench.

# Re-assessment: what the evidence supports (2026-12-28)

*Superseded by the synthesis at the top (2026-12-29).* At the time, this section superseded the
conclusions in every section below. Those sections are kept as the
experiment log, but several of their headline claims overstate the evidence.

## What was tested

About 200 runs and ≈ $1005 of model spend over four rounds: night 1 (Opus 5.5, $25 per run, 4
problems), iteration 2 (Opus, $25, C2 plus 5 screened problems), iteration 3 (Haiku 5.5, $0.80, C2,
C1, Heilbronn plus a 6-problem screen), then all nine configurations and an adaptive-allocation
check (Haiku, $0.80, C2 and C1).

## Why the evidence is weak

1. **One discriminating problem.** Of nine problems, only C2 (second autocorrelation constant)
   separated configurations.
   - C1, C3, Erdős and circle packing are near saturation: the first build reaches ≥ 0.9987 of the
     best known value.
   - Every arm reaches the optimum on Heilbronn.
   - Merit factor has floor = ceiling.
   - On Java build, every arm passes the visible tests and generalises equally.

   All separating evidence is from one numerical optimisation problem, where builds are about 70% of
   tasks. Research, strategy and review, the stages Refactory adds, barely matter there.
2. **Little headroom, even on C2.** The best candidate from a run's first build task already scores a
   median 0.939 of the best known value (n=66 Haiku runs). Finals land at 0.97–0.99. Configurations
   compete over the last few points.
3. **Too few runs for the effects that turned up.**
   - Run-to-run spread within a configuration on Haiku C2 is 0.0056 (pooled sd).
   - Smallest difference detectable at 80% power, 5% two-sided:
     - n=4 vs 16: 0.0087.
     - n=10 vs 16: 0.0063.
     - n=6 vs 6: 0.0090.
   - Observed differences between iterating configurations: ≤ 0.002.
   - Detecting 0.002 needs about 120 runs per configuration; detecting 0.003 needs about 55.
4. **Many uncorrected comparisons.**
   - The all-configurations analysis alone ran 32 one-sided tests (8 configurations × 2 references
     × 2 directions). About 1.6 would come out at p < 0.05 by chance.
   - Pooling choices were made after seeing data. Iteration 2's "parallel" group of four arms is
     one example.
5. **Optional stopping in both directions.**
   - "Adaptive is best so far" was a call at n=4 that the data could not support.
   - "Adaptive's lead was noise" was a call at n=10 that the data could not support either.
   - The honest statement is that no difference was detected and the test could not have detected
     one this small.
6. **Problem-specific mechanism tests.** The adaptive policy's up-front assessment rated both
   problems identically (research 2, strategy 2, build 3, review 2: all 16 flat-adaptive runs and 3 of 4
   swarm-adaptive). C1 and C2 are the same kind of problem, so the policy was never tested on
   problems whose stage needs differ.

## Claim by claim

| claim made earlier | status | why |
|---|---|---|
| Iterating agents beat best-of-N at equal dollars | **supported** | Haiku C2 −0.0108 (n=10 vs 16, p < 0.001); Haiku C1 −0.0008 (6 vs 12, p < 0.001); Opus C2 −0.0068 (3 vs 6, p = 0.05). Same direction in every round. Expected rather than surprising: iterating on shared feedback beats independent attempts. |
| Parallel agents finish in ~1/5 of single's wall time | **supported** | 0.7–0.8 h vs 3.8–4.2 h at $0.80; 1.0 h vs 3.8 h at $25. A design property more than a finding. |
| Flat beats a single agent on quality (pooled p = 0.004) | **not established** | Per problem: Opus C2 +0.0050 (p = 0.03), Haiku C2 +0.0036 (p = 0.06), C1 tie once one single run's re-scoring timeout is accounted for. The pooled test standardised differences by sd, which turns C1's ±0.0003 at the ceiling into "sd units". Night 1 (n=1) went the other way. Direction on C2 is consistent; magnitude and generality are unknown. |
| Layout does not matter (flat ≈ islands ≈ swarm) | **not established** | No difference detected, but the detectable difference was 0.006–0.009 and the observed ones ≤ 0.002. One problem. |
| Fewer builds hurts (flat-fixed −0.0046, p = 0.06) | **not established** | One configuration, n=4, one of 32 uncorrected tests. |
| Adaptive allocation: "best so far", then "no gain" | **not established either way** | Underpowered, and the assessment never varied across the problems tried. |
| Haiku is good enough for the swarm to beat a single agent | **not established** | Haiku C2 flat vs single p = 0.06–0.09. Haiku runs the whole loop at ~1/50 of Opus's cost, which is the defensible part. |
| Single wins at small budgets | **descriptive only** | Matched-spend curves from in-run scores; consistent across rounds, not tested formally. |
| Shipping code between islands is harmful (night 1) | **not established** | n=2–3, p = 0.11, not reproduced as a clear effect in iteration 2. |

## What would make the comparison trustworthy

1. **A benchmark suite with headroom**: 6–10 problems where a first attempt is far from the best
   known value and budgeted search still climbs. Include software tasks with hidden tests, since that
   is what Refactory is for and where non-build stages should matter.
2. **One pre-stated primary comparison** per round, with the run count set from a power estimate
   (at C2's spread, ~55 runs per arm for 0.003). With Haiku at $0.80 that is ~$45 per arm per
   problem in model spend; the binding cost is CPU time for graded programs.
3. **Effect sizes with confidence intervals**, on a scale that reflects headroom (e.g. share of
   the gap between first build and best known closed), not raw score near 1.0.
4. **Multiplicity correction** across secondary comparisons, and no pooling decided after seeing
   the data.

# Adaptive allocation check (2026-12-28)

`scripts/adaptive_check.sh`: flat vs flat-adaptive, 6 more seeds each on C2 (seeds 14–19) and on
C1 (seeds 0–5), Claude Haiku 5.5, $0.80 per run, 24 runs, $19.12. The 18 earlier C1 finals
(iteration 3) were re-scored too, now that the re-scoring bug is fixed. Analyses:
`runs/adp.analysis.c2.txt`, `runs/adp.analysis.c1.txt` (`scripts/analyze_configs.py`; its
permutation test is now exact up to 200k splits and Monte Carlo with 200k samples above that).

| problem | config | n | mean | sd | vs flat |
|---|---|---|---|---|---|
| C2 | flat | 16 | 0.9803 | 0.0042 | |
| C2 | flat-adaptive | 10 | 0.9804 | 0.0056 | +0.0001, p = 0.49 |
| C1 | flat | 12 | 0.9995 | 0.0003 | |
| C1 | flat-adaptive | 6 | 0.9994 | 0.0003 | −0.0001, p = 0.63 |

- **No difference detected** (see the re-assessment: this test could only detect ≈ 0.006). Its
  +0.0027 lead on C2 at n=4 did not hold up: the six new
  adaptive runs averaged 0.9784 and the six new flat runs 0.9799. On C1 the two are tied.
- **The up-front assessment does not tell problems apart.** All 16 flat-adaptive runs, on both
  problems, rated research 2, strategy 2, build 3, review 2, so every adaptive run started from the
  same shares. Mid-run adjustments (stall, invalid builds) did not change the outcome either.
- `rules` stays the default because it is simpler, not because adaptive was shown to be worse.
- **Updated C2 ranking** (all configurations): swarm-lessons 0.9814 (n=4), flat-adaptive 0.9804
  (10), swarm-adaptive 0.9803 (4), flat 0.9803 (16), islands 0.9799 (4), swarm 0.9787 (4),
  single 0.9767 (10), flat-fixed 0.9759 (4), best-of-n 0.9695 (10). Every iterating
  multi-agent layout is within ±0.0016 of flat (all p > 0.26). Flat > single (+0.0036,
  p = 0.06) at a sixth of the wall time; flat > best-of-n (p < 0.001).
- **C1, re-scored:** flat 0.9995 (n=12) > best-of-n 0.9987 (6, p < 0.001). Single is effectively
  tied with flat on C1. Its re-scored mean is 0.8328 only because the final program of
  `h-main-c1-single-s5` (0.9995 in the run) times out at 75 s in all three re-scoring reps; with
  the in-run score, single is 0.9993 (flat − single +0.0002, p = 0.20). Single takes 4.2 h of
  wall time against 0.8 h for flat.

# All configurations on one problem (2026-12-28)

Every file in `examples/` on C2, Claude Haiku 5.5, $0.80 per run, seeds 10–13
(`scripts/all_configs.sh`, 36 runs, ~$29); single, flat and best-of-n pooled with the six
iteration-3 runs each (same problem, model and budget). Re-evaluated finals:

| config | n | mean | sd | wall h | stage mix (research/strategize/build/review % of tasks) |
|---|---|---|---|---|---|
| flat-adaptive | 4 | **0.9833** | 0.0051 | 0.69 | 6 / 12 / 72 / 10 |
| swarm-lessons | 4 | 0.9814 | 0.0015 | 0.56 | 4 / 18 / 55 / 23 |
| flat | 10 | 0.9805 | 0.0040 | 0.70 | 1 / 8 / 66 / 25 |
| swarm-adaptive | 4 | 0.9803 | 0.0030 | 0.67 | 5 / 15 / 70 / 10 |
| islands | 4 | 0.9799 | 0.0078 | 0.66 | 3 / 15 / 58 / 24 |
| swarm | 4 | 0.9787 | 0.0063 | 0.56 | 4 / 18 / 55 / 24 |
| single | 10 | 0.9767 | 0.0071 | 4.03 | 1 / 7 / 69 / 24 |
| flat-fixed | 4 | 0.9759 | 0.0054 | 0.64 | 5 / 15 / 55 / 25 |
| best-of-n | 10 | 0.9695 | 0.0062 | 0.41 | 0 / 0 / 100 / 0 |

- **Every iterating multi-agent layout lands within ±0.002 of flat**; none separates from it
  (all p > 0.25). Layout matters much less than "agents iterate on shared work".
- **Adaptive allocation looked best here** (+0.0027 over flat, p = 0.15 at n=4); the follow-up
  above did not confirm it. In every adaptive run Haiku rated C2 research 2, strategy 2, build 3,
  review 2, which kept builds at ~72% of tasks and cut reviews to ~10%.
- **Taking agents off building hurts**: fixed shares with 55% build are below flat (−0.0046,
  p = 0.06).
- Flat > single again (pooled n=10 each, +0.0039, p = 0.08) at a sixth of the wall time;
  best-of-n is last (flat > best-of-n, p < 0.001).
- Follow-up: see the adaptive allocation check above.

# Iteration 3 (2026-12-27): the design holds on a second problem and a cheaper model

## TL;DR

*Superseded: see the re-assessment at the top. Items 1, 2 and 5 overstate the evidence.*

1. **Recommended design: flat.** One shared board, 6 identical agents running the Refactory task
   loop (research, strategize, build, review) in parallel, code scheduler, build-mode bandit. No
   islands and no global layer: across iterations 1–3 they never added anything measurable.
2. **Flat beats a single agent at equal dollars** on every problem that can separate the arms:
   pooled over Opus-C2, Haiku-C2 and Haiku-C1, +0.90 sd, p = 0.004 (Haiku alone: p = 0.02).
   Per problem the direction is the same each time; individually p = 0.03 (Opus C2), 0.09 (Haiku
   C2), 0.09 (Haiku C1).
3. **Flat beats best-of-N clearly**: pooled p < 0.0001; per problem p = 0.006 (Haiku C2), 0.001
   (Haiku C1), 0.05 (Opus C2). Iterating on a shared pool beats independent sampling.
4. **Flat finishes in about a fifth of single's wall time** (0.7–0.8 h vs 3.8–4.2 h at $0.80).
5. **It works with Claude Haiku 5.5** at ~1/50 of Opus's cost per candidate. Haiku-flat C2 at
   $0.80 (0.9803) is below Opus-flat at $25 (0.9880) but close to Opus-single at $25 (0.9830).
6. **Where single wins:** small budgets and problems with a reachable ceiling. Single leads at
   ≤1/8 of the budget everywhere, and reaches Heilbronn's known optimum first ($0.05–0.10 vs
   $0.20 for flat). All arms end at the optimum there, so Heilbronn ties at the cap.

## Setup

Claude Haiku 5.5 on Vertex (Sonnet 5.6 is not enabled on the project). Screen: 6 problems ×
{single, flat, bon} at $0.40, n=1 (`runs/h-screen.report.txt`): circle packing and Erdős are
saturated for Haiku too (first build ≥ 0.9994), c3 has little room, c1/c2/Heilbronn have room.
Main: single, flat, bon × {c2 $0.80, c1 $0.80, Heilbronn $0.40} × 6 seeds = 54 runs, ~$36, each run
on its own pinned CPU block (`scripts/h_main.sh`, `scripts/run_queue.py`); analysis
`runs/h-main.analysis.txt`. C2 and Heilbronn use the interleaved re-evaluation; c1 uses the in-run
score (see Known issue), which matched re-evaluation to ~1e-4 on every pinned run checked.

## Results

| problem (Haiku) | single | flat | bon | flat − single | flat − bon | wall h (s / f / b) |
|---|---|---|---|---|---|---|
| C2 ($0.80) | 0.9751 | **0.9803** | 0.9686 | +0.0052, p = 0.088 | +0.0117, p = 0.006 | 3.8 / 0.7 / 0.4 |
| C1 ($0.80) | 0.99933 | **0.99967** | 0.99867 | +0.00033, p = 0.088 | +0.00100, p = 0.001 | 4.2 / 0.8 / 0.8 |
| Heilbronn ($0.40) | 1.0000 | 1.0000 | 1.0000 | tie (all at optimum) | tie | 2.1 / 0.4 / 0.6 |

Matched spend (mean best so far, in-run): single leads at 1/8 of the budget on all three problems;
flat overtakes by 1/4 (C2) or at the cap (C1), the same crossover Opus showed on C2 at $12.50 of
$25. Single − bon is positive too (C2 p = 0.07, C1 p = 0.009): iteration matters for Haiku.

## Re-scoring bug (found and fixed)

`scripts/reeval_interleaved.py` scored every c1 final 0 (`scorer error: FileNotFoundError: '1'`).
Cause: running `python scripts/x.py` puts `scripts/` first on the import path, and the new job
queue was named `scripts/queue.py`, so scipy's `import queue` (inside the c1 scorer) ran the queue
script, which tried to open its first argument (`'1'`) as a jobs file. C2 and Heilbronn do not use
scipy, so they were unaffected. Fixed by renaming it `scripts/run_queue.py`; a test now fails if any
script shadows a standard-library module. Runs were never affected, only the separate re-scoring.

# Iteration 2 (2026-12-25/26)

All iteration-2 runs used branch `next` and ran on a remote CPU cluster CPU workspace, not the Mac. Each run
had its own `taskset` CPU block (2 CPUs per slot plus 2 for the controller), so every program in
every arm got the same compute. Model, efforts and the $25 budget per run are the same as night 1.
The scripts are on `next`: `iter2_c2.sh`, `iter2_c2b.sh`, `iter3_c2.sh`, `iter2_screen*.sh`,
`analyze_iter2.py`, `mechanism.py` and `merge_reeval.py`. Raw runs are under `runs/i2-*`,
`runs/i2b-*` and `runs/i3-*`.

**Authoritative numbers.** All 47 C2 finals (night 1's 14 and iteration 2's 33) were re-run together
in one interleaved session. Each final was evaluated 3 times, once on each of three pinned CPU
pairs (`runs/c2-final.reeval.json`, `runs/c2-final.analysis.txt`). Score = C2 / 0.96359.

## TL;DR

*Superseded: see the re-assessment at the top. Item 1 pools arms chosen after seeing the data and
is uncorrected for the other comparisons; item 2 is "no difference detected", not "no difference".*

1. **Parallel iteration beats a single agent at equal dollars, in about a quarter of the time.**
   The four parallel arms that iterate (flat, islands, nomig, flatcum) average 0.9869 over n=21.
   The single agent averages 0.9830 over n=9. The difference is +0.0039 (exact permutation
   p = 0.021), and 74% of parallel runs beat a randomly chosen single run. Wall time is 0.9–1.1 h
   against 3.8 h. This reverses night 1, where single led at n=1.
2. **Structure adds nothing measurable at this scale.** Flat (one shared pool, 6 slots) scored 0.9880,
   islands 0.9872, lessons-only swarm 0.9856, and flat with the old bandit 0.9868. The structured
   arms (islands and nomig, n=12) trail the unstructured ones (flat and flatcum, n=9) by 0.0012.
   Migrating lessons is no better than isolation (−0.0015, p ≈ 0.3). The island layer and global
   layer are complexity without a measured payoff at K=3 and $25.
3. **Iteration is the active ingredient; parallel sampling alone is not.** Best-of-N (0.9812) is the
   lowest arm, and single (0.9830) is not distinguishable from it (p = 0.29).
4. **The windowed mode bandit changes behaviour, not outcomes.** In flat, it raised crossover from
   17% to 31% of builds and record-setting crossovers from 2 to 43. Flat with the night-1 cumulative
   bandit nonetheless scores the same (0.9868 vs 0.9880, p = 0.39). What separates night 1's flat
   (0.9820) from iteration 2's flat (0.9874 for flat and flatcum together, p = 0.055) is therefore
   the run conditions, not the code.
   - Night 1's Mac was CPU-starved by our own controllers: unpinned OpenBLAS spun one thread per
     core. That degraded the time-bounded in-run evaluations, and with them selection.
   - Inference, not proven: night 1's single agent spent most of its 4.9 h running alone after the
     other arms had finished, so it got better conditions. That likely explains why it won.
5. **The gap opens with budget.** At matched spend, single leads at $2.5 and ties at $6.25, then
   flattens (0.980 → 0.983 from $6 to $25). The parallel arms keep climbing to 0.986–0.988, so larger
   budgets should widen the gap. This is the next thing to test.
6. **New problems: none passed the headroom screen.**
   - C1, C3 and Erdős minimum overlap are saturated: the first build reaches ≥ 0.9987 of
     AlphaEvolve's bound for about $0.50, and bon ≥ single.
   - The binary merit factor was chosen because it is after the model's cutoff: OpenAI's October
     2026 release (github.com/openai/math, family 076) proves merit factors are unbounded.
     It fails the opposite way, with floor equal to ceiling. Every arm hits the Legendre-type
     construction (F = 6.33 at N = 307) and nothing beats it. The proof is existential, and search
     cost grows about as 1.34^N. "Unseen" is not enough: a benchmark needs a graded climb within
     budget.
7. **Measurement is now clean.**
   - With pinned threads and per-run CPU blocks, in-run scores agree with the re-evaluation
     (islands 0.9873 vs 0.9872).
   - Night 1's finals re-scored on remote CPU cluster match their Mac re-evaluation, typically within
     0.0005 (at most 0.0014).

## Final C2 table (all finals re-run together; $25 per run)

| code | arm | n | mean ± sd over runs | wall h | runs |
|---|---|---|---|---|---|
| next | flat | 6 | **0.9880 ± 0.0051** | 1.08 | 0.9954, 0.9900, 0.9896, 0.9876, 0.9853, 0.9801 |
| next | islands | 6 | 0.9872 ± 0.0043 | 1.00 | 0.9926, 0.9921, 0.9870, 0.9852, 0.9832, 0.9829 |
| next | flatcum (flat, cumulative bandit) | 3 | 0.9868 ± 0.0056 | 0.92 | 0.9906, 0.9894, 0.9804 |
| next | nomig (swarm, lessons only) | 6 | 0.9856 ± 0.0051 | 0.98 | 0.9917, 0.9893, 0.9876, 0.9862, 0.9800, 0.9789 |
| next | single | 9 | 0.9830 ± 0.0041 | 3.81 | 0.9891, 0.9879, 0.9871, 0.9825, 0.9823, 0.9816, 0.9810, 0.9786, 0.9773 |
| next | bon | 3 | 0.9812 ± 0.0037 | 0.90 | 0.9841, 0.9825, 0.9770 |
| night 1 | single | 1 | 0.9863 | 4.85 | |
| night 1 | islands / nomig | 2 / 2 | 0.9853 / 0.9854 | 1.0 | |
| night 1 | swarm / flat / bon | 3 / 3 / 3 | 0.9823 / 0.9820 / 0.9801 | 1.2–1.3 | |

**Exact one-sided permutation tests on run means.** None is corrected for multiplicity. The
pre-planned question since night 1 is parallel vs single.

| comparison | diff | p |
|---|---|---|
| parallel iterative (n=21) > single (n=9) | +0.0039 | **0.021** |
| flat > single | +0.0050 | 0.032 |
| islands > single | +0.0041 | 0.044 |
| islands > bon / flat > bon | +0.0059 / +0.0068 | 0.048 / 0.048 |
| single > bon | +0.0018 | 0.29 |
| flat > islands | +0.0009 | 0.38 |
| islands > nomig (isolation vs lessons) | +0.0015 | 0.29 |
| structured (islands + nomig) > flat + flatcum | −0.0012 | 0.72 |
| flat (windowed) > flatcum (cumulative) | +0.0012 | 0.39 |
| flat + flatcum (iter 2) > flat (night 1) | +0.0056 | 0.055 |

**Best score so far at matched spend** (in-run local grader, mean over runs, from each run's
trajectory):

| arm | @$2.5 | @$6.25 | @$12.5 | @$25 |
|---|---|---|---|---|
| single (n=9) | **0.9757** | **0.9804** | 0.9812 | 0.9830 |
| islands (6) | 0.9652 | 0.9794 | 0.9817 | 0.9873 |
| nomig (6) | 0.9761 | 0.9780 | 0.9828 | 0.9856 |
| flat (6) | 0.9739 | 0.9791 | 0.9836 | **0.9880** |
| flatcum (3) | 0.9748 | 0.9787 | 0.9859 | 0.9868 |
| bon (3) | 0.9748 | 0.9788 | 0.9808 | 0.9812 |

**Mechanism** (`scripts/mechanism.py`): build mix, the modes that set run records, and the lineage
depth of the final best.

| group | builds new / refine / crossover | records by new / refine / crossover | depth of final best |
|---|---|---|---|
| next/flat | 0.20 / 0.50 / 0.31 | 7 / 58 / 43 | 5–8 |
| next/flatcum | 0.18 / 0.64 / 0.17 | 2 / 35 / 2 | 4–7 |
| next/islands | 0.49 / 0.20 / 0.31 | 24 / 7 / 38 | 3–8 |
| next/nomig | 0.52 / 0.26 / 0.22 | 25 / 15 / 11 | 2–5 |
| next/single | 0.18 / 0.39 / 0.43 | 18 / 55 / 101 | 10–21 |
| night1/islands | 0.51 / 0.35 / 0.14 | 11 / 4 / 0 | 1–2 |

The single agent builds the deepest lineages (10–21 steps), yet plateaus after about $6. Depth
alone is not enough. The winning arms combine parallel lineages with refine and crossover chains
5–8 deep.

## Headroom screens ($10 per arm)

| problem | single best | bon best | first build | verdict |
|---|---|---|---|---|
| c1 (first autocorrelation, ref. AlphaEvolve 1.5053) | 0.99911 | 0.99801 (stopped at $3.40) | 0.99867 | saturated |
| c3 (third autocorrelation, ref. 1.4557) | 0.99800 | 0.99888 (stopped at $3.75) | 0.99535 | saturated |
| erdos (minimum overlap, ref. 0.380924) | 0.99997 | 0.99992 (stopped at $3.14) | 0.99933 | saturated |
| merit307 (binary merit factor, ref. 6.3421) | 0.99804 | 0.99804 | 0.99804 | floor = ceiling |
| merit4099 | 1.00906 | 1.00906 | 1.00906 | floor = ceiling |

At N=307, 46 of 48 bon candidates returned exactly F = 6.329684 (E = 7445). Offline probes
using the agents' own tabu search gained nothing in 5 min at N=307, nothing at N=151 or N=211,
and 5.46 → 5.84 at N=101 in 45 s.

## Infrastructure findings

- **Self-inflicted load.** The controller scores candidates in-process (`numpy.convolve` up to
  N = 200k), and unpinned OpenBLAS spun about 27 cores per controller. The first remote CPU cluster launch
  had 9 controllers using all 140 cores, and candidate programs got 2.6× less CPU. The fix,
  `swarm/__init__.py`, pins threads to 1 and cut controller CPU from 139 cores to 0.1. The same bug
  very likely drove the Mac's load of 20–180 and its heat on night 1. The aborted batch cost $15.89.
- **Per-run CPU blocks.** Each run uses `taskset` with `scripts/cpuset.py`. A greedy program in one
  run cannot slow another run, and per-program compute is equal across arms.
- **Parallel re-evaluation.** One process per CPU pair (`REEVAL_OUT`, then `merge_reeval.py`)
  cut 47 × 3 evaluations to about 45 min.

---

# Night 1 (2026-12-24/25)

Status: **complete** for the first night (31 runs, ≈ $528 of model spend at list prices).
Design: `docs/design.md` (§6 = revisions from these results). Raw runs: `runs/<name>/`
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
- **Models available on the Vertex project used:**
  - working: opus-5-5, sonnet-5-5, sonnet-5, opus-4-8, haiku-5-5
  - 404: Opus/Sonnet 5.6 and Opus 5
  - 429, zero quota: Fable 5.x
  - 403, needs a data-sharing setting: Mythos 5.2

  No project settings or quotas were changed.
