#!/usr/bin/env python3
"""Run all 60 tickets through the shared-memory loop and write metrics + traces."""
import argparse, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agents import Intake, Solver, MemoryAgent
from meko_client import LocalMeko, MekoClient

ROOT = pathlib.Path(__file__).resolve().parent.parent

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["local", "meko"], default="local")
    args = ap.parse_args()

    meko = LocalMeko() if args.mode == "local" else MekoClient()
    intake, solver, memory_agent = Intake(), Solver(), MemoryAgent(meko)

    tickets = json.loads((ROOT / "data/tickets.json").read_text())
    results, traces = [], []
    for t in tickets:
        issue = intake.classify(t)
        outcome = memory_agent.try_memory(t)
        if outcome is None:
            outcome = solver.solve(t)
            meko.save_memory(issue, {"fix": outcome["fix"], "source_ticket": t["id"]})
        meko.save_conversation(t)
        trace = {"ticket": t["id"], "issue_type": issue, "source": outcome["source"],
                 "why": f"Fix reused/solved for issue '{issue}' via {outcome['source']}", "steps": outcome["steps"]}
        meko.save_trace(trace); traces.append(trace)
        meko.save_session_memory(t, outcome)
        if outcome["source"] == "scratch":
            # QA: the fix is saved — re-run the same search to confirm the
            # shared context now answers it (Meko's add-context loop).
            memory_agent.confirm_fix(t)
        results.append({**trace, "tokens": outcome["tokens"], "is_repeat": t["is_repeat"]})

    first = [r for r in results if not r["is_repeat"]]
    repeat = [r for r in results if r["is_repeat"]]
    def avg(rows, k): return round(sum(r[k] for r in rows) / len(rows), 1) if rows else 0
    metrics = {
        "tickets": len(results),
        "first_occurrence_avg_steps": avg(first, "steps"), "repeat_avg_steps": avg(repeat, "steps"),
        "first_occurrence_avg_tokens": avg(first, "tokens"), "repeat_avg_tokens": avg(repeat, "tokens"),
        "resolved_from_memory": sum(1 for r in results if r["source"].startswith("memory")),
        "context_search_calls": memory_agent.context_search_calls,
        "resolved_via_context_search": memory_agent.resolved_via_context_search,
        "resolved_via_memory_fallback": memory_agent.resolved_via_memory_fallback,
        "confirmation_searches": memory_agent.confirmation_searches,
        "confirmation_fix_found": memory_agent.confirmation_fix_found,
        "quarantined_fixes": len(getattr(meko, "quarantine", [])),
    }
    if args.mode == "meko":
        # Read back Meko's Self-learning quality with this run's searches
        # in the window, so the run records the score it produced.
        try:
            status = meko.selflearning_status()
            if status and isinstance(status.get("quality"), dict):
                metrics["selflearning_quality_pct"] = status["quality"].get("pct")
                metrics["selflearning_window_searches"] = status["quality"].get("searches")
                metrics["selflearning_window_high"] = status["quality"].get("high")
        except Exception as exc:  # a failed read-back must not fail the run
            print(f"selflearning_status read-back failed: {exc}", file=sys.stderr)
    (ROOT / "results/metrics.json").write_text(json.dumps(metrics, indent=2))
    (ROOT / "results/traces.json").write_text(json.dumps(traces, indent=2))
    print(json.dumps(metrics, indent=2))

if __name__ == "__main__":
    main()
