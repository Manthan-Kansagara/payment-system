"""Why money is a whole number of paise, and how to find the GST inside a price."""

print("0.1 + 0.2 =", 0.1 + 0.2)
print("int(1.15 * 100) =", int(1.15 * 100), "paise, one paisa lost")


def included_tax(amount: int, rate: int) -> int:
    bottom = 100 + rate
    return (2 * amount * rate + bottom) // (2 * bottom)  # rounds half up without floats


for rupees, rate in ((118, 18), (349, 5), (19, 18)):
    paise = rupees * 100
    tax = included_tax(paise, rate)
    print(f"Rs {rupees} at {rate}%: tax {tax} paise, net {paise - tax} paise")
