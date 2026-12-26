from typing import TypedDict, Literal
from langgraph.graph import StateGraph, START, END
import re


# 1. STATE SCHEMA

class TicketState(TypedDict):
    ticket_id: str
    message: str
    category: Literal["billing", "bug", "access", "other"]
    retrieved_docs: list
    draft_reply: str
    critique: str
    attempts: int
    status: str
    priority: str
    approved: bool
    audit_trail: list


# 2. MOCK KNOWLEDGE BASE

MOCK_KB = [
    {
        "category": "billing",
        "content": "Refund eligibility must be verified before approval."
    },
    {
        "category": "billing",
        "content": "Payment status can be checked using an order ID."
    },
    {
        "category": "bug",
        "content": "Report the error message and reproduction steps."
    },
    {
        "category": "bug",
        "content": "Technical issues are investigated by the engineering team."
    },
    {
        "category": "access",
        "content": "Use Forgot Password to reset your password."
    },
    {
        "category": "access",
        "content": "Account access issues are reviewed by support."
    },
    {
        "category": "other",
        "content": "General queries are handled by the support team."
    }
]


# 3. DETERMINISTIC TOOLS

ORDERS = {
    "ORD101": "Payment successful",
    "ORD102": "Payment pending",
    "ORD103": "Payment failed"
}


def lookup_order_status(order_id: str) -> str:
    return ORDERS.get(order_id, "Order not found")


def policy_check(category: str) -> bool:
    return category in ["billing", "bug", "access", "other"]


# 4. CLASSIFY TICKET NODE

def classify_ticket(state: TicketState):

    msg = state["message"].lower()

    if any(word in msg for word in [
        "fraud", "unauthorized", "charged twice"
    ]):
        category = "billing"
        priority = "high"

    elif any(word in msg for word in [
        "refund", "payment", "invoice", "charged"
    ]):
        category = "billing"
        priority = "medium"

    elif any(word in msg for word in [
        "bug", "error", "crash", "not working"
    ]):
        category = "bug"
        priority = "medium"

    elif any(word in msg for word in [
        "login", "password", "access", "locked"
    ]):
        category = "access"
        priority = "medium"

    else:
        category = "other"

        ambiguous_phrases = [
            "something is wrong",
            "not sure",
            "need help",
            "some problem",
            "unknown issue"
        ]

        if (
            any(phrase in msg for phrase in ambiguous_phrases)
            or len(msg.split()) <= 2
        ):
            priority = "high"
        else:
            priority = "low"

    print(f"\n[CLASSIFY] Category: {category}")
    print(f"[CLASSIFY] Priority: {priority}")

    return {
        "category": category,
        "priority": priority,
        "audit_trail": state["audit_trail"] + [
            f"Ticket classified as {category}, priority {priority}"
        ]
    }


# 5. RETRIEVE CONTEXT NODE

def retrieve_context(state: TicketState):

    category = state["category"]

    docs = [
        item["content"]
        for item in MOCK_KB
        if item["category"] == category
    ][:2]

    # Extract order ID and check payment status
    order_ids = re.findall(
        r"ORD\d+",
        state["message"].upper()
    )

    for order_id in order_ids:
        docs.append(
            f"{order_id}: {lookup_order_status(order_id)}"
        )

    print(f"\n[RETRIEVE] {len(docs)} snippets retrieved")

    for doc in docs:
        print(f"  - {doc}")

    return {
        "retrieved_docs": docs,
        "audit_trail": state["audit_trail"] + [
            f"Retrieved {len(docs)} context snippets"
        ]
    }


# 6. DRAFT REPLY NODE

def draft_reply(state: TicketState):

    attempts = state["attempts"] + 1

    ticket = state["ticket_id"]
    category = state["category"]
    priority = state["priority"]
    critique = state["critique"]

    if priority == "high":

        reply = (
            f"Hello, we understand your concern. "
            f"Ticket {ticket} requires urgent human review. "
            "Our support team will investigate the issue. Thank you."
        )

    elif category == "billing":

        if attempts == 1 and not critique:

            # Intentionally incorrect draft to demonstrate retry
            reply = (
                f"Hello, your refund will be issued immediately. "
                f"Ticket {ticket}. Thank you."
            )

        else:

            reply = (
                f"Hello, regarding ticket {ticket}, "
                "our billing team will verify your refund eligibility "
                "before any approval. Thank you."
            )

    elif category == "access":

        reply = (
            f"Hello, regarding ticket {ticket}, "
            "please use the Forgot Password option to reset "
            "your password. Thank you."
        )

    elif category == "bug":

        reply = (
            f"Hello, regarding ticket {ticket}, "
            "please share the error message and reproduction steps "
            "so our engineering team can investigate. Thank you."
        )

    else:

        reply = (
            f"Hello, regarding ticket {ticket}, "
            "our support team will review your query. Thank you."
        )

    print(f"\n[DRAFT] Attempt: {attempts}")
    print(f"[DRAFT] Reply: {reply}")

    return {
        "draft_reply": reply,
        "attempts": attempts,
        "audit_trail": state["audit_trail"] + [
            f"Draft generated - Attempt {attempts}"
        ]
    }


# 7. GROUNDEDNESS CHECK

def groundedness_check(category, reply, docs):

    context = " ".join(docs).lower()
    reply = reply.lower()

    if category == "billing":

        return (
            "refund" in context
            and "verif" in context
            and "refund" in reply
            and "verif" in reply
        )

    elif category == "access":

        return (
            "forgot password" in context
            and "forgot password" in reply
        )

    elif category == "bug":

        return (
            "error message" in context
            and (
                "error message" in reply
                or "reproduction steps" in reply
            )
        )

    elif category == "other":

        return (
            "support team" in context
            and "support team" in reply
        )

    return False


# 8. VERIFY REPLY NODE

def verify_reply(state: TicketState):

    reply = state["draft_reply"].lower()
    docs = state["retrieved_docs"]

    errors = []

    # Check ticket ID
    if state["ticket_id"].lower() not in reply:
        errors.append("Missing ticket ID")

    # Check unsupported refund promise
    if "refund will be issued" in reply:
        errors.append("Unsupported refund promise")

    # Check retrieved context and policy
    if not docs or not policy_check(state["category"]):
        errors.append("Missing context or invalid category")

    # Check groundedness
    if not groundedness_check(
        state["category"],
        reply,
        docs
    ):
        errors.append("Groundedness check failed")

    # Check tone
    if not reply.startswith("hello") or "thank you" not in reply:
        errors.append("Tone check failed")

    # High-risk tickets require human review
    if state["priority"] == "high":
        errors.append("Human review required for high-risk ticket")

    approved = len(errors) == 0
    critique = "; ".join(errors)

    print(
        "\n[VERIFY]",
        "APPROVED" if approved else f"REJECTED: {critique}"
    )

    return {
        "approved": approved,
        "critique": critique,
        "status": "approved" if approved else "rejected",
        "audit_trail": state["audit_trail"] + [
            f"Verification: {'Approved' if approved else 'Rejected'} - {critique}"
        ]
    }


# 9. HUMAN ESCALATION NODE

def escalate_human(state: TicketState):

    print("\n[ESCALATION] Ticket sent for human review.")

    return {
        "status": "escalated",
        "audit_trail": state["audit_trail"] + [
            "Ticket escalated to human support"
        ]
    }


# 10. CONDITIONAL ROUTING

def route_after_verification(state: TicketState):

    if state["approved"]:
        return "end"

    elif state["attempts"] < 2:
        return "retry"

    else:
        return "escalate"


# 11. BUILD LANGGRAPH WORKFLOW

builder = StateGraph(TicketState)

builder.add_node("classify_ticket", classify_ticket)
builder.add_node("retrieve_context", retrieve_context)
builder.add_node("draft_reply", draft_reply)
builder.add_node("verify_reply", verify_reply)
builder.add_node("escalate_human", escalate_human)

builder.add_edge(START, "classify_ticket")
builder.add_edge("classify_ticket", "retrieve_context")
builder.add_edge("retrieve_context", "draft_reply")
builder.add_edge("draft_reply", "verify_reply")

builder.add_conditional_edges(
    "verify_reply",
    route_after_verification,
    {
        "end": END,
        "retry": "draft_reply",
        "escalate": "escalate_human"
    }
)

builder.add_edge("escalate_human", END)

agent = builder.compile()


# 12. RUN TICKET

def run_ticket(ticket_id, message):

    initial_state = {
        "ticket_id": ticket_id,
        "message": message,
        "category": "other",
        "retrieved_docs": [],
        "draft_reply": "",
        "critique": "",
        "attempts": 0,
        "status": "pending",
        "priority": "low",
        "approved": False,
        "audit_trail": []
    }

    result = agent.invoke(initial_state)

    print("\n========== FINAL RESULT ==========")
    print("Ticket ID:", result["ticket_id"])
    print("Category:", result["category"])
    print("Priority:", result["priority"])
    print("Attempts:", result["attempts"])
    print("Status:", result["status"])
    print("Final Reply:", result["draft_reply"])

    print("\n========== AUDIT TRAIL ==========")

    for event in result["audit_trail"]:
        print("-", event)

    return result


# 13. CLI AND DEMO TESTS

if __name__ == "__main__":

    print("\n===== SUPPORT TICKET TRIAGE AGENT =====")
    print("1. Run demo tests")
    print("2. Enter a new customer ticket")

    choice = input("\nEnter your choice (1/2): ").strip()

    if choice == "1":

        print("\nTEST 1: HAPPY PATH")
        run_ticket(
            "TKT001",
            "I forgot my password and cannot login."
        )

        print("\nTEST 2: RETRY")
        run_ticket(
            "TKT002",
            "I want a refund for my payment."
        )

        print("\nTEST 3: HIGH-RISK ESCALATION")
        run_ticket(
            "TKT003",
            "I was charged twice and suspect fraud."
        )

        print("\nTEST 4: AMBIGUOUS TICKET")
        run_ticket(
            "TKT004",
            "Something is wrong with my account, please help."
        )

        print("\nTEST 5: ORDER STATUS LOOKUP")
        run_ticket(
            "TKT005",
            "My payment for order ORD101 is not confirmed."
        )

        print("\nTEST 6: BUG TICKET")
        run_ticket(
            "TKT006",
            "My application has an error and is not working."
        )

    elif choice == "2":

        ticket_id = input("\nEnter Ticket ID: ").strip()
        message = input("Enter customer message: ").strip()

        if ticket_id and message:
            run_ticket(ticket_id, message)
        else:
            print("Ticket ID and message cannot be empty.")

    else:
        print("Invalid choice. Please select 1 or 2.")
