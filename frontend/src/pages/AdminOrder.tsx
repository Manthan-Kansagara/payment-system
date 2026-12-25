import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import type { AdminOrder } from "../api/types";
import { money, toPaise, when } from "../components/format";
import { Problem, Status, Waiting } from "../components/ui";

export function AdminOrderPage() {
  const { id } = useParams();
  const query = useQuery({
    queryKey: ["admin", "order", id],
    queryFn: () => api<AdminOrder>("GET", `/admin/orders/${id}`),
    refetchInterval: 3000,
  });
  if (!query.data) return <Waiting query={query} />;
  const o = query.data;
  return (
    <>
      <p>
        <Link to="/admin">All orders</Link>
      </p>
      <h1>
        Order #{o.number} <Status of={o} />
      </h1>
      <p>
        {o.user.name}, {o.user.email}. {o.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}.
        Total {money(o.total, o.currency)}, refunded {money(o.amount_refunded, o.currency)}.
      </p>
      <div className="split">
        <section>
          <h2>What happened</h2>
          <ol className="timeline">
            {o.events.map((e, i) => (
              <li key={i}>
                <time dateTime={e.created_at}>{when(e.created_at)}</time>
                {e.message}
              </li>
            ))}
          </ol>
        </section>
        {o.refundable > 0 && <RefundForm key={o.refundable} order={o} />}
      </div>
      <h2>Payments</h2>
      {o.payments.length === 0 && <p>The buyer has not opened a checkout yet.</p>}
      {o.payments.map((p) => (
        <section key={p.id} className="payment">
          <h3>
            {money(p.amount, o.currency)} at {p.provider}: {p.status}
            {p.status === "captured" && !p.accepted && ", not used for this order"}
          </h3>
          <p>
            <code>{p.provider_ref ?? "no checkout yet"}</code>{" "}
            {p.provider_payment_id && <code>{p.provider_payment_id}</code>}
          </p>
          {p.last_error && <p className="problem">{p.last_error}</p>}
          <ul className="rows">
            {p.refunds.map((r) => (
              <li key={r.id}>
                <strong>−{money(r.amount, o.currency)}</strong>
                <span>
                  {r.reason}
                  {r.error && `. ${r.error}`}
                </span>
                <span>{r.status}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function RefundForm({ order }: { order: AdminOrder }) {
  const client = useQueryClient();
  const [amount, setAmount] = useState((order.refundable / 100).toFixed(2));
  const [reason, setReason] = useState("");
  // Made once per form. If the answer gets lost and you press again, it is the same refund.
  const [id] = useState(() => crypto.randomUUID());
  const paise = toPaise(amount);
  const valid = paise !== null && paise > 0 && paise <= order.refundable;
  const refund = useMutation({
    mutationFn: () =>
      api("POST", `/admin/orders/${order.id}/refunds`, { id, amount: paise, reason }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["admin"] }),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    refund.mutate();
  };
  return (
    <form onSubmit={submit}>
      <h2>Refund</h2>
      <label>
        Amount in rupees, up to {money(order.refundable, order.currency)}
        <input
          inputMode="decimal"
          required
          value={amount}
          aria-invalid={!valid}
          onChange={(e) => setAmount(e.target.value)}
        />
      </label>
      <label>
        Reason, only for the team
        <input
          required
          minLength={3}
          maxLength={200}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <button type="submit" className="main" disabled={!valid || refund.isPending}>
        {valid ? `Refund ${money(paise, order.currency)}` : "Enter a valid amount"}
      </button>
      {refund.error && <Problem error={refund.error} />}
    </form>
  );
}
