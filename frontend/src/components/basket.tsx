import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

type Lines = Record<string, number>; // product id -> quantity
type Basket = { lines: Lines; set: (id: string, quantity: number) => void; clear: () => void };

const KEY = "shop-basket";
const Context = createContext<Basket | null>(null);

function load(): Lines {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "{}");
  } catch {
    return {};
  }
}

export function BasketProvider({ children }: { children: ReactNode }) {
  const [lines, setLines] = useState(load);
  useEffect(() => localStorage.setItem(KEY, JSON.stringify(lines)), [lines]);
  const set = (id: string, quantity: number) =>
    setLines((old) => {
      const next = { ...old, [id]: Math.min(quantity, 20) };
      if (quantity < 1) delete next[id];
      return next;
    });
  return (
    <Context.Provider value={{ lines, set, clear: () => setLines({}) }}>
      {children}
    </Context.Provider>
  );
}

export function useBasket() {
  return useContext(Context)!;
}
