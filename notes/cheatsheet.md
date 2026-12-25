# Online Payments Revision Cheat Sheet

Everything on a few pages for the night before.

## Words

| Word | One line |
|---|---|
| Authorization | The bank reserves the money |
| Capture | We take it: the order is paid |
| Settlement | It reaches our bank account |
| Issuer / acquirer | Buyer's bank / merchant's side bank |
| Idempotency key | Name of one intention; repeating it is safe |
| Webhook | Signed POST from provider to server |
| Outbox | Job saved in the same transaction as the data |
| Reconciliation | Compare our records with the provider's |
| Chargeback | The bank takes the money back after a complaint |

## The six rules

1. The server calculates the amount, in paise.
2. Only the provider's answer makes an order paid.
3. Browser, webhook and scheduled check call the same function.
4. No answer means unknown: retry with the same key.
5. Save the intention, commit, then call the provider.
6. Captured money that cannot be used is refunded at once.

## Two providers

| | Razorpay | Stripe |
|---|---|---|
| Object | Order `order_...` | Session `cs_...` |
| Payment id | `pay_...` | `pi_...` |
| Checkout | Popup, `checkout.js` | Redirect to `session.url` |
| Paid when | `captured` is true | `payment_status` is `paid` |
| Close it | Not possible | `expire` |
| Refund states | pending, processed, failed | pending, requires_action, succeeded, failed, canceled |
| Refund key | `X-Refund-Idempotency` | `Idempotency-Key` |
| INR minimum | ₹1.00 | ₹0.50 |
| Business in India | Open | By invitation |

## Signatures (all HMAC-SHA256)

| What | Message | Secret |
|---|---|---|
| Razorpay checkout | `order_id\|payment_id`, order id from our database | Key secret |
| Razorpay webhook | Raw body | Webhook secret |
| Stripe webhook | `t.body`, at most 5 minutes old | `whsec_...` |

## Numbers

| Item | Value |
|---|---|
| Razorpay webhook answer | 2xx within 5 s |
| Razorpay webhook retries | 24 hours, then disabled |
| Stripe webhook retries | up to 3 days |
| Uncaptured payment at Razorpay | refunded after 3 days |
| Razorpay settlement | T+2 domestic, T+7 international (working days) |
| Razorpay standard fee | 2% + 18% GST on the fee |
| Fee on ₹1,000 | ₹20 + ₹3.60 = ₹23.60 |
| Stripe session life | 30 minutes to 24 hours |
| Stripe idempotency key | kept at least 24 hours, 255 characters |
| Razorpay receipt | 40 characters |
| GST inside ₹118 at 18% | ₹18 |

## SQL to remember

```sql
-- Sell the last item once
UPDATE products SET stock = stock - 1 WHERE id = 1 AND stock >= 1 RETURNING id;

-- One worker per job
SELECT * FROM jobs WHERE done_at IS NULL AND failed_at IS NULL AND run_at <= now()
ORDER BY run_at LIMIT 1 FOR UPDATE SKIP LOCKED;

-- Only one payment pays for an order
CREATE UNIQUE INDEX uq_payments_accepted ON payments (order_id) WHERE accepted;
```

## What if

| Case | Answer |
|---|---|
| Browser never returns | Webhook |
| Webhook is lost | Scheduled check |
| Webhook arrives twice | Unique event, repeat-safe handler |
| Wrong sequence | Fetch the state, never go back from captured |
| Refund times out | Look for our id, then same key |
| Paid twice | Refund the second |
| Paid after cancelling | Refund; if only authorized, do not capture |
| Two admins refund | Lock the order, count waiting refunds |
| Double click | Key made by the browser |

## Security

| Topic | Remember |
|---|---|
| Card data | Never on our server; SAQ A |
| India, stored cards | Last four digits and issuer name only |
| India, two factors | Since 1 April 2026, with exceptions: one unique to the payment; SMS OTP still allowed |
| Public | Key id only |
| Compare | `hmac.compare_digest` |
| `success_url` | Proves nothing |

## Test data

| Data | Result |
|---|---|
| `success@razorpay`, `failure@razorpay` | UPI yes, no |
| `4100 2800 0000 1007`, OTP of 4 to 10 digits | Razorpay yes |
| `4100 2800 0006 0003` | Razorpay declined |
| `4242 4242 4242 4242` | Stripe yes |
| `4000 0000 0000 0002` | Stripe declined |
| `4000 0027 6000 3184` | Stripe asks for 3-D Secure |

## Traps

- "Complete" at Stripe is not always paid.
- A Stripe refund that succeeded can still fail later.
- Test and live mode have separate keys **and** webhooks.
- Parsing JSON before checking the signature breaks it.
- Tax inside a price is not price × rate.
- After a network call, lock and read again: the order may have changed.
- Razorpay's 400 "operation is in progress" means later, not no.
- A database lock during a network call can stop the shop.
