# AGENTS.md: guide for coding agents using this repo

You are probably here because a user asked you to use Swarm Refactory to optimise something.
This file tells you how to do that safely and how to read the results. Humans: see `README.md`.

## What this is

A team of identical Claude agents works one problem through four stages: research, strategize,
build and review. The stages are tasks on a shared board, not separate specialist agents. A build
writes a program; a grader scores it; the best-scoring program is kept and refined. The input is
a **problem** (a statement, a starting program, a grader) and a **dollar budget**. The output is
the best program found, plus a full log.

Good fit: anything with an automatic, fast, higher-is-better score and room to improve, such as
heuristics, optimisation, compression, or performance tuning. Poor fit: tasks without an automatic
score, or where the first attempt is already near the best possible.

The same team method is also built into [Refactory](https://github.com/boston-harness-group/refactory).
There it runs as `refactory optimize <package>/<mode> --strategy team`, or as
`refactory design ... --mode team_design/design` for software changes graded by approved tests.
If the user works in Refactory, use it there. This repository runs standalone problem files and the
studies.

## Rules you must follow

1. **Every real run spends the user's money** on model calls. Before a real run:
   - Get a budget from the user, unless they already gave one.
   - Show them the `--dry-run` output.
   - Start with `--model claude-haiku-5-5` and a budget of $1 or less.

   `--budget` is required and is a hard cap: tasks reserve their cost before they start. `--mock`
   runs cost nothing.
2. **Credentials come from the environment only.** Never ask the user to paste a key into the chat,
   and never write keys into files.
   - Claude API: the user runs `ant auth login`, or sets `ANTHROPIC_API_KEY`.
   - Google Vertex AI: set `ANTHROPIC_VERTEX_PROJECT_ID` and run
     `gcloud auth application-default login`.
3. **Candidate programs are model-written code that runs on this machine.**
   - **Everywhere:** each program, and each agent's scratch code, runs in a subprocess with a
     timeout, a CPU-time limit and a minimal environment.
   - **On Linux with unprivileged user namespaces:** they also run isolated (`src/swarm/sandbox.py`):
     - no network;
     - their own process table;
     - a private /tmp and /dev/shm;
     - the home directory and the repo hidden;
     - the Python environment read-only.

     Set `SWARM_ISOLATE=1` to refuse to run without this.
   - **On macOS:** there is no isolation.

   Even isolated, this is not a hardened security boundary. Run inside a container or VM if that
   matters to the user.
4. **Do not oversell configurations.** `flat` with 4 agents is the default: it matched a single
   agent's quality at about a quarter of the wall time (Study 2). No layout or stage policy has been
   shown to beat another, and the team is not shown to be better on quality. See "What is known"
   below.

## Setup

```bash
git clone https://github.com/akashgit/refactory-swarm && cd refactory-swarm
uv sync                 # Python ≥ 3.12, installs numpy, scipy, anthropic
uv run pytest -q        # no model calls; must pass
```

## Recipe 1: optimise the user's own problem (most common)

1. **Write a problem file.** Start from `uv run swarm init problem > my_problem.py`. A problem file
   is a plain Python module:

   | name | required | meaning |
   |---|---|---|
   | `BRIEF` | yes | The full statement every agent sees. Say what to produce, the constraints, and exactly how it is scored. Agents know nothing else. |
   | `SEED` | yes | A starting `program.py` that the grader accepts. A poor score is fine. |
   | `score(output)` | one of the two | The framework runs the candidate's `main()` in a subprocess and passes you the dict it returns. |
   | `evaluate(program)` | one of the two | You get the program's source and grade it however you need (tests, timing). It runs in the swarm's own process: run candidate code in a subprocess with a timeout yourself. Sync or async. |
   | `NAME`, `TIMEOUT_S`, `BEST` | no | Name (default: file name); seconds per candidate (default 60); a best known score shown to agents. |
| `SCALE` | no | `"linear"` (default) or `"log"`: how analysis scripts measure progress toward `BEST`. Use `"log"` for multiplicative scores such as speedups. |
   | `FILES` | no | `{filename: text}`, placed next to `program.py` when it runs and in each agent's scratch directory. |
   | `validate(program)`, `test(program)` | no | Hidden graders. `validate` picks the final answer among the top candidates (guards against overfitting the visible score); `test` is only reported. |

   A grader returns a number, a `(number, feedback)` tuple, or `None` (or raises) for an invalid
   candidate. **Higher is better.** Agents read the feedback string, so say what was wrong or how
   far off it was.

   Worked examples:
   - `examples/problems/tsp.py`: a `score` grader, with input data passed in through `FILES`.
   - `examples/problems/compress.py`: an `evaluate` grader with a subprocess harness and
     anti-cheating rules.
2. **Make the grader hard to game.** Agents optimise exactly what you score, and red teams beat
   our first graders by factors of 200–3000.
   - Check every constraint.
   - If a program could embed the answer, count its size or test it on hidden inputs (`validate`).
   - If state could carry between steps, run them in separate processes (as `compress.py` does).
   - Use `swarm.problems.kit`:
     - `strict_use(program)`: an import allowlist plus bans on file, clock, introspection and
       code-execution routes. Put `STRICT_RULES` in the BRIEF.
     - `run_harness(...)`: runs the program in a separate, isolated process. Its output counts only
       if your harness finishes, and `usage=` gives kernel-measured CPU time.
     - `DETERMINISM_PRELUDE`: seeds every unseeded random generator.
   - Validate the output again in the grader with exact types and counts.
   - Make scores exactly repeatable: budget search by iteration counts, never by time.
   - `benchmarks/*.py` are worked examples of all of this.
3. **Check it, then test the plumbing for free:**
   ```bash
   uv run swarm check my_problem.py          # grades SEED; exit 0 means valid
   uv run swarm run --problem my_problem.py --mock --budget 1 --name plumbing
   ```
4. **Run for real**, after the user agrees to the budget:
   ```bash
   uv run swarm run --problem my_problem.py --budget 1 --model claude-haiku-5-5 --dry-run
   uv run swarm run --problem my_problem.py --budget 1 --model claude-haiku-5-5 --name first
   ```
   As a guide, a $0.80 Haiku run with 6 agents took 0.7–0.8 h of wall time and produced about 90
   graded candidates on our problems. Most of that time is spent grading, so slow graders mean slow
   runs.
5. **Hand back the result:**
   - The best program is in `runs/<name>/final_program.py`.
   - `uv run swarm report runs/<name>` summarises the run.
   - Report the final score, the seed score, the money spent and the wall time.

## Recipe 2: built-in problems and example configurations

- `uv run swarm problems` lists the built-in problems: math constructions (c1, c2, c3, erdos,
  circle_packing, heilbronn, merit*) and java_build.
- `examples/*.toml` holds one config per layout and stage policy, plus `tsp.toml` and
  `compress.toml` for the problem-file examples. Run one with
  `uv run swarm run --config examples/flat.toml`. Flags override the file.

## Configuration reference

Flags override the TOML file. `swarm init` prints a commented config, and
`swarm run --help` lists every flag.

| TOML | flag | default | meaning |
|---|---|---|---|
| `problem` | `--problem` | (required) | Built-in name, or a path to a problem file. A relative path in a config is looked up next to the config first. |
| `budget` | `--budget` | (required) | Dollars for the whole run (hard cap). |
| `model` | `--model` | `claude-opus-5-5` | Model for every stage. `claude-haiku-5-5` costs ~1/50 as much per candidate. |
| `seed`, `name`, `out` | `--seed`, `--name`, `--out` | 0, auto, `runs` | Random seed; run directory name; parent directory. |
| `[team] layout` | `--layout` | `flat` | `single`, `flat`, `islands`, `swarm` or `best-of-n` (see README). |
| `[team] agents` | `--agents` | 4 (islands/swarm: 6) | Number of agents. |
| `[team] groups` | `--groups` | 3 | Islands/swarm only; `agents` must be a multiple. |
| `[stages] allocation` | `--stages` | `rules` | `rules`, `fixed` (needs `shares`) or `adaptive`. |
| `[stages] shares` | `--shares` | none | e.g. `{ research = 0.05, strategize = 0.1, build = 0.7, review = 0.15 }`. |
| `[models]`, `[effort]` | `--route stage=model`, `--effort stage=level` | none | Per-stage model and effort (`low` … `max`). |
| `[swarm] migrate`, `epoch`, `reset_after` | `--migrate`, `--epoch`, `--reset-after` | `lessons+best`, 4, 3 | Swarm coordinator settings. |
| `candidates`, `target`, `max_wall` | `--candidates`, `--target`, `--max-wall` | none | Stop after N candidates, at a score, or after N seconds. |
| `[build] max_evals`, `max_scratch`, `max_turns`, `mode_window` | same names | 3, 6, 14, 6 | Per-build limits and the build-mode bandit's memory. |
| `concurrency` | `--concurrency` | 12 | Maximum simultaneous model requests. |

During a build an agent has these tools:
- `evaluate`: grades a complete `program.py`; at most `max_evals` per build.
- `run_python`: runs scratch code, up to `max_scratch` times.
- `submit`: ends the build.

## Outputs: `runs/<name>/`

| file | contents |
|---|---|
| `final_program.py` | The final answer: the highest-scoring valid candidate, or, if the problem has `validate`, the top candidates' best by the hidden grader. |
| `summary.json` | Key fields listed below. |
| `events.jsonl` | One JSON object per line, with an `ev` field: `start`, `seed`, `task_start`, `call` (model call with cost), `candidate` (score, feedback, lineage, parents, build mode), `build_end`, `epoch`, `reset`, `assess`, `validate`, `final_holdout`, `finish`, plus error events. |
| `objects/` | Content-addressed artifacts. |
| `scratch/` | Agents' scratch directories. |

Key `summary.json` fields:
- `final.score`, `final.val`, `final.test`;
- `seed_score`, `best_local`;
- `budget.spent` and `budget.by_kind` (dollars per stage);
- `candidates_valid`, `wall_s`, `errors`;
- `islands[].stages` (how many tasks of each stage ran);
- `trajectory` (spend, best score and candidate count over time).

## Recipe 3: comparing configurations (research use)

If the user wants to know which configuration works best on their problem, do not compare single
runs: run-to-run variation is large. What we learned the hard way:

- **Headroom.** Check how far the seed and the first builds are from the best possible. If the
  first build is near the ceiling, the problem cannot separate configurations.
- **Run count.** Estimate run-to-run spread from a few pilot runs first. To detect a difference
  `d` at 80% power, you need about `2 × (2.8 × sd / d)²` runs per arm. On our C2 problem, sd was
  0.0056, so detecting 0.003 needed about 55 runs per arm.
- **Fair grading.** Graders that use time limits depend on machine load. Give each concurrent run
  its own CPUs (`scripts/run_queue.py`), and re-score all finals together before comparing
  (`scripts/reeval_interleaved.py`).
- **Analysis.** Use permutation tests on run means and report effect sizes with intervals
  (`scripts/analyze_configs.py`). Correct for multiple comparisons, and decide on pooling before
  looking at the results.

## What is known (details: `RESULTS.md`, top section)

**Supported:**
- **Quality and speed (Study 2).** A team of 4 on one shared board matches one agent's quality at
  equal dollars and finishes about 3.6× sooner (3.2–4.1×).
  - Pre-registered: Sonnet 5.5, $3 per run with build effort `low`, 5 screened problems, 140 runs.
  - D = −0.10 sd, 95% interval −0.44 to +0.26, p = 0.56.
- **Iterating vs independent attempts.** Agents iterating on shared work beat independent attempts
  that share nothing (`best-of-n`) at equal dollars.

**Mixed (exploratory rounds before Study 2):**
- The team led single in 8 of 11 problem × model comparisons.
- It was clearly ahead only on C2, with Opus (d ≈ +1.1) and with Haiku (d ≈ +0.7). There the
  single agent plateaued while the team kept climbing.
- It was clearly behind on equation discovery with Haiku (d ≈ −1.4).
- Do not tell users the team gives better answers.

**Not established:**
- A quality difference between team and single smaller than the interval above.
- Whether bigger budgets favour the team.
- That any layout or stage policy beats another.
  - Adaptive allocation: no gain detected in three tests.
  - But its ratings barely varied by problem, so it has not had a real test.
- Anything about software tasks, other models or other budgets.

**Practical:**
- With Sonnet 5.5, pass `--effort build=low`: builds cost about $0.11 instead of about $1.05 at
  the default effort.
- Recommend `flat` with 4 agents (the default) when wall time matters, and `single` when it does
  not.

## Changing the framework

```
src/swarm/
  cli.py          commands: init, check, run, problems, report, compare
  config.py       TOML/flag schema, plain-language description, templates
  engine.py       runs, workers, layouts, swarm coordinator, final selection
  island.py       a board's scheduler: which stage a free agent takes, build-mode bandit
  stages.py       stage allocation policies (rules, fixed, adaptive)
  board.py        notes, strategies, candidates with lineage, reviews
  tasks.py        stage prompts and JSON schemas; build tools
  agent.py        the agent program: structured calls and the build tool loop
  llm.py          Claude API / Vertex client, prices, refusal fallback
  budget.py       dollar budget with reservations
  problem.py      Problem protocol and lookup
  problems/       custom.py (problem files), math_tasks.py, java_build/
  sandbox.py      subprocess runner for candidate code
  mock.py         model-free agent for tests
benchmarks/       graders with hidden splits (worked examples of grader hardening)
tests/            pytest suite, no model calls (`uv run pytest -q`)
scripts/          experiment queues and analyses behind RESULTS.md
docs/             design proposal, study protocols, project status
```

Conventions:
- Run `uv run pytest -q` before committing; add a mock-mode test for new behaviour.
- `runs/` is not tracked.
- Never commit credentials, project IDs or machine-specific paths.
- Do not name a script after a standard-library module (`tests/test_scripts.py` checks this).
