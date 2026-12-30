# Project status (updated 2026-12-29)

**Latest release: v0.2.1** (2026-12-29). It adds the cross-study synthesis and tidies the docs.

v0.2.0 added Study 2, Linux isolation for candidate code, the grader-hardening kit
(`swarm.problems.kit`), the screened benchmarks, and a default team size of 4.

**Current assessment:** RESULTS.md, top section ("Synthesis: what all the studies show"). In
short:
- **Supported:**
  - A team finishes 3–5× sooner at equal dollars.
  - Iterating on shared work beats independent attempts (`best-of-n`).
  - The loop runs with Haiku, Sonnet and Opus under a hard dollar cap.
- **Team vs single quality:**
  - Study 2 (pre-registered, Sonnet, 5 problems, 140 runs) found no difference: D = +0.10 sd for
    the team, 95% interval −0.26 to +0.44.
  - The exploratory rounds disagree by problem. The team was clearly ahead on C2 with Opus and
    with Haiku, and clearly behind on equation discovery with Haiku.
- **No difference detected:** layout (three rounds), and adaptive stage allocation (three tests).
  The adaptive policy's ratings barely varied by problem, so it has not had a real test.

**Nothing is running.** Total model spend across all studies ≈ $1,650 at list prices; Study 2,
including its pilot and screen, cost $502.76.

**Next (options, none started):**
1. **Depth:** team vs single at a larger budget on problems where single plateaus, pre-registered.
   This tests the C2 pattern, where single plateaued after about $6 of $25.
2. **Software tasks with hidden tests.** This is Refactory's own target, and the place where
   research, strategy and review should matter. Needs multi-turn build assembly for large
   programs (CommonMark builds hit the output limit).
3. **Adaptive allocation, retried properly:** first confirm its ratings differ between problems,
   then compare it with `rules`.

**History.** Earlier rounds (night 1, iterations 2–3, the all-configurations test, the adaptive
check, Study 1) are written up in `RESULTS.md`, newest first. The day-by-day working log that used
to live here is in the git history of this file.
