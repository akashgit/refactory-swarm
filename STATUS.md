# Status / how to resume (updated 2026-12-28, 22:00 UTC)

**Released v0.1.0** (2026-12-28): https://github.com/akashgit/refactory-swarm/releases/tag/v0.1.0.
MIT. Aimed at coding agents (AGENTS.md); users bring their own problem files (`swarm init problem`,
`swarm check`). Real-model smoke run on `examples/problems/tsp.py` worked (Haiku).

**Next (proposed):** establish the open claims on a benchmark suite with headroom. Pilot about 8
candidate problems first, keep those where the first build closes ≤ 70% of the gap and runs keep
climbing, then run power-planned comparisons.

**Current assessment:** RESULTS.md top section. The framework works; the comparison between
configurations rests on one problem with little headroom and too few runs per configuration, so
only "iterating beats best-of-N" and "parallel is ~5× faster" are supported. Next step, if
continued: a benchmark suite with headroom and power-planned run counts (RESULTS.md, last part of
the re-assessment).

**Done, nothing running.** All-configurations test (36 Haiku runs on C2) and the adaptive
allocation check (24 runs, C2 + C1) are written up at the top of RESULTS.md. `flat` with `rules` allocation
is the default as the simplest option, not a proven winner. All runs are copied to
`runs/` on the Mac (not tracked). The remote CPU workspace is stopped and the ADC credential
copied to it is deleted.

**Spend:** ≈ $1005 of the $1200 cap.

## Iteration 2 summary (2026-12-26)

**Headline:** parallel lineage iteration beats a single agent at equal dollars on C2 (+0.0039,
n=21 vs 9, p = 0.02) in about a quarter of the wall time. Flat ≈ islands ≈ lessons-only swarm, so
the structure adds nothing measurable. The windowed bandit is neutral. Single flattens after about
$6 while parallel arms keep climbing. Spend: night 1 ≈ $528, iteration 2 ≈ $915.

## Iteration 2 (log, 2026-12-25 14:52 → 12-26 04:20)

Akash chose option 3 now with option 2 in parallel, with a ~$500 cap for the round, raised to ~$700 at 16:20 and to $1000 at 22:40. Everything CPU-heavy
runs on remote CPU cluster (not the Mac, for heat): CPU workspace `swarm` (node cluster-node), code in
`~/rs-next` = branch `next` (synced by git bundle; `ssh cpu-server`).

- **C2 batch** (`scripts/iter2_c2.sh`, $225): branch `next` × {swarm `--no-migrant`, islands,
  single} × seeds 0–2 at $25, each run on its own `taskset` CPU block (2 CPUs per slot + 2). Then
  `compare` and an interleaved re-evaluation of these 9 finals *together with night 1's 14 C2 finals*
  (copied to `runs/night1/`), all on the workspace. Done when `runs/i2-c2.done` exists.
- **Headroom screen** (`scripts/iter2_screen.sh`, $60): new problems `c1`, `c3`, `erdos` (first and
  third autocorrelation inequalities, Erdős minimum overlap; minimisation, score = reference/value,
  references are AlphaEvolve's bounds). Single at $10 starts at once; bon at $10 starts after the C2
  6-slot runs finish. Done when `runs/i2-screen.done` exists.
- **Screen result (16:00):** c1, c3, erdos fail: the first build already scores 0.999 (≈$0.50) and
  bon ≥ single, i.e. memorised or easy. bon screens stopped early.
- **Unseen problem (Akash: "something recent Opus has not seen"; source: OpenAI's Oct 2026
  release, github.com/openai/math):** family 076 proves binary merit factors are unbounded
  (existential, no algorithm). New problems `merit307`, `merit4099` (score = F / 6.3421, the
  Jedwab–Katz–Schmidt asymptotic for explicit constructions). Screen `scripts/iter2_screen_merit.sh`
  ($40, single + bon at $10 each); done when `runs/i2-merit.done` exists.
- **Merit screen result (18:15):** fails the other way. Every arm hits the Legendre-type
  construction at once (F = 6.3297 at N=307; 1.009 at N=4099) and nothing beats it: 48 bon and 24
  single candidates, all modes. Offline probes with the agents' own tabu code: 5 min at N=307 gives
  no gain; LABS search cost grows ~1.34^N. Floor = ceiling, so arms tie. Not used further.
- **C2 second batch** (`scripts/iter2_c2b.sh`, $300, launched 18:20): seeds 3–5 of flat, bon,
  islands, single (names `i2b-c2-*`), one seed of every arm per wave. Ends with a combined
  interleaved re-evaluation of all 21 iteration-2 C2 finals + night 1's 14
  (`runs/i2-c2-all.reeval.txt`); done when `runs/i2b-c2.done` exists (expected ~02:00–03:00).
- **Night 2 (`scripts/iter3_c2.sh`, $300, launched 22:55 from `~/rs-i3`, a detached worktree of
  `next` at 52006e3 whose `runs/` links to `~/rs-next/runs`):** Akash asked for the most useful
  experiments without waiting for approval. Seeds 6–8 of: flat (→ n=6: do islands add anything over
  one pool?), `flatcum` = flat with `--mode-window 0`, the night-1 cumulative bandit (is the
  windowed bandit what improved iteration 2, or the machine?), nomig (→ n=6: lessons vs isolation),
  single (→ n=9). Then one re-evaluation of all 47 C2 finals on three pinned CPU pairs in parallel,
  merged (`runs/c2-final.reeval.json`) and analysed (`runs/c2-final.analysis.txt`). Done when
  `runs/i3-c2.done` exists (expected ~05:00). Mechanism script: `scripts/mechanism.py`.
- **Wrap-up when done:** analysis + RESULTS.md section; copy runs to the Mac; delete the credential
  (`ssh cpu-server rm -rf (RAM-only credential directory)`) and kill the backstop sleeper.
- **Aborted first launch** ($15.89, `runs/aborted/i2-c2-blas/`): each controller's unpinned OpenBLAS
  spun ~27 cores (it scores candidates in-process), so 9 runs used all 140 cores and starved the
  time-bounded programs. Fixed in `swarm/__init__.py` (threads pinned to 1). The same thing very
  likely inflated the Mac's load on night 1.
- **Caveat:** remote CPU cluster cores are ~2.4× slower per thread than the Mac (numpy microbenchmark), so
  time-bounded C2 programs do less work per evaluation. Compare only within the workspace's
  re-evaluation, never against night-1 absolute numbers.
- **Credential:** Akash's ADC is in RAM only on the workspace (`$GOOGLE_APPLICATION_CREDENTIALS`,
  mode 600). A backstop deletes it at ~10:40 local on 12-26; delete it yourself when the round
  ends: `ssh cpu-server rm -rf (RAM-only credential directory)`. Then `cluster-cli stop swarm`.
- Spend committed: ≈ $925 of $1000 (C2 $225 + $300 + $300, aborted $16, screens ~$80). The rest is slack.
  the screen.

## Night 1

**State:** night 1 is complete. Everything is committed on `main` (local only, never pushed).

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
- **Model access:** set `ANTHROPIC_VERTEX_PROJECT_ID` (plus `gcloud auth application-default
  login`) for Vertex, or `ANTHROPIC_API_KEY` / `ant auth login` for the Claude API. Region is `global`. Check access with:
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
