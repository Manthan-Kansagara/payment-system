import { api } from "../api/client";
import type { Checkout, Order } from "../api/types";

type Proof = { razorpay_payment_id: string; razorpay_signature: string };
type Popup = { open: () => void };
declare global {
  interface Window {
    Razorpay?: new (options: Record<string, unknown>) => Popup;
  }
}

function loadScript(src: string) {
  if (window.Razorpay) return Promise.resolve();
  return new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.onload = () => resolve();
    script.onerror = () => {
      script.remove(); // so that the next try loads it again
      reject(new Error("The payment window could not be loaded. Check your ad blocker"));
    };
    document.head.append(script);
  });
}

export const confirm = (paymentId: string, proof?: Proof) =>
  api<Order>("POST", `/payments/${paymentId}/confirm`, proof ?? {});

/**
 * Let the buyer pay. A redirect never returns: the browser leaves this page.
 * Closing the popup proves nothing, because a slow bank may still say yes. So the
 * server is asked in every case, and only its answer is shown.
 */
export async function pay(orderId: string, provider: string): Promise<Order> {
  const checkout = await api<Checkout>("POST", `/orders/${orderId}/payments`, { provider });
  if (checkout.url) {
    window.location.assign(checkout.url);
    return new Promise(() => {});
  }
  await loadScript(checkout.script!);
  const proof = await new Promise<Proof | undefined>((resolve) => {
    new window.Razorpay!({
      ...checkout.options,
      theme: { color: "#0f4c3a" },
      handler: resolve,
      modal: { ondismiss: () => resolve(undefined) },
    }).open();
  });
  return confirm(checkout.payment_id, proof);
}
