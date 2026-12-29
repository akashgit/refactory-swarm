# Swarm Refactory

A swarm version of [Refactory](https://github.com/boston-harness-group/refactory): a team of
identical agents works a problem through Refactory's stages (research, strategize, build, review).
The stages are task types any agent can take, not specialist agents. How the agents are arranged
and how their time is split across stages are both configurable.

**Status: research prototype, early evidence.** The framework works end to end and every
configuration below runs. The evidence about *which* configuration is best is weak (see
[What the experiments do and do not show](#what-the-experiments-do-and-do-not-show)): about 200
runs, but only one problem (C2) on which configurations could separate at all, and too few runs
per configuration to detect differences of the size that turned up. `flat` is the default because
it is the simplest layout that iterates, not because it was shown to beat the others.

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

**Benchmarks:** `benchmarks/` holds the graders used for Study 2. Each has hidden validate and test
splits, exactly repeatable scores and tests against known exploits:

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

| layout | what it is | evidence so far (C2 only) |
|---|---|---|
| `flat` (default) | all agents share one board | the reference; simplest layout that iterates |
| `islands` | agents split into isolated groups, each with its own board and angle of attack | no difference from flat detected (tests could only detect large ones) |
| `swarm` | islands + a coordinator: distils lessons, passes them (and optionally each group's best result) to the next group, moves agents to the improving group, restarts stalled groups | no difference from flat detected (same caveat) |
| `single` | one agent does every stage itself | similar final quality, about 5× the wall time; ahead early in a run, slightly behind at the end (not significant) |
| `best-of-n` | independent attempts that share nothing, keep the best (baseline) | clearly worst: the one robust result |

Islands and the swarm coordinator come from evolutionary search (island models keep
sub-populations diverse so the whole team does not converge on one idea). They have only been
tested on one problem, where a single shared board did about as well; whether they help where
diversity matters more is open.

### Stage allocation (how agent time is split across stages)

| `[stages] allocation` | behaviour |
|---|---|
| `rules` (default) | research once, keep two strategies open, review about one strong candidate per three builds, otherwise build |
| `fixed` | target shares of tasks, e.g. `shares = { research = 0.05, strategize = 0.15, build = 0.55, review = 0.25 }`; each free agent takes the feasible stage furthest below its share |
| `adaptive` | one up-front model call rates how much this problem needs each stage (0–3) and sets starting shares; during the run, research and strategy get more agents while the board is stalled, review gets more while builds keep failing (build never drops below 40%). Untested where it should matter: on the two (similar) problems tried, the up-front call gave the same ratings every time, and no difference from `rules` was detected |

Per-stage models and effort: `[models] review = "claude-opus-5-5"`, `[effort] build = "high"`
(or `--route review=... --effort build=...`), e.g. a cheap builder with a stronger reviewer.

### Example configurations

`examples/` has one file per configuration run in `RESULTS.md`: `single`, `flat`,
`flat-adaptive`, `flat-fixed`, `islands`, `swarm`, `swarm-lessons`, `swarm-adaptive`,
`best-of-n` (C2, Haiku, $0.80). It also has `tsp.toml` and `compress.toml`, which use the
example problem files.

## What the experiments do and do not show

Details and numbers: `RESULTS.md` (top section is the current assessment).

**What holds up**
- The system runs end to end with Claude Opus 5.5 and Claude Haiku 5.5, under a dollar budget.
  Everything except building costs about 10% of spend.
- Agents that iterate on shared work beat independent attempts that share nothing (`best-of-n`)
  at equal dollars. This held on both problems with any headroom (C2 with both models, C1 with Haiku), by
  about 1.5–2.5 run-to-run standard deviations.
- Several agents in parallel reach about the same quality as one agent in about a fifth of the
  wall time.

**What is not established**
- That any layout (`flat`, `islands`, `swarm`) or stage-allocation policy beats another.
  Differences seen were ≤ 0.002 of the best-known score. With 4–16 runs per configuration and
  run-to-run spread ≈ 0.0056, the tests could only detect differences of ≈ 0.006–0.009.
  Detecting 0.002 would take about 120 runs per configuration.
- That parallel agents beat a single agent on quality. Point estimates favour parallel on C2
  (+0.004, both models), but individual tests are p ≈ 0.03–0.09 with no correction for the many
  comparisons made, and the first night (n=1) went the other way.
- Anything beyond one problem type. Nine problems were tried. Eight could not separate
  configurations: the first build was already near the best known value, every arm reached the
  optimum, or (Java build) every arm passed the visible tests and generalised equally. All the
  separating evidence comes from C2, a numerical optimisation problem where builds are about 70% of
  the work. Refactory's own target, software tasks where research, strategy and review should
  matter more, is untested.
- Behaviour at other budgets and team sizes. Haiku runs used $0.80 and 6 agents, Opus runs $25.

**What it would take**: a benchmark suite of several problems with real headroom (including
software tasks with hidden tests), the comparison and run counts fixed in advance from a power
estimate, effect sizes with confidence intervals, and correction for multiple comparisons.

## Models and cost

The Claude API by default; Google Vertex AI when `ANTHROPIC_VERTEX_PROJECT_ID` is set
(`src/swarm/llm.py`). Experiments used `claude-opus-5-5` (default) and `claude-haiku-5-5`
(~1/50 of Opus's cost per candidate; it runs the whole loop, but a $0.80 Haiku run ends below a
$25 Opus run).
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
examples/        one config per tested configuration; problems/ has example problem files
scripts/         experiment queues and analyses behind RESULTS.md
research/        dossiers on re:factory v1, Refactory v2, named works, swarm literature
tests/           pytest suite (no model calls)
```

Design and evidence: `PROPOSAL.md`, `research/00-synthesis.md`. Experiment log: `STATUS.md`.
Guide for coding agents: `AGENTS.md`.

## License

MIT, see [`LICENSE`](LICENSE).
