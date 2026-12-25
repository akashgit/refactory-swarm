# Status / how to resume (as of 2026-12-25 morning)

**State:** night 1 is complete. Nothing is running. Everything is committed on `main` (local
only, never pushed).

## Where things are

| what | where |
|---|---|
| research | `research/` (start with `00-synthesis.md`) |
| design | `PROPOSAL.md`; §6 = revisions after night 1 |
| results | `RESULTS.md` (TL;DR at top) |
| raw runs | `runs/` (gitignored, ~16 MB on disk) |
| prototype fixes | branch `next`, worktree `../refactory-swarm-next` |

- **Raw runs:** e1–e8 plus the smoke tests. Each has `events.jsonl`, `summary.json`, `objects/`
  and its final artifact. The comparison and re-evaluation text files in `runs/` are the ones
  `RESULTS.md` cites.
- **Prototype fixes:**
  - windowed mode bandit
  - final selection over every candidate tied at the top local score
  - `migrant_first` option, off by default

  Mock-tested only; no real runs yet.
- **Java item library sources:** `src/swarm/problems/java_build/libsrc/`.

## Environment after a restart

- **Python:** `uv sync` (the `.venv` already exists). The CLI is `.venv/bin/swarm` or
  `uv run swarm`.
- **Vertex:** `gcloud` ADC credentials. The project defaults to `YOUR_GCP_PROJECT`; override it
  with `ANTHROPIC_VERTEX_PROJECT_ID`. Region is `global`. Check access with:
  `uv run swarm run --problem heilbronn --mock --budget 1`, then a $1 real run.
- **JDK:** Homebrew `openjdk` at `/opt/homebrew/opt/openjdk/bin`; the Java problem sets PATH
  itself.
- **Watch:** the machine is often heavily loaded by unrelated processes. The C2 grader is
  time-bounded, so compare finals only with `scripts/reeval_interleaved.py`.

## Open decision (for Akash)

What should the second iteration focus on? The options from `PROPOSAL.md` §6:

1. **Adversary/QA task type:** agents write test cases that break the current best, and the
   accepted ones grow the local grader. This attacks the verifier bottleneck seen on Java.
2. **Harder problems with headroom over `single`:** C2 is the only one so far. Candidates are
   Erdős minimum overlap, the uncertainty inequality, and larger-n packing variants.
3. **Real runs of branch `next` plus lessons-only migration on C2,** with n ≥ 3 against `single`
   and `islands`.

## Resuming the Claude session

`claude --resume` in this directory reopens the conversation. A fresh session should start from
this file and the TL;DR of `RESULTS.md`; project memory also records the summary.
