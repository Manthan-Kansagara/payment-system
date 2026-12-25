import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { AdminOrders, Job, Summary, Webhook } from "../api/types";
import { money, when } from "../components/format";
import { Action, Status, Waiting } from "../components/ui";

export function Admin() {
  const summary = useQuery({
    queryKey: ["admin", "summary"],
    queryFn: () => api<Summary>("GET", "/admin/summary"),
    refetchInterval: 10_000,
  });
  const s = summary.data;
  return (
    <>
      <h1>Payments</h1>
      {s && (
        <dl className="facts">
          <div>
            <dt>Received</dt>
            <dd>{money(s.received)}</dd>
          </div>
          <div>
            <dt>Refunded</dt>
            <dd>{money(s.refunded)}</dd>
          </div>
          <div>
            <dt>Paid orders</dt>
            <dd>{s.paid_orders}</dd>
          </div>
          <div>
            <dt>Waiting for payment</dt>
            <dd>{s.waiting_orders}</dd>
          </div>
          <div>
            <dt>Refunds in progress</dt>
            <dd>{s.refunds_in_progress}</dd>
          </div>
          <div className={s.failed_refunds ? "bad" : ""}>
            <dt>Failed refunds</dt>
            <dd>{s.failed_refunds}</dd>
          </div>
        </dl>
      )}
      {!!s?.failed_jobs && <FailedJobs />}
      <OrderTable />
      <Webhooks />
    </>
  );
}

function OrderTable() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const search = new URLSearchParams({ q, page: String(page), ...(status && { status }) });
  const orders = useQuery({
    queryKey: ["admin", "orders", q, status, page],
    queryFn: () => api<AdminOrders>("GET", `/admin/orders?${search}`),
    placeholderData: (previous) => previous,
  });
  const pages = Math.max(1, Math.ceil((orders.data?.total ?? 0) / 20));
  return (
    <section>
      <h2>Orders</h2>
      <div className="filters">
        <label>
          Search
          <input
            type="search"
            value={q}
            maxLength={100}
            placeholder="Order number, email or payment id"
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
          />
        </label>
        <label>
          Status
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">All</option>
            <option value="pending">Waiting for payment</option>
            <option value="paid">Paid</option>
            <option value="refunded">Refunded</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </label>
      </div>
      {!orders.data ? (
        <Waiting query={orders} />
      ) : orders.data.orders.length === 0 ? (
        <p>No orders match.</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Order</th>
                <th>Buyer</th>
                <th>Placed</th>
                <th>Status</th>
                <th className="amount">Total</th>
              </tr>
            </thead>
            <tbody>
              {orders.data.orders.map((o) => (
                <tr key={o.id}>
                  <td>
                    <Link to={`/admin/orders/${o.id}`}>#{o.number}</Link>
                  </td>
                  <td>{o.user.email}</td>
                  <td>{when(o.created_at)}</td>
                  <td>
                    <Status of={o} />
                  </td>
                  <td className="amount">{money(o.total, o.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <p className="pages">
          <button type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          Page {page} of {pages}
          <button type="button" disabled={page >= pages} onClick={() => setPage(page + 1)}>
            Next
          </button>
        </p>
      )}
    </section>
  );
}

function FailedJobs() {
  const client = useQueryClient();
  const jobs = useQuery({
    queryKey: ["admin", "jobs"],
    queryFn: () => api<Job[]>("GET", "/admin/jobs/failed"),
  });
  return (
    <section>
      <h2>Needs attention</h2>
      <ul className="rows">
        {jobs.data?.map((j) => (
          <li key={j.id}>
            <strong>{j.kind}</strong>
            <span>
              Gave up after {j.attempts} tries: {j.error}
            </span>
            <Action
              onClick={async () => {
                await api("POST", `/admin/jobs/${j.id}/retry`);
                await client.invalidateQueries({ queryKey: ["admin"] });
              }}
            >
              Try again
            </Action>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Webhooks() {
  const hooks = useQuery({
    queryKey: ["admin", "webhooks"],
    queryFn: () => api<Webhook[]>("GET", "/admin/webhooks"),
    refetchInterval: 10_000,
  });
  return (
    <details>
      <summary>Latest webhooks</summary>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Received</th>
              <th>Provider</th>
              <th>Event</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            {hooks.data?.map((h, i) => (
              <tr key={i}>
                <td>{when(h.received_at)}</td>
                <td>{h.provider}</td>
                <td>{h.type}</td>
                <td>{h.result ?? "waiting"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
