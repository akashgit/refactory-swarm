# Swarm Refactory

A swarm version of [Refactory](https://github.com/boston-harness-group/refactory): a team of
identical agents works a problem through Refactory's stages (research, strategize, build, review).
The stages are task types any agent can take, not specialist agents. How the agents are arranged
and how their time is split across stages are both configurable.

Results so far (`RESULTS.md`): **one shared board ("flat") beat a single agent at equal dollars
on every problem where the configurations could separate** (pooled over Opus and Haiku runs,
p = 0.004), **beat best-of-N clearly** (p < 0.0001), and finished in about a fifth of the wall
time. It is the default. The other layouts stay available because one benchmark family is not
proof that flat always wins.

## Quick start

```bash
uv sync
ant auth login            # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
                          # (Vertex AI instead: set ANTHROPIC_VERTEX_PROJECT_ID and run
                          #  gcloud auth application-default login)

uv run swarm init > swarm.toml                  # commented template
uv run swarm run --config swarm.toml --dry-run  # what will run, in plain words
uv run swarm run --config swarm.toml            # run it (~$0.80 with Haiku)
```

Or with flags only: `uv run swarm run --problem c2 --budget 0.8 --model claude-haiku-5-5`.
Flags override the file, so one file can drive many runs:
`swarm run --config examples/swarm.toml --seed 3 --agents 9`. `swarm problems` lists problems;
`swarm run --help` lists every option.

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

| layout | what it is | evidence |
|---|---|---|
| `flat` (default) | all agents share one board | best on every separating problem |
| `islands` | agents split into isolated groups, each with its own board and angle of attack | ≈ flat on Opus C2 |
| `swarm` | islands + a coordinator: distils lessons, passes them (and optionally each group's best result) to the next group, moves agents to the improving group, restarts stalled groups | ≈ flat or slightly below |
| `single` | one agent does every stage itself | wins at small budgets and on easy ceilings; loses at full budget |
| `best-of-n` | independent one-shot solutions, keep the best (baseline) | worst everywhere iteration matters |

Islands and the swarm coordinator come from evolutionary search (island models keep
sub-populations diverse so the whole team does not converge on one idea). On the problems tested,
one shared board did as well or better; they are kept for problems where diversity matters more.

### Stage allocation (how agent time is split across stages)

| `[stages] allocation` | behaviour |
|---|---|
| `rules` (default) | research once, keep two strategies open, review about one strong candidate per three builds, otherwise build |
| `fixed` | target shares of tasks, e.g. `shares = { research = 0.05, strategize = 0.15, build = 0.55, review = 0.25 }`; each free agent takes the feasible stage furthest below its share |
| `adaptive` | one up-front model call rates how much this problem needs each stage (0–3) and sets starting shares; during the run, research and strategy get more agents while the board is stalled, review gets more while builds keep failing (build never drops below 40%). Measured no better than `rules` on C2 and C1 (RESULTS.md) |

Per-stage models and effort: `[models] review = "claude-opus-5-5"`, `[effort] build = "high"`
(or `--route review=... --effort build=...`), e.g. a cheap builder with a stronger reviewer.

### Example configurations

`examples/` has one file per configuration tested in `RESULTS.md`: `single`, `flat`,
`flat-adaptive`, `flat-fixed`, `islands`, `swarm`, `swarm-lessons`, `swarm-adaptive`,
`best-of-n` (C2, Haiku, $0.80).

## Models and cost

The Claude API by default; Google Vertex AI when `ANTHROPIC_VERTEX_PROJECT_ID` is set
(`src/swarm/llm.py`). Experiments used `claude-opus-5-5` (default) and `claude-haiku-5-5`
(~1/50 of Opus's cost per candidate, and good enough for the swarm to beat a single agent).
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
  problems/      math_tasks.py (c1, c2, c3, erdos, circle_packing, heilbronn, merit*),
                 java_build/ (30 verified build trees in three splits)
  report.py, cli.py, mock.py, sandbox.py, store.py
examples/        one config per tested configuration
scripts/         experiment queues and analyses behind RESULTS.md
research/        dossiers on re:factory v1, Refactory v2, named works, swarm literature
tests/           pytest suite (no model calls)
```

Design and evidence: `PROPOSAL.md`, `research/00-synthesis.md`. Experiment log: `STATUS.md`.
