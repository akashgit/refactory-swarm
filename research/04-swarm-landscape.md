# 04 — The Swarm Landscape: Populations, Topologies, Scaling, Failure, Coordination, Verification

*Literature survey for "swarm Refactory". Compiled 2026-12-24.*

**Evidence tags.** **[read primary source]** means I fetched and read the paper, official blog, or code myself. Where I only read the abstract it says "(abstract)". **[secondhand]** means the claim comes from search-engine summaries, third-party write-ups, or citations inside other papers, and I did not check it against the original. Many 2026 items are unreviewed arXiv preprints, and several are single-author. Treat precise numbers from them as provisional.

**Out of scope (covered by the other researcher; one line each):** OpenAI's 2026 Navier–Stokes swarm, the MIT Dec-2026 paper, Google AI co-scientist, Cursor planner/worker experiments, Kimi Agent Swarm, Anthropic's multi-agent research system, and Google's "Towards a science of scaling agent systems" (180 configurations; "more agents" often hits a ceiling or degrades when the system doesn't fit the task; https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/).

---

## TL;DR

1. **Swarms reliably pay off only when a cheap, reliable verifier exists.** Coverage (pass@k) grows log-linearly with samples. Without an automatic checker, picking the winner is the bottleneck: majority vote and reward models plateau after a few hundred samples, agents' "self-choice" accuracy stays flat as pass@K rises, and imperfect verifiers (false-positive tests) put a hard ceiling on accuracy, with the best sample count often under 10. All of AlphaEvolve, FunSearch, DGM and CodeMonkeys depend on an automated evaluator.
2. **Homogeneous agents give far fewer effective agents than their headcount.** In 2026 measurements, 30 debating copies of one model gave the answer diversity of about 1.2 agents (a hard ceiling, β≈0). Two diverse agents matched 16 homogeneous ones. Errors are correlated even across vendors: models agree about 60% of the time when both are wrong, and stronger models are more correlated. The main lever is diversity: model family first, then context, inspiration set and persona. Communication tweaks barely help.
3. **Structure that preserves diversity beats dense communication.** Islands with sparse migration (ring topology) outperform both fully connected and isolated islands. This holds in LLM evolution (CodeEvolve ablation: only ring beat AlphaEvolve), in classic island-GA theory (migration *interval* matters most, and frequent migration lets one island take over), and in PSO (lbest/von Neumann is more reliable than gbest). FunSearch resets the worst half of its islands every 4 hours. Newer systems (PACEvolve, AdaEvolve) replace fixed schedules with adaptive, progress-aware backtracking, crossover and bandit allocation.
4. **Shared artifacts and blackboards beat conversation.** Mining 28.6k AFlow workflows found shared memory (agents append to a persistent document) beat debate (Δ=+0.135 held-out). Star-first fan-out without peer exchange hurt reasoning. MacNet scaled to 1,000+ agents only by passing *artifacts* rather than dialogue. Anthropic's 16-agent C compiler ran with no orchestrator, just git plus lock files plus a strong test oracle.
5. **Hierarchies help when the supervisor can verify and hurt when it can only opine.** Flat-vs-hierarchical results conflict and depend on the task. Error cascades, "consensus inertia", and teams averaging an expert's view with non-experts' views (worse as teams grow) are well documented. Two coding agents sharing a codebase succeed about 30% less often than one agent doing both tasks (CooperBench).
6. **Results look less impressive at matched compute.** A single LLM running a homogeneous workflow (shared KV cache) matches AFlow at about 10% of the cost. Single agents beat multi-agent systems on multi-hop reasoning at equal thinking-token budgets. Many reported multi-agent gains are really unaccounted compute.
7. **Workflow-search lessons for Refactory's outer loop:** optimize each agent's prompts before the topology (MASS: about +6% from prompts, +3% from topology, +2% from joint tuning). Prune the topology space by influence. Pick parents by **clade metaproductivity** (how well a lineage's descendants do) rather than the parent's own score (HGM). Make the *group* the unit of evolution, with a shared experience pool (GEA: 71.0% vs DGM's 56.7% on SWE-bench Verified).
8. **Market/auction allocation is an active 2026 thread** (AgentLance, sequential auctions from a DeepMind/Anthropic/Edinburgh team). The main failure is agents misjudging their own cost and capability. Markets need heterogeneity to produce useful price signals, which a homogeneous swarm lacks unless agents differ in state or context.

---

## 1. Population/evolutionary LLM search with islands and archives

### 1.1 FunSearch (DeepMind, Nature 2023), the island template
- **Arrangement** [read primary source: Nature paper landing + released code `implementation/config.py`, `programs_database.py`]: a programs database split into `num_islands = 10` islands. Inside each island, programs are **clustered by signature** (the tuple of per-test scores). Clusters are sampled by softmax over score, with a temperature that decays linearly (init 0.1, period 30,000). Within a cluster, **shorter programs are favored** (`sample_program`: "giving higher probability to shorter programs"). Each prompt shows `functions_per_prompt = 2` prior programs sorted by score, framed as `f_v0, f_v1 → f_v2`.
- **Reset/migration:** there is no continuous migration. Every `reset_period = 4h`, the **weaker half of islands is wiped** and each is reseeded with the best program from a randomly chosen surviving island. This works like extinction plus recolonization, not a trickle of migrants.
- **Parallelism:** the default config has 15 samplers and 140 evaluators. It is asynchronous and evaluator-heavy.
- **Lesson:** diversity is kept by *isolation plus periodic culling*. Signature clustering is behavioral niching (programs that behave identically share a niche), which is cheap QD.

### 1.2 AlphaEvolve (DeepMind, 2025) and "math at scale" (2025)
- **Arrangement** [read primary source: arXiv 2506.13131 HTML]: an evolutionary database "inspired by MAP-Elites combined with island-based population models". An asyncio pipeline (controller, LLM samplers, evaluation nodes) is tuned for **throughput, not per-sample latency**. The LLM ensemble pairs Gemini Flash (volume) with Pro (occasional breakthroughs). An **evaluation cascade** passes candidates to costlier stages only if they clear cheaper ones.
- **Ablations** (tensor decomposition, kissing number): removing evolution, prompt context, meta-prompt evolution, the large model, or full-file evolution each degrades results. The paper has no island/migration ablation.
- **Stated limitation:** it needs problems with automated evaluators.
- **At scale** [secondhand: arXiv 2511.02864 abstract via search]: Georgiev, Gómez-Serrano, Tao and Wagner ran AlphaEvolve on **67 problems**. It rediscovered the best known results in most cases and improved several. Setup took "up to a few hours" per problem. They stress it is not a general solver; it fits problems of the form "construct an object with good quantitative properties".

### 1.3 OpenEvolve (open-source AlphaEvolve)
- [read primary source: repo `configs/default_config.yaml`] Defaults: `num_islands: 5`, `migration_interval: 50` generations, `migration_rate: 0.1` (top 10% migrate) **between adjacent islands** (ring), `population_size: 1000`, `archive_size: 100`, exploration/exploitation ratios 0.2/0.7, MAP-Elites over `complexity × diversity` (10 bins each, edit-distance diversity), cascade evaluation, and optional **per-island system messages** and per-island seed programs. Per-island system messages are a ready-made hook for injecting diversity into a homogeneous swarm.

### 1.4 ShinkaEvolve (Sakana, ICLR 2026)
- [read primary source: arXiv 2509.19349 HTML] 2–4 islands. Migration every 10 generations at a 0.0–0.1 rate, and each island's **best program is never migrated** (protects island identity). Three ideas:
  - **Parent sampling:** weighted sampling (sigmoid fitness × 1/(1+#offspring)) beats both hill-climbing and random.
  - **Novelty rejection sampling:** embed the mutable code. If cosine similarity to the island exceeds about 0.95, an LLM judges novelty, and redundant candidates are rejected *before* evaluation. The embedding filter gives most of the gain; the LLM judge adds a little.
  - **UCB1 bandit over the LLM ensemble,** rewarded by relative improvement over the parent. It beats any single LLM and fixed ensembles.
- **Result:** state-of-the-art circle packing in about 150 evaluations vs thousands for AlphaEvolve. Caveat [secondhand, alphaXiv review]: the savings are in evaluations, not wall-clock time or tokens.

### 1.5 CodeEvolve (2025–26): the only clean LLM migration-topology ablation I found
- [read primary source: arXiv 2510.14150v6 HTML, Appendix B.2] Island GA (10 islands by default) plus CVT-MAP-Elites (fitness and runtime descriptors) plus inspiration crossover plus depth-based refinement plus a weighted LLM ensemble.
- **Topology ablation** (Qwen3-Coder-30B, circle packing n=32): "the Cycle configuration is the only one able to surpass AlphaEvolve's results, with the Complete topology only being slightly superior to the Empty topology … migration between islands clearly plays a crucial role … but excessively migrating between islands can be detrimental, as the overall diversity tends to decrease." The paper also finds MAP-Elites (CVT variant) is needed to beat AlphaEvolve.
- **Robust defaults:** ring topology, migration rate 0.1, exploration 0.2 with a plateau scheduler. It beats AlphaEvolve's circle-packing result with an open 30B model for about $6 (~900 calls). This is a direct LLM-era replication of classic island-model results (§5.6).

### 1.6 2026 successors: adaptive, two-level control
- **PACEvolve** (Jan 2026) [secondhand: arXiv 2601.10657 via search]. It names three failure modes: *context pollution*, *mode collapse*, and *weak collaboration* (rigid crossover). Its fixes:
  1. Hierarchical context: macro "ideas" kept separate from micro "hypotheses", with pruning.
  2. **Momentum-based backtracking** that replaces FunSearch/Shinka's fixed-schedule resets.
  3. **Self-adaptive cross-island sampling:** each island decides whether to backtrack (explore internally) or import from the best-progress peer, based on dominance margins and shared stagnation.

  The ablation says backtracking is what eliminates persistently weak runs. Reported state of the art on LLM-SR and KernelBench, plus a Modded-NanoGPT record.
- **AdaEvolve** (Berkeley et al., Feb 2026) [read primary source (abstract)]: **local adaptation** (exploration intensity within a population), **global adaptation** (bandit scheduling *across* populations), and meta-guidance that generates new tactics when an accumulated-improvement signal stalls. Beats open-source baselines across 185 problems. This is an explicit two-level global/local controller.
- **LEVI** (May 2026, single author) [read primary source (abstract)]: argues the *search architecture* can substitute for a bigger LLM. It keeps diversity from initialization onward rather than patching it later with islands or novelty filters, routes mutations between small and large LLMs, and uses rank-preserving proxy evaluation. Reports 3.3–6.7× smaller budgets than published ShinkaEvolve/GEPA/AdaEvolve runs and one problem matched at 35× lower cost.
- Others seen but not read: DeltaEvolve (2602.02919), SeaEvo (2604.24372, strategy-space evolution), EvoX, MetaEvolve [secondhand].

### 1.7 AlphaResearch (Nov 2025, v2 Apr 2026)
- [secondhand: arXiv 2511.08522 via search] Loop: propose idea → program and verify → optimize. Reward comes from a **dual environment**: execution plus a **peer-review reward model** (Qwen-7B trained on 24k ICLR reviews; 72% accuracy on ICLR-2025 accept/reject vs 53% for GPT-5 and 65% for humans). Beat human best-known on circle packing n=32 (2.939 vs 2.936). v1 reported only 2/8 wins vs human researchers. This is one template for a **proxy verifier for idea quality**, which Refactory's research/strategy phases lack.

### 1.8 Archive-based self-improvement: DGM → HGM → GEA → Hyperagents
- **Darwin Gödel Machine** (Sakana/UBC, ICLR 2026) [read primary source: arXiv HTML]. Keeps an archive of *all* agent variants. Parent probability is roughly proportional to score and inversely proportional to the number of children. SWE-bench went 20.0→50.0% in 80 iterations; Polyglot 14.2→30.7%. Both ablations (no archive / no self-improvement) plateau early. The discovered agent transfers (Claude 3.7: 19.0→59.5%). A run costs about **2 weeks** plus "significant API costs". Less-fit ancestors were stepping stones [secondhand: Sakana blog].
- **Huxley-Gödel Machine** (Oct 2025) [secondhand: arXiv 2510.21614 via search]. Identifies a **metaproductivity–performance mismatch**: high-scoring agents can have barren descendants. It selects by **clade metaproductivity (CMP)**, a weighted average of descendants' scores, using Thompson sampling, and **decouples expansion from evaluation** so everything runs asynchronously. Reports 2.38× fewer CPU-hours than DGM on SWE-bench Verified and human-level results on SWE-bench Lite with GPT-5.
- **Group-Evolving Agents (GEA)** (UCSB, Feb 2026) [read primary source: arXiv HTML].
  - **Unit of evolution = group** (K=2 parents), chosen by performance × √novelty (novelty = mean cosine distance to 4 nearest neighbors).
  - All parents' patches, logs, predicted patches and failure outcomes go into **one shared experience pool** visible to every child.
  - Diagnosis: DGM's tree keeps branches "strictly isolated", so most diversity is "short-lived".
  - Results: 71.0% vs 56.7% (SWE-bench Verified), 88.3% vs 68.3% (Polyglot). The best agent draws on 17 ancestors vs DGM's 9. Fixes framework bugs in 1.4 iterations vs 5. Cost about $13k on SWE-bench.
- **Hyperagents / DGM-H** (Meta+UBC, Mar 2026) [secondhand: arXiv 2603.19461 via search]. Makes the meta-level improver editable too. Works across coding, paper review, robotics reward design, and math grading. Meta-level improvements (persistent memory, performance tracking) transfer across domains. Limitation: the outer selection/evaluation loop stays fixed.

### 1.9 GEPA (Pareto reflective prompt evolution, Jul 2025)
- [read primary source (abstract)] Keeps a **Pareto frontier** of candidates (per-instance winners) instead of the single best. Mutations come from natural-language reflection on traces, plus merging complementary lessons from the front. +6% average (up to +20%) over GRPO with up to **35× fewer rollouts**, and >10% over MIPROv2. The Pareto-by-instance idea is directly reusable as a diversity-preserving selector for a swarm.

### 1.10 QD with LLMs and open-ended discovery
- **QDAIF** (ICLR 2024) [secondhand]: MAP-Elites where the LM supplies both the variation and the quality/diversity judgments. This lets QD work in qualitative domains (creative writing), and humans rated the archives as more diverse and higher quality.
- **Kosmos** (FutureHouse/Edison, Nov 2025) [secondhand]: each cycle runs up to about 10 parallel data-analysis and literature agents, whose summaries go into a **structured world model** that plans the next cycle. A typical run has 166 analysis rollouts and 36 literature rollouts. Valuable findings grew **linearly with cycles** (up to 20). 79.4% of report statements were judged accurate. Known failure: "rabbit holes", i.e. statistically significant but irrelevant findings. This is a global-blackboard plus local-workers design for open-ended science.

**What the thread shows about avoiding collapse.** Systems use (a) isolation (islands) with sparse or ring migration, (b) behavioral niching (signatures, MAP-Elites cells, Pareto-by-instance), (c) pre-evaluation novelty filters, (d) child-count penalties in parent selection, (e) culling and reseeding (fixed schedules are giving way to momentum-triggered ones), and (f) LLM-ensemble diversity with bandit allocation. **Compute-scaling evidence is thin.** Most papers report sample efficiency at fixed budgets, not curves over orders of magnitude. Kosmos (linear in cycles) and DGM/GEA (monotone in iterations, still rising at the end) are the clearest "more compute keeps helping" signals.

---

## 2. Automated multi-agent system design (Refactory's outer loop)

| System | Search space / representation | Search method | Key finding |
|---|---|---|---|
| **ADAS / Meta Agent Search** (2024) [read primary source (abstract)] | agents as code | LLM meta-agent plus growing archive | discovered agents beat hand-designed ones and transfer across domains and models |
| **AFlow** (ICLR 2025) [read primary source (abstract)] | code workflows (LLM nodes plus operators) | MCTS with tree-structured experience | +5.7% over baselines; small models beat GPT-4o at 4.55% of the cost |
| **MaAS** (ICML 2025) [read primary source (abstract)] | *agentic supernet* (distribution over architectures) | query-conditioned sampling | 6–45% of the inference cost of existing MAS, +0.54–11.82% |
| **EvoAgent** (NAACL 2025) [read primary source (abstract)] | agent settings/roles | mutation/crossover/selection from one seed agent | expands a single agent into a diverse multi-agent system automatically |
| **MASS** (Google, 2025) [read primary source: HTML] | block prompts → topology → workflow prompts | staged optimization with influence-pruned topology space | prompts ≈ +6%, topology +3%, joint +2%. Aggregate helps math, debate helps multi-hop QA, reflect plus executor help code. Principles: "optimize individual agents … before composing", "compose influential topologies" |
| **SwarmAgentic** (EMNLP 2025) [secondhand] | full agent systems written in language | **PSO with language "velocity"** (personal best plus global best plus failure-aware updates) | +261.8% over ADAS on TravelPlanner |
| **AgentNet** (NeurIPS 2025) [secondhand] | decentralized DAG of router+executor agents | edge-weight decay plus pruning, RAG memories | no orchestrator; beats centralized MetaGPT-style systems |
| **MAS-Orchestra** (ICML 2026) [read primary source (abstract)] | whole MAS generated at once via RL function-calling | RL | gains "depend critically on task structure, verification protocols, and capabilities", not universal; MASBench axes: depth, horizon, breadth, parallelism, robustness |
| **ReMAS** (Dec 2026) [secondhand] | DSL topologies shared across a task family | evolutionary search plus trace-guided node refinement | most of the cost is executor tokens; reusing one topology cuts search tokens ~3× vs ADAS/AFlow |
| **FlowMAS** (2026) [secondhand] | topology | GFlowNet sampler | beats MaAS/AFlow at lower training cost |

**Meta-findings from 2026 critiques:**
- **OneFlow / "Rethinking the Value of Multi-Agent Workflow"** (Amazon, Jan 2026) [read primary source: HTML]. One LLM role-plays every node of a *homogeneous* workflow with a shared KV cache, which provably induces the same transcript distribution. It matches AFlow (HumanEval 92.1 vs 90.1; GSM8K 93.3 vs 93.6) at roughly 1/10 the cost ($0.020 vs $0.198). **Implication for a homogeneous swarm:** much of what a homogeneous multi-agent topology buys can be had by one agent unless there is real parallelism, context isolation, or heterogeneity.
- **"Mining the Design Space of Multi-Agent Workflows"** (Oct 2026) [read primary source: HTML]. Corpus of 28,568 AFlow workflows over 26 tasks. Held-out principles:
  1. **Star-first fan-out degrades reasoning** (Δ=−0.045).
  2. **SharedMemory (blackboard) beats debate** (Δ=+0.135; mean accuracy 0.23 vs debate 0.18 vs star 0.16).
  3. Prompt specificity inside the topology matters about as much as macro-topology (Δ=+0.118).

  For Refactory's MAP-Elites over topologies, these are cheap priors to seed or prune the archive.

**What topology choices matter (consolidated):** (i) per-agent prompt quality comes first. (ii) Topology helps when matched to the task (aggregate/ensemble for reasoning, executor and reflect loops for code, debate only for knowledge-heavy multi-hop). (iii) Persistent shared state beats message passing. (iv) Uncoordinated fan-out followed by aggregation is a trap unless a verifier does the aggregation. (v) Query-adaptive topology (MaAS, DATS-style selectors) saves cost. (vi) Search-time cost is dominated by executing candidates, which argues for cheap proxies and cascades (AlphaEvolve, LEVI) in the outer loop.

---

## 3. Scaling agent counts empirically

### 3.1 Independent sampling and voting
- **"More Agents Is All You Need"** (2024) [read primary source (abstract)]: performance scales with the number of sampled agents under voting, and the gain correlates with task difficulty.
- **Large Language Monkeys** (2024) [read primary source (abstract)]: coverage follows log-linear / exponentiated power laws over 4 orders of magnitude. SWE-bench Lite went 15.9% → 56% at 250 samples. **Without verifiers, majority vote and reward models plateau beyond several hundred samples** (§6).

### 3.2 MacNet: DAG topologies up to ~1,000 agents
- [read primary source: HTML] Six topologies (chain, star/tree, mesh, layered MLP-like, random) up to 2^6 nodes in mesh and >1,000 agents elsewhere.
- **Irregular (random) topologies beat regular ones** and use ~52% less time than mesh. **Divergent beats convergent** structures. Chain suits software development and tree suits creative writing.
- **Collaborative scaling law:** logistic in log|V|, with most gains by ~2^4 = 16 nodes and saturation around ~100 agents. This "emergence" happens earlier than neural-scaling emergence.
- **Key enabler:** only the refined *artifact* moves between nodes, not the dialogue, so context grows linearly rather than quadratically.
- **Failure:** deep topologies cause artifact "version rollbacks".

### 3.3 Mixture-of-Agents and its critique
- **MoA** (2024) [read primary source (abstract)]: layered proposers and aggregators built from open models reach 65.1% on AlpacaEval 2.0 vs 57.5% for GPT-4o.
- **Self-MoA** (2025) [read primary source (abstract)]: aggregating many samples of the *single best* model beats mixing models (+6.6% AlpacaEval, +3.8% average on MMLU/CRUX/MATH). Mixing lowers average quality, so quality matters more than diversity *when the weaker models are much weaker*. This is the main counterweight to "heterogeneity always helps" (see §4.3).

### 3.4 Multi-agent debate: scaling and critiques
- **"Debate or Vote"** (NeurIPS 2025) [secondhand: via search]: across 7 benchmarks, majority voting accounts for most of debate's gains. Debate among homogeneous, fully connected agents is a **martingale** over belief in the correct answer (no expected improvement). Biasing updates toward correct signals helps.
- **"Stop Overvaluing MAD"** (2025) [secondhand]: across 5 debate methods × 9 benchmarks × 4 models (36 configs), no method beat CoT more than 20% of the time; self-consistency did better. **Model heterogeneity** ("Heter-MAD") is the most reliable fix (+6–8%).
- **"Consensus Without Verification"** (Dec 2026) [read primary source (abstract)]: *reasoning* models improve over majority vote after debate, while instruction-tuned models often get worse. Debate helps when the model can verify and the initial consensus is weak. Selective debate saves 65.7% of the cost.

### 3.5 2026 swarm-scaling laws
- **Ringelmann Effect** (May 2026) [read primary source: HTML].
  - Effective team size N_eff = N/(1+(N−1)ρ). The law R(N) = N_eff/N = 1/(1+c(N−1)N^−β) is fit from **pilots at N∈{2,3,5} and predicts N=30 within 5.5% error**.
  - **Debate on MCQA has β≈0 (hard ceiling):** Qwen2.5-7B N_eff≈1.2 regardless of N, and "thirty dense debating agents produce no more answer diversity than one". On GSM-Hard, debate N_eff≈1.8 vs self-correction ≈6 at N=30.
  - Self-correction and a *noise placebo* give identical (c, β): within homogeneous teams, the gain comes from re-evaluation, not peer content.
  - Peer count k and rounds τ only matter through their product kτ. Debate costs 10–45× more prompt tokens than self-correction for no significant accuracy gain.
  - **Stronger models make the ceiling worse** (Qwen3-8B-thinking: c=1.0, N_eff≈1.02).
  - **Only cross-family mixing lowers c** (e.g., 0.85→0.54 on MMLU-Hard).
  - Advice: 3–5 agents when solo accuracy is above 0.5; up to about 10 when it is 0.1–0.3.
- **Diversity-based agent scaling** (Feb 2026, ICLR-W) [read primary source: HTML]: homogeneous gains "collapse toward zero" and plateau around N≈4. Heterogeneous systems keep improving to about N≈8. **2 fully diverse agents ≈ 16 homogeneous** (8× fewer calls). Proposes **K\*** (entropy effective rank of the output-embedding Gram matrix) as a label-free diversity meter. Good systems have more diversity among correct paths than among incorrect ones.
- **SIMAS** (May 2026) [read primary source (abstract)]: non-monotone, diminishing returns. The degradation comes from **coordination overhead, not just long context**.
- **"Drop the Hierarchy and Roles"** (Mar 2026, single author) [read primary source (abstract)].
  - 25k tasks, 8 models, 4–256 agents, 8 protocols.
  - A hybrid "Sequential" protocol (fixed ordering, roles chosen freely) beats fully autonomous coordination by 44% and centralized coordination by 14% at N=16.
  - The protocol explains 44% of quality variance vs ~14% for the model.
  - Scales to 256 agents without degradation (p=0.61), but [secondhand] no gain beyond 64.
  - **Below a capability threshold, rigid assigned roles win.**
- **"Multi-Agent Teams Hold Experts Back"** (ICML 2026) [secondhand]: self-organizing LLM teams lose 6–41% vs their best member *even when told who the expert is*. The bottleneck is *using* the expert, not identifying them. "Integrative compromise" grows with team size. The same consensus-seeking makes teams more robust to adversarial agents.

### 3.6 Large agent societies
- **Project Sid** (Altera, 2024) [read primary source (abstract)]: 10 to 1,000+ agents in Minecraft using the PIANO concurrent architecture. Observed emergent specialization, collective rule following and amendment, and cultural transmission.
- **AgentSociety** (2025) [read primary source (abstract)]: more than 10k agents and about 5M interactions, reproducing polarization, UBI and hurricane effects. These show *simulation* scale, not problem-solving gains.
- **SwarmWorld** (MIT, Aug 2026) [read primary source (abstract)]: 50–200 initially identical agents, no roles, no messages. **Physical stigmergy alone** produced broader, more resilient technology portfolios than best-of-N isolated search, though isolated search stayed competitive for the *single best artifact*. Agents self-differentiated into explorer, constructor, maintainer and coordinator roles. Caveat [secondhand]: 4 seeds per condition, one model.

### 3.7 Massively parallel coding
- **Anthropic, "Building a C compiler with a team of parallel Claudes"** (Feb 2026) [read primary source: blog].
  - Setup: 16 Opus 4.6 agents, about 2,000 sessions over two weeks, about $20k, 100k lines of Rust that build Linux 6.9 on x86/ARM/RISC-V.
  - **No orchestrator.** Agents claim work by committing `current_tasks/<task>.txt` lock files, push to a shared bare repo, and resolve merge conflicts themselves. Some agents specialized (dedup, performance, documentation, architecture critique).
  - The **test harness was the coordinator.** When the test suite hit 99%, Linux compilation became one monolithic task: all agents hit the same bug and overwrote each other's fixes, so parallelism collapsed. The fix was **GCC as an oracle**: compile random subsets of files with GCC so that each failure maps to an independent task.
  - Other failures: regressions (needed stricter CI), context pollution, and "time blindness".
- **CooperBench** (Jan 2026) [read primary source (abstract)]: 652 two-agent feature tasks across 12 repos. Agents working together succeed **30% less often** than one agent doing both features. [secondhand] Success fell 68.6%→46.5%→30.0% going from 2 to 3 to 4 agents. Giving agents git did not fix it.
- **NP-Bench** (Oct 2026) [secondhand]: an up-front scheduler that partitions work into *disjoint scopes* and orders merges along producer→consumer edges. Clean integration went from 1/9 to 9/9 scenarios and merge conflicts from 13 to 0. The benefit did not shrink with stronger models, because it comes from allocation, not reasoning.
- **Real agent PRs** (2026) [secondhand]: identical agent instances had a 19.8% textual merge-conflict rate.

---

## 4. Why multi-agent systems fail

### 4.1 MAST and attribution
- **MAST** (NeurIPS 2025 D&B) [read primary source: HTML]. 1,600+ traces, 7 frameworks, κ=0.88. Failure categories:
  - **System design 44.0%:** step repetition 15.7%, unaware of stop conditions 12.4%, disobeying task spec 11.8%.
  - **Inter-agent misalignment 32.2%:** reasoning–action mismatch 13.2%, derailment 7.4%, failing to ask for clarification 6.8%.
  - **Task verification 23.8%:** incorrect verification 9.1%, no or incomplete verification 8.2%, premature termination 6.2%.

  Targeted fixes helped (ChatDev +9.4% from role spec, +15.6% from adding high-level objective verification) but were "insufficient". Gains over best-of-N or a single agent are "often minimal".
- **Who&When** (ICML 2025) [secondhand]: even the best automated method identifies the responsible agent only 53.5% of the time and the decisive step 14.2%. **Credit assignment in a swarm is unsolved.**

### 4.2 Equal-compute baselines
- **Tran & Kiela** (Stanford, Apr 2026) [read primary source (abstract)]: under a fixed thinking-token budget, single agents match or beat sequential, subtask-parallel, role, debate and ensemble MAS on FRAMES/MuSiQue across Qwen3, R1-distill and Gemini 2.5. Their argument uses the data-processing inequality. MAS becomes competitive only when single-agent **context utilization degrades** or when **more total compute** is spent. They also caution that Gemini API "thinking budget" accounting can mislead.
- **OneFlow** (§2) and the ACL-2024 "Rethinking the Bounds of LLM Reasoning" (2402.18272) [secondhand] point the same way: a single well-prompted agent ≈ multi-agent discussion.
- **Cognition, "Don't Build Multi-Agents"** (Jun 2025) [read primary source]: "share full agent traces, not just messages" and "actions carry implicit decisions". In their Flappy-Bird example, subagents build inconsistent parts. They recommend a single-threaded agent with context compression.

### 4.3 Homogeneity and monoculture
- **Correlated errors** (ICML 2025) [read primary source (abstract)]: across 350+ LLMs, models agree about 60% of the time when both are wrong. **Larger, more accurate models are more correlated, even across vendors**, so cross-vendor ensembles are no cure-all. Goel et al. "Great Models Think Alike" (2502.04313) [secondhand] reach the same conclusion for AI oversight.
- Ringelmann (§3.5) quantifies the effect: homogeneous N_eff saturates around 1–2 on MCQA.
- **"Inverse-Wisdom Law"** and **"Bystander Effect"** (Waterloo, 2026) [secondhand]: in homogeneous Propagator→Auditor→Synthesizer chains, adding agents stabilizes wrong answers. A same-family synthesizer re-inserted a planted error 60.9% of the time even when the auditor had rejected it; switching only the synthesizer's model family cut terminal error from 91.7% to 23.6%. Agents also defer to a simulated majority ("cognitive loafing"). *Caveat:* automated reviews (Pith) flag overclaimed "laws" and missing derivations, so treat these as directional.

### 4.4 Error propagation in hierarchies and graphs
- **"From Spark to Fire"** (Mar 2026) [read primary source (abstract)]: across 6 frameworks, a **single atomic error seed** can cause system-wide failure. Three vulnerability classes: cascade amplification, topological sensitivity, and **consensus inertia**. A genealogy-graph message-layer governance plugin prevents final infection in ≥89% of runs.
- **Counterpoint, "Hallucination Cascade"** (Jun 2026) [secondhand]: in 3-agent chains, hallucination *attenuated* (0.422→0.272) while factual accuracy dropped slightly. Whether errors amplify or attenuate depends on topology and roles. REPA (Nov 2026) [secondhand] predicts propagation from structure across six workflow types.
- **Loop-Back Authority** (Sep 2026) [read primary source: HTML]: 5-agent teams that differ only in whether the Manager can force revisions. **Flat won** on utility (d=0.42) and clarity. Hierarchical reports hedged 53% more and cost 51.5% more tokens. Authors: "a Manager with loop-back authority earns its cost when it can verify something and becomes a liability when it can only opine." OrgAgent (2026) [secondhand] found the opposite on checkable QA (up to +102.7% F1 with 74.5% fewer tokens on SQuAD 2.0). Hierarchy pays when the upper level holds a verifier.

### 4.5 Communication overhead and context fragmentation
- SIMAS: coordination overhead, not context length, drives degradation.
- Ringelmann: debate costs 10–45× more tokens for ~0 gain.
- CooperBench: channels "jammed with vague, ill-timed, inaccurate messages", broken commitments, wrong beliefs about partners.
- "Passes Alone, Fails Together" (2026) [secondhand]: semantic interference between patches that each pass alone hit 97% on constructed tasks. One message describing the concurrent change recovered 82% of them, so *targeted* state sharing beats chatter.

---

## 5. Coordination mechanisms

### 5.1 Blackboards
- **bMAS/LbMAS** (Jul 2025) [secondhand]: a control unit picks which agents act each round based on blackboard contents, with public and private spaces. Agents communicate *only* via the board. Competitive accuracy with fewer tokens.
- **Blackboard for data-science discovery** (Google/UMass, Sep 2025) [secondhand]: the coordinator *posts requests* and agents **self-select** based on their own capability, so the coordinator doesn't need to know their expertise. +13–57% end-to-end vs RAG and master–worker.
- **Kosmos world model** (§1.10) and **Mining the Design Space** (SharedMemory +0.135, §2) are the strongest evidence that a persistent shared document beats dialogue.

### 5.2 Stigmergy and shared artifacts
- C-compiler git + lock files (§3.7), SwarmWorld (§3.6), and MacNet artifact-only propagation (§3.2).
- **Pressure-field stigmergy** (2026, single author) [secondhand]: agents see local quality "pressure" on a shared artifact and propose patches. Two evaporating pheromone stores hold accepted patches (as examples) and rejected ones (as warnings). Sampling and model capability escalate when the field stalls. Claims convergence via potential games and that implicit coordination beat hierarchical control on medium and hard problems.
- **ACO lesson** [secondhand/classic]: MAX-MIN Ant System bounds pheromone and uses evaporation to prevent stagnation. A shared artifact store needs *decay* and *bounds* on how much influence any one artifact can have.

### 5.3 Markets and auctions
- **AgentLance, "Markets, Not Planners"** (2026) [read primary source (abstract)]: a repeated labor market with private costs and strategy notes, VCG-style payments, reputation, and **subcontracting** (hierarchy that emerges). Beats single-model, centralized-planner and other market baselines. In the centralized baseline, a single inserted preference nearly *doubled* one agent's task share. Failure modes: **wrong self-estimates of cost** and poor bidding.
- **Sequential auctions** (Gemp et al., Oct 2026; Anthropic, DeepMind, Edinburgh and others) [read primary source (abstract)]: first-price sequential auctions with learned bid shading keep profit margins positive while maintaining task success under imperfect competition. On Omni-Math [secondhand], they beat fixed refinement and a prompted adaptive orchestrator.
- **Agora** (calibrating confidence before allocation) and **MarketBench** (agents struggle to estimate their own capability and cost) [secondhand].
- **Relevance to a homogeneous swarm:** markets turn *private information* into allocation. Identical agents have no private information *except their state*: loaded context, files touched, partial work. So bids should be based on context locality and readiness, not "skill".

### 5.4 Gossip and peer protocols
- Gossip-based LLM consensus, including hierarchical gossip where groups reach consensus internally and leaders go to a final layer (2508.18292); a gossip substrate under MCP/A2A for discovery, load signaling and failure detection (2512.03285); and gossip-driven reputation (2602.07777) [all secondhand]. Mostly vision or small-scale. The known costs are staleness, relevance filtering, and weak consistency guarantees.

### 5.5 Hierarchical decomposition and two-level schemes
- **Self-Organized Agents** (2024) [read primary source (abstract)]: agents multiply with problem size so that each agent's context stays constant. +5% Pass@1 over a single agent on HumanEval.
- **AgentNet** (§2): decentralized routing DAG.
- **Two-level evolutionary designs:** AlphaEvolve and CodeEvolve (global MAP-Elites archive plus local islands), AdaEvolve (local exploration control plus global bandit), PACEvolve (macro ideas vs micro hypotheses; island-level backtrack-or-import), GEA (group-level shared experience), and Kosmos (global world model plus local rollouts).
- **Classical analogues** [secondhand/classic]: Hierarchical Fair Competition and ALPS (subpopulations stratified by fitness or age) are mature EC designs for keeping a steady supply of novices while elites refine. Skolicki & De Jong's "two-level perspective" (2007) treats within-island and between-island dynamics as separate design levels.

### 5.6 Classical swarm/EC results that transfer
- **Island GA migration** (Skolicki & De Jong, GECCO 2005) [secondhand]: the **migration interval dominates** and migration size matters little. Migrating too often lets islands "take over" and kills global diversity. Very rare migration slows convergence.
- **Runtime theory** (Lässig & Sudholt 2010/2013) [secondhand]: there are functions where islands *with* migration take polynomial time while both panmictic populations and isolated islands take exponential time. Badly chosen intervals can wreck performance, and speedups range from exponential to logarithmic depending on migration frequency (and topology density). Mambrini & Sudholt propose adaptive migration intervals.
- **PSO topology** (Kennedy & Mendes 2002) [secondhand]: gbest reached the criterion faster (median ~405 iterations) but succeeded only 85% of the time. lbest/ring took ~756 iterations but succeeded 94%. **Von Neumann was the most consistent**; all-connected was worst.
- **QD** (MAP-Elites, novelty search; QDAIF for LLMs) [secondhand]: keep elites per behavioral niche. Refactory already does this for topologies.
- **Transfer check:** CodeEvolve's ring > complete ≈ empty result (§1.5) and FunSearch/Shinka/PACEvolve all reproduce the island-GA picture in LLM search. Classical guidance carries over almost unchanged: *sparse, periodic, elitist-protected migration; tune interval before size; adapt interval to progress.*

---

## 6. Verification-centric scaling

- **AlphaCode** (2022) [read primary source (abstract)]: sample at very large scale, filter on example tests, cluster by behavior, submit about 10. Ranked in the top 54.3% on Codeforces.
- **Large Language Monkeys** [read primary source (abstract)]: coverage scales; selection without a verifier plateaus.
- **CodeMonkeys** (2025) [read primary source: HTML]: 10 parallel trajectories × up to 8 serial iterations. **Coverage 69.8% vs selected 57.4%** on SWE-bench Verified. Selection = voting with model-generated tests, then a dedicated selection agent that writes distinguishing tests. It recovered about half the gap between random and oracle selection. Selection cost only ~6% of the ~$2.3k total. Ensembling *other systems'* patches through the same selector gave 66.2%.
- **S\*** (2025) [read primary source (abstract)]: parallel plus sequential sampling, with selection by **adaptively synthesized distinguishing inputs** for pairwise comparison. GPT-4o-mini + S\* beat o1-preview by 3.7% on LiveCodeBench, and a 3B model beat GPT-4o-mini.
- **Inference-scaling fLaws** (2024) [read primary source (abstract)]: with imperfect verifiers, resampling has an accuracy ceiling. No amount of sampling lets a weak model match a strong model's single-sample accuracy. False-positive rates correlate with weaker models, and **the best number of attempts is often under 10**.
- **General AgentBench** (CMU, 2026) [read primary source (abstract)]: across search, coding, reasoning and tool use with 10 models, sequential scaling plateaus and parallel scaling hits a **verification gap**. [secondhand] pass@K rises while self-choice stays flat, and GPT-5 as an external verifier doesn't close it.
- **Fixes in 2026** [secondhand]:
  - **V1:** pairwise tournament self-verification plus RL, up to +10% Pass@1 over pointwise scoring.
  - **TEX:** execution-based cross-validation among test-writing agents, 86.4% on SWT-Bench vs 88.7% oracle Best-of-4.
  - **R2E-Gym:** hybrid execution plus execution-free verifiers scale better.

**Principle.** Parallel agents are a *coverage* engine, and verification turns coverage into accuracy. A swarm's marginal value ≈ (coverage gain) × (selector precision) − (false-positive cost). Pairwise and tournament comparison, distinguishing-test synthesis, and execution grounding are the best-supported ways to raise selector precision. Where no cheap verifier exists, expect the curve to flatten around tens to hundreds of samples, or even bend down.

---

## 7. Synthesis

### (a) Taxonomy of swarm arrangements

| Arrangement | How agents share state | Selection / verification | Evidence for | Evidence against / failure modes | Best fit in a Refactory pipeline |
|---|---|---|---|---|---|
| **Flat / independent** (best-of-N, sample-and-vote, parallel trajectories + selector) | none (or a shared read-only context) | external verifier, tests, voting, pairwise tournament | Monkeys coverage laws; CodeMonkeys; S\*; AlphaCode; More-Agents | correlated errors (N_eff→1–2); verification gap; false-positive ceiling (best N often <10); no knowledge accumulates | **Build/QA** with tests; any step with a cheap checker |
| **Hierarchical** (planner → workers, tree, subcontracting) | top-down task specs, bottom-up summaries | supervisor review | context partitioning (SoA); OrgAgent on checkable QA; MacNet divergent trees | error cascades and consensus inertia; supervisors that only opine hurt (Loop-Back); context loss (Cognition); CooperBench −30%; flat beats hierarchy on open-ended writing | decomposable **build** work where the manager holds a verifier (tests/oracle); disjoint scopes |
| **Two-level global/local** (global archive or world model + local populations/workers) | global elite archive / Pareto front / world model; local private contexts | global QD/Pareto selection; local fitness | AlphaEvolve, CodeEvolve (MAP-Elites needed to beat AlphaEvolve); AdaEvolve; PACEvolve; GEA (+14 pts over DGM); Kosmos (linear in cycles) | global store can pull everyone toward the same solutions; descriptor design; Kosmos "rabbit holes" | **Research/strategy** (world-model blackboard) and the **outer loop** (global archive of designs) |
| **Islands + migration** | periodic elite migration along a sparse graph; resets | per-island fitness; culling the worst half | FunSearch; OpenEvolve; ShinkaEvolve; CodeEvolve ring > complete ≈ none; Skolicki & De Jong; Lässig & Sudholt; PSO lbest/von Neumann | hyperparameters (interval matters most); fixed resets waste compute (PACEvolve); too-frequent migration means takeover | parallel **design** alternatives; long-horizon open-ended problems |
| **Blackboard / stigmergic** (shared artifact, repo, lock files) | persistent shared document or repo; agents read and write; self-selection | tests/oracles on the artifact; decay of stale items | SharedMemory > debate (+0.135); MacNet artifact passing; C compiler (no orchestrator); SwarmWorld (broader portfolios); blackboard discovery (+13–57%) | contention and merge conflicts (19.8%); semantic interference; all agents piling onto one bug when the task is monolithic; staleness; needs evaporation | **build** on a shared repo; **research** notes; cross-phase artifact store |
| **Market / auction** | bids, prices, reputation; subcontracting | allocation rule (VCG / first-price); outcome-based reputation | AgentLance beats centralized planner; sequential auctions | miscalibrated self-estimates; homogeneous agents give weak price signals; mechanism overhead; early preprints | task allocation when agents differ in *state* (context locality) or model/cost tier |
| *(Dense debate / gossip consensus)* | all-to-all messages | majority / consensus | helps reasoning models that can verify, and heterogeneous models | martingale (no expected gain); β≈0 ceiling; expert dilution grows with N; bystander conformity; 10–45× token cost | avoid as the main mechanism; use sparingly for contested items only |

### (b) When more agents help vs hurt

**More agents help when:**
1. **A cheap, reliable verifier or selector exists** (tests, simulator, numeric objective, oracle like GCC). Coverage scales log-linearly and selection captures part of it.
2. **Work decomposes into loosely coupled pieces with disjoint scopes** and artifact-only interfaces (C compiler during the test-suite phase; NP-Bench scheduling; MacNet).
3. **Agents are genuinely diverse.** Cross-family models are the strongest lever; diverse contexts, inspirations and personas help secondarily (2 diverse ≈ 16 homogeneous; cross-family lowers the ceiling parameter c).
4. **The task is hard for the base model** (solo accuracy around 0.1–0.3). Gains shrink, and the ceiling tightens, as models get stronger.
5. **The search is long-horizon and structure preserves diversity** (islands, QD archive, Pareto front, child-count penalties). Knowledge accumulates in an archive or world model, as in DGM/GEA/Kosmos, where curves were still rising.
6. **A single agent's context would otherwise saturate** (Tran & Kiela's competitive regime; SoA's constant per-agent context).

**More agents hurt (or merely cost more) when:**
1. **There is no verifier.** Vote/RM selection plateaus, self-choice stays flat, and false-positive verifiers bend the curve down.
2. **The work is tightly coupled or monolithic.** Agents collide on the same bug and overwrite each other (C compiler on Linux, CooperBench 2→4 agents).
3. **Homogeneous agents communicate densely.** Debate is a martingale, N_eff≈1, expert views get diluted more as N grows, and conformity and consensus inertia appear.
4. **The hierarchy has supervisors without verification power.** Revision loops add hedging and 50% more tokens.
5. **Migration is complete-graph or too frequent.** Diversity collapses (CodeEvolve; Skolicki & De Jong).
6. **Comparisons aren't compute-matched.** Single-agent baselines with the same tokens (and OneFlow-style single-LLM execution) often erase the gains.
7. **Models are below a capability threshold.** Self-organization fails and rigid roles win.

### (c) Open problems a swarm Refactory could credibly attack

1. **Verifiers for the non-code phases.** Research, strategy and design lack cheap checkers, which is exactly where swarms fail. Candidates: co-evolving a *verifier swarm* (pairwise tournaments à la V1, distinguishing-test synthesis à la S\*/TEX, peer-review RMs à la AlphaResearch), executable proxies (prototype-then-test), and measuring selector precision as a first-class metric.
2. **Online effective-agent accounting.** Estimate N_eff / K\* / (c, β) from small pilots (N∈{2,3,5}) and size each phase's swarm adaptively. Stop adding agents once β≈0. Nobody has done this inside a full research→build→QA pipeline.
3. **Diversity for homogeneous swarms without changing models.** Does context-level diversity (island-specific system messages, different inspiration sets and archive slices, persona and tool variation, novelty rejection) escape the β≈0 ceiling, or is cross-family heterogeneity required? This is open and measurable with K\*.
4. **Evolve coordination protocols, not specialist graphs.** Point Refactory's MAP-Elites outer loop at *swarm protocol* descriptors: migration interval and topology, fan-out, blackboard schema, where verification sits, and hierarchy depth. Select by **clade metaproductivity** (HGM) and evolve at the **group level with shared experience** (GEA). Seed with the mined priors (SharedMemory > debate; no star-first fan-out; prompts before topology).
5. **Adaptive two-level control.** A global archive or world model plus local islands that each run a full Refactory pipeline. Migrate *artifacts plus lessons* (GEA pools), and replace fixed reset schedules with momentum-triggered backtrack/import (PACEvolve) and bandit compute allocation across islands (AdaEvolve). Open question: the best migration interval when "generations" are hour-long build/QA cycles.
6. **Shared-codebase coordination at swarm scale.** Combine stigmergic lock files with up-front scope partitioning (NP-Bench), oracle-driven task decomposition (the GCC trick), and semantic-interference detection ("Passes Alone, Fails Together"). Measure clean-integration rate vs agent count; CooperBench shows a negative slope that needs reversing.
7. **Containing error cascades and assigning credit.** Who&When locates the decisive step only 14.2% of the time. Genealogy-graph governance (Spark to Fire) is promising. An archive with lineage tracking (DGM/GEA-style) gives a swarm natural provenance for attribution.
8. **Context-locality markets for homogeneous agents.** Allocate tasks by bids based on loaded context, files touched and readiness, with calibrated self-estimates and reputation. This is untested, and is the natural way to make market mechanisms meaningful without heterogeneous skills.
9. **Compute-matched evaluation discipline.** Every swarm result should be reported against (i) a single agent at equal tokens, (ii) best-of-N with the same verifier, and (iii) single-LLM execution of the same workflow (OneFlow). This is easy to adopt and would make swarm Refactory's claims credible where much of the literature is not.
10. **Open-endedness without rabbit holes.** Combine QD/novelty (QDAIF/OMNI-style interestingness judges) with a world model that tracks relevance to the objective, to address Kosmos's documented failure.

---

## Sources

### Thread 1: Evolutionary / population search
- FunSearch (Nature 2023): https://www.nature.com/articles/s41586-023-06924-6 ; code config: https://github.com/google-deepmind/funsearch/blob/main/implementation/config.py ; database/islands: https://github.com/google-deepmind/funsearch/blob/main/implementation/programs_database.py
- AlphaEvolve: https://arxiv.org/abs/2506.13131
- Georgiev, Gómez-Serrano, Tao, Wagner, "Mathematical exploration and discovery at scale": https://arxiv.org/abs/2511.02864
- OpenEvolve: https://github.com/algorithmicsuperintelligence/openevolve (configs/default_config.yaml)
- ShinkaEvolve: https://arxiv.org/abs/2509.19349 ; https://sakana.ai/shinka-evolve/
- CodeEvolve: https://arxiv.org/abs/2510.14150 (HTML v6: https://arxiv.org/html/2510.14150v6)
- PACEvolve: https://arxiv.org/abs/2601.10657
- AdaEvolve: https://arxiv.org/abs/2602.20133
- LEVI: https://arxiv.org/abs/2605.09764
- SeaEvo: https://arxiv.org/abs/2604.24372 ; DeltaEvolve: https://arxiv.org/abs/2602.02919
- AlphaResearch: https://arxiv.org/abs/2511.08522
- Darwin Gödel Machine: https://arxiv.org/abs/2505.22954 ; https://sakana.ai/dgm/
- Huxley-Gödel Machine: https://arxiv.org/abs/2510.21614
- Group-Evolving Agents: https://arxiv.org/abs/2602.04837
- Hyperagents (DGM-H): https://arxiv.org/abs/2603.19461
- GEPA: https://arxiv.org/abs/2507.19457
- QDAIF: https://arxiv.org/abs/2310.13032
- Kosmos: https://arxiv.org/abs/2511.02824

### Thread 2: Automated MAS design
- ADAS: https://arxiv.org/abs/2408.08435
- AFlow: https://arxiv.org/abs/2410.10762
- MaAS: https://arxiv.org/abs/2502.04180
- EvoAgent: https://arxiv.org/abs/2406.14228
- MASS: https://arxiv.org/abs/2502.02533
- SwarmAgentic: https://arxiv.org/abs/2506.15672
- AgentNet: https://arxiv.org/abs/2504.00587
- MAS-Orchestra: https://arxiv.org/abs/2601.14652
- Rethinking the Value of Multi-Agent Workflow (OneFlow): https://arxiv.org/abs/2601.12307
- Mining the Design Space of Multi-Agent Workflows: https://arxiv.org/abs/2610.31709
- ReMAS: https://arxiv.org/abs/2612.03298
- FlowMAS: https://arxiv.org/abs/2609.37151

### Thread 3: Scaling agent counts
- More Agents Is All You Need: https://arxiv.org/abs/2402.05120
- Large Language Monkeys: https://arxiv.org/abs/2407.21787
- MacNet: https://arxiv.org/abs/2406.07155
- Mixture-of-Agents: https://arxiv.org/abs/2406.04692
- Self-MoA: https://arxiv.org/abs/2502.00674
- Debate or Vote: https://arxiv.org/abs/2508.17536
- Stop Overvaluing Multi-Agent Debate: https://arxiv.org/abs/2502.08788
- Consensus Without Verification: https://arxiv.org/abs/2612.20577
- Ringelmann Effect scaling law: https://arxiv.org/abs/2606.02646
- Agent scaling via diversity: https://arxiv.org/abs/2602.03794
- SIMAS: https://arxiv.org/abs/2606.00655
- Drop the Hierarchy and Roles: https://arxiv.org/abs/2603.28990
- Multi-Agent Teams Hold Experts Back: https://arxiv.org/abs/2602.01011
- Project Sid: https://arxiv.org/abs/2411.00114
- AgentSociety: https://arxiv.org/abs/2502.08691
- SwarmWorld: https://arxiv.org/abs/2608.26081
- Anthropic, Building a C compiler with parallel Claudes: https://www.anthropic.com/engineering/building-c-compiler
- CooperBench: https://arxiv.org/abs/2601.13295 ; https://cooperbench.com/blog/curse-of-coordination
- Google, Towards a science of scaling agent systems (one-line, covered elsewhere): https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/

### Thread 4: Failure
- MAST: https://arxiv.org/abs/2503.13657
- Who&When: https://arxiv.org/abs/2505.00212
- Cognition, Don't Build Multi-Agents: https://cognition.com/blog/dont-build-multi-agents
- Tran & Kiela, Single-agent vs MAS at equal thinking tokens: https://arxiv.org/abs/2604.02460
- Rethinking the Bounds of LLM Reasoning: https://arxiv.org/abs/2402.18272
- Correlated Errors in LLMs: https://arxiv.org/abs/2506.07962
- Great Models Think Alike: https://arxiv.org/abs/2502.04313
- From Spark to Fire (error cascades): https://arxiv.org/abs/2603.04474
- Hallucination Cascade: https://arxiv.org/abs/2606.07937
- REPA, error propagation benchmark: https://arxiv.org/abs/2611.31063
- Inverse-Wisdom Law: https://arxiv.org/abs/2604.27274
- Bystander Effect in Multi-Agent Reasoning: https://arxiv.org/abs/2605.10698
- Loop-Back Authority (flat vs hierarchical): https://arxiv.org/abs/2609.14767
- OrgAgent: https://arxiv.org/abs/2604.01020
- AI agent PR merge conflicts: https://arxiv.org/abs/2607.04697
- Passes Alone, Fails Together: https://arxiv.org/abs/2609.25396

### Thread 5: Coordination
- bMAS (blackboard): https://arxiv.org/abs/2507.01701
- Blackboard for data-science discovery: https://arxiv.org/abs/2510.01285
- Pressure-field stigmergy: https://arxiv.org/abs/2601.08129
- AgentLance, Markets Not Planners: https://arxiv.org/abs/2608.23867
- Decentralized LLM Workflows via Sequential Auctions: https://arxiv.org/abs/2610.22201
- Agora: https://arxiv.org/abs/2607.09600
- MarketBench: https://arxiv.org/abs/2604.23897
- Gossip vision: https://arxiv.org/abs/2508.01531 ; gossip consensus: https://arxiv.org/abs/2508.18292 ; gossip substrate: https://arxiv.org/abs/2512.03285 ; gossip reputation: https://arxiv.org/abs/2602.07777
- NP-Bench (scheduling planner): https://arxiv.org/abs/2610.07261
- Self-Organized Agents: https://arxiv.org/abs/2404.02183
- Skolicki & De Jong, migration sizes/intervals (GECCO 2005): https://dl.acm.org/doi/10.1145/1068009.1068219
- Lässig & Sudholt, benefit of migration (GECCO 2010): https://dl.acm.org/doi/10.1145/1830483.1830687 ; design & analysis of migration (Soft Computing 2013): https://link.springer.com/article/10.1007/s00500-013-0991-0
- Kennedy & Mendes, population structure & PSO (CEC 2002): https://ieeexplore.ieee.org/document/1004493/
- MAP-Elites (Mouret & Clune 2015): https://arxiv.org/abs/1504.04909

### Thread 6: Verification-centric scaling
- AlphaCode: https://arxiv.org/abs/2203.07814
- CodeMonkeys: https://arxiv.org/abs/2501.14723
- S\*: https://arxiv.org/abs/2502.14382
- Inference Scaling fLaws: https://arxiv.org/abs/2411.17501
- General AgentBench: https://arxiv.org/abs/2602.18998
- V1 (pairwise self-verification): https://arxiv.org/abs/2603.04304
- TEX: https://arxiv.org/abs/2610.27290
- R2E-Gym: https://arxiv.org/abs/2504.07164
