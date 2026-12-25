# Architecture

## The idea

The browser, webhooks and a scheduled check all call `payment_service.sync`. It asks the provider for the current state, locks the order and stores the result. No message is trusted for its content, so repeated, late and shuffled messages are harmless.

```mermaid
flowchart LR
    A["Browser came back"] --> S["sync"]
    B["Webhook, through a job"] --> S
    C["Scheduled job"] --> S
    S --> P["Provider: what is the state?"]
    P --> D[("Order, payment, refunds")]
```

## Decisions

| Decision | Reason | Cost |
|---|---|---|
| Fetch the state instead of using the webhook's body | No sequence problems, no personal data stored | One API call per event |
| Jobs in Postgres | They commit together with the data, no extra server | Not made for very high rates |
| Every refund goes through a job | One path for admins and automatic refunds, survives crashes | One or two seconds of delay |
| Stock is reserved when ordering | Nobody pays for something that is gone | Limits per buyer are needed |
| Unusable money is refunded at once | Nobody has to notice it first | Provider fees are lost |
| Stripe through its SDK, Razorpay through `httpx` | The Stripe SDK is typed and checks signatures; Razorpay needs six calls and a custom refund header | We maintain those six calls |
| Demo gateway speaks both real APIs | The same adapters run in tests and in production | It knows only documented behaviour |

## Locks

Sequence: buyer row, order row, payment rows, product rows by id. No lock or transaction stays open during a network call.

## Jobs

| Kind | Does | Repeats |
|---|---|---|
| `webhook` | Finds the payment and syncs it | |
| `sync` | Checks an open payment or a waiting refund | 1 minute to 6 hours, for 4 days |
| `refund` | Sends a refund; looks for an earlier one first when it is a retry | |
| `close` | Closes checkouts of an order that is paid or cancelled | |
| `expire` | Cancels an unpaid order | 15 minutes while a bank is working |
| `email` | Payment and refund emails | |

Errors are retried 12 times over about 3.5 hours. After that the job is shown on the admin page.

## Production notes

- Only nginx is public. Never publish port 8100.
- Behind a load balancer, set `real_ip_header` in `frontend/nginx.conf`, or all buyers share one rate limit.
- Run at least one worker, and alert on `failed_jobs` and `failed_refunds` in `GET /api/admin/summary`.
- Turn on automatic capture in the Razorpay dashboard. The shop also captures authorized payments itself.
