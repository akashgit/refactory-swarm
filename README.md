# Swarm Refactory

A team of identical Claude agents works your problem through the stages of
[Refactory](https://github.com/boston-harness-group/refactory): research, strategize, build and
review. It runs under a hard dollar budget. You bring a problem: a statement, a starting program
and an automatic grader. You get back the best program found and a full log of the run.

The stages are task types that any agent can take, not specialist agents. How the agents are
arranged, and how their time is split across stages, are both configurable.

**What the experiments show** (more than 500 runs with Claude Opus, Sonnet and Haiku; details in
[`RESULTS.md`](RESULTS.md)):
- **Speed.** A team of 4 matches one agent's quality at the same price and finishes about 3.6×
  sooner. This comes from a pre-registered study: Sonnet 5.5, 5 problems, 140 runs.
- **Iteration.** Agents iterating on shared work beat independent attempts at equal dollars.
- **Not shown.** That a team gives *better* answers in general: it depends on the problem. Also,
  no layout or stage-allocation policy has been shown to beat another.

**Now part of Refactory.** Since 2027-01-01 the team method is built into
[Refactory](https://github.com/boston-harness-group/refactory). It is opt-in, and Refactory's
normal runs are unchanged. There are three routes:
- `refactory optimize <package>/<mode> --strategy team` puts a team on a scored search;
- `refactory design "<what you want>" --check "<test command>" --mode team_design/design` has a
  team build a design run's first attempt, graded by tests you approve;
- a Swarm problem file becomes a Refactory package.

See Refactory's [team section](https://github.com/boston-harness-group/refactory/blob/main/refactory/docs/outer-loop.md#the-team---strategy-team).
This repository stays the research prototype and the home of the studies.

**Status:** research prototype. Everything below runs, has tests, and has been used in the
studies. It has been tested on optimisation, search, control and synthesis problems with
automatic scores, not yet on everyday software tasks.

| document | for |
|---|---|
| [`AGENTS.md`](AGENTS.md) | coding agents (and people) using the repo: setup, problem files, safety, config, outputs |
| [`RESULTS.md`](RESULTS.md) | every experiment, newest first; the top section is the current assessment |
| [`docs/study2.md`](docs/study2.md), [`docs/study1.md`](docs/study1.md) | the two pre-registered study protocols |
| [`docs/design.md`](docs/design.md) | the original design proposal and its revisions |
| [`docs/status.md`](docs/status.md) | where the project stands and the open questions |

## Use it with a coding agent

Point your coding agent (Claude Code, Codex, Cursor, ...) at this repo. Everything it needs is
in [`AGENTS.md`](AGENTS.md): setup, how to write a problem file, cost and safety rules, the
configuration reference, and how to read the outputs. For example:

> Clone https://github.com/akashgit/refactory-swarm, read AGENTS.md, and use it to improve
> `<your problem>`. Write the problem file, check it, show me the dry run, and keep the budget
> under $1 with Haiku.

## Quick start

```bash
git clone https://github.com/akashgit/refactory-swarm && cd refactory-swarm
uv sync
ant auth login            # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
                          # (Vertex AI instead: set ANTHROPIC_VERTEX_PROJECT_ID and run
                          #  gcloud auth application-default login)

uv run swarm init problem > my_problem.py      # template: statement, seed program, grader
uv run swarm check my_problem.py               # grades the seed, no model calls
uv run swarm run --problem my_problem.py --budget 1 --model claude-haiku-5-5 --dry-run
uv run swarm run --problem my_problem.py --budget 1 --model claude-haiku-5-5
# best program: runs/<name>/final_program.py
```

Or install the command once: `uv tool install git+https://github.com/akashgit/refactory-swarm`,
then run `swarm ...` anywhere. `--budget` is required for real runs and is a hard cap. `--mock`
runs the whole pipeline with no model calls.

Other entry points:
- `swarm problems` lists built-in problems.
- `swarm init > swarm.toml` writes a commented run config.
- `swarm run --config examples/flat.toml` runs a saved config. Flags override the file, so one file
  can drive many runs (`--seed 3 --agents 9`).
- `swarm run --help` lists every option.

### Your own problem

A problem file is a plain Python module with a statement, a seed program and a grader:

```python
BRIEF = """Place 30 points in the unit square to maximise the smallest pairwise distance.
main() returns {"points": [[x, y], ...]}. Score: the smallest distance (higher is better)."""
SEED = """def main():
    return {"points": [[i / 29, (i * 7 % 30) / 29] for i in range(30)]}
"""

def score(output):            # gets the dict main() returned; or define evaluate(program_source)
    pts = output["points"]
    if len(pts) != 30 or any(not (0 <= v <= 1) for p in pts for v in p):
        return None, "need 30 points inside the unit square"
    return min(((a[0]-b[0])**2 + (a[1]-b[1])**2) ** 0.5 for i, a in enumerate(pts) for b in pts[i+1:])
```

Optional fields include `FILES` (input data), `TIMEOUT_S`, `BEST`, and the hidden graders
`validate`/`test`; see [`AGENTS.md`](AGENTS.md). Worked examples:
[`examples/problems/tsp.py`](examples/problems/tsp.py) (a `score` grader, with input data passed in
through `FILES`) and [`examples/problems/compress.py`](examples/problems/compress.py) (an `evaluate`
grader that runs candidates in separate processes so they cannot cheat).

**Safety:** candidate programs and agents' scratch code are model-written code run on your machine.
- **Everywhere:** each runs in a subprocess with a timeout and a CPU-time limit.
- **On Linux:** they also run in user namespaces, with no network, their own process table, a
  private /tmp, the home directory and the repo hidden, and the Python environment read-only.
  Set `SWARM_ISOLATE=1` to make this mandatory.
- **On macOS:** there is no isolation.

This is not a hardened sandbox; use a container or VM if that matters.

**Benchmarks:** `benchmarks/` holds the graders screened for Study 2. Each has:
- hidden validate and test splits;
- exactly repeatable scores;
- tests against known exploits.

| problem | task |
|---|---|
| `vm_sort` | sort on a small VM; cost is the number of instructions executed |
| `job_shop` | job-shop scheduling |
| `logic_synth` | smallest circuits for given functions |
| `merge_puzzle` | policy for a stochastic puzzle |
| `lander` | control policy for a 2D lander |
| `srbench` | equation discovery |
| `compress_text` | lossless compression of Python source |
| `graph_coloring` | graph colouring |
| `cifar10_numpy` | CIFAR-10 from scratch in numpy |

Run one with `uv run swarm run --problem benchmarks/job_shop.py --budget 3 ...`.
`src/swarm/problems/kit.py` has the helpers for writing graders like these.

The folder also holds the earlier Study 1 candidates. They are less hardened: they run in a
separate process but have no import allowlist.
- `algotune_ode_stiff_vanderpol` and `algotune_ode_stiff_robertson` (speed-ups);
- `ale_ahc039` (a contest heuristic);
- `heurigym_pdptw` (vehicle routing);
- `toml` and `commonmark` (parsers with hidden tests).

## How it works

Every agent runs the same program. When an agent is free, its **board's scheduler** (plain code)
decides which stage it works on next, from the board's state and the stage-allocation policy:

- **research**: write notes on known results, techniques and pitfalls;
- **strategize**: propose an approach that differs from those already tried;
- **build**: implement, run and grade candidates (a tool loop; new lineage, refine, or crossover,
  chosen by a bandit that tracks which build mode has been paying off);
- **review**: diagnose a strong candidate and say what to fix next.

There are no per-stage teams. A board is one shared factory floor: notes, strategies, candidates
with their lineage, and reviews, all visible to every agent on it.

### Layouts (how agents are arranged)

| layout | what it is | evidence so far |
|---|---|---|
| `flat` (default, 4 agents) | all agents share one board | the reference; simplest layout that iterates |
| `islands` | agents split into isolated groups, each with its own board and angle of attack | no difference from flat detected in three rounds (Opus, Haiku; differences under about 0.4 sd not ruled out) |
| `swarm` | islands + a coordinator: distils lessons, passes them (and optionally each group's best result) to the next group, moves agents to the improving group, restarts stalled groups | no difference from flat detected (C2 only) |
| `single` | one agent does every stage itself | same quality as a team of 4 in the pre-registered study, at 3–4× the wall time; better or worse on some single problems in earlier rounds |
| `best-of-n` | independent attempts that share nothing, keep the best (baseline) | clearly worst every time it was tested |

Islands and the swarm coordinator come from evolutionary search (island models keep
sub-populations diverse so the whole team does not converge on one idea). In our tests a single
shared board did about as well. Whether they help where diversity matters more is open.

### Stage allocation (how agent time is split across stages)

| `[stages] allocation` | behaviour |
|---|---|
| `rules` (default) | research once, keep two strategies open, review about one strong candidate per three builds, otherwise build |
| `fixed` | target shares of tasks, e.g. `shares = { research = 0.05, strategize = 0.15, build = 0.55, review = 0.25 }`; each free agent takes the feasible stage furthest below its share |
| `adaptive` | one up-front model call rates how much this problem needs each stage (0–3) and sets starting shares; during the run, research and strategy get more agents while the board is stalled, review gets more while builds keep failing (build never drops below 40%). No gain detected in three tests on four problems. But its ratings barely varied (builds got 61–80% of tasks every time), so it is untested where stage needs really differ |

Per-stage models and effort: `[models] review = "claude-opus-5-5"`, `[effort] build = "high"`
(or `--route review=... --effort build=...`), e.g. a cheap builder with a stronger reviewer.

### Example configurations

`examples/` has one file per configuration run in `RESULTS.md`: `single`, `flat`,
`flat-adaptive`, `flat-fixed`, `islands`, `swarm`, `swarm-lessons`, `swarm-adaptive`,
`best-of-n` (C2, Haiku, $0.80). It also has `tsp.toml` and `compress.toml`, which use the
example problem files.

## What the experiments do and do not show

Details and numbers are in `RESULTS.md`. Its top section, a synthesis of every study so far, is the
current assessment.

**What holds up**
- **Team vs one agent (Study 2).** A team of 4 agents on one board matches one agent on quality at
  equal dollars, and finishes in about a quarter of the wall time.
  - The study was pre-registered: Claude Sonnet 5.5, $3 per run, 5 problems with hidden test
    splits, 140 runs.
  - Difference in quality: D = −0.10 run-to-run sd (95% interval −0.44 to +0.26). That is at most
    0.015 of the gap from the seed to our reference solution on any problem.
  - The team was 3.2–4.1× faster on every problem.
- **Iterating vs independent attempts.** Agents that iterate on shared work beat independent
  attempts that share nothing (`best-of-n`) at equal dollars.
- **Cost.** The system runs end to end with Claude Opus 5.5, Sonnet 5.5 and Haiku 5.5 under a
  dollar budget. With Sonnet, `--effort build=low` made builds about 10× cheaper than the default
  effort ($0.11 vs $1.05). Study 2 used it.

**Recommendation:** use `flat` with 4 agents (the default) when wall time matters. One agent
(`single`) gives the same quality at the same price if you can wait about 4× longer.

**What is not established**
- **When a team beats one agent.** The earlier, exploratory rounds disagree by problem.
  - Clearly ahead: one problem, C2, with Opus (d ≈ +1.1) and with Haiku (d ≈ +0.7). There the
    single agent plateaued while teams kept climbing, so larger budgets may favour the team.
  - Clearly behind: equation discovery with Haiku (d ≈ −1.4).
  - Neither pattern has been tested in a pre-registered study.
- **Small quality differences.** "Not detected" is not "no effect". Differences smaller than about
  0.44 sd in the team's favour or 0.26 sd in the single agent's remain possible.
- **Layouts and stage allocation.** That any layout (`flat`, `islands`, `swarm`) or stage-allocation
  policy beats another. Study 1 (Haiku, 2 problems) found all within about ±0.4 sd of `flat`.
  - Adaptive stage allocation was tested three times, and no gain was detected.
  - Its up-front ratings, however, barely differed between problems: builds got 61–80% of tasks
    every time. So it has not had a real test.
- **Other models, budgets and team sizes.** Study 2 used Sonnet 5.5, $3 per run and 4 agents.
- **Software tasks.** Refactory's own target is software tasks, where research, strategy and
  review should matter more. The team's quality and speed there are unmeasured. Study 2's
  problems are optimisation, search, control and synthesis tasks with automatic scores.
  - Inside Refactory, real runs on small software tasks checked that the process works end to
    end. The tasks were websites, a calculator built from nothing and a math library.
  - Those runs did not compare the team with a single agent.

## Models and cost

The Claude API by default; Google Vertex AI when `ANTHROPIC_VERTEX_PROJECT_ID` is set
(`src/swarm/llm.py`). Experiments used three models:
- `claude-opus-5-5` (the default);
- `claude-sonnet-5-5` with `--effort build=low`, about $0.11 per build;
- `claude-haiku-5-5`, about 1/50 of Opus's cost per candidate. It runs the whole loop, but a $0.80
  Haiku run ends below a $25 Opus run.
Refusals fall back to `claude-opus-4-8` through the SDK's client-side fallback middleware. Dollar
figures use Anthropic list prices as an estimate; the budget is enforced with per-task
reservations.

## Running experiments

```bash
uv run swarm run --config examples/flat.toml --name my-run   # writes runs/my-run/
uv run swarm report runs/my-run
uv run swarm compare runs/a runs/b --at 0.2 --at 0.4         # matched-spend comparison
python3 scripts/run_queue.py jobs.txt                            # many runs, each on its own CPUs
uv run python scripts/watch.py runs/*                        # live progress
uv run pytest                                                # config, allocation and mock-run tests
```

Each run writes `runs/<name>/`: `events.jsonl` (every call, task, candidate, epoch), `objects/`
(content-addressed artifacts), `summary.json`, and the final artifact. Graded programs are
time-bounded, so compare finals from different batches only after re-running them together
(`scripts/reeval_interleaved.py`), and give concurrent runs separate CPUs (`scripts/run_queue.py`).

## Code

```
src/swarm/
  cli.py         commands: init, check, run, problems, report, compare
  config.py      TOML / flag configuration, plain-language description, template
  engine.py      runs, workers, the swarm coordinator (framing, consolidation, ring migration,
                 agent reallocation, resets, holdout gate), layouts
  island.py      a board + its scheduler (stage choice, build-mode bandit)
  stages.py      stage allocation policies: rules | fixed | adaptive
  board.py       notes, strategies, candidates (add-only, lineage), reviews
  tasks.py       task prompts and JSON schemas (the Refactory stages)
  agent.py       the one agent program: structured single calls and the build tool loop
  llm.py         Claude API / Vertex client (streaming, refusal fallback, cost accounting)
  budget.py      dollar/candidate budgets with reservations
  problem.py     the Problem protocol and lookup (built-in name or problem file)
  problems/      custom.py (your own problem files), math_tasks.py (c1, c2, c3, erdos,
                 circle_packing, heilbronn, merit*), java_build/ (30 verified build trees)
  report.py, mock.py, sandbox.py, store.py
benchmarks/      graders with hidden splits (Studies 1 and 2), each with tests
examples/        one config per tested configuration; problems/ has example problem files
scripts/         experiment queues and analyses behind RESULTS.md
tests/           pytest suite (no model calls)
docs/            design proposal, study protocols, project status
```

## Author and license

Swarm Refactory was created by **Akash Srivastava**, who also created
[Refactory](https://github.com/boston-harness-group/refactory). MIT, see [`LICENSE`](LICENSE).
