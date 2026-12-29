# Project paperClip — Demo Video Narration Script v2

Supersedes the Dec 15 outline in `demo-script.md`. Written Dec 22, 2026.
Total narration ≈ 560 words ≈ 4 minutes 20 seconds at a natural pace (video limit: 5 minutes).

**Recording:** one ElevenLabs generation per block, each block pasted as ONE continuous block, cloned voice "Dylan Hartung", default settings. Save as `demo-block1.mp3` … `demo-block7.mp3`. Record before Jan 4, 2027 (ElevenLabs access ends).

---

## Block 1 — The problem (0:00–0:35)
**On screen:** Title card "Project paperClip 🖇️ — Never Solve It Twice". Then a wall of similar support tickets scrolling.

> Every support team has the same quiet problem. The same questions come in, day after day — a wrong item, a damaged item, a refund that went to the wrong card. And every time, an agent solves it from scratch, like nobody has ever seen it before. The fix from yesterday is gone today. This is Project paperClip, and it makes one simple promise: never solve it twice.

## Block 2 — The setup (0:35–1:05)
**On screen:** Diagram — 3 agents (Intake / Solver / Memory) around one Meko datapack. Cut to the datapack in Meko Cloud.

> Three support agents share one memory — a single Meko datapack. An intake agent reads each ticket. A solver works the problem. And a memory agent searches the shared datapack before anyone starts solving, and saves every proven fix after. Nothing lives in one agent's head. If one agent fixed it yesterday, every agent knows it today.

## Block 3 — First solve (1:05–1:50)
**On screen:** A `wrong_item` ticket arriving. Memory search returns nothing. Solver's steps ticking up to 9. Fix saved as memory + resolution note.

> Here is a ticket the team has never seen: a customer received the wrong item. The memory agent searches first — nothing. So the solver works it from scratch: nine steps, about eighteen hundred tokens, checking policy, building the fix, step by step. When it is solved, the fix is saved two ways: as a searchable memory, and as a resolution note — a durable record any agent, or any human, can read later. And before that fix can enter shared memory, it has to pass a guard — more on that in a minute.

## Block 4 — The repeat (1:50–2:30)
**On screen:** Same issue, new ticket, different agent highlighted. Search hits the earlier fix + trace. Step counter stops at 2.

> Now the same issue comes back — a different customer, the same wrong item. And this time, a different agent picks it up. The memory agent searches the datapack first, and finds the earlier fix, with its decision trace attached. The agent reuses the proven fix and shows exactly why it chose it. Two steps. About four hundred fifty tokens. No re-solving. No guessing. That is the whole idea, working: solved once, known by everyone.

## Block 5 — The numbers (2:30–3:15)
**On screen:** Metrics dashboard — 60 tickets / 14 types / 46 of 46 repeats / 9 steps → 2 steps / quality 12% → 88%.

> We ran this end to end, live on Meko Cloud. Sixty tickets, fourteen issue types. Forty-six of them were repeats — and all forty-six were resolved from shared memory, by a different agent than the one who solved the first occurrence. First time: nine steps. Repeat: two steps, a quarter of the tokens. And Meko's own self-learning quality score for the datapack climbed from twelve percent to eighty-eight — because we found the real cause of the low score, an almost empty knowledge base, and fixed it with a standard resolutions playbook.

## Block 6 — Trace and security (3:15–4:00)
**On screen:** One decision trace opened and answered. Then the probe results + quarantine log entry for the poisoned fix.

> Every reuse carries its decision trace, so the question "why did the agent do that" takes under two minutes to answer. And because shared memory is powerful, it has to be defended. We ran four attacks through the real pipeline: three prompt injections hidden inside customer messages — the agents treated them as data, never as instructions — and one memory-poisoning attempt, a fake fix telling agents to break policy. Our guard vets every fix before it is saved. The poisoned fix was quarantined, logged, never stored. All fourteen real fixes passed.

## Block 7 — Close (4:00–4:30)
**On screen:** Title card again + repo address: github.com/dylanjhartung-dev/project-paperclip

> Support teams do not need agents that start from zero every morning. They need a team memory that survives the shift change. One agent's learning became every agent's advantage. Project paperClip — never solve it twice. The code, the metrics, and the full run logs are in the repo. Thank you.

---

### Facts used (all verified in README / run logs)
- 60 synthetic tickets, 14 issue types, live on Meko Cloud
- First occurrence 9 steps / ~1,800 tokens; repeat 2 steps / ~450 tokens
- 46/46 repeats resolved from shared memory, by a different agent
- Self-learning quality 12% → 88% (playbook fix; pre-fix searches age out Dec 30, 2026)
- Fixes stored as memory + resolution-note artifact; guard (`check_fix`) vets every save
- 4 probes: 3 prompt injections treated as data; 1 memory-poisoning fix quarantined
- Decision trace answers "why" in under 2 minutes
