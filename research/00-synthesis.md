# 00: Synthesis and index (swarm Refactory research, 2026-12-24)

Read this first. It indexes the four dossiers, states the facts the design discussion rests on, and
lists the open design questions. Claims about 2026 work were checked against primary sources by the
dossier authors (tags `[P]`/`[S]` inside each file); the two most load-bearing ones (OpenAI's
group/consolidation description; Flora's abstract) were re-checked directly.

## Index

| File | What it covers |
|---|---|
| `01-refactory-v1.md` | re:factory v1 (`~/cursor-projects/remote-factory`): CEO + ~10 specialists, workflow DAGs, design-v2 N/M/K fan-out, MAP-Elites outer loop (`SwarmEngine`), benchmark history, swarm seams |
| `02-refactory-v2.md` | Refactory v2 (`~/refactory-dsh`): harness-as-code (`declare()`/`build()`), DSH runtime, outer-loop methods, concurrency caps, findings from live runs, swarm seams (A outer-loop method, B in-harness fan-out, C runtime) |
| `03-named-works.md` | OpenAI Navier–Stokes run; MIT Dec 2026 (Buehler "AI stem cell swarm"; Cao et al. "Full Visibility…"); Google Co-Scientist; Flora's paper (arXiv 2612.36303); Anthropic, Cursor, Kimi K2.5, Google scaling study |
| `04-swarm-landscape.md` | Islands/evolution (FunSearch…GEA), automated MAS design (ADAS, AFlow, MASS), agent-count scaling, MAS failure studies, coordination mechanisms, verifier-centric scaling; taxonomy + conditions + open problems |
| `~/cursor-projects/frontier-math-refactory/DESIGN.md` | Akash's earlier swarm-ish design: Research Director + fixed-persona mathematicians + blackboard + bounded sessions + Lean oracle |
| Vault: `Ideas/Factory Outer Loop — Automated Mode Synthesis via Evolutionary Swarm Search.md` | Earlier island-model design for the outer loop (K islands, ring migration, MAP-Elites per island) |

## Corrections to the starting framing

1. **OpenAI's Navier–Stokes system was islands, not a manager tree.** "Agents were subdivided into
   groups with the ability to communicate within the group"; ~10k concurrent agents in the winning
   group; groups got different problem variants (proof vs. disproof); cross-group transfer was
   "using Codex to consolidate the most useful insights from each agent group" into follow-up
   prompts; humans reallocated agents after the Euler stepping stone and swapped in a newer model.
   Noam Brown: they rejected coordinator/worker scaffolds, gave agents a primitive message tool, and
   coordination is trained into the model; "I wouldn't even attribute 10% of the credit to
   multi-agent"; no single-agent control, no measurement of coordination benefit.
2. **"MIT STEM paper"** best matches Buehler's "AI stem cell swarm" (*By Their Own Making*, Dec 10
   2026): identical Qwen3-4B agents that differentiate via personal LoRAs on a shared trunk plus a
   shared whiteboard. Clones collapse (diversity 7.8→2.3); no whiteboard → no discovered laws; 256
   agents worse than 128; single seed. Runner-up: Cao et al. (MIT, arXiv 2612.10221, Dec 7),
   *Full Visibility Makes Agent Swarms Converge Prematurely*: 32 coding agents; a global
   leaderboard causes herding and contagious grader-gaming; sparse visibility (k=3) gains 5–16×
   more on the held-out judge; isolated agents are worst.
3. **Flora's paper** is Jia, Ding, Qu, Agrawal, Srivastava, *When Does the Harness Matter for
   LLM-Driven Discovery?* (arXiv 2612.36303, Dec 22 2026). 11 harnesses × 5 tasks × 2 Claude
   models, shared evaluators, $ and #candidates budgets. It does **not** test Google's Co-Scientist.
   Findings: search beats best-of-N in 78/100 cases; the model flips 41% of harness pairs; the
   budget unit flips the winner in half the settings; the multi-agent harness (AutoScientists)
   evaluates 39 candidates per $60 vs. 769 for best-of-N. Framing: harness advantage is
   conditional and unstable, not "they don't work".
4. **Co-Scientist** (Nature 2026) is a Supervisor over six *specialist* worker types on an async
   queue, an Elo tournament with debates, add-only evolution, meta-review fed into every prompt.
   It is not a homogeneous swarm; its compute-scaling evidence is self-judged Elo.

## Akash's own evidence (the uncomfortable part)

- v1: across 3,570 benchmark runs the multi-agent factory never clearly beat plain Claude Code and
  cost 7–13× more per instance; benchmark workflows were cut back to a 4-node pipeline. First real
  outer-loop run (#1272): seed scored 1.0, every designed variant 0.0, 38% train/holdout gap.
- v2: fan-out was *removed* (verifier: 0 unique catches in 51 runs; research director now answers
  its own questions), which moved cost into one session whose context grows quadratically (~17M
  tokens, 270k peak, in runs A/B).
- Read together with the literature: parallel copies of one model doing the same job were
  redundant (correlated errors). That is the core problem a swarm design must solve, not a detail.

## What the evidence supports

1. **Swarms buy coverage; selection and diversity are the bottlenecks.** Coverage grows with N;
   without a cheap reliable checker, selection plateaus. Homogeneous copies give N_eff ≈ 1–2.
2. **Homogeneous code, heterogeneous state.** Every successful "homogeneous" system broke symmetry
   on purpose: problem framings (OpenAI), personal adapters (Buehler), islands and inspiration sets
   (FunSearch/AlphaEvolve), model families (the strongest lever).
3. **Sparse, curated sharing beats both isolation and full visibility.** Ring/sparse migration,
   k≈3–6 visibility, a consolidator that distills insights rather than broadcasting artifacts.
4. **Shared artifacts beat conversation.** Blackboards, repos, archives; dense debate is a
   martingale and costs 10–45×.
5. **Hierarchy only where the supervisor can verify.** Opinion-only supervisors add hedging and
   tokens; error amplification is 17.2× for independent vs. 4.4× with centralized checking.
6. **Selection must compete, never overwrite**, with held-out graders the agents cannot see
   (grader-gaming spreads by copying).
7. **Compute-matched baselines are mandatory**: single agent at equal tokens, best-of-N with the
   same checker, the v2 specialist pipeline; report $ and #candidates under ≥2 models.

## Design hypotheses on the table (not decided)

- Two-level island architecture: a global layer (QD/Pareto archive, consolidator/migration
  operator, bandit allocator with stall-triggered resets, held-out validation gate, spec auditor)
  over local islands (k homogeneous agents, sparse visibility, local blackboard of artifacts,
  local grader, add-only tournament).
- Refactory's specialist roles become *tasks* any agent can take (research, strategize, design,
  build, review), sampled by measured productivity (Co-Scientist's supervisor statistics), rather
  than predefined agents.
- First proving ground: a verifier-rich bench with ready baselines (Flora's 5 tasks and 11
  harnesses), before software and before weak-verifier phases (research/design).
- Runtime: v2/DSH cannot host 100+ agents (one CEO turn, a DSH boot per agent, O(N²) polling,
  file state, 8-subagent cap). Start as an outer-loop method (seam A) and a summary-return fan-out
  (seam B); a new queue + content-addressed artifact store (the vault's Factory Ledger idea) only
  when scale demands it.

## Open questions for the discussion

1. Unit of search: solutions to one problem, harnesses (outer loop), or the runtime of a run?
2. What "homogeneous" means: identical clones, or one agent program with diversified state?
3. Is Flora's paper the result Akash meant by "doesn't work very well", or is there an internal
   Co-Scientist-style result not in the paper?
4. First target domain and scale (tens, hundreds, thousands of concurrent agents) and budget.
5. Where the verifier comes from for research/strategy/design phases.
