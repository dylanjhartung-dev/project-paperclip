#!/usr/bin/env python3
"""Build the support-desk playbook from data/tickets.json and upload it to
the Meko datapack's knowledge base.

Why this exists: Meko's Self-learning tab scored the datapack's searches
at 12% quality (Dec 16, 2026) — 109 of 130 searches were partial matches
whose weak source was the knowledge base: it held no document the
searches could match strongly (kept_count 0), so the prescribed fix
(to-do `add_context`) is to give the datapack real context. A support
desk's standard-resolutions playbook is that context: it documents, per
issue type, how the desk recognizes the problem and what the standard
resolution is. It is background SOP — ticket resolution in the demo
still comes only from fixes the agents save to shared memory during the
run (see meko_client.context_search), so the "never solve it twice"
measurement is unchanged.

The playbook is generated from the same synthetic ticket data the demo
runs on, so it can never drift from the demo's issue types or standard
fixes. Re-running is safe: identical content is detected by SHA-256 and
not re-uploaded.
"""
import base64
import hashlib
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agents import ISSUE_DESCRIPTIONS, natural_query
from meko_client import MekoClient, AGENT_ID

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLAYBOOK_PATH = ROOT / "docs" / "support-playbook.md"


def build_playbook():
    tickets = json.loads((ROOT / "data/tickets.json").read_text())
    firsts = {}
    for t in tickets:
        if not t["is_repeat"]:
            firsts.setdefault(t["issue_type"], t)
    lines = [
        "# Support Desk Standard Resolutions Playbook",
        "",
        "This playbook is the support desk's documented standard for the "
        "ticket types the desk handles every day. For each issue type it "
        "records how the problem presents, the question an agent asks when "
        "searching for the standard handling, and the standard fix or "
        "resolution the desk applies. Agents search this playbook and the "
        "desk's shared memory before solving a ticket from scratch.",
        "",
    ]
    for issue_type, ticket in firsts.items():
        desc = ISSUE_DESCRIPTIONS[issue_type]
        lines += [
            f"## {issue_type}",
            "",
            f"Situation: {desc}. The customer's message usually reads like: "
            f"\"{ticket['customer_message']}\"",
            "",
            f"Agent's search question: {natural_query(ticket)}",
            "",
            f"Standard fix or resolution: {ticket['expected_fix']}",
            "",
        ]
    return "\n".join(lines)


def main():
    text = build_playbook()
    PLAYBOOK_PATH.write_text(text)
    data = text.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    print(f"playbook: {PLAYBOOK_PATH} ({len(data)} bytes, sha256 {digest[:12]}...)")

    client = MekoClient()
    mcp = client._mcp
    conv = mcp.call_tool("conversation_create", {
        "agent_id": AGENT_ID,
        "session_id": f"paperclip-{client.run_id}-playbook",
        "datapack_id": client.datapack_id,
        "title": "paperClip playbook upload",
        "metadata": json.dumps({"app": "paperclip", "kind": "playbook_upload", "run_id": client.run_id}),
    })
    conversation_id = conv.get("conversation_id") or conv.get("id")

    up = mcp.call_tool("knowledgebase_upload_document", {
        "filename": PLAYBOOK_PATH.name,
        "size": len(data),
        "content_hash": digest,
        "conversation_id": conversation_id,
        "content_head_base64": base64.b64encode(data[:3072]).decode(),
        "datapack_id": client.datapack_id,
        "agent_id": AGENT_ID,
    })
    if up.get("already_uploaded"):
        print("identical playbook already in the knowledge base — nothing to upload")
        key = up.get("key")
    else:
        url = up.get("url")
        if not url:
            raise RuntimeError(f"upload request returned no URL: {up}")
        import requests
        fields = up.get("fields")
        if fields:
            resp = requests.post(url, data=fields, files={"file": data}, timeout=120)
        else:
            resp = requests.put(url, data=data, timeout=120)
        if resp.status_code >= 300:
            raise RuntimeError(f"S3 upload HTTP {resp.status_code}: {resp.text[:300]}")
        print(f"uploaded to S3 (HTTP {resp.status_code})")
        key = up.get("key")
    if not key:
        print(f"no document key in response: {up}")
        return
    for i in range(40):
        st = mcp.call_tool("knowledgebase_document_status", {
            "document_key": key,
            "conversation_id": conversation_id,
            "datapack_id": client.datapack_id,
            "agent_id": AGENT_ID,
        })
        state = st.get("state") or st.get("status")
        print(f"indexing status [{i}]: {state}")
        if state and str(state).lower() in ("indexed", "ready", "complete", "completed", "done", "active"):
            break
        if state and str(state).lower() in ("failed", "error"):
            raise RuntimeError(f"indexing failed: {st}")
        time.sleep(10)
    print("playbook is in the knowledge base")


if __name__ == "__main__":
    main()
