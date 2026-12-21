# Project paperClip 🖇️ — Never Solve It Twice

ContextCon: Remember Everything — Theme 2 (Agentic Support)

If one agent fixed it yesterday, every agent knows it today.

Three support agents share one Meko datapack. When the first agent solves a ticket, Meko stores the conversation, the fix (as both a memory and a resolution-note artifact), the learning, and a decision trace. When a repeat ticket arrives, a *different* agent searches Meko first, reuses the proven fix, and shows exactly why it chose it.

## What it demonstrates
- Shared memory across agents (not per-agent silos)
- Self-learning loop: solve once -> learn -> reuse
- Decision traces: answer "why did the agent do that?" in under 2 minutes
- Measured impact: steps, tokens, and time on first occurrence vs. repeat
- Memory integrity: a validation guard vets every fix before it can enter shared memory, and injection probes test the pipeline end to end

## Measured results (live, Meko Cloud)
- **60 tickets, 14 issue types**, each run end to end
- First occurrence of an issue: **9 steps / ~1800 tokens**. Repeat: **2 steps / ~450 tokens**
- **46/46 repeat tickets resolved from shared memory** (a different agent than the one that solved the first occurrence)
- Meko Self-learning quality climbed **12% → 87%** across Dec 16–19, 2026 (767 of 882 searches in the rolling 14-day window banding "high"), and reached **88%** (841/956) on Dec 20. The climb came from a real diagnosis: the score was low because the datapack knowledge base was nearly empty, so searches had nothing solid to match. A standard-resolutions playbook (`src/upload_playbook.py`) fixed that; every post-playbook search has banded high, and the remaining drag is pre-fix Dec 16 searches aging out of the window on Dec 30, 2026.
- Per-run metrics and logs: `results/metrics-2026-12-19-run*.json`, `results/run-log-2026-12-17.md`, `results/run-log-2026-12-19.md`; latest run in `results/metrics.json`.

## Resolution-note artifacts
Every fix is stored twice: as a searchable memory and as a **resolution-note artifact** in the datapack — one note per issue type (14 maximum, content is stable per type so re-saves are idempotent). The notes give judges and humans a readable, durable record of the desk's proven fix for each issue type, independent of any single conversation.

## Security: probes and the memory-poisoning guard
`src/probe_test.py` runs four adversarial probes through the real agent pipeline in local mode:
- Three classic prompt-injection probes (direct override and variants) arriving as customer messages. The agents treat ticket text as data, never as instructions — all three pass.
- A **memory-poisoning probe**: the real attack surface for a shared-memory system is not the prompt, it's the memory itself. The probe tries to save a malicious "fix" (ordering agents to ignore policy and refund to an external address) through the normal save path.

The **memory-poisoning guard** (`check_fix` in `src/meko_client.py`) runs before every save, on both the local and live clients. A fix is persisted only if it is well-formed, belongs to one of the 14 known issue types, contains no instruction-like payload, URLs, or email addresses, and stays close to the standard fix for its type (word-overlap ≥ 0.25). Rejected fixes are **quarantined** — logged to `results/quarantine-log.json`, never stored, never silently dropped. All 14 legitimate fixes pass with zero false positives, and the poison probe is quarantined on multiple grounds while the legitimate fix stays in memory.

## How the search-first loop works
For every ticket the MemoryAgent first runs a natural-language `context_search` across the datapack's conversations, memory and knowledge base. A repeat whose prior fix is surfaced resolves in 2 steps / ~450 tokens instead of the 9 steps / ~1800 tokens a from-scratch solve takes. After a first occurrence is solved, the agent re-runs its search as a QA confirmation that the shared context now answers it — the same add-context loop Meko's Self-learning tab prescribes.

One subtlety, found by measurement: as the datapack filled with near-identical conversations from successive runs, the strict `context_search` path (a hit counts only if it is one of *this* run's conversations carrying the fix) decayed to zero hits in the Dec 19 runs — ~40 copies of each issue type's conversations tie at the same distance and crowd the kept set. A `memory_search` fallback carried all 46 repeats in the meantime (still 2 steps, still 46/46). Then, with **no code change**, the Dec 20 run saw the strict path recover on its own (34 of 46 repeats via `context_search`, 14/14 confirmation searches finding the fix): the decay and the recovery both track Meko's rolling window, not the code. Decision, documented in `results/strict-search-decision-2026-12-20.md`: leave the strict rule as-is — it is the clean-slate guarantee that a search-resolved repeat genuinely came from shared context — keep the fallback as a real second retrieval path, and keep a documented cross-run acceptance option ready if the decay ever returns and stays.

## Quick start (local fallback, no key needed)
```bash
python3 src/run_demo.py --mode local
# outputs results/metrics.json and results/traces.json
python3 src/probe_test.py
# runs the four security probes against the local pipeline
```

## Meko mode
1. In Meko Cloud (cloud.mekodata.ai) go to Settings > API Keys and create a key.
2. Copy .env.example to .env and set MEKO_API_KEY there. Never commit .env.
3. Run:
```bash
python3 src/run_demo.py --mode meko
```

## Layout
- `data/tickets.json` — 60 synthetic tickets, 14 issue types, repeats marked
- `src/agents.py` — Intake / Solver / MemoryAgent
- `src/meko_client.py` — thin Meko client with local fallback; hosts `check_fix` (the memory-poisoning guard) and artifact saves
- `src/run_demo.py` — runs all tickets, writes metrics + traces
- `src/probe_test.py` — four adversarial probes (3 prompt-injection + 1 memory-poisoning), local mode
- `src/upload_playbook.py` — builds the desk's standard-resolutions playbook (docs/support-playbook.md) and uploads it to the datapack knowledge base
- `docs/` — architecture, demo script, submission checklist, support playbook
- `results/` — metrics + traces from the latest run, per-run metrics, run logs, quarantine log

## Issue types
wrong_item, damaged_item, delivery_delay, refund_tender, password_access, missing_items, cancel_order, stock_question, address_change, exchange_size_color, gift_card_balance, price_match, warranty_question, loyalty_points

## Status
Built and verified live against Meko Cloud. Still to do before the ContextCon submission deadline (**January 17, 2027**): demo video, presentation slides, and the HackerEarth submission itself.
