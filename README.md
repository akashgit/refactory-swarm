# Swarm Refactory

A swarm version of Refactory: identical agents arranged in islands under a thin global layer.
Refactory's stages (research, strategize, build, review) are task types any agent can take, not
predefined specialist agents. Design and evidence: `PROPOSAL.md`, `research/00-synthesis.md`.
Results: `RESULTS.md`.

## Recommended configuration

**Use the `flat` arm:** one shared board, 6 parallel slots, the full task loop. It beat a single
agent at equal dollars on every problem that could separate them (pooled p = 0.004, Opus and Haiku)
and beat best-of-N clearly, in about a fifth of the wall time. Islands, migration and the global
layer are kept for research but never helped measurably. Claude Haiku 5.5 works as the model at
~1/50 of Opus's cost; use Opus when the last fraction of quality matters.

```bash
uv run swarm run --problem c2 --arm flat --budget 25                              # Opus 5.5
uv run swarm run --problem c2 --arm flat --budget 0.80 --model claude-haiku-5-5   # Haiku 5.5
```

## Layout

```
src/swarm/
  engine.py      runs, workers, global layer (framing, consolidation, ring migration, allocation,
                 resets, holdout gate), arms: swarm | flat | single | bon | islands
                 (framed but isolated), plus --no-migrant (lessons-only migration)
  island.py      island board + code scheduler (task choice, build-mode bandit)
  board.py       notes, strategies, candidates (add-only, lineage), reviews
  tasks.py       task prompts and JSON schemas (the Refactory stages)
  agent.py       the one agent program: structured single calls and the build tool loop
  llm.py         Claude on Vertex (streaming, refusal fallback, cost accounting, concurrency)
  budget.py      dollar/candidate budgets with reservations
  problems/      math_tasks.py (circle_packing, heilbronn, c2), java_build/ (30 verified trees:
                 java_build, java_build_hard, java_build_mixed splits)
  report.py, cli.py, mock.py, sandbox.py, store.py
scripts/experiment.sh   four arms on one problem at one budget, then compare
scripts/overnight*.sh   the queued batches behind RESULTS.md (e1-e8)
scripts/analyze.py      which mode / mechanism produced each improvement, ancestry of the best
scripts/reeval_interleaved.py  re-run finals together (time-bounded graders are load-sensitive)
scripts/holdout_all.py  score every train-perfect candidate on the hidden splits
scripts/watch.py        live progress from event logs
research/               dossiers on re:factory v1, Refactory v2, named works, swarm literature
```

## Use

```bash
uv sync
# one run (Claude Opus 5.5 on Vertex by default; uses gcloud ADC + ANTHROPIC_VERTEX_PROJECT_ID)
uv run swarm run --problem c2 --arm swarm --budget 25 --islands 3 --slots 2
# route task kinds to other models / efforts
uv run swarm run --problem heilbronn --route review=claude-opus-4-8 --effort build=xhigh
# stop when a score is reached (dollars-to-target)
uv run swarm run --problem heilbronn --target 0.9999 --budget 10
# plumbing test without model calls
uv run swarm run --problem heilbronn --mock --budget 1
# compare arms
sh scripts/experiment.sh c2 25 e1
uv run swarm compare runs/e1-c2-swarm runs/e1-c2-flat runs/e1-c2-single runs/e1-c2-bon
uv run python scripts/watch.py runs/*
```

Each run writes `runs/<name>/`: `events.jsonl` (every call, task, candidate, epoch), `objects/`
(content-addressed artifacts), `summary.json`, and the final artifact.

## Models

Vertex project `YOUR_GCP_PROJECT` serves `claude-opus-5-5` (default), `claude-sonnet-5-5`,
`claude-haiku-5-5`, `claude-opus-4-8`. Fable has no quota there and Mythos needs the project's
data-sharing setting, so neither is used. Refusals fall back to `claude-opus-4-8` through the SDK's
client-side refusal-fallback middleware. Dollar figures use Anthropic list prices as an estimate.
