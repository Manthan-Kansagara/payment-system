import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { Config, Order, OrderLine } from "../api/types";
import { money, when } from "../components/format";
import { confirm, pay } from "../components/pay";
import { Action, Problem, Status, Waiting } from "../components/ui";

export function Orders() {
  const orders = useQuery({
    queryKey: ["orders"],
    queryFn: () => api<OrderLine[]>("GET", "/orders"),
  });
  if (!orders.data) return <Waiting query={orders} />;
  return (
    <>
      <h1>Your orders</h1>
      {orders.data.length === 0 && (
        <p>
          You have not ordered yet. <Link to="/">Look at the teas</Link>
        </p>
      )}
      <ul className="rows">
        {orders.data.map((o) => (
          <li key={o.id}>
            <Link to={`/orders/${o.id}`}>Order #{o.number}</Link>
            <span>{when(o.created_at)}</span>
            <Status of={o} />
            <strong>{money(o.total, o.currency)}</strong>
          </li>
        ))}
      </ul>
    </>
  );
}

const busyRefund = (o: Order) =>
  o.payments.some((p) => p.refunds.some((r) => r.status === "queued" || r.status === "pending"));

export function OrderPage() {
  const { id } = useParams();
  const order = useQuery({
    queryKey: ["order", id],
    queryFn: () => api<Order>("GET", `/orders/${id}`),
    // The webhook may arrive while this page is open. Ask again until nothing can change soon.
    refetchInterval: ({ state: { data } }) =>
      data && (data.status === "pending" || busyRefund(data)) ? 3000 : false,
  });
  if (!order.data) return <Waiting query={order} />;
  const o = order.data;
  const refunds = o.payments.flatMap((p) =>
    p.refunds.filter((r) => r.status !== "failed").map((r) => ({ ...r, extra: !p.accepted })),
  );
  return (
    <div className="order">
      <article className="bill" aria-label={`Order ${o.number}`}>
        <h1>Order #{o.number}</h1>
        <p>{when(o.created_at)}</p>
        {o.status !== "pending" && (
          <p className={`stamp ${o.status}`} role="status">
            {o.status}
          </p>
        )}
        <ul>
          {o.items.map((i) => (
            <li key={i.product_id}>
              <span>{i.name}</span>
              <span className="count">
                {i.quantity} × {money(i.unit_price, o.currency)}
              </span>
              <span className="amount">{money(i.unit_price * i.quantity, o.currency)}</span>
            </li>
          ))}
        </ul>
        <p className="total">
          <span>Total</span>
          <strong>{money(o.total, o.currency)}</strong>
        </p>
        <p className="part">
          <span>GST inside this total</span>
          <span>{money(o.tax, o.currency)}</span>
        </p>
        {refunds.map((r) => (
          <p className="part" key={r.id}>
            <span>
              {r.extra ? "Extra payment returned" : "Refund"}
              {r.status !== "processed" && ", on its way"}
            </span>
            <span>−{money(r.amount, o.currency)}</span>
          </p>
        ))}
      </article>
      {o.status === "pending" ? <PayPanel order={o} /> : <Result order={o} />}
    </div>
  );
}

function Result({ order }: { order: Order }) {
  const paid = order.payments.find((p) => p.accepted);
  if (order.status === "cancelled")
    return (
      <section>
        <h2>This order was cancelled</h2>
        <p>If money still left your account, we send it back automatically.</p>
        <Link to="/">Back to the shop</Link>
      </section>
    );
  return (
    <section>
      <h2>{order.status === "refunded" ? "Your money is on its way back" : "Thank you"}</h2>
      {order.status === "refunded" ? (
        <p>Banks usually need 5 to 7 working days.</p>
      ) : (
        <p>We received your payment and sent you an email.</p>
      )}
      {paid && (
        <p>
          Paid {when(paid.captured_at!)} with {paid.provider === "stripe" ? "Stripe" : "Razorpay"} (
          {paid.method}).
        </p>
      )}
      <button type="button" onClick={() => print()}>
        Print receipt
      </button>
    </section>
  );
}

function PayPanel({ order }: { order: Order }) {
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  // The address is typed by anyone. Only a payment of this order may be used in a request.
  const returned = order.payments.find((p) => p.id === params.get("payment"))?.id ?? null;
  const asked = useRef(false);
  const [problem, setProblem] = useState<Error | null>(null);
  const config = useQuery({
    queryKey: ["config"],
    queryFn: () => api<Config>("GET", "/config"),
  });
  const show = (next: Order) => client.setQueryData(["order", order.id], next);

  useEffect(() => {
    if (!returned || asked.current) return;
    asked.current = true; // back from the redirect checkout: ask the server once
    confirm(returned)
      .then((next) => client.setQueryData(["order", order.id], next))
      .catch(setProblem)
      .finally(() => setParams({}, { replace: true }));
  }, [returned, client, order.id, setParams]);

  const waiting = returned !== null || order.payments.some((p) => p.in_progress);
  const declined = order.payments.findLast((p) => p.last_error && p.status === "created");
  return (
    <section>
      <h2>Pay {money(order.total, order.currency)}</h2>
      {waiting && !problem && (
        <p className="notice" role="status">
          Waiting for your bank to confirm. This page updates by itself. Do not pay again unless
          your bank says it failed.
        </p>
      )}
      {declined && !waiting && (
        <p className="problem" role="alert">
          {declined.last_error}. No money was taken. Try again or choose another way.
        </p>
      )}
      {problem && <Problem error={problem} />}
      <Countdown until={order.expires_at} />
      <div className="choices">
        {config.data?.providers.map((p) => (
          <Action
            key={p.name}
            className="main"
            busy={`Opening ${p.label}…`}
            onClick={async () => show(await pay(order.id, p.name))}
          >
            Pay with {p.label}
          </Action>
        ))}
      </div>
      {config.data?.demo_payments && <p>Demo payments are on. No real money moves.</p>}
      <Action
        className="plain"
        busy="Cancelling…"
        onClick={async () => show(await api<Order>("POST", `/orders/${order.id}/cancel`))}
      >
        Cancel order
      </Action>
    </section>
  );
}

function Countdown({ until }: { until: string }) {
  const left = () => Math.max(0, Math.floor((Date.parse(until) - Date.now()) / 1000));
  const [seconds, setSeconds] = useState(left);
  useEffect(() => {
    const timer = setInterval(() => setSeconds(left()), 1000);
    return () => clearInterval(timer);
  });
  if (seconds === 0) return <p>Time is up. The order is being cancelled.</p>;
  return (
    <p>
      We keep these items for you for{" "}
      <strong>
        {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
      </strong>
    </p>
  );
}
