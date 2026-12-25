"""A lost answer: retry without a key, then with a key."""


class Provider:
    def __init__(self) -> None:
        self.refunds: list[int] = []
        self.answers: dict[str, tuple[int, str]] = {}

    def refund(self, amount: int, key: str | None = None, lose_answer: bool = False) -> str:
        if key in self.answers:
            before, answer = self.answers[key]
            if before != amount:
                raise ValueError("same key, different request")
            return answer
        self.refunds.append(amount)
        answer = f"rfnd_{len(self.refunds)}"
        if key:
            self.answers[key] = (amount, answer)
        if lose_answer:
            raise TimeoutError  # the refund HAPPENED, but the caller cannot know
        return answer


for key in (None, "refund-42"):
    provider = Provider()
    try:
        provider.refund(500, key, lose_answer=True)
    except TimeoutError:
        provider.refund(500, key)
    print(f"key={key}: refunded {sum(provider.refunds)} in {len(provider.refunds)} refund(s)")

try:
    provider.refund(900, "refund-42")
except ValueError as error:
    print("reusing the key for another amount:", error)
