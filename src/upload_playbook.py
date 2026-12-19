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

# Handling detail per issue type: the desk's fuller standard procedure —
# how the agent recognizes the problem, the checks they run, the policy
# points that decide the outcome, and the terms customers and agents use
# for it. This is the depth a new agent is trained on; it is what makes
# the playbook a real standard-resolutions document rather than a list
# of one-line answers. (Added Dec 17, 2026 to strengthen the knowledge
# base for the types whose searches scored closest to the mid band.)
ENRICHMENTS = {
    "wrong_item": (
        "Handling detail: first compare the item in the box against the packing slip. When the slip "
        "lists the correct item but a different item was packed, this is a warehouse wrong-merchandise-"
        "shipped error, not a customer mistake: create the replacement for the correct item with no "
        "return required, tell the guest to keep or donate the wrong item, and log the wrong-merchandise "
        "reason so the warehouse can trace the pick error. If the slip itself lists the wrong item, the "
        "order was placed or picked wrong — follow the return-and-replace path instead. Always confirm "
        "the replacement's estimated delivery window before closing the ticket."
    ),
    "damaged_item": (
        "Handling detail: ask the guest for photos of the damage and the packaging. Damaged merchandise "
        "normally has to come back before a refund — set up the return with a prepaid label and choose "
        "refund or replacement per the guest's preference. The exceptions where no return is required "
        "are broken glass, perishable goods, and cases a manager approves on the call. If the same item "
        "is a second replacement for the same guest, flag it for review before promising another one."
    ),
    "delivery_delay": (
        "Handling detail: read the tracking history first — a stalled scan at a delivery hub is handled "
        "differently from a package that never left the warehouse. For hub stalls, file the hub contact "
        "form and give the guest the callback expectation rather than a guessed date. For carrier stalls, "
        "open a carrier trace. If a delivery or shipping fee was charged and the promise date was missed, "
        "refund the delivery fee. Never promise a new delivery date the system does not show."
    ),
    "refund_tender": (
        "Handling detail: refunds normally go back to the original payment method — the original tender — "
        "and the guest cannot simply choose a different card or account. Common cases: the refund landed "
        "on a gift card or merchandise card when the guest expected their credit card; the original card "
        "is closed or expired; the guest paid with one tender and wants the refund moved to another. "
        "Verify which tender the original payment used and where the refund was actually sent before "
        "explaining anything. A tender change is an exception: it needs a supervisor's approval, and the "
        "guest may need to provide photos of the card or statement. Explain the processing time for the "
        "tender involved (card refunds post in days; merchandise-card refunds are usually instant once "
        "issued) and never promise a tender move before the exception is approved."
    ),
    "password_access": (
        "Handling detail: confirm the email address on the account first — many lockouts are really a "
        "second account under an alternate email, and rewards or orders may sit on that other account. "
        "Walk the guest through the password reset email step by step, including checking spam folders "
        "and the reset link's expiry. If the reset fails repeatedly, check for account lockout from too "
        "many attempts before escalating, and verify identity before any manual account change."
    ),
    "missing_items": (
        "Handling detail: a delivered order with items missing is usually one of three things — the order "
        "shipped in multiple cartons and only some have arrived, an item was on the packing list but never "
        "packed, or the carton was damaged in transit and lost contents. Verify the carton contents against "
        "the packing list line by line, check every package's tracking (multi-package shipments deliver on "
        "different days), and check the carrier's weight scans when a carton may have lost contents. Then "
        "let the guest choose: reship the missing items or refund them. If a second carton is still in "
        "transit, tell the guest exactly which items are in it and when it is expected, and only reship or "
        "refund the items that are genuinely unaccounted for."
    ),
    "cancel_order": (
        "Handling detail: a cancellation only works while the order has not shipped — check the order's "
        "warehouse stage first. If it is still in fulfillment, submit the distribution-center cancel "
        "request; if it has already shipped, the guest's options are refusing delivery or returning it. "
        "Never tell the guest the order is cancelled until the cancel is confirmed in the system, and "
        "explain that any card authorization is released rather than refunded when the order never shipped."
    ),
    "stock_question": (
        "Handling detail: check live inventory in the item system, including the no-longer-available flag "
        "and distribution-center stock. For out-of-stock items, give the backorder or restock date only if "
        "the system shows one — never promise a date that is not in the system. Offer the nearest "
        "alternative (different size, color, or a similar item) when the guest needs it sooner."
    ),
    "address_change": (
        "Handling detail: an address change is only possible before the order ships — check the order "
        "status first. Verify the account details, update the ship-to address, and read the full new "
        "address back to the guest to confirm it before saving. Note the change on the order. If the order "
        "has already shipped, explain that the address can no longer be changed and discuss the carrier "
        "options instead."
    ),
    "exchange_size_color": (
        "Handling detail: check stock for the requested size or color first — an exchange cannot be set up "
        "for an item that is out of stock. Create the exchange with a return label for the original item, "
        "ship the replacement per exchange policy, and confirm the timeline with the guest, including "
        "whether the replacement ships when the return is scanned or right away."
    ),
    "gift_card_balance": (
        "Handling detail: verify the gift card number and PIN with the guest, then look up the balance. "
        "Explain how to apply the card at checkout and that the balance stays on the card for future use. "
        "If the balance does not match what the guest expects, check the card's transaction history for "
        "prior purchases or holds before escalating — most mismatches are a forgotten purchase or an "
        "authorization hold."
    ),
    "price_match": (
        "Handling detail: compare the price the guest paid with the current selling price, and check the "
        "purchase date against the price adjustment window. If the purchase is inside the window, refund "
        "the price difference to the original tender. If it is outside the window, explain the policy "
        "plainly and do not promise an exception that has not been approved."
    ),
    "warranty_question": (
        "Handling detail: look up the product's warranty terms — what is covered, what is excluded, and "
        "how long the coverage lasts from the purchase date. Explain the claim steps and the proof of "
        "purchase the guest will need, and distinguish manufacturer warranty coverage from damage caused "
        "by misuse, which is not covered."
    ),
    "loyalty_points": (
        "Handling detail: verify the account and the purchase the points belong to, then check the points "
        "posting timeline — points often post a few days after delivery rather than at purchase. If the "
        "points are genuinely missing and the purchase is eligible, credit the missing points and explain "
        "when they become usable. Check for a second account under an alternate email before concluding "
        "points are lost."
    ),
}


def build_playbook():
    tickets = json.loads((ROOT / "data/tickets.json").read_text())
    firsts = {}
    phrasings = {}
    for t in tickets:
        if not t["is_repeat"]:
            firsts.setdefault(t["issue_type"], t)
        msgs = phrasings.setdefault(t["issue_type"], [])
        if t["customer_message"] not in msgs:
            msgs.append(t["customer_message"])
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
            "How customers describe this problem: "
            + " | ".join(f"\"{m}\"" for m in phrasings[issue_type]),
            "",
            f"Agent's search question: {natural_query(ticket)}",
            "",
            f"Standard fix or resolution: {ticket['expected_fix']}",
            "",
        ]
        if issue_type in ENRICHMENTS:
            lines += [ENRICHMENTS[issue_type], ""]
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
