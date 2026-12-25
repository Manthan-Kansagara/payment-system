"""Money is always a whole number of the smallest unit: 49900 paise is Rs 499.00."""


def included_tax(amount: int, rate: int) -> int:
    """The tax inside a price that already includes it, rounded half up.

    Rs 118.00 at 18% contains Rs 18.00, not 18% of 118.
    """
    bottom = 100 + rate
    return (2 * amount * rate + bottom) // (2 * bottom)


def show(amount: int, currency: str) -> str:
    """For people, never for calculations. Assumes two decimals, which holds for INR and USD."""
    whole, part = divmod(amount, 100)
    digits = str(whole)
    if currency == "INR" and len(digits) > 3:  # Indian grouping: 12,34,567
        head, tail = digits[:-3], digits[-3:]
        groups: list[str] = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        digits = ",".join([*groups, tail])
    elif currency != "INR":
        digits = f"{whole:,}"
    return f"{'₹' if currency == 'INR' else currency + ' '}{digits}.{part:02d}"
