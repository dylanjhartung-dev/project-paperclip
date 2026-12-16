# Project paperClip 🖇️ — Never Solve It Twice

ContextCon: Remember Everything — Theme 2 (Agentic Support)

If one agent fixed it yesterday, every agent knows it today.

Three support agents share one Meko datapack. When the first agent solves a ticket, Meko stores the conversation, the fix (artifact), the learning, and a decision trace. When a repeat ticket arrives, a *different* agent searches Meko first, reuses the proven fix, and shows exactly why it chose it.

## What it demonstrates
- Shared memory across agents (not per-agent silos)
- Self-learning loop: solve once -> learn -> reuse
- Decision traces: answer "why did the agent do that?" in under 2 minutes
- Measured impact: steps, tokens, and time on first occurrence vs. repeat

## Quick start (local fallback, no key needed)
```bash
python3 src/run_demo.py --mode local
# outputs results/metrics.json and results/traces.json
```

## Meko mode
1. In Meko Cloud (cloud.mekodata.ai) go to Settings > API Keys and create a key.
2. Copy .env.example to .env and set MEKO_API_KEY there. Never commit .env.
3. Run:
```bash
python3 src/run_demo.py --mode meko
```

## Layout
- `data/tickets.json` — 35 synthetic tickets, 8 issue types, repeats marked
- `src/agents.py` — Intake / Solver / MemoryAgent
- `src/meko_client.py` — thin Meko client with local fallback
- `src/run_demo.py` — runs all tickets, writes metrics + traces
- `docs/` — architecture, demo script, submission checklist

## Issue types
wrong_item, damaged_item, delivery_delay, refund_tender, password_access, missing_items, cancel_order, stock_question
