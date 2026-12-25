"""Fill the shop: python -m scripts.seed (safe to repeat; does not reset stock)"""

from sqlalchemy.dialects.postgresql import insert

from app.db.session import SessionLocal
from app.models import Product

# slug, name, description, icon, price in paise, GST percent, stock
PRODUCTS: list[tuple[str, str, str, str, int, int, int]] = [
    (
        "assam",
        "Assam Breakfast",
        "Malty black tea for milk and sugar. 250 g.",
        "leaf",
        34900,
        5,
        40,
    ),
    (
        "masala",
        "Masala Chai",
        "Assam with cardamom, ginger and clove. 200 g.",
        "spice",
        39900,
        5,
        25,
    ),
    ("darjeeling", "Darjeeling First Flush", "Light spring harvest. 100 g.", "peak", 89900, 5, 3),
    ("kettle", "Steel Kettle", "1.2 litres, whistles when ready.", "kettle", 149900, 18, 12),
    ("cups", "Kulhad Cups", "Six unglazed clay cups.", "cup", 59900, 12, 18),
    ("sticker", "Tea Garden Sticker", "The cheapest way to test a payment.", "tag", 1900, 18, 500),
]


def main() -> None:
    names = ("slug", "name", "description", "icon", "price", "tax_rate", "stock")
    rows = [dict(zip(names, product, strict=True)) for product in PRODUCTS]
    with SessionLocal() as db:
        db.execute(insert(Product).values(rows).on_conflict_do_nothing(index_elements=["slug"]))
        db.commit()
    print(f"{len(rows)} products ready")


if __name__ == "__main__":
    main()
