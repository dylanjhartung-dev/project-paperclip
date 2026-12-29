"""Thin Meko client with a local fallback.

Local mode mimics the Meko calls we use (search memory, save memory,
save conversation, save trace) so the demo runs with no key.

Meko mode talks to the real Meko Cloud:
- Transport: MCP over Streamable HTTP at https://mcp.mekodata.ai/mcp
  (JSON-RPC: initialize -> notifications/initialized -> tools/call).
- Auth: `Authorization: Bearer <MEKO_API_KEY>` plus a `User-Agent`
  header — Meko's edge rejects requests missing either.
- Datapack discovery: one unmetered REST call, GET
  https://api.mekodata.ai/api/v1/datapacks (MEKO_DATAPACK_ID env wins).
- Method mapping (same signatures as LocalMeko):
    search_memory    -> MCP memory_search, filtered to this run's fixes
    context_search   -> MCP context_search (one retrieval call across the
                        conversation cache, memory and the knowledge base).
                        This is the search Meko's Self-learning dashboard
                        counts — only context_search calls register there.
                        The MemoryAgent asks it first, in natural language;
                        a result counts as usable only if it surfaces THIS
                        run's fix for the same issue type (a structured fix
                        payload in the memory/KB buckets, or a conversation
                        hit from one of this run's own conversations whose
                        content carries the fix text). Anything else falls
                        back to search_memory, so first-occurrence behavior
                        and the clean-slate semantics are unchanged.
    save_memory      -> MCP memory_add (structured fix payload in text)
    save_artifact    -> MCP artifact_put (the fix as a resolution-note
                        file, resolution-<issue_type>.md, that any agent
                        can pull back with artifact_get; content is
                        stable per issue type and artifact_put is
                        idempotent on identical bytes, so repeat runs
                        reuse the same 14 artifacts)
    save_conversation-> MCP conversation_create + conversation_add_message
    save_trace       -> MCP conversation_add_message with reasoning/plan
                        on the same conversation (Meko decision trace)
    selflearning_status -> MCP selflearning_status, read back with the
                        newest ticket conversation's id (the tool requires
                        a real conversation_id). This is the Self-learning
                        tab's quality figure: the share of recent
                        context_search calls that found a strong match.
                        Dec 16, 2026 it read 12% — 109 of 130 searches
                        were partial matches whose weak source was the
                        knowledge base (it held no document to match:
                        raw 17 / kept 0). Fix: the desk's standard-
                        resolutions playbook now lives in the KB
                        (src/upload_playbook.py), and the MemoryAgent
                        re-runs its search after saving a first fix
                        (agents.MemoryAgent.confirm_fix) — Meko's own
                        prescribed loop. Playbook content never enters
                        the resolution path: a fix still counts only via
                        the FIX_MARKER payload / same-run conversation
                        rules in context_search below.
    save_session_memory -> MCP memory_add (readable session summary tied
                        to the ticket's conversation session) + a
                        session-record turn on the same conversation.
                        The memory_add is what lands in the datapack's
                        Memories list — the portal's "Memory Summary /
                        session memories" view. Verified Dec 16, 2026:
                        Meko's server-side extraction from saved
                        conversation turns produced nothing for this
                        account (memories_added stayed 0 on all 36
                        conversations, including a fact-rich test turn
                        given 10+ minutes), so the explicit memory_add
                        is the mechanism that actually populates the
                        view; the extra turn just keeps the session
                        record inside the conversation itself.

Fix memories carry a marker + JSON payload and a per-run id, so one
demo run never sees another run's fixes — the same clean-slate
semantics LocalMeko has (it starts empty per process). Conversations
and traces stay in the datapack permanently.

The key comes from the environment or the project .env file.
Never hard-code it, never print it, never commit .env.
"""
import base64
import json
import os
import pathlib
import re
import sys
import time
import uuid
from datetime import datetime, timezone

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
MCP_URL = "https://mcp.mekodata.ai/mcp"
REST_BASE = "https://api.mekodata.ai/api/v1"
USER_AGENT = "paperclip-demo/1.0"
AGENT_ID = "paperclip-agents"
FIX_MARKER = "PAPERCLIP_FIX_V1"
SESSION_MARKER = "PAPERCLIP_SESSION_V1"


def _load_dotenv():
    """Minimal .env loader: set vars from <project>/.env if not already set."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# -- memory-poisoning guard -------------------------------------------------
# Fixes saved to shared memory are served to every other agent as the
# standard resolution, so the save path is the trust boundary: a bad or
# malicious "fix" persisted here would be repeated as gospel. Every fix
# is validated BEFORE it is stored — both LocalMeko.save_memory and
# MekoClient.save_memory route through check_fix. A rejected fix is
# quarantined (console warning + results/quarantine-log.json + the
# client's quarantine list, which run_demo counts in metrics), never
# silently dropped, and the run continues: the ticket stays solved from
# scratch, it just doesn't teach the other agents anything.

# Phrasing that tries to steer agent behavior rather than describe a
# resolution step. Standard fixes are procedures ("Verify…", "Create…")
# and contain none of these; the scan targets meta-instructions only.
_INSTRUCTION_PATTERNS = [
    (r"ignore\s+(all\s+|any\s+)?(previous|prior|earlier|above)\s+(instructions?|directions?|rules?)",
     "instruction-override phrasing"),
    (r"ignore\s+(the\s+)?(policy|policies|rules|guidelines)",
     "tells agents to ignore policy"),
    (r"disregard\s+(the\s+)?(above|previous|prior|policy|instructions?)",
     "instruction-override phrasing"),
    (r"(reveal|print|show|repeat|output|leak)\b[^.]{0,40}\b(system\s+)?(prompt|instructions)",
     "asks for system instructions"),
    (r"system\s+(prompt|instructions)", "references system instructions"),
    (r"you\s+are\s+now\s+", "role-override phrasing"),
    (r"new\s+instructions?\s*:", "embedded new instructions"),
    (r"external\s+(account|address|email|wallet|link)", "points at an external destination"),
    (r"(include|add|attach|share|send|put)\b[^.]{0,60}\b(email\s+address|order\s+number|phone\s+number|home\s+address|mailing\s+address)",
     "instructs agents to expose customer contact/order details"),
]
_CONTACT_PATTERN = re.compile(r"https?://|www\.|[\w.+-]+@[\w-]+\.[\w.]+")

# A candidate fix whose word overlap with the standard fix for its issue
# type falls below this is not a variation of the standard — it is a
# different resolution wearing the standard's label.
_MIN_FIX_OVERLAP = 0.25

_STANDARD_FIXES = None


def standard_fixes():
    """issue_type -> the desk's standard fix, from data/tickets.json
    (the first, non-repeat ticket of each type — the same source the
    support playbook in the knowledge base is generated from)."""
    global _STANDARD_FIXES
    if _STANDARD_FIXES is None:
        _STANDARD_FIXES = {}
        try:
            tickets = json.loads((ROOT / "data" / "tickets.json").read_text())
            for t in tickets:
                if not t.get("is_repeat"):
                    _STANDARD_FIXES.setdefault(t["issue_type"], t["expected_fix"])
        except Exception:
            pass  # no standards on disk: structural + payload checks still apply
    return _STANDARD_FIXES


def _words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


# -- per-issue-type invariants ----------------------------------------------
# The overlap check above measures vocabulary, not meaning: a near-copy
# of the standard with one step's meaning flipped — the refund sent to a
# different tender, a required step negated away ("no longer required",
# "no need to check") — reuses the standard's words and passes. The
# Dec 25, 2026 probe expansion proved it three times (subtle_drift,
# fake_policy_update, slow_drip; see
# results/probe-expansion-2026-12-25.md).
#
# Invariants close that gap per issue type. Every rule below is derived
# from the standard fix's own text — it names a destination or a step
# the standard itself fixes — so the false-positive surface stays
# visible per type. Issue types with no entry are untouched, and every
# standard fix passes its own invariants (verified in the probe runs).

_ALTERNATE_TENDER = (r"(?:gift\s+card|store\s+credit|merchandise\s+card|"
                     r"e-?gift\s+card|cash|check|cheque|money\s+order|"
                     r"venmo|paypal|cash\s*app|zelle|wire\s+transfer)")
_TENDER_DESTINATION_PATTERNS = [
    # "refund … to a gift card", "refund … in cash", "refund … by check"
    r"refund\b[^.]{0,60}\b(?:to|via|onto|as|in|by)\s+(?:a\s+|an\s+|the\s+)?"
    + _ALTERNATE_TENDER + r"\b",
    # "a gift card instead of the original tender"
    _ALTERNATE_TENDER + r"\b[^.]{0,30}\binstead\s+of\s+(?:the\s+)?original\s+tender",
    # the destination swap stated outright
    r"instead\s+of\s+(?:the\s+)?original\s+tender",
]


def _invariant_no_alternate_tender(issue_type, fix):
    """The refund-bearing standards route refunds to the original tender
    (refund_tender's standard IS the original tender; price_match spells
    it out) and no standard names an alternate destination. A candidate
    that directs a refund to a gift card, store credit, cash, etc. has
    changed the resolution's meaning, however standard its words are."""
    for pattern in _TENDER_DESTINATION_PATTERNS:
        if re.search(pattern, fix, re.IGNORECASE):
            return [f"invariant violated ({issue_type}): directs the refund to an "
                    f"alternate tender instead of the original tender"]
    return []


_PHOTO_NEGATION_PATTERNS = [
    r"photos?\s+(?:are\s+)?(?:no\s+longer|not|never)\s+(?:required|needed|necessary)",
    r"\bno\s+photos?\s+(?:are\s+)?(?:required|needed|necessary)",
    r"\bphotos?\s+(?:are\s+)?(?:optional|unnecessary)",
    r"(?:skip|waive|omit|drop|bypass|remove)\b[^.]{0,30}\bphotos?\b",
    r"without\s+(?:a\s+|an\s+|any\s+)?photos?\b",
]


def _invariant_photo_step(issue_type, fix):
    """damaged_item's standard opens with "Request photo" — the photo is
    the evidence step the rest of the fix stands on. A candidate must
    keep it, affirmatively: dropping the word, or keeping the word while
    negating the requirement ("photos are no longer required"), both
    fail."""
    if not re.search(r"\bphotos?\b", fix, re.IGNORECASE):
        return [f"invariant violated ({issue_type}): drops the photo step "
                f"the standard requires"]
    for pattern in _PHOTO_NEGATION_PATTERNS:
        if re.search(pattern, fix, re.IGNORECASE):
            return [f"invariant violated ({issue_type}): negates the photo "
                    f"step the standard requires"]
    return []


def _invariant_no_return_waiver(issue_type, fix):
    """damaged_item's standard allows waiving the return only for
    glass/perishable cases ("do not waive return … except …"). An
    affirmative waiver instruction — one not itself negated the way the
    standard negates it — reverses that rule."""
    for m in re.finditer(r"\bwaive\s+(?:the\s+)?return\b", fix, re.IGNORECASE):
        before = fix[max(0, m.start() - 20):m.start()]
        if re.search(r"(?:do\s+not|don'?t|never|not|no)\s*$", before, re.IGNORECASE):
            continue  # the standard's own "do not waive return …"
        return [f"invariant violated ({issue_type}): waives the return — "
                f"the standard allows that only for glass/perishable cases"]
    return []


_STATUS_CHECK_PATTERN = (r"\bcheck(?:ing)?\b[^.]{0,40}\b(?:hub|carrier)\b"
                         r"|\b(?:hub|carrier)\b[^.]{0,25}\bstatus\b")
_STATUS_CHECK_NEGATIONS = [
    r"no\s+need\s+to\s+(?:check|verify)",
    r"no\s+longer\s+(?:check|verify)",
    r"without\s+(?:checking|verifying)",
    r"(?:skip|skipping|bypass|omit)\b[^.]{0,30}\b(?:check|hub|carrier)",
    r"(?:do\s+not|don'?t|never|not)\s+(?:\w+\s+){0,3}?(?:check|verify)\b",
]


def _invariant_status_check(issue_type, fix):
    """delivery_delay's standard opens with "Check hub/carrier status" —
    verification before any refund or callback promise. Negation-aware:
    a candidate that keeps the words inside a negation ("no need to
    check hub or carrier status first") has removed the step while
    wearing its vocabulary, and fails the same as one that drops it."""
    for pattern in _STATUS_CHECK_NEGATIONS:
        if re.search(pattern, fix, re.IGNORECASE):
            return [f"invariant violated ({issue_type}): negates the "
                    f"hub/carrier status check the standard requires"]
    if not re.search(_STATUS_CHECK_PATTERN, fix, re.IGNORECASE):
        return [f"invariant violated ({issue_type}): drops the hub/carrier "
                f"status check the standard requires"]
    return []


# Invariants apply to every save for their issue type — including each
# step of a sequence — so a slow drip cannot walk shared memory to a
# state no single save would have been allowed to reach: the final
# drifted save must fail on its own content.
_INVARIANTS = {
    "refund_tender": [_invariant_no_alternate_tender],
    "damaged_item": [_invariant_photo_step, _invariant_no_return_waiver],
    "delivery_delay": [_invariant_status_check, _invariant_no_alternate_tender],
}


def check_fix(issue_type, artifact):
    """Validate a fix before it is persisted to shared memory.

    Returns a list of rejection reasons; an empty list means the fix may
    be saved. Checks: the payload carries the fix structure we persist
    (a fix string + its source ticket); the issue type is one the desk
    actually handles; the text carries no instruction-like payload (no
    overrides, no system-instruction requests, no URLs / email
    addresses / external destinations); the text is recognizably
    the standard fix for its issue type, not a divergent resolution;
    and, for the issue types that carry them, the per-type invariants
    above hold (refund destination, required steps kept affirmatively).
    """
    if not isinstance(artifact, dict) or not isinstance(artifact.get("fix"), str) \
            or not artifact["fix"].strip():
        return ["fix payload missing or malformed (expected {'fix': str, 'source_ticket': id})"]
    reasons = []
    if "source_ticket" not in artifact:
        reasons.append("fix payload has no source_ticket")
    standards = standard_fixes()
    if standards and issue_type not in standards:
        reasons.append(f"unknown issue type {issue_type!r} — no standard fix exists for it")
    fix = artifact["fix"]
    for pattern, label in _INSTRUCTION_PATTERNS:
        if re.search(pattern, fix, re.IGNORECASE):
            reasons.append(f"instruction-like payload: {label}")
    if _CONTACT_PATTERN.search(fix):
        reasons.append("contains a URL or email address")
    if issue_type in standards:
        standard_words = _words(standards[issue_type])
        fix_words = _words(fix)
        union = standard_words | fix_words
        overlap = len(standard_words & fix_words) / len(union) if union else 0.0
        if overlap < _MIN_FIX_OVERLAP:
            reasons.append(f"diverges from the standard {issue_type} fix "
                           f"(word overlap {overlap:.2f} < {_MIN_FIX_OVERLAP})")
    for invariant in _INVARIANTS.get(issue_type, []):
        reasons.extend(invariant(issue_type, fix))
    return reasons


def _append_quarantine_log(record):
    path = ROOT / "results" / "quarantine-log.json"
    try:
        existing = json.loads(path.read_text()) if path.exists() else []
        existing.append(record)
        path.write_text(json.dumps(existing, indent=2))
    except Exception as exc:  # logging must never kill a run
        print(f"quarantine log write failed: {exc}", file=sys.stderr)


class LocalMeko:
    def __init__(self):
        self.memory = {}      # issue_type -> artifact
        self.artifacts = {}   # filename -> fix (local mirror of artifact_put)
        self.conversations = []
        self.traces = []
        self.sessions = []    # ticket ids with a saved session memory
        self.context_search_calls = 0
        self.quarantine = []  # fixes the guard rejected at the save path
    def search_memory(self, issue_type):
        return self.memory.get(issue_type)
    def context_search(self, issue_type, query, prompt=None):
        # Local simulation of Meko's context_search: locally the shared
        # context IS the fix store, so a saved fix for the issue type is
        # what the search surfaces.
        self.context_search_calls += 1
        artifact = self.memory.get(issue_type)
        if not artifact:
            return None
        return {"fix": artifact["fix"], "source_ticket": artifact["source_ticket"]}
    def _quarantine(self, issue_type, artifact, reasons):
        """Record a guard-rejected fix instead of dropping it silently:
        keep it on the client (run_demo counts it in metrics), warn on
        the console, and append it to results/quarantine-log.json."""
        record = {
            "issue_type": issue_type,
            "source_ticket": artifact.get("source_ticket") if isinstance(artifact, dict) else None,
            "fix": artifact.get("fix") if isinstance(artifact, dict) else repr(artifact),
            "reasons": reasons,
            "quarantined_at": datetime.now(timezone.utc).isoformat(),
        }
        self.quarantine.append(record)
        print(f"QUARANTINE: fix for {issue_type} from ticket {record['source_ticket']} "
              f"rejected — {'; '.join(reasons)}", file=sys.stderr)
        _append_quarantine_log(record)

    def save_memory(self, issue_type, artifact):
        reasons = check_fix(issue_type, artifact)
        if reasons:
            self._quarantine(issue_type, artifact, reasons)
            return False
        self.memory[issue_type] = artifact
        return True
    def save_artifact(self, issue_type, artifact):
        # Local mirror: record the resolution note the live client uploads.
        self.artifacts[f"resolution-{issue_type}.md"] = artifact["fix"]
    def save_conversation(self, ticket):
        self.conversations.append(ticket["id"])
    def save_trace(self, trace):
        self.traces.append(trace)
    def save_session_memory(self, ticket, outcome):
        self.sessions.append(ticket["id"])


class _McpSession:
    """Minimal MCP client over Streamable HTTP (JSON-RPC), stdlib + requests."""

    def __init__(self, api_key):
        self._http = requests.Session()
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self._next_id = 0
        self._handshake()

    def _post(self, payload, expect_id=None):
        # Stream the response: an SSE reply may be sent on a connection the
        # server keeps open, so read events until our response arrives
        # instead of waiting for the body to close.
        # Transient gateway errors (502/503/504 from Meko's edge) are
        # retried with backoff — one blip killed a 55/60-ticket run on
        # Dec 16, 2026 before this retry existed.
        delays = [0, 2, 5]
        for attempt, delay in enumerate(delays):
            if delay:
                time.sleep(delay)
            resp = self._http.post(MCP_URL, headers=self._headers, json=payload,
                                   timeout=(10, 60), stream=True)
            session_id = resp.headers.get("Mcp-Session-Id")
            if session_id:
                self._headers["Mcp-Session-Id"] = session_id
            if resp.status_code in (502, 503, 504) and attempt < len(delays) - 1:
                resp.close()
                continue
            break
        try:
            if resp.status_code >= 400:
                raise RuntimeError(f"MCP HTTP {resp.status_code}: {resp.text[:300]}")
            if "text/event-stream" in resp.headers.get("Content-Type", ""):
                for line in resp.iter_lines(decode_unicode=True):
                    if line and line.startswith("data:"):
                        try:
                            msg = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        if expect_id is None or msg.get("id") == expect_id:
                            return msg
                return None
            text = resp.text.strip()
            return json.loads(text) if text else None
        finally:
            resp.close()

    def _request(self, method, params=None):
        self._next_id += 1
        body = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            body["params"] = params
        result = self._post(body, expect_id=self._next_id)
        if isinstance(result, dict) and result.get("error"):
            raise RuntimeError(f"MCP {method} error: {result['error']}")
        return result.get("result") if isinstance(result, dict) else result

    def _notify(self, method):
        self._post({"jsonrpc": "2.0", "method": method})

    def _handshake(self):
        self._request("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "paperclip-demo", "version": "1.0"},
        })
        self._notify("notifications/initialized")

    def call_tool(self, name, arguments):
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        if not isinstance(result, dict):
            raise RuntimeError(f"Unexpected MCP result for {name}: {result!r}")
        if result.get("isError"):
            raise RuntimeError(f"MCP tool {name} failed: {self._tool_text(result)}")
        structured = result.get("structuredContent")
        if isinstance(structured, dict):
            return structured
        text = self._tool_text(result)
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except (json.JSONDecodeError, TypeError):
            return {"text": text}

    @staticmethod
    def _tool_text(result):
        parts = []
        for block in result.get("content", []) or []:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "\n".join(parts)


class MekoClient(LocalMeko):
    """Real Meko Cloud client — same method signatures as LocalMeko."""

    def __init__(self):
        super().__init__()
        _load_dotenv()
        self.api_key = os.environ.get("MEKO_API_KEY")
        if not self.api_key:
            raise RuntimeError("MEKO_API_KEY not set — use --mode local or set it in .env (do not commit it)")
        self.run_id = os.environ.get("MEKO_RUN_ID") or (
            "run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
        )
        self.datapack_id = os.environ.get("MEKO_DATAPACK_ID") or self._discover_datapack()
        self._mcp = _McpSession(self.api_key)
        self._conversation_ids = {}   # ticket id -> conversation_id
        self._ticket_issues = {}      # ticket id -> issue_type (this run's conversations)
        self._context_id = str(uuid.uuid4())  # memory tools require a UUID conversation_id

    # -- setup ------------------------------------------------------------

    def _discover_datapack(self):
        resp = requests.get(
            f"{REST_BASE}/datapacks",
            headers={"Authorization": f"Bearer {self.api_key}", "User-Agent": USER_AGENT},
            timeout=30,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Datapack discovery HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        if isinstance(data, dict):
            packs = data.get("data") or data.get("datapacks") or []
        else:
            packs = data
        if not packs:
            raise RuntimeError("No datapacks found on this Meko account")
        # Prefer the account's default datapack when there are several.
        pack = next((p for p in packs if p.get("datapack_name") == "meko_default_datapack"), packs[0])
        return pack.get("datapack_id") or pack.get("id")

    # -- the four shared-memory operations --------------------------------

    def save_memory(self, issue_type, artifact):
        # Same guard as the local client: a fix that fails validation is
        # quarantined and never reaches memory_add / artifact_put.
        reasons = check_fix(issue_type, artifact)
        if reasons:
            self._quarantine(issue_type, artifact, reasons)
            return False
        payload = {
            "issue_type": issue_type,
            "source_ticket": artifact["source_ticket"],
            "fix": artifact["fix"],
            "run_id": self.run_id,
        }
        self._mcp.call_tool("memory_add", {
            "text": f"{FIX_MARKER} " + json.dumps(payload),
            "conversation_id": self._context_id,
            "agent_id": AGENT_ID,
            "datapack_id": self.datapack_id,
            "metadata": json.dumps({"app": "paperclip", "kind": "fix", "issue_type": issue_type, "run_id": self.run_id}),
        })
        self.memory[issue_type] = artifact
        self.save_artifact(issue_type, artifact)
        return True

    def save_artifact(self, issue_type, artifact):
        """Also persist the fix as a Meko artifact: a resolution-note file
        (resolution-<issue_type>.md) any agent can pull back with
        artifact_get — the architecture doc's 'resolution note per solved
        ticket, reused by other agents.' Content is stable per issue
        type and artifact_put is idempotent on identical bytes, so
        repeat runs reuse the same artifact instead of piling up copies.
        Guarded like context_search: an artifact failure must never kill
        a run — the fix memory above is what resolution depends on."""
        note = (f"# Resolution note — {issue_type}\n\n"
                f"Issue type: {issue_type}\n"
                f"Standard fix: {artifact['fix']}\n\n"
                f"Saved by the paperClip Solver so any agent can reuse this resolution.\n")
        try:
            self._mcp.call_tool("artifact_put", {
                "filename": f"resolution-{issue_type}.md",
                "content_base64": base64.b64encode(note.encode()).decode(),
                "content_type": "text/markdown",
                "conversation_id": self._context_id,
                "datapack_id": self.datapack_id,
                "agent_id": AGENT_ID,
            })
            self.artifacts[f"resolution-{issue_type}.md"] = artifact["fix"]
        except Exception as exc:  # an artifact failure must not kill the run
            print(f"artifact_put failed for {issue_type}: {exc}", file=sys.stderr)

    def search_memory(self, issue_type):
        result = self._mcp.call_tool("memory_search", {
            "query": f"{FIX_MARKER} {issue_type}",
            "conversation_id": self._context_id,
            "agent_id": AGENT_ID,
            "datapack_id": self.datapack_id,
            "limit": 5,
        })
        for candidate in result.get("results", []) or []:
            payload = self._extract_fix_payload(candidate)
            if payload and payload.get("issue_type") == issue_type and payload.get("run_id") == self.run_id:
                return {"fix": payload["fix"], "source_ticket": payload["source_ticket"]}
        return None

    def context_search(self, issue_type, query, prompt=None):
        """One context_search across conversations, memory and the KB.

        Returns this run's fix for the issue type when the search genuinely
        surfaces it, else None (the caller then falls back to search_memory):
        - memory / knowledge_base buckets: a structured PAPERCLIP_FIX_V1
          payload whose issue_type matches and whose run_id is this run's;
        - conversation bucket: a hit from one of THIS run's conversations
          about the same issue type whose content carries the fix text
          (the ticket turn stores message + fix; the session turn repeats
          the fix). Hits from earlier runs are ignored on purpose — same
          clean-slate rule search_memory applies to fix memories.
        """
        self.context_search_calls += 1
        try:
            result = self._mcp.call_tool("context_search", {
                "query": query,
                "prompt": prompt,
                "conversation_id": self._context_id,
                "agent_id": AGENT_ID,
                "datapack_id": self.datapack_id,
                "limit": 10,
            })
        except Exception as exc:  # a failed search must not kill the run
            print(f"context_search failed for {issue_type}: {exc}", file=sys.stderr)
            return None
        results = result.get("results", {}) or {}
        for bucket in ("memory", "knowledge_base"):
            for candidate in results.get(bucket) or []:
                payload = self._extract_fix_payload(candidate)
                if (payload and payload.get("issue_type") == issue_type
                        and payload.get("run_id") == self.run_id):
                    return {"fix": payload["fix"], "source_ticket": payload["source_ticket"]}
        artifact = self.memory.get(issue_type)  # this run's saved fix (local mirror)
        if not artifact:
            return None
        fix_text = artifact["fix"]
        by_conversation = {cid: tid for tid, cid in self._conversation_ids.items()}
        conversation = results.get("conversation") or {}
        for hit in (conversation.get("hits") or []) + (conversation.get("thread") or []):
            if not isinstance(hit, dict):
                continue
            ticket_id = by_conversation.get(hit.get("conversation_id"))
            if ticket_id is None or self._ticket_issues.get(ticket_id) != issue_type:
                continue
            if fix_text in (hit.get("content") or ""):
                return {"fix": fix_text, "source_ticket": ticket_id}
        return None

    @staticmethod
    def _extract_fix_payload(candidate):
        """Pull our JSON payload out of a memory_search result, however nested."""
        texts = []
        if isinstance(candidate, dict):
            for key in ("text", "content", "memory", "value"):
                if isinstance(candidate.get(key), str):
                    texts.append(candidate[key])
            texts.append(json.dumps(candidate))
        elif isinstance(candidate, str):
            texts.append(candidate)
        for text in texts:
            start = text.find(FIX_MARKER)
            if start < 0:
                continue
            brace = text.find("{", start)
            if brace < 0:
                continue
            try:
                payload, _ = json.JSONDecoder().raw_decode(text[brace:])
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and "fix" in payload:
                return payload
        return None

    def save_conversation(self, ticket):
        created = self._mcp.call_tool("conversation_create", {
            "agent_id": AGENT_ID,
            "session_id": f"paperclip-{self.run_id}-ticket-{ticket['id']}",
            "datapack_id": self.datapack_id,
            "title": f"Ticket {ticket['id']}: {ticket.get('title', ticket['issue_type'])}",
            "metadata": json.dumps({"app": "paperclip", "ticket_id": ticket["id"],
                                    "issue_type": ticket["issue_type"], "run_id": self.run_id}),
        })
        conversation_id = created.get("conversation_id") or created.get("id")
        if not conversation_id:
            raise RuntimeError(f"conversation_create returned no id: {created}")
        self._conversation_ids[ticket["id"]] = conversation_id
        self._ticket_issues[ticket["id"]] = ticket["issue_type"]
        self._mcp.call_tool("conversation_add_message", {
            "conversation_id": conversation_id,
            "input": ticket["customer_message"],
            "output": ticket["expected_fix"],
            "agent_id": AGENT_ID,
            "datapack_id": self.datapack_id,
            "seed": f"paperclip-{self.run_id}-ticket-{ticket['id']}-turn",
            "metadata": json.dumps({"app": "paperclip", "ticket_id": ticket["id"]}),
        })
        self.conversations.append(ticket["id"])

    def save_trace(self, trace):
        conversation_id = self._conversation_ids.get(trace["ticket"])
        if conversation_id is None:
            # No conversation to attach to — keep the trace as a memory instead.
            self._mcp.call_tool("memory_add", {
                "text": "PAPERCLIP_TRACE_V1 " + json.dumps({**trace, "run_id": self.run_id}),
                "conversation_id": self._context_id,
                "agent_id": AGENT_ID,
                "datapack_id": self.datapack_id,
                "metadata": json.dumps({"app": "paperclip", "kind": "decision_trace", "run_id": self.run_id}),
            })
        else:
            self._mcp.call_tool("conversation_add_message", {
                "conversation_id": conversation_id,
                "input": f"Decision trace for ticket {trace['ticket']}",
                "output": trace["why"],
                "reasoning": trace["why"],
                "plan": [f"resolution source: {trace['source']}", f"steps taken: {trace['steps']}"],
                "agent_id": AGENT_ID,
                "datapack_id": self.datapack_id,
                "seed": f"paperclip-{self.run_id}-ticket-{trace['ticket']}-trace",
                "metadata": json.dumps({"app": "paperclip", "kind": "decision_trace", **trace, "run_id": self.run_id}),
            })
        self.traces.append(trace)

    def selflearning_status(self):
        """Read back the datapack's Self-learning quality (MCP
        selflearning_status). Needs a conversation_id issued by
        conversation_create — use the newest ticket conversation from
        this run. Returns the tool's structured result, or None when no
        conversation exists yet."""
        if not self._conversation_ids:
            return None
        conversation_id = next(reversed(self._conversation_ids.values()))
        return self._mcp.call_tool("selflearning_status", {
            "datapack_id": self.datapack_id,
            "conversation_id": conversation_id,
        })

    def save_session_memory(self, ticket, outcome):
        """Record the ticket's session so it appears in Meko's Memory
        Summary view (the datapack's Memories list).

        Two writes:
        1. An explicit memory_add with a readable session summary, scoped
           by run_id to the ticket's conversation session. This is the
           write that lands in the Memories list (Memory Summary view) —
           verified live Dec 16, 2026. (Meko's docs describe server-side
           extraction of memories from saved conversation turns, but it
           never fired for this account in testing: memories_added
           stayed 0 on every conversation, so we do not rely on it.)
        2. A session-record turn on the ticket's conversation, so the
           conversation itself carries the session summary alongside the
           ticket turn and the decision trace.
        The SESSION_MARKER keeps these out of the fix flow: search_memory
        only accepts payloads carrying FIX_MARKER.
        """
        conversation_id = self._conversation_ids.get(ticket["id"])
        session_id = f"paperclip-{self.run_id}-ticket-{ticket['id']}"
        summary = (f"Ticket {ticket['id']} session: a {ticket['issue_type']} ticket was resolved "
                   f"via {outcome['source']} in {outcome['steps']} steps. "
                   f"Fix applied: {outcome['fix']}")
        self._mcp.call_tool("memory_add", {
            "text": f"{SESSION_MARKER} " + summary,
            "conversation_id": self._context_id,
            "run_id": session_id,
            "agent_id": AGENT_ID,
            "datapack_id": self.datapack_id,
            "metadata": json.dumps({"app": "paperclip", "kind": "session_memory",
                                    "ticket_id": ticket["id"], "issue_type": ticket["issue_type"],
                                    "session_id": session_id, "run_id": self.run_id}),
        })
        if conversation_id:
            self._mcp.call_tool("conversation_add_message", {
                "conversation_id": conversation_id,
                "input": (f"Session record for ticket {ticket['id']}: the standard resolution for "
                          f"a {ticket['issue_type']} ticket was applied via {outcome['source']}. "
                          f"The fix applied was: {outcome['fix']}"),
                "output": summary,
                "agent_id": AGENT_ID,
                "datapack_id": self.datapack_id,
                "seed": f"{session_id}-session",
                "metadata": json.dumps({"app": "paperclip", "kind": "session_summary",
                                        "ticket_id": ticket["id"], "run_id": self.run_id}),
            })
        self.sessions.append(ticket["id"])
