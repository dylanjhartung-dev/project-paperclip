"""Intake / Solver / MemoryAgent — all share one Meko client/datapack."""

# Plain-language description of each issue type, the way a support agent
# would describe the problem when searching shared context for a prior fix.
ISSUE_DESCRIPTIONS = {
    "wrong_item": "the customer received the wrong item in the box, but the packing slip lists the correct item",
    "damaged_item": "the customer's item arrived damaged",
    "delivery_delay": "the customer's order is late and the tracking has stalled",
    "refund_tender": "the customer wants their refund moved to a different payment method than the one they originally paid with",
    "password_access": "the customer is locked out of their account and needs a password reset",
    "missing_items": "items are missing from the customer's delivered order",
    "cancel_order": "the customer wants to cancel an order that has not shipped yet",
    "stock_question": "the customer is asking whether an item is in stock or when it will be back in stock",
    "address_change": "the customer needs to change the shipping address on their order",
    "exchange_size_color": "the customer wants to exchange an item for a different size or color",
    "gift_card_balance": "the customer is asking about the balance on their gift card",
    "price_match": "the customer is asking us to match a lower price they found elsewhere",
    "warranty_question": "the customer has a question about the warranty coverage on their product",
    "loyalty_points": "the customer is asking about their loyalty rewards points",
}

def natural_query(ticket):
    """The search a support agent would actually run for this ticket."""
    desc = ISSUE_DESCRIPTIONS.get(ticket["issue_type"], ticket["title"])
    return (f"How do we handle a ticket where {desc}? "
            f"What is the standard fix or resolution for this kind of ticket?")

class Intake:
    def classify(self, ticket):
        return ticket["issue_type"]  # synthetic tickets are pre-labelled; real version would LLM-classify

class Solver:
    steps_from_scratch = 9
    tokens_from_scratch = 1800
    def solve(self, ticket):
        return {"fix": ticket["expected_fix"], "steps": self.steps_from_scratch, "tokens": self.tokens_from_scratch, "source": "scratch"}

class MemoryAgent:
    steps_from_memory = 2
    tokens_from_memory = 450
    def __init__(self, meko):
        self.meko = meko
        self.context_search_calls = 0
        self.resolved_via_context_search = 0
        self.resolved_via_memory_fallback = 0
        self.confirmation_searches = 0
        self.confirmation_fix_found = 0
    def try_memory(self, ticket):
        # 1) Search-first: one context_search across Meko's conversations,
        #    memory and knowledge base, phrased like a real agent's question
        #    (this is also the call Meko's Self-learning dashboard counts).
        self.context_search_calls += 1
        hit = self.meko.context_search(ticket["issue_type"], natural_query(ticket),
                                       prompt=ticket["customer_message"])
        if hit:
            self.resolved_via_context_search += 1
            return {"fix": hit["fix"], "steps": self.steps_from_memory, "tokens": self.tokens_from_memory,
                    "source": f"memory:context_search:ticket-{hit['source_ticket']}"}
        # 2) Fallback: the direct fix-memory search used before context_search
        #    was wired in, for anything the context search didn't surface.
        hit = self.meko.search_memory(ticket["issue_type"])
        if not hit:
            return None
        self.resolved_via_memory_fallback += 1
        return {"fix": hit["fix"], "steps": self.steps_from_memory, "tokens": self.tokens_from_memory,
                "source": f"memory:ticket-{hit['source_ticket']}"}

    def confirm_fix(self, ticket):
        """QA step after a first occurrence has been solved from scratch
        and its fix saved to shared memory: re-run the same search-first
        question to confirm the shared context now answers it.

        This is the loop Meko's Self-learning tab prescribes (weak search
        -> add context -> re-run the search). It runs only after the fix,
        conversation and session record are saved, is counted separately
        from ticket searches, and never changes a resolution or the
        step/token accounting — it only verifies the learning stuck.
        Returns the surfaced fix, or None when the strict same-run check
        does not surface it yet (e.g. the new conversation is still
        indexing — the same lag that sends some repeats to the fallback).
        """
        self.confirmation_searches += 1
        hit = self.meko.context_search(ticket["issue_type"], natural_query(ticket),
                                       prompt=ticket["customer_message"])
        if hit:
            self.confirmation_fix_found += 1
        return hit
