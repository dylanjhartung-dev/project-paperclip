# Strict context_search path — decision note, Dec 20, 2026

## Background
The Dec 17 health check (results/run-log-2026-12-17.md) found the strict
`context_search` path decaying: as the datapack filled with near-identical
conversations from successive runs, the conversation bucket returned a fixed
kept set, and this run's own conversations stopped making it. Resolutions via
context_search fell 33 → 25 → 7 → 0 across Dec 17's runs, and hit **0 again in
Dec 19 runs 5–6** (with confirmation searches also finding the fix 0/14). The
`memory_search` fallback carried all 46 repeats throughout — still 46/46,
still 2 steps — so search *quality* was never affected; only the split of
which retrieval path resolved a repeat moved.

Three options were documented Dec 17 (Dylan's call):
1. Accept a conversation hit from any run when its content contains the exact
   fix text saved for that issue type; label the trace by conversation.
2. Prune old demo conversations from the datapack before a demo run.
3. Leave as-is; present the fallback as part of the design.

## New evidence — Dec 20, 2026 live run
One live run (results/metrics-2026-12-20-run1.json), **no code changed**:
- Quality 87% → **88%** (841 high / 956 in window)
- Resolved from memory: **46/46**
- Resolved via context_search (strict path): **34** — vs 0 in Dec 19 runs 5–6
- Resolved via memory fallback: 12
- Confirmation searches: **14/14 found the fix** — vs 0/14 in Dec 19 runs 5–6
- Quarantined fixes: 0

## Decision: no code change
The strict path recovered on its own. The decay and the recovery both track
Meko's rolling window / index state, not anything in this codebase — the
identical code produced 0 strict hits on Dec 19 and 34 on Dec 20. Changing
the retrieval rule now (option 1) would add cross-run acceptance logic to fix
a condition that is not currently present, and would weaken the clean-slate
guarantee the strict rule exists to provide (a repeat only counts as
search-resolved when *this* run's shared context genuinely surfaces it).

**Option 3 stands, with option 1 documented and ready** if the strict path
decays again during the demo window and stays decayed. The fallback is a
genuine second retrieval path over the same shared datapack, not a crutch:
on its worst day it still resolved 46/46 repeats in 2 steps.
