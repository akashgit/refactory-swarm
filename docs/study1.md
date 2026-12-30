# Benchmark study: plan, fixed before data (pre-registration)

Drafted 2026-12-28, before any screen or study run. The problem list is filled in from the
headroom screen and the file is committed before the first study run. Changes after that are
listed under "Deviations" with reasons.

## Questions

The earlier work (RESULTS.md, re-assessment) left three claims unestablished:

- **A. Team vs one agent.** At equal dollars, does a team of 6 agents on one board (`flat`) end
  with better answers than one agent (`single`)?
- **B. Layout.** Does splitting the team into isolated groups (`islands`, 3 groups × 2) change
  the result compared with one shared board (`flat`)?
- **C. Stage allocation.** Does how agent time is split across stages matter?
  - **C1 (precondition).** Does shifting time away from building matter? `flat-think` uses fixed
    shares research 0.15, strategize 0.20, build 0.40, review 0.25. Under `rules`, `flat` builds
    about 67% of the time.
  - **C2.** Does `adaptive` allocation beat `rules` (`flat-adaptive` vs `flat`)?

## Problems

Candidates are the problem files in `benchmarks/`. A problem enters the study only if it passes the
headroom screen (`scripts/screen.sh`, `scripts/analyze_screen.py`):
- the median independent first attempt closes at most 70% of the gap between the seed and the
  reference (`BEST`);
- flat runs climb at least 0.10 beyond that.

At most one problem per family enters (the two AlgoTune stiff-ODE tasks are one family): if
several from one family qualify, the one with the largest climb is used. If more than 7 problems
qualify, the 7 with the largest climb are used. C2 from the earlier work
does not qualify (first attempts close about 80% of its gap) and is not included.

**Qualifying problems** (screen of 2026-12-28, `runs/scr.analysis.txt`; Haiku, $0.80 flat runs,
$0.30 best-of-n):

| problem | median first attempt g | flat finals g (visible) | climb | verdict |
|---|---|---|---|---|
| `srbench` (equation discovery) | 0.33 | 0.55 | +0.22 | **in** |
| `algotune_ode_stiff_vanderpol` (speed-up) | 0.54 | 1.30 | +0.76 | **in** |
| `algotune_ode_stiff_robertson` | 0.79 | 1.44 | +0.65 | out: first attempt > 0.7; same family as van der Pol |
| `ale_ahc039` (contest heuristic) | 0.87 | 1.02 | +0.15 | out: first attempt > 0.7 |
| `heurigym_pdptw` (vehicle routing) | 0.99 | 1.00 | +0.01 | out: saturated |
| `toml` (parser) | 1.00 | 1.00 | 0.00 | out: first attempt already perfect |
| `commonmark` (parser) | none | none | n/a | out: every build hit the 64k output-token limit (thinking + code) before submitting; no candidate in any run |

## Arms

All arms use Claude Haiku 5.5 and a $0.80 budget per run. All except `single` use 6 agents.

| arm | layout | stages |
|---|---|---|
| flat (reference) | flat, 6 agents | rules |
| single | single, 1 agent | rules |
| islands | islands, 3 groups × 2 | rules |
| flat-adaptive | flat, 6 agents | adaptive |
| flat-think | flat, 6 agents | fixed: research 0.15, strategize 0.20, build 0.40, review 0.25 |

## Runs

- 8 runs per arm per problem, seeds 100–107. The same seeds are used across arms.
- Each run gets its own pinned CPU block (`scripts/run_queue.py`):
  - 4 CPUs for problems with deterministic graders;
  - 8 CPUs for graders that depend on run time.
- Runs that fail for infrastructure reasons (crash, API outage) are rerun with the same seed.
- A run with no valid candidate keeps the seed's score (gap closure 0).

## Outcome

The outcome is the final answer's score on the problem's **hidden test split**. That split is never
seen or used for selection during a run. Scores are put on one scale per problem as gap closure:

    g = (test score − seed's test score) / (BEST − seed's test score)

Problems with multiplicative scores (speedups; `SCALE = "log"`, i.e. the AlgoTune tasks) use
g = log(max(score, seed) / seed) / log(BEST / seed). On those problems, a final answer that is
wrong on hidden instances scores 0 and therefore counts as no improvement (g = 0). Both rules were
set before any screen data (`swarm.problems.kit.gap_closure`).

For problems whose grader depends on run time, all finals are re-scored together with the test
grader: 3 interleaved repetitions on pinned CPUs (`REEVAL_GRADER=test
scripts/reeval_interleaved.py`). The mean of the three is used.

## Analysis

There are four contrasts, each against `flat`: `single`, `islands`, `flat-think` and
`flat-adaptive`.

1. **Per-problem effect.**

       d_p = (mean g of the arm − mean g of flat) / s_p

   s_p is the pooled within-arm standard deviation of g on problem p, across all five arms.
2. **Overall effect.** D is the mean of d_p across problems.
   - Test: a stratified permutation test that shuffles arm labels within each problem.
     Two-sided, 20,000 permutations.
   - Confidence interval: 95% bootstrap, resampling runs within each arm and problem.
3. **Multiplicity.** Holm correction across the four contrasts.
4. **Reporting.** For each problem: raw mean difference in g and d_p, both with intervals.
   Heterogeneity between problems is described, not tested.

**Power.** With K problems and 8 runs per arm, the smallest overall effect detectable at 80% power
is about 2.8 × √(2 / 8K) standard deviations: 0.63 for K = 5, 0.53 for K = 7. For scale, the
flat-vs-single difference on C2 was about 0.6 sd. Smaller effects will be reported as "not
detected (could detect ≥ X)", not as "no effect".

**What will be claimed**
- An effect is called established if its Holm-adjusted p < 0.05 and the overall confidence
  interval excludes 0.
- Otherwise the result is "not detected", with the detectable size stated.
- An overall effect that holds on most problems is described as general. One driven by one or two
  problems is described as problem-specific.

**Secondary analyses (descriptive, no tests):**
- best score so far at matched spend ($0.10, $0.20, $0.40, $0.80) from in-run scores;
- lineage diversity (effective lineages among the top 10) for islands vs flat;
- each arm's stage mix;
- whether the adaptive assessment rates different problems differently;
- wall time per arm.

## No peeking

- All planned runs are completed before outcomes are analysed.
- During the batch, only health is monitored: crashes, error counts and spend.
- No run is added or removed based on its outcome.

## Budget

5 arms × K problems × 8 runs × $0.80 = $32 per problem: $192 for K = 6, $224 for K = 7. The screen
costs about $2 per candidate problem. The total stays within the $1300 cap (about $295 left
when this plan was drafted). If spend projections exceed the cap, `flat-think` is dropped first
and the drop is recorded below.

## Deviations

1. **Two problems instead of 5–7, so 16 runs per arm instead of 8** (seeds 100–115, 160 runs,
   $128). Decided after the screen, before any study run, to recover power: the smallest overall
   effect detectable at 80% power is about 2.8 × √(2 / 32) = 0.70 sd. Conclusions cover two
   problem types (equation discovery, numerical speed-up), not "problems in general".
2. **CPUs per run: 3 for `srbench`** (deterministic grader) instead of 4, and 8 for the van der
   Pol task as planned. Single-agent runs get 2 (`srbench`) or 3 (van der Pol), because one agent
   grades one candidate at a time. This fits the batch into one night. The van der Pol outcome is
   re-scored on separate pinned CPU pairs in any case.
3. **CommonMark excluded for a framework reason**, not by the headroom rule: Claude Haiku 5.5
   could not fit a full implementation plus its thinking into one 64k-token response. Recorded as
   a limitation of single-response builds.
