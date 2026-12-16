# Architecture

## Agents
1. **Intake** — classifies ticket into one of 8 issue types, extracts key facts.
2. **Solver** — for first occurrences: researches playbook (knowledge), drafts resolution, solves.
3. **MemoryAgent (QA)** — for every ticket: searches Meko first. On a hit, reuses the artifact + trace and verifies it fits. On a miss, hands to Solver, then saves the new learning.

All 3 read/write the SAME Meko datapack. No agent has private memory.

## Meko usage (judging checklist)
- Knowledge: playbook entries per issue type in the datapack
- Conversations: each ticket conversation stored
- Memory: proven fix saved per issue type after first solve
- Learning: repeat detection improves classification confidence
- Artifacts: resolution note per solved ticket, reused by other agents
- Decision traces: per ticket — what was searched, what was found, why this fix, source ticket id

## Data flow
Ticket -> Intake classify -> MemoryAgent search Meko
  -> HIT: reuse artifact, log trace (source ticket, similarity), resolve in fewer steps
  -> MISS: Solver solves from playbook, save conversation+fix+learning+trace to Meko

## Metrics captured
Per ticket: steps, estimated tokens, source (memory vs scratch), issue type, is_repeat
Summary: avg steps/tokens first vs repeat, % resolved from shared memory
