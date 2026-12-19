# Project paperClip 🖇️ — ContextCon: Never Solve It Twice — Build Plan

Owner: Dylan Hartung (solo, team of 1-4 allowed)
Hackathon: ContextCon: Remember Everything (HackerEarth / YugabyteDB)
Theme: 2 — Never Solve It Twice (Agentic Support)
Submission due: Jan 17, 2027
Judging: Jan 18-24, 2027 | Winners: Feb 2027

## One-line pitch
If one support agent fixed it yesterday, every agent knows it today — 3 agents share one Meko datapack, learn from each solved ticket, and resolve repeats faster with a full decision trace.

## Judging map (how we score)
- Use of Meko 30%: Use ALL parts — knowledge, conversations, memory, learning, artifacts, decision traces. One shared datapack for all 3 agents.
- Impact & usefulness 25%: Real service-desk problem Dylan knows from Williams Sonoma support + WrenchWrite dealership service. Measured time/token savings on repeat tickets.
- Technical execution 20%: Working demo, clean code, public GitHub repo, setup instructions.
- Innovation 15%: Cross-agent learning loop + trace-first resolution (borrow auditability from Theme 7, token measurement from Theme 8, stay in Theme 2).
- Presentation 10%: <5 min demo video showing the before/after moment, clear README + architecture doc.

## The killer demo moment
Ticket A (first occurrence): Agent Solver researches from scratch, solves in many steps, saves fix + trace to Meko.
Ticket B (repeat, different agent): Agent QA/Intake searches Meko first, pulls Solver's fix + trace, solves in 2 steps.
Dashboard shows: steps down, tokens down, time down, same correct resolution.

## Scope (locked, do not widen)
- 3 agents: Intake (classify), Solver (research + solve), MemoryAgent/QA (search-first on repeats, verify trace)
- 1 Meko datapack (already created in Meko Cloud, FREE tier, signed in as dylanjhartung@icloud.com)
- 60 synthetic tickets, 14 issue types, 46 repeats (77%) — see data/tickets.json (grew from 35 tickets / 8 types on Dec 16, 2026)
- Local fallback mode when no Meko API key: in-memory store mimics Meko calls so demo/code runs anywhere; Meko mode uses MEKO_API_KEY from env (never committed)

## Timeline
- Dec 16-22, 2026: Datapack structure, tickets, agent loop working end-to-end (local fallback first, then Meko)
- Dec 23 - Jan 5, 2027: Run all 35 tickets, capture learning, traces, metrics to results/
- Jan 6-12: Demo polish, README, architecture doc, public GitHub repo
- Jan 13-16: Record <5 min demo video, presentation, submit EARLY (not Jan 17)

## Submission checklist
See docs/submission-checklist.md

## Status
- [x] Joined ContextCon (Dec 15, 2026)
- [x] Signed in to Meko Cloud — FREE tier, workspace ready, 1 default datapack created
- [x] Theme locked: 2
- [x] Plan + scaffold built (Dec 15, 2026)
- [x] Meko API key created (Dec 16, 2026, named paperClip; stored in project .env, gitignored)
- [x] Session memories wired (Dec 16, 2026): each ticket now also saves a session memory (MekoClient.save_session_memory — explicit memory_add with a readable PAPERCLIP_SESSION_V1 summary scoped to the ticket's conversation session, plus a session-record turn on the conversation). Verified live Dec 16, 2026 with a 6-ticket run (tickets 1-5 + repeat 9): read-back via memory_get_all showed 6/6 session memories in the datapack's Memories list (the Memory Summary view, previously 0), alongside the 5 fix memories; ticket 9 still resolved from memory in 2 steps, and local-mode metrics are unchanged. Note: Meko's server-side extraction from conversation turns never fired for this account (memories_added = 0 on all 42 conversations, incl. a fact-rich test turn) — the explicit memory_add is the mechanism that populates the view. Side finding: Dylan promoted the Dec 16 run's 9 fix learnings to the knowledge base himself (Dec 16, 14:11 UTC), so they now live in KB/collective memory rather than the private memory list.
- [ ] GitHub repo created / pushed
- [x] Full 35-ticket run with metrics (Dec 16, 2026 — ran live against Meko Cloud via MCP: 27/27 repeats resolved from shared memory; first occurrence 9 steps/1800 tokens vs repeat 2 steps/450 tokens; see results/metrics.json)
- [x] Ticket set grown + full live run (Dec 16, 2026): data/tickets.json expanded 35 → 60 tickets (ids 36-60 appended, 1-35 unchanged) and 8 → 14 issue types — new types: address_change, exchange_size_color, gift_card_balance, price_match, warranty_question, loyalty_points (1 first + 2 repeats each), plus 7 extra repeats of original types; 14 firsts / 46 repeats total. Local run sane, then full set ran live against Meko Cloud (run_id run-20261216T142348Z-60grow): all 46/46 repeats resolved from shared memory; first occurrence 9 steps/1800 tokens vs repeat 2 steps/450 tokens (see results/metrics.json). Meko read-back after the run: conversations 42 → 102 (+60), unpromoted memories 11 → 85 (fix 5 → 19, session 6 → 66), promoted learnings in KB/collective unchanged at 9.
- [x] context_search wired search-first (Dec 16, 2026): the MemoryAgent now calls Meko's context_search FIRST for every ticket, with a natural agent-style question per issue type ("How do we handle a ticket where …? What is the standard fix or resolution…?", prompt = the customer message), and genuinely resolves from a returned fix when the search surfaces this run's fix for the same issue type (structured fix payload in the memory/KB buckets, or a conversation hit from one of this run's own conversations carrying the fix text); otherwise it falls back to the direct memory_search used before. Local mode simulates context_search over the local store. Findings: context_search's memory and KB buckets returned nothing for our fix memories in testing (mem0 retrieval doesn't surface them; the 9 promoted fixes aren't retrievable there either) — the conversation bucket is what actually returns fixes, with natural full-sentence queries (short/keyword queries fall under the conversation distance gate). Also added a bounded retry on MCP HTTP 502/503/504 after a gateway blip killed a first live attempt at ticket 56/60. Verified: local run unchanged (60 tickets, 46/46 from memory, 9/1800 vs 2/450); full live run (run_id suffix -ctxsearch) completed with identical headline metrics — 60 context_search calls, repeats split 22 resolved via context_search hit / 24 via memory fallback (fallback covers repeats whose first-occurrence conversation wasn't indexed yet). Meko read-back via selflearning_status: datapack searches in the 7-day window 13 → 130 (completed run's 60 + the crashed attempt's ~55 + probes), the "Run your first searches from an agent" to-do now reads done, and the query log's newest rows are the run's natural queries (banded mid/high). Caveat: Meko bands many run searches as partial/low matches (searches made before a fix exists), so the dashboard's quality % dropped to 12% with a large "add context" to-do — the searches register; the quality score is a separate, stricter measure.
- [x] Self-learning quality fixed (Dec 16, 2026): read-backs (selflearning_status / selflearning_query_log) showed the 12% was NOT mainly "searches fired before a fix exists." Of 130 window searches, 109 were mid-band `partial_match` whose weak source was the **knowledge base**: it held no document a search could keep (one full log row: KB raw_count 17, kept_count 0, best_score null; band follows best score — high ≈ ≥0.75 — and conversation hits topped out ~0.74). Fix, following Meko's own `add_context` prescription: (1) **Playbook in the KB** — docs/support-playbook.md, the desk's standard-resolutions playbook (per issue type: situation, the agent's search question, the standard fix), generated from data/tickets.json by src/upload_playbook.py and uploaded via knowledgebase_upload_document. Verified before the run with selflearning_verify replays of the three searches Meko flagged: wrong_item mid 0.7423 → high 0.8101, delivery_delay mid 0.7044 → high 0.8184, damaged_item → high 0.8250 — top hit the matching playbook section each time. The playbook is background SOP only: resolution still requires this run's FIX payload / same-run conversation, so the demo measurement is untouched. (2) **Post-fix confirmation searches** — MemoryAgent.confirm_fix re-runs the same search-first question after a first occurrence's fix, conversation and session record are saved (14/run, counted separately in metrics, never affects resolution): the add-context → re-run loop as a QA step. Full live run (run suffix -qualityfix): headline metrics unchanged (60 tickets, 46/46 repeats from memory, 9 steps/1800 tokens vs 2/450); repeats resolved via context_search rose 22 → 35 (memory fallback 24 → 11); confirmations surfaced the just-saved fix 14/14. **Quality: 12% → 43%** read back by the run itself (203 window searches, 88 high) and **44%** on an independent read-back minutes later (204 searches, 89 high) — all 74 of the run's searches banded high; the remaining mid/low rows are the 115 pre-fix searches still inside the 14-day window, which age out by Dec 30, 2026. The `add_content` setup to-do flipped to done; `add_context` recoverable points dropped 87 → 56 via the verified replays.
- [x] Health check + quality push (Dec 17, 2026): three full live runs verified end-to-end (each 60 tickets, 46/46 repeats from shared memory, 9/1800 vs 2/450). Playbook enriched to v2 (all phrasings + handling detail per type, 20 KB, indexed; verify replays: missing_items 0.8033→0.8185, wrong_item 0.8101→0.8164). Self-learning quality 44% → 73% (310 high / 425 window searches); every post-playbook search ever logged bands high — the only non-high rows left are the 115 pre-fix Dec 16 searches, which age out Dec 30, 2026, after which the score converges to ~100% on its own (Meko reports potential 100%). NEW FINDING: the context_search strict same-run hit path is crowded out at the current corpus size (conversation bucket caps at 19 near-identical hits; same-run conversations no longer surface — split decayed 33→25→7→0 across the night's runs; the memory_search fallback resolved all repeats regardless). Fix options in results/run-log-2026-12-17.md — Dylan's call, not yet applied. Full log: results/run-log-2026-12-17.md.
- [ ] Demo video + presentation
- [ ] Submitted on HackerEarth
