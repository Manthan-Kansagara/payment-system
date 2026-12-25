import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { Order, Product } from "../api/types";
import { useBasket } from "../components/basket";
import { money } from "../components/format";
import { Action, Icon, Waiting } from "../components/ui";

const KEY = "shop-order-key";

/** The same basket keeps the same key, even after a reload. A changed basket gets a new one. */
function orderKey(basket: string) {
  const saved = sessionStorage.getItem(KEY)?.split(" ");
  if (saved?.[0] === basket) return saved[1];
  const key = crypto.randomUUID();
  sessionStorage.setItem(KEY, `${basket} ${key}`);
  return key;
}

export function Shop() {
  const products = useQuery({
    queryKey: ["products"],
    queryFn: () => api<Product[]>("GET", "/products"),
  });
  const { lines, set } = useBasket();
  if (!products.data) return <Waiting query={products} />;
  return (
    <div className="shop">
      <section>
        <h1>Tea, and what you need to make it</h1>
        <ul className="tins">
          {products.data.map((p) => (
            <li key={p.id} className={`tin ${p.icon}`}>
              <Icon name={p.icon} />
              <h2>{p.name}</h2>
              <p>{p.description}</p>
              <div className="buy">
                <strong>{money(p.price)}</strong>
                <button
                  type="button"
                  disabled={(lines[p.id] ?? 0) >= Math.min(p.stock, 20)}
                  onClick={() => set(p.id, (lines[p.id] ?? 0) + 1)}
                  aria-label={`Add ${p.name}`}
                >
                  {p.stock === 0 ? "Sold out" : "Add"}
                </button>
              </div>
              {p.stock > 0 && p.stock <= 5 && <small>Only {p.stock} left</small>}
            </li>
          ))}
        </ul>
      </section>
      <BasketPanel products={products.data} />
    </div>
  );
}

function BasketPanel({ products }: { products: Product[] }) {
  const { lines, set, clear } = useBasket();
  const navigate = useNavigate();
  const client = useQueryClient();
  const chosen = products.filter((p) => lines[p.id]);
  const total = chosen.reduce((sum, p) => sum + p.price * lines[p.id], 0);

  async function order() {
    const items = chosen.map((p) => ({ product_id: p.id, quantity: lines[p.id] }));
    const key = orderKey(items.map((i) => `${i.product_id}=${i.quantity}`).join(","));
    try {
      const placed = await api<Order>(
        "POST",
        "/orders",
        { items, expected_total: total },
        { "Idempotency-Key": key },
      );
      sessionStorage.removeItem(KEY);
      clear();
      client.setQueryData(["order", placed.id], placed);
      navigate(`/orders/${placed.id}`);
    } catch (error) {
      // The price or stock changed while this page was open: show the new facts.
      if (error instanceof ApiError && error.status === 409)
        await client.invalidateQueries({ queryKey: ["products"] });
      throw error;
    }
  }

  return (
    <aside className="bill" aria-label="Basket">
      <h2>Your basket</h2>
      {chosen.length === 0 ? (
        <p>Nothing here yet. Add a tin to start.</p>
      ) : (
        <>
          <ul>
            {chosen.map((p) => (
              <li key={p.id}>
                <span>{p.name}</span>
                <span className="count">
                  <button
                    type="button"
                    aria-label={`One less ${p.name}`}
                    onClick={() => set(p.id, lines[p.id] - 1)}
                  >
                    −
                  </button>
                  {lines[p.id]}
                  <button
                    type="button"
                    aria-label={`One more ${p.name}`}
                    disabled={lines[p.id] >= Math.min(p.stock, 20)}
                    onClick={() => set(p.id, lines[p.id] + 1)}
                  >
                    +
                  </button>
                </span>
                <span className="amount">{money(p.price * lines[p.id])}</span>
              </li>
            ))}
          </ul>
          <p className="total">
            <span>Total, GST included</span>
            <strong>{money(total)}</strong>
          </p>
          <Action className="main" busy="Placing order…" onClick={order}>
            Place order
          </Action>
        </>
      )}
    </aside>
  );
}
