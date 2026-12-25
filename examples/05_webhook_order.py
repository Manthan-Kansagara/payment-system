"""Webhooks arrive twice and in the wrong order. Compare two ways to handle them."""

import random

EVENTS = ["payment.failed", "payment.captured", "refund.processed"]
FINAL = {"paid": True, "refunded": True}  # what the provider knows at the end


def trust_the_message(events: list[str]) -> str:
    status = "pending"
    for event in events:
        status = {
            "payment.failed": "failed",
            "payment.captured": "paid",
            "refund.processed": "refunded",
        }[event]
    return status


def ask_the_provider(events: list[str]) -> str:
    status = "pending"
    for _ in events:  # the event is only a doorbell
        truth = FINAL
        status = "refunded" if truth["refunded"] else "paid" if truth["paid"] else "pending"
    return status


random.seed(7)
for handler in (trust_the_message, ask_the_provider):
    results = set()
    for _ in range(200):
        delivered = EVENTS + random.choices(EVENTS, k=2)  # some arrive again
        random.shuffle(delivered)
        results.add(handler(delivered))
    print(f"{handler.__name__}: {sorted(results)}")
