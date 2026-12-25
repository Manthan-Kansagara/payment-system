# Online Payments Learning Handbook

How a website takes money: from the "Pay" button to the bank and back, with Razorpay and Stripe. Every topic has a simple explanation, the technical definition, diagrams and code from a complete working shop.

> **Sources:** The code in this project (`backend/`, `frontend/`) and the official documentation of Razorpay, Stripe, the RBI and the PCI Security Standards Council, read in December 2026. The links are at the end.

> **Added:** Boxes marked like this are practical advice or warnings that go beyond the code. The project was tested with a local **demo gateway** that copies the parts of both APIs the shop uses. It was **not** run against real Razorpay or Stripe accounts, because that needs your own keys. Chapter 9 shows how to do that.

**Contents**

---

<!--pagebreak-->

## 1. How online payments work

### 1.1 Who is involved

> **In simple words:** You do not carry cash to the shop's bank yourself. You tell a trusted messenger, the messenger asks your bank, and the shop's bank gets the money later.

> **Technical definition:** A **payment gateway** collects the payment details and sends them to the banking networks. A **payment aggregator** also receives the money for many merchants and pays it out to them. Razorpay and Stripe do both jobs, so people simply say "payment gateway".

```mermaid
flowchart LR
    B["Buyer"] --> S["Your shop"]
    B --> G["Razorpay or Stripe"]
    S <--> G
    G --> N["Card network or UPI"]
    N --> I["Buyer's bank (issuer)"]
    G --> A["Your bank account"]
```

| Party | Job |
|---|---|
| **Merchant** | You. Sells something and wants to know: is it paid? |
| **Provider** (gateway, aggregator) | Shows the payment form, talks to the banks, pays you out |
| **Network** | Visa, Mastercard, RuPay or UPI. Carries the request between banks |
| **Issuer** | The buyer's bank. Says yes or no |
| **Acquirer** | The bank on the merchant's side, usually hidden behind the provider |

### 1.2 The life of one payment

> **In simple words:** A hotel first blocks an amount on your card, then takes it. For most shops the two steps happen together, but they are still two steps.

> **Technical definition:** **Authorization** reserves the money at the issuer. **Capture** takes it. **Settlement** moves it to the merchant's bank account. A **refund** sends captured money back.

```mermaid
flowchart LR
    C["Created"] --> A["Authorized"] --> P["Captured"] --> S["Settled"]
    C --> F["Failed"]
    A -->|"never captured"| X["Released to the buyer"]
    P --> R["Refunded"]
```

| Step | What it means for your order |
|---|---|
| Created | Nothing. The buyer only opened the form |
| Failed | Not paid. The buyer may try again on the same order |
| Authorized | The bank said yes, but the money is **not yours yet** |
| Captured | Paid. Now you can deliver |
| Settled | The provider sent the money to your bank account |

Razorpay settles domestic payments after **T+2 working days** and international ones after **T+7 working days** by default, where T is the capture date. A payment that is authorized but not captured within **3 days** is refunded automatically.

**Trap:** "Settled" is an accounting event. Do not wait for it before delivering, and do not treat "authorized" as paid.

### 1.3 UPI, cards and the second factor

With a card, the buyer types the details into the provider's form and then confirms with the bank (OTP or app; the international name is 3-D Secure). With UPI, the buyer approves in a UPI app with a PIN. In both cases **your server never sees the secret**.

In India, digital payments need at least **two different factors**, and for payments without a physical card at least one must be unique to that transaction. There are exceptions, for example small contactless payments and later payments of a mandate. The RBI directions of 25 September 2025 made this the rule from **1 April 2026**. SMS OTP is still allowed as one of the factors, but banks may also use app approval or biometrics.

What this means for your code: the buyer is away for a minute, on another page or in another app. They may never come back. The rest of this handbook is about that minute.

### 1.4 What it costs

| Item | Razorpay, standard plan |
|---|---|
| Domestic payments | 2% of the amount (corporate cards 2.15%) |
| International cards | up to 3% |
| GST | 18% **on the fee**, not on the payment |
| Setup, yearly and normal refund fees | none (instant refunds cost extra) |

For a payment of ₹1,000 the fee is ₹20 plus ₹3.60 GST, so ₹976.40 reaches you. Stripe states that its processing fee is **not returned** when you refund.

> **Added:** Prices change and larger shops negotiate. Check the pricing page before you calculate margins.

### 1.5 Razorpay or Stripe?

| Question | Razorpay | Stripe |
|---|---|---|
| Can an Indian business sign up? | Yes | **By invitation only** |
| UPI, RuPay, netbanking | Core products | Check what your account offers |
| Checkout used here | Popup on your page | Redirect to Stripe's page |
| Smallest INR payment | ₹1.00 | ₹0.50 |
| Main events | `payment.captured`, `order.paid` | `checkout.session.completed` |

For a shop in India, start with Razorpay. For customers in many countries, look at Stripe. This project supports both behind one interface.

## 2. Architecture and database

### 2.1 The parts

> **In simple words:** The API is the shop assistant who answers at once. The worker is the person in the back room who posts letters, checks with the bank and tidies up.

> **Technical definition:** A **synchronous** part (the API) answers the browser. An **asynchronous** part (the worker) runs saved jobs: webhooks, refunds, checks, emails and expiry. Both share one PostgreSQL database.

```mermaid
flowchart TB
    U["Browser: React"] --> W["nginx"]
    W --> API["API: FastAPI"]
    API --> DB[("PostgreSQL")]
    K["Worker"] --> DB
    API --> P["Razorpay, Stripe"]
    K --> P
    P -->|"webhooks"| W
    K --> M["Mail server"]
```

| Folder in `backend/app` | Holds |
|---|---|
| `api/` | Routes. They check who is asking and call a service |
| `services/` | The rules: orders, payments, webhooks, jobs |
| `gateways/` | One adapter per provider behind one interface |
| `models/` | Tables |
| `worker.py` | Takes jobs from the database and runs them |

### 2.2 One interface, two providers

The rest of the code never asks "is this Stripe?". It calls the same few methods:

| Method | Question it answers |
|---|---|
| `create` | Please open a checkout |
| `fetch` | What is the state of this checkout **right now**? |
| `capture` | Take the money that is on hold |
| `refund` | Send this much back |
| `close` | Stop accepting money, if possible |
| `read_webhook` | Is this message genuine, and which payment is it about? |

This is the **adapter pattern**. A third provider needs one more adapter file, its settings, and small additions in the frontend and the Content Security Policy. The rules for orders and refunds stay as they are.

### 2.3 The tables

```mermaid
erDiagram
    USERS ||--o{ ORDERS : places
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : "copied into"
    ORDERS ||--o{ PAYMENTS : "tried with"
    PAYMENTS ||--o{ REFUNDS : has
    ORDERS ||--o{ ORDER_EVENTS : logs
```

Two more tables have no foreign keys: `webhook_events` (what arrived) and `jobs` (what must still be done).

**Order and payment are different things.** An order is what the buyer wants. A payment is one try to pay for it. One order can have a Razorpay checkout that was abandoned and a Stripe checkout that worked.

| Table | Important columns |
|---|---|
| `orders` | `status`, `total`, `amount_refunded`, `expires_at`, `idempotency_key` |
| `payments` | `provider_ref` (`order_...`, `cs_...`), `provider_payment_id` (`pay_...`, `pi_...`), `status`, `accepted` |
| `refunds` | `amount`, `status`, `provider_refund_id`, `reason`, `created_by` |
| `order_items` | A **copy** of name, price and tax rate at the time of sale |

**Trap:** If `order_items` only points to `products`, tomorrow's price change rewrites yesterday's receipt.

### 2.4 States

```mermaid
stateDiagram-v2
    [*] --> pending: order placed, stock reserved
    pending --> paid: money captured
    pending --> cancelled: buyer cancels or 30 minutes pass
    paid --> refunded: everything sent back
    refunded --> paid: the bank returned the refund
    cancelled --> [*]
```

A partial refund leaves the order `paid` and only raises `amount_refunded`. A failed card changes nothing: the order is still `pending`, and the buyer can try again.

### 2.5 Let the database say no

Code has bugs, and two servers can run the same code at the same moment. The last guard is a constraint:

| Rule | Constraint |
|---|---|
| Stock never goes below zero | `CHECK (stock >= 0)` |
| Only one payment pays for an order | Unique index on `order_id` where `accepted` |
| One open checkout per provider | Unique index on `(order_id, provider)` where `status = 'created'` |
| A webhook is stored once | Unique `(provider, event_id)` |
| The stored refund sum stays within the total | `CHECK (amount_refunded BETWEEN 0 AND total)` |

An index with a `WHERE` is called a **partial index**. It is the easiest way to say "at most one active row".

## 3. Money, GST, orders and stock

### 3.1 Money is a whole number

> **In simple words:** Count coins, not decimals. ₹499.00 is 49900 paise.

> **Technical definition:** Amounts are stored as integers in the currency's **smallest unit** (minor unit). Both providers expect the same format in their APIs.

```python
print("0.1 + 0.2 =", 0.1 + 0.2)
print("int(1.15 * 100) =", int(1.15 * 100), "paise, one paisa lost")
```

```text
0.1 + 0.2 = 0.30000000000000004
int(1.15 * 100) = 114 paise, one paisa lost
```

Convert to rupees only when a person reads it. When a person types an amount, convert the **text** to paise, not a float.

> **Added:** Not every currency has two decimals. The Japanese yen has none: 500 means ¥500. Check the provider's currency list before you add one.

### 3.2 GST inside the price

Indian shop prices usually already include GST. The tax inside is **not** price × rate:

- Price with tax: ₹118 at 18%
- Tax inside: 118 × 18 / 118 = **₹18**, and the net price is ₹100
- Wrong: 118 × 18% = ₹21.24

```python
def included_tax(amount: int, rate: int) -> int:
    bottom = 100 + rate
    return (2 * amount * rate + bottom) // (2 * bottom)  # rounds half up without floats
```

> **Added:** The shop shows the GST part, but its receipt is **not a legal tax invoice**. A tax invoice also needs your GSTIN, HSN codes, the CGST/SGST/IGST split and continuous numbering. Ask an accountant.

### 3.3 Never trust the browser's price

The browser sends product ids and quantities. The server reads the prices from its own database and adds them up.

The shop also sends `expected_total`, the number the buyer saw. It is used for one thing only: if it differs from the server's total, the order is refused with `price_changed`. So nobody pays a price they did not see, and nobody can choose their own price.

### 3.4 Selling the last item once

> **In simple words:** Two people see one tin on the shelf. Looking is not taking. Only the hand that takes it wins.

The wrong way reads the stock, checks it and writes the new number. Two buyers can both read "1" before either writes. The right way checks and subtracts in **one statement**:

```sql
UPDATE products SET stock = stock - 1
WHERE id = 1 AND active AND stock >= 1
RETURNING name, price;
```

If no row comes back, it is sold out. The test sends 12 orders for the last item, 8 at a time: 1 succeeds, 11 get "out of stock".

**Trap:** Baskets with several products can **deadlock**. Asha locks tea and waits for the pot, Meera locks the pot and waits for tea. The fix is to update products always in the same sequence, here sorted by id.

### 3.5 Reserve, then release

When is stock taken? If you wait for the payment, you can receive money for something that is gone. So the order reserves stock at once and has a deadline of 30 minutes. A job then cancels unpaid orders and returns the stock.

Reserving is free for the buyer, so it needs limits: here at most 5 open orders and 20 units of each product per person. The check first locks the buyer's row. Without that lock, 30 requests at the same moment all see "0 open orders" and all pass.

## 4. Checkout

### 4.1 Two shapes

| | Popup (Razorpay Standard Checkout) | Redirect (Stripe Checkout) |
|---|---|---|
| Buyer sees | A window over your page | Stripe's own page |
| You load | `checkout.js` | Nothing |
| Server creates | An **order** | A **session** |
| Browser returns with | Payment id and signature | Only the address you chose |
| Proof | Signature, then ask the server | Ask the server |

### 4.2 Razorpay step by step

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Shop server
    participant R as Razorpay
    B->>S: Pay order 1007 with Razorpay
    S->>R: Create order (amount, receipt)
    R-->>S: order_abc
    S-->>B: Public key, order_abc
    B->>R: Popup: buyer pays
    R-->>B: payment id, signature
    B->>S: Confirm with payment id, signature
    S->>S: Check signature with OUR order id
    S->>R: Which payments has order_abc?
    R-->>S: Captured, amount
    S-->>B: Paid
    R->>S: Webhook payment.captured
```

**1. The server creates the order.** The amount is fixed here, on the server.

```python
body = {
    "amount": payment.amount,       # paise
    "currency": payment.currency,
    "receipt": payment.id.hex,      # at most 40 characters, unique
    "notes": {"order": title},
}
```

**2. The browser opens the popup.** It gets the key **id**, which is public. The key **secret** never leaves the server.

```javascript
new window.Razorpay({
  ...checkout.options,              // key, order_id, amount, currency, prefill
  handler: resolve,                 // called after a successful payment
  modal: { ondismiss: () => resolve(undefined) },   // the buyer closed it
}).open();
```

**3. The server checks and asks.** See chapter 5 for the signature.

One Razorpay order can have **many payments**: two declined cards and then a UPI payment that works. After one is captured, the order accepts no more.

### 4.3 Stripe step by step

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Shop server
    participant T as Stripe
    B->>S: Pay order 1007 with Stripe
    S->>T: Create Checkout Session
    T-->>S: cs_abc and its url
    S-->>B: url
    B->>T: Whole page moves to Stripe
    T-->>B: Back to success_url
    B->>S: Did payment 42 work?
    S->>T: Retrieve cs_abc
    T-->>S: payment_status = paid
    S-->>B: Paid
    T->>S: Webhook checkout.session.completed
```

```python
client.v1.checkout.sessions.create(
    params={
        "mode": "payment",
        "ui_mode": "hosted_page",
        "line_items": [{"quantity": 1, "price_data": {...}}],
        "success_url": f"{page}?payment={payment.id}",
        "cancel_url": page,
        "expires_at": ...,          # 30 minutes to 24 hours from now
    },
    options={"idempotency_key": f"checkout-{payment.id}"},
)
```

| Session field | Values |
|---|---|
| `status` | `open`, `complete`, `expired` |
| `payment_status` | `unpaid`, `paid`, `no_payment_required` |

**Trap:** `status = complete` with `payment_status = unpaid` is possible. The buyer finished, but a slow method such as a bank debit has not. Deliver only when it is **paid**.

**Trap:** Arriving at `success_url` proves nothing. Anyone can type that address.

> **Added:** Do not send `payment_method_types`. Without it, Stripe shows the methods that fit the buyer, and you manage them in the dashboard. This is in Stripe's own guidance.

### 4.4 Three doors, one function

The most important idea of the project:

```mermaid
flowchart TB
    A["Browser came back"] --> S
    B["Webhook arrived"] --> S
    C["Scheduled check"] --> S
    S["sync: ask the provider, lock the order, store the truth"] --> D{"Captured and still needed?"}
    D -->|"yes"| P["Order paid, email"]
    D -->|"no"| R["Refund automatically"]
    S --> N["Not captured: wait"]
```

| Door | Good at | Fails when |
|---|---|---|
| Browser | Fast answer for the buyer | The tab is closed, the phone loses signal |
| Webhook | Works without the buyer | Your server was down, wrong address, wrong secret |
| Scheduled check | Finds everything the others missed | It is only slow |

`sync` does not believe any of them. It asks the provider for the current state. That is why it can run once or ten times, in any sequence, with the same result.

### 4.5 What the buyer should see

| Situation | Good behaviour |
|---|---|
| Card declined | Say why, say that no money was taken, keep the order open |
| Popup closed | Show the pay buttons again |
| Bank is slow | "Waiting for your bank. Do not pay again." The page updates by itself |
| Time is up | Order cancelled, stock released |

## 5. Signatures and webhooks

### 5.1 What a webhook is

> **In simple words:** Instead of calling the bank every minute, you leave your phone number. They call you when something happens.

> **Technical definition:** A **webhook** is an HTTP POST from the provider to your server about an event. It has no login. A signature proves who sent it.

### 5.2 HMAC in one minute

> **In simple words:** Both sides know a secret word. The sender mixes the message with it and adds the result. Without the word, nobody can make the right result for a changed message.

> **Technical definition:** An **HMAC** is a keyed hash. Here it is HMAC-SHA256: `signature = HMAC(secret, message)`. The receiver calculates it again and compares.

There are three signatures. They differ in message and secret:

| Signature | Message | Secret | Where |
|---|---|---|---|
| Razorpay checkout | `order_id + "\|" + payment_id` | API key secret | From the browser |
| Razorpay webhook | Raw body | Webhook secret | `X-Razorpay-Signature` |
| Stripe webhook | `timestamp + "." + raw body` | Endpoint secret `whsec_...` | `Stripe-Signature: t=...,v1=...` |

Output of `examples/02_signatures.py`:

```text
checkout, right order: True
checkout, other order: False
webhook, raw body: True
webhook, one space added: False
stripe, now: accepted
stripe, replayed after 10 minutes: refused, too old
stripe, changed amount: refused, wrong signature
```

### 5.3 Four mistakes with signatures

1. **Parsing first.** `json.loads` and `json.dumps` change spaces, so the signature no longer fits. Check the **raw bytes**.
2. **Using the browser's order id.** A buyer pays for a ₹19 sticker and sends that valid proof for the ₹1,499 kettle. Use the order id from **your** database, and the proof fails.
3. **Comparing with `==`.** It stops at the first different character, and the time tells an attacker how far they got. Use `hmac.compare_digest`.
4. **Mixing up secrets.** The Razorpay webhook secret is not the API key secret. Each Stripe endpoint has its own secret, and so does the Stripe CLI.

### 5.4 Receive fast, work later

```mermaid
sequenceDiagram
    participant P as Provider
    participant A as API
    participant D as Database
    participant W as Worker
    P->>A: POST webhook
    A->>A: Check signature of the raw body
    A->>D: Save event and job in one transaction
    A-->>P: 200
    W->>D: Take the job
    W->>P: What is the state now?
    P-->>W: Captured
    W->>D: Order paid
```

| Fact | Razorpay | Stripe |
|---|---|---|
| Must answer with | 2xx within **5 seconds** | 2xx, quickly |
| Tries again for | **24 hours**, then the webhook is **disabled** | Up to **3 days** in live mode |
| Same event twice? | Yes, at least once | Yes, sometimes |
| In the right sequence? | Not guaranteed | Not guaranteed |
| Public address needed? | Yes, no `localhost` | Yes, or the Stripe CLI |

So a webhook handler must survive **repeats** and **shuffled sequence**. Example: `payment.failed` can arrive after `payment.captured`. If you copy the message into the status, a paid order becomes "failed".

`examples/05_webhook_order.py` delivers the same three events 200 times, shuffled and repeated. It prints every final status that came out:

```text
trust_the_message: ['failed', 'paid', 'refunded']
ask_the_provider: ['refunded']
```

> **Added:** Razorpay also sends an event id in `x-razorpay-event-id`. That header is **not** covered by the signature. This project uses a hash of the signed body as the event id, so an old message cannot be replayed as a new one.

### 5.5 Which events to choose

- **Razorpay payments:** `payment.authorized`, `payment.captured`, `payment.failed`, `order.paid`
- **Razorpay refunds:** `refund.processed`, `refund.failed`
- **Stripe sessions:** `checkout.session.completed`, `checkout.session.expired`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`
- **Stripe refunds:** `refund.created`, `refund.updated`, `refund.failed`

## 6. Idempotency, retries and background jobs

### 6.1 "No answer" is not "no"

> **In simple words:** You send a letter with money and hear nothing. Was the letter lost, or only the reply? If you send again, you may pay twice.

> **Technical definition:** An operation is **idempotent** when doing it several times has the same effect as doing it once. An **idempotency key** is a unique name for one intention. The server does the work once per key and repeats the saved answer.

Output of `examples/03_idempotency.py`, where the first answer gets lost:

```text
key=None: refunded 1000 in 2 refund(s)
key=refund-42: refunded 500 in 1 refund(s)
reusing the key for another amount: same key, different request
```

| Answer | Meaning | What the code does |
|---|---|---|
| 2xx | Done | Save the result |
| 400 | A clear no | Stop and tell a person (automatic refunds try again, see 7.1) |
| Timeout, 5xx, 429 | **Unknown** | Try again later with the **same key** |

In the code these are two exceptions: `GatewayRejected` and `GatewayUnavailable`.

### 6.2 Keys in this project

| Action | Key | Who makes it |
|---|---|---|
| Place an order | `Idempotency-Key` header, one per basket | Browser |
| Razorpay order | `receipt` = our payment id | Server |
| Stripe session | `checkout-{payment id}` | Server |
| Razorpay refund | `X-Refund-Idempotency` = our refund id | Server |
| Stripe refund | `refund-{refund id}` | Server |
| Refund by an admin | Refund id made by the form | Browser |

Rules: make the key **before** the first try, save it, and send **identical** parameters with it. Stripe refuses the same key with other parameters. That is why the session's `expires_at` is calculated from the saved creation time and not from "now".

**Trap:** Keys do not live for ever. Stripe may forget them after **24 hours**. Before a second try, the worker therefore looks for a refund that carries our id in its `notes` or `metadata`.

### 6.3 Commit, call, save

```mermaid
flowchart LR
    A["1. Save the intention and commit"] --> B["2. Call the provider with its key"] --> C["3. Save the answer"]
    B -.->|"crash or timeout"| D["Try again: same row, same key"]
    D --> B
```

**Trap:** Do not keep a database transaction open during the network call. If the provider takes 10 seconds, a lock and a connection are blocked for 10 seconds. A few such calls stop the whole shop.

### 6.4 The outbox: a job queue in the database

> **In simple words:** Write the to-do note on the same page as the decision. Then you cannot have one without the other.

> **Technical definition:** A **transactional outbox** saves the message to be sent in the same transaction as the data. A worker sends it afterwards.

```text
commit, then send: paid []
outbox: paid ['email']
```

In the first line (`examples/06_outbox.py`) the program crashes between the commit and the email: the order is paid, and the email is lost for ever. In the second line the job was saved together with the order, so the worker still finds it.

The worker takes jobs with this query:

```sql
SELECT * FROM jobs
WHERE done_at IS NULL AND failed_at IS NULL AND run_at <= now()
ORDER BY run_at LIMIT 1
FOR UPDATE SKIP LOCKED;
```

`SKIP LOCKED` lets several workers share one table: each skips the rows another one holds.

| Situation | What happens |
|---|---|
| The worker crashes during a job | The job is free again after 2 minutes |
| The job fails | It waits 10 s, 20 s, 40 s and so on, at most 1 hour |
| It fails 12 times | It stops and appears on the admin page |
| The same job is requested twice | One waiting job, thanks to a partial unique index |

Such a queue runs every job **at least once**. "Exactly once" does not exist across two systems, so every handler must be safe to repeat.

> **Added:** An email can arrive twice if the worker crashes right after sending. That is acceptable. Money must not move twice, so refunds have keys.

### 6.5 Locks

Two workers may handle two webhooks for the same order at the same moment. Before any change the code locks the order row with `SELECT ... FOR UPDATE`. The second one waits, then sees the new state and has nothing to do.

After the lock, the code reads the row **again**. A captured payment never goes back to "created", even if an older answer from the provider arrives last.

### 6.6 What changes while you wait

A network call takes a second. In that second the rest of the shop goes on working. An independent review of this project found these bugs. Each one has a test in `backend/tests/test_races.py` now.

| During the call | Bug | Fix |
|---|---|---|
| The order is cancelled while a checkout is being created | The buyer could still pay for a dead order | Lock again, look at the order, close the checkout |
| The refund webhook is faster than the refund answer | The old answer changed "processed" back to "pending" | Read the row again after getting the lock |
| Try 1 is lost, try 2 is refused, but try 1 did work | "Failed" was final, so an admin could refund twice | The provider's word beats our own conclusion |
| Money arrives while an old payment is being closed | A paid payment became "closed" | Close only under the lock, after reading again |

> **In simple words:** After every phone call, look at the table again. Somebody may have moved the papers.

**Trap:** Not every 400 means "no". Razorpay answers 400 with "another payment operation is in progress" when two refunds of one payment meet. That one means "later".

> **Added:** Stripe repeats its saved answer for a key, even a 500, for at least 24 hours. If a refund keeps failing like that, retry the job from the admin page one day later.

## 7. Refunds, late money and reconciliation

### 7.1 Refunds

```mermaid
stateDiagram-v2
    [*] --> queued: an admin or a rule decides
    queued --> pending: provider accepted it
    queued --> processed
    queued --> failed: provider said no to an admin
    pending --> processed: money sent
    pending --> failed
    processed --> failed: the bank sent it back
    failed --> processed: an earlier try did work
```

| Rule | Why |
|---|---|
| Refund the **payment**, not the card | The provider knows where the money came from |
| Add up all refunds that did not fail, also waiting ones | Otherwise two admins can refund 60% each |
| Lock the order before adding up | Two clicks at the same moment |
| Calculate `amount_refunded` from the rows each time | Adding on every event counts repeated events twice |
| Give the reason and the person | Every refund is money leaving the company |

Refunds can also be made in the provider's dashboard. `sync` reads the provider's list of refunds, finds the unknown one and adds it.

If the provider refuses an **automatic** refund, usually because the account balance is too low, the job tries again for about 3.5 hours. Then the admin page lists it with a retry button. An admin's own refund fails at once, because a person is there to see it.

**Trap:** At Stripe, a refund that succeeded can still fail later. A bank account can be closed, and the refund comes back. Razorpay calls `processed` final. Then the order must be `paid` again.

### 7.2 Money that arrives at the wrong moment

| Case | How it happens | What the shop does |
|---|---|---|
| **Paid twice** | Two tabs, two providers | First one pays the order, second one is refunded |
| **Paid after cancelling** | UPI approved after 30 minutes | Refund, stock stays released |
| **Wrong amount** | A bug or a changed order | Refund, order stays open |
| **More than expected** | "Customer pays the fee" is switched on at Razorpay | Counts as a wrong amount, so leave it off |
| **On hold for a dead order** | Authorized after cancelling | Do **not** capture. The provider releases it. With automatic capture on, Razorpay captures it anyway, and the shop refunds it |

All these cases use one rule: *if captured money cannot be used, send it back at once and write down why.* Nobody has to notice it first.

Stripe sessions can be closed with `expire`. Razorpay orders cannot be closed, so late payments are normal there and the rule is necessary.

### 7.3 Cancelling carefully

1. Close the checkout at the provider, if possible.
2. Then ask one last time: is there money? The other way round, a payment could slip in between.
3. If yes, the order is paid and stays paid.
4. If Stripe says the bank is still working, do not cancel. The expiry job asks again after 15 minutes. A Razorpay order is cancelled, and late money is refunded.
5. If no, cancel and return the stock.

### 7.4 Reconciliation

> **In simple words:** At closing time you compare the till with the receipts.

> **Technical definition:** **Reconciliation** compares your records with the provider's and explains every difference.

This project checks **every open payment** again after 1 minute and then less and less often, for 4 days. Razorpay itself asks the banks for up to 3 days.

> **Added:** Accounting needs one more level: compare the provider's **settlement report** with the bank statement. The formula at Razorpay is: settlement = payments ± adjustments − refunds − fee − tax − transfers. This project does not do that.

### 7.5 Disputes

A **chargeback** is a refund forced by the buyer's bank: "I did not buy this." You get a deadline to send evidence such as the receipt, the delivery proof and the emails. Stripe names 7 to 21 days as usual and says buyers can usually complain within 120 days of the payment. Razorpay has the phases fraud, retrieval, chargeback, pre-arbitration and arbitration.

What helps: a clear name on the bank statement, easy refunds, and the event list of each order as evidence.

## 8. Security and rules

### 8.1 Card data stays away from you

> **In simple words:** What you never hold, nobody can steal from you.

> **Technical definition:** **PCI DSS** is the security standard for everyone who stores, processes or transmits card data. **SAQ A** is the short self-assessment for merchants who have outsourced all of that to a validated provider.

With a popup or redirect, the card number never touches your server. If you build your own card form and send the number to your backend, you need the full programme.

Since 31 March 2025, SAQ A no longer contains requirements 6.4.3 and 11.6.1 about scripts on payment pages. In exchange, merchants who **embed** the provider's form, such as the Razorpay popup, must confirm that their site is **not open to script attacks**. PCI FAQ 1588 explains how: protections like those two requirements, or a confirmation from the provider. A plain redirect, such as Stripe Checkout, is not affected. A strict **Content Security Policy** (CSP) helps, but may not be enough alone:

```text
script-src 'self' https://*.razorpay.com; frame-src https://*.razorpay.com
```

In India there is one more rule: only card issuers and card networks may store the actual card number for online payments. Everyone else may keep the **last four digits and the issuer's name**. "Saved cards" are therefore **tokens**, and the provider handles them.

### 8.2 Threats and answers

| Attack | Answer |
|---|---|
| Change the price in the browser | Server calculates the total |
| Fake webhook | HMAC on the raw body |
| Replay an old webhook | Time limit (Stripe), event id, repeat-safe handler |
| Use one proof for another order | Signature is checked with our own order id |
| Open somebody else's order | Check the owner, answer 404 |
| Reserve the whole stock | Limits per buyer, checked under a lock |
| Make us call the provider all the time | Rate limit per buyer in nginx, no call for paid orders |
| Stolen admin account | Second factor for admins, reason and name on refunds |
| Leaked key | `.env` is not in git, restricted keys, change the key at once |

**Trap:** Count requests per signed-in buyer, not only per address. Mobile networks put many buyers behind one address, and a tight limit there blocks honest customers. The browser tests found this here.

### 8.3 Keys

| Key | Example | May the browser see it? |
|---|---|---|
| Razorpay key id | `rzp_test_...`, `rzp_live_...` | Yes |
| Razorpay key secret | | **No** |
| Stripe secret or restricted key | `sk_...`, `rk_...` | **No** |
| Webhook secrets | `whsec_...` | **No** |

Prefer a Stripe **restricted key** that can only do what the shop needs. If it leaks, the damage is smaller.

### 8.4 Settings that refuse to start

The likeliest accident is not a hacker but a forgotten setting. The program therefore does not start when:

- live keys are used without `APP_ENV=production`
- the password-free demo sign-in is on and the address is not `localhost`
- a provider has a key but no webhook secret
- production uses the demo gateway, test keys, plain http or a default password

> **Added:** The independent review of this project found the first case: with live keys and a forgotten `APP_ENV`, anyone could have signed in as the demo admin and made real refunds.

### 8.5 Personal data

Webhook bodies contain names, emails and phone numbers. Because the shop asks the provider anyway, it stores only technical data: provider, event type, event id, payment reference, time and result. What you do not store needs no protection and no deletion.

### 8.6 Who is the buyer?

Sign-in is a separate job. In `AUTH_MODE=authkit` the shop passes the token to the auth system (`GET /api/me`) and gets the user back. The shop never knows the signing secret, and a blocked user is out at once. An admin needs the permission `payments:manage` **and** a login with a second factor.

> **Added:** Two parts are missing before this shop can go live: the web app has no login page for this mode, and the auth system does not define the permission `payments:manage` yet.

## 9. Testing and going live

### 9.1 What to test

The normal payment is the easy part. These tests found or prevent the expensive mistakes:

| Test | Expected |
|---|---|
| Pay, but the browser never returns | The webhook marks the order as paid |
| The webhook is lost too | The scheduled check finds the money |
| Webhooks repeated and reversed | Paid once, one email |
| Proof of a cheap order for an expensive one | Refused |
| Pay with both providers | One accepted, one refunded |
| Pay after cancelling | Refunded, stock unchanged |
| The refund answer is lost, and the key is forgotten | One refund |
| 12 orders, last item | One order |
| Double click everywhere | One order, one checkout, one refund |

### 9.2 The demo gateway

`backend/scripts/demo_gateway.py` answers the API calls of both providers, shows a payment page and sends **really signed** webhooks. Its buttons play the difficult cases: decline, lost connection, slow bank.

A copy is never perfect: it only knows the behaviour that its author read about. So the next step is test mode.

### 9.3 Real test mode

1. Create a Razorpay account and switch to **Test Mode**. For Stripe, use a **sandbox**.
2. Get the webhook secrets **first**, because the app refuses a provider without one. Stripe: `stripe listen --all-snapshot --forward-to localhost:8100/api/webhooks/stripe` prints it (CLI 1.51 or newer).
3. Razorpay: you choose the secret when you create the webhook. It needs a public address. `localhost` and some tunnel services such as ngrok.io are refused. The documentation suggests **zrok**.
4. Copy `.env.example` to `.env`, set `PAYMENT_BACKEND=real` and add keys and secrets. With Docker, also set `PAYMENT_ORIGINS=https://*.razorpay.com` and use port 8180 instead of 8100.
5. In `backend`, run `uv run python -m scripts.check_keys`. It opens one unpaid checkout per provider and reads it back.
6. Pay with test data.

| Test data | Result |
|---|---|
| Razorpay UPI `success@razorpay` | Success |
| Razorpay UPI `failure@razorpay` | Failure |
| Razorpay Visa `4100 2800 0000 1007` | Success. OTP: 4 to 10 digits |
| Razorpay Visa `4100 2800 0006 0003` | Declined |
| Stripe `4242 4242 4242 4242` | Success |
| Stripe `4000 0000 0000 0002` | Declined |
| Stripe `4000 0027 6000 3184` | Always asks for 3-D Secure |
| Stripe `4000 0000 0000 5126` | The refund first works, then fails |

Use any future date and any CVV.

### 9.4 Going live

| Before the first real payment | Done when |
|---|---|
| Login page and `payments:manage` for `AUTH_MODE=authkit` | A buyer and an admin can sign in |
| Business check (KYC) at the provider | Live mode is active |
| Live keys in a secret store, never in git | The app starts with `APP_ENV=production` |
| Webhook created **in live mode** with its own secret | A test event gets 200 |
| Automatic capture is on in the dashboard | A payment becomes captured by itself |
| Terms, privacy, refund and contact pages | They are linked in the footer |
| Backups, and one tested restore | You restored it once |
| Alerts for failed jobs and refunds | Somebody receives them |
| One real payment of ₹19 and its refund | The money came back |

**Trap:** Test mode and live mode are separate worlds. Keys, webhooks and settings must be created twice.

### 9.5 When something goes wrong

| Symptom | First look |
|---|---|
| Buyer paid, order still pending | Order page in the admin area, then "Latest webhooks" |
| No webhook arrives | Address, live or test mode, is it disabled after 24 hours of errors? |
| Webhook answers 400 | Wrong secret, or something changed the body |
| Refund failed | Its error text; often too little balance |
| Everything waits | Is the worker running? |

Search by order number or email. **Trap:** the shop learns the payment id (`pay_...`) only when it sees the money. For a pending order, open the payment in the provider's dashboard and search for its `order_...` or `cs_...` id.

## 10. Extensions

This chapter is theory. Nothing here is built in the project.

### 10.1 Subscriptions

> **In simple words:** A one-time payment asks "did it work?". A subscription asks it again every month, while the customer is asleep.

> **Technical definition:** A **subscription** charges a saved payment method on a schedule, based on a **mandate**: the customer's permission for later payments.

| Provider | States |
|---|---|
| Razorpay | created, authenticated, active, pending, halted, cancelled, paused, expired, completed |
| Stripe | trialing, active, incomplete, incomplete_expired, past_due, canceled, unpaid, paused |

New problems: a card fails in month 7 (**dunning**: try again, remind, then stop the access), a customer changes the plan in the middle of a month (**proration**), and a customer wants to cancel. Renewals happen without the buyer, so you learn about them from webhooks, with a scheduled check of the subscription as the safety net. Save "paid until" in your database and give access until that date.

### 10.2 Marketplaces

If you sell for others and pass the money on, use **Razorpay Route** or **Stripe Connect**. Do not collect it in your own account and transfer it by hand: holding other people's money is a regulated business.

### 10.3 Other useful additions

| Addition | Think about |
|---|---|
| Coupons | Calculate on the server, limit uses with one `UPDATE`, spread partial refunds |
| Tax invoices | GSTIN, HSN, continuous numbers, credit notes for refunds |
| Shipping | The order needs a delivery state separate from the payment state |
| Disputes | Handle the dispute webhooks, show the deadline |
| Accounting | A **double-entry ledger**: every movement has two sides that add up to zero |
| Saved cards | Tokens at the provider only |

## 11. Sources

| Topic | Page |
|---|---|
| Razorpay checkout and signature | [Standard Checkout integration](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/) |
| Razorpay orders | [Create an order](https://razorpay.com/docs/api/orders/create/), [payments of an order](https://razorpay.com/docs/api/orders/fetch-payments/) |
| Razorpay capture | [Capture settings](https://razorpay.com/docs/payments/payments/capture-settings/), [capture API](https://razorpay.com/docs/api/payments/capture/) |
| Razorpay refunds | [Create a refund](https://razorpay.com/docs/api/refunds/create-normal/) |
| Razorpay webhooks | [Validate and test](https://razorpay.com/docs/webhooks/validate-test/), [best practices](https://razorpay.com/docs/webhooks/best-practices/) |
| Razorpay money | [Settlements](https://razorpay.com/docs/payments/settlements/), [pricing](https://razorpay.com/pricing/), [disputes](https://razorpay.com/docs/payments/disputes/) |
| Razorpay test data | [Cards](https://razorpay.com/docs/payments/payments/test-card-details/), [UPI](https://razorpay.com/docs/payments/payments/test-upi-details/) |
| Stripe Checkout | [Fulfil orders](https://docs.stripe.com/checkout/fulfillment), [create a session](https://docs.stripe.com/api/checkout/sessions/create) |
| Stripe webhooks and keys | [Webhooks](https://docs.stripe.com/webhooks), [idempotent requests](https://docs.stripe.com/api/idempotent_requests) |
| Stripe refunds and disputes | [Refunds](https://docs.stripe.com/refunds), [disputes](https://docs.stripe.com/disputes/how-disputes-work) |
| Stripe testing and India | [Test cards](https://docs.stripe.com/testing), [India](https://docs.stripe.com/india-accept-international-payments) |
| Subscriptions | [Razorpay states](https://razorpay.com/docs/payments/subscriptions/states/), [Stripe overview](https://docs.stripe.com/billing/subscriptions/overview) |
| Two factors in India | [RBI directions, 25 September 2025](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12898) |
| Card data in India | [RBI directions, 27 November 2026](https://www.rbi.org.in/scripts/FS_Notification.aspx?Id=13760&Mode=0&fn=9) |
| SAQ A | [PCI SSC announcement, January 2025](https://blog.pcisecuritystandards.org/important-updates-announced-for-merchants-validating-to-self-assessment-questionnaire-a) |
