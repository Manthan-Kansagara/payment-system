import { useMutation } from "@tanstack/react-query";
import type { ReactNode } from "react";

/** A button that cannot be pressed twice and shows its own error. */
export function Action({
  onClick,
  children,
  busy = "Working…",
  className,
  disabled,
}: {
  onClick: () => Promise<unknown>;
  children: ReactNode;
  busy?: string;
  className?: string;
  disabled?: boolean;
}) {
  const action = useMutation({ mutationFn: onClick });
  return (
    <>
      <button
        type="button"
        className={className}
        disabled={disabled || action.isPending}
        onClick={() => action.mutate()}
      >
        {action.isPending ? busy : children}
      </button>
      {action.error && <Problem error={action.error} />}
    </>
  );
}

export function Problem({ error }: { error: Error }) {
  return (
    <p className="problem" role="alert">
      {error.message}
    </p>
  );
}

/** What to show while a query has no data yet. */
export function Waiting({ query }: { query: { error: Error | null } }) {
  return query.error ? <Problem error={query.error} /> : <p role="status">Loading…</p>;
}

const WORDS: Record<string, string> = {
  pending: "Waiting for payment",
  paid: "Paid",
  refunded: "Refunded",
  cancelled: "Cancelled",
};

export function Status({ of }: { of: { status: string; amount_refunded: number } }) {
  const partly = of.status === "paid" && of.amount_refunded > 0;
  return (
    <span className={`status ${of.status}`}>{partly ? "Partly refunded" : WORDS[of.status]}</span>
  );
}

const ICONS: Record<string, ReactNode> = {
  leaf: <path d="M12 52C8 26 26 10 54 10c0 28-16 44-38 40M12 56c6-18 16-28 30-36" />,
  spice: <path d="M32 8v48M8 32h48M15 15l34 34M49 15 15 49M32 24a8 8 0 1 0 0 16 8 8 0 0 0 0-16" />,
  peak: <path d="M4 52 24 16l12 20 8-12 16 28zM17 29l7 6 6-8M46 8a5 5 0 1 0 0 10 5 5 0 0 0 0-10" />,
  kettle: <path d="M16 26h30l6 28H10zM22 26c0-20 18-20 18 0M50 34l10-8M31 14V8" />,
  cup: <path d="M14 22h36l-6 34H20zM16 32h32M24 6c-5 5 5 6 0 11M38 6c-5 5 5 6 0 11" />,
  tag: <path d="M8 30 30 8h24v24L32 56zM44 14a4 4 0 1 0 0 8 4 4 0 0 0 0-8M22 34l10 10" />,
};

export function Icon({ name }: { name: string }) {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true">
      {ICONS[name] ?? ICONS.leaf}
    </svg>
  );
}
