export type Config = {
  shop: string;
  currency: string;
  auth_mode: "demo" | "authkit";
  demo_payments: boolean;
  providers: { name: string; label: string }[];
};

export type Me = { id: string; name: string; email: string; is_admin: boolean };

export type Product = {
  id: string;
  slug: string;
  name: string;
  description: string;
  icon: string;
  price: number;
  tax_rate: number;
  stock: number;
};

export type OrderStatus = "pending" | "paid" | "refunded" | "cancelled";

export type OrderLine = {
  id: string;
  number: number;
  status: OrderStatus;
  currency: string;
  total: number;
  amount_refunded: number;
  created_at: string;
};

export type Refund = {
  id: string;
  amount: number;
  status: "queued" | "pending" | "processed" | "failed";
  created_at: string;
  processed_at: string | null;
};

export type Payment = {
  id: string;
  provider: string;
  status: "created" | "captured" | "closed";
  accepted: boolean;
  amount: number;
  method: string | null;
  last_error: string | null;
  in_progress: boolean;
  created_at: string;
  captured_at: string | null;
  refunds: Refund[];
};

export type Order = OrderLine & {
  tax: number;
  expires_at: string;
  paid_at: string | null;
  items: {
    product_id: string;
    name: string;
    unit_price: number;
    tax_rate: number;
    quantity: number;
  }[];
  payments: Payment[];
};

export type Checkout = {
  payment_id: string;
  provider: string;
  url: string | null;
  script: string | null;
  options: Record<string, unknown> | null;
};

type Buyer = { name: string; email: string };

export type AdminOrders = { orders: (OrderLine & { user: Buyer })[]; total: number };

export type AdminOrder = Omit<Order, "payments"> & {
  user: Buyer;
  payments: (Omit<Payment, "refunds"> & {
    provider_ref: string | null;
    provider_payment_id: string | null;
    refunds: (Refund & {
      reason: string;
      error: string | null;
      provider_refund_id: string | null;
    })[];
  })[];
  events: { message: string; created_at: string }[];
  refundable: number;
};

export type Summary = {
  received: number;
  refunded: number;
  paid_orders: number;
  waiting_orders: number;
  refunds_in_progress: number;
  failed_refunds: number;
  failed_jobs: number;
};

export type Job = {
  id: string;
  kind: string;
  key: string;
  attempts: number;
  error: string | null;
  failed_at: string;
};

export type Webhook = {
  provider: string;
  type: string;
  ref: string | null;
  received_at: string;
  result: string | null;
};
