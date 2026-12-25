# Online Payments Interview Answer Guide

How to approach a question, how deep to go and where to stop, followed by spoken answers for a backend developer who has built a checkout with Razorpay and Stripe.

**Contents**

---

## Part 1: The method

### The one rule

Answer the question that was asked, first and briefly. Then offer more.

```mermaid
flowchart LR
    A["Layer 1: direct answer"] --> B["Layer 2: reason and example"] --> C["Layer 3: failure case or trade-off"] --> D["Stop and let them ask"]
```

In payment interviews, layer 3 is almost always a **failure case**: a lost answer, a repeated message, two requests at once.

### Depth levels

| Level | Time | Use it for |
|---|---|---|
| Depth 1 | 10 to 20 seconds | yes or no, a single fact |
| Depth 2 | 30 to 60 seconds | "what", "why", "how" |
| Depth 3 | 1 to 2 minutes | comparisons, design choices |
| Depth 4 | 2 to 5 minutes, as a conversation | design, incidents and debugging |

### For "design a payment system"

1. **Scope**: one-time or subscription, which country, which provider?
2. **States**: draw order, payment and refund states first.
3. **Normal flow**: order, checkout, confirm, webhook.
4. **Failures**: lost answer, repeated webhook, paid twice, paid late.
5. **Consistency**: transactions, locks, idempotency keys, outbox.
6. **Security**: amounts from the server, signatures, no card data.
7. **Operations**: reconciliation, alerts, admin refunds.

### Be honest about experience

**Say:** I built a complete checkout with both providers and tested it against a local simulator with signed webhooks. I have not run it with real money; before going live I would repeat the tests in the provider's test mode.

<!--pagebreak-->

## Part 2: Basics

### 1. What does a payment gateway do?
*Depth 2*

**Say:** It takes the payment details from the buyer, sends them through the card network or UPI to the buyer's bank and tells me the result. Providers like Razorpay and Stripe are also aggregators: they collect the money for me and pay it out to my bank account. The big benefit is that card data never touches my server.

### 2. Authorization, capture and settlement?
*Depth 2*

**Say:** Authorization means the bank has reserved the money. Capture means we take it. Settlement means it arrives in my bank account, at Razorpay after two working days for domestic payments. I deliver after capture, not after authorization and not after settlement.

**Follow-up:** *What if you never capture?* At Razorpay it is refunded automatically after three days.

### 3. Walk me through a Razorpay payment.
*Depth 3*

**Say:** My server creates a Razorpay order with the amount in paise. The browser opens the popup with the public key id and that order id. After the payment the browser gets a payment id and a signature and sends them to my server. The server checks the signature with its own order id, asks Razorpay for the state and marks the order as paid. In parallel a webhook arrives and ends in the same function, so it does not matter which one is first.

### 4. How is Stripe Checkout different?
*Depth 2*

**Say:** It redirects to a page hosted by Stripe. There is no signature in the browser, and arriving at the success page proves nothing. So the server retrieves the session and checks that `payment_status` is `paid`.

### 5. Why store money as an integer?
*Depth 1*

**Say:** Floats cannot represent most decimal fractions. `int(1.15 * 100)` gives 114. I store paise as an integer and format it only for people.

### 6. A price of 118 includes 18% GST. How much is the tax?
*Depth 1*

**Say:** Eighteen rupees. The price is 118 percent of the net price, so tax is 118 times 18 divided by 118. Multiplying 118 by 18% is the common mistake.

## Part 3: Webhooks and signatures

### 7. Why do you need webhooks if the browser already reports success?
*Depth 2*

**Say:** Because the browser may never come back. The buyer closes the tab or loses the connection after the bank has taken the money. The webhook goes from server to server, so it does not depend on the buyer.

**Add if asked:** I also have a third way, a scheduled check of open payments, for the case that the webhook fails too.

### 8. How do you verify a webhook?
*Depth 2*

**Say:** The provider sends an HMAC-SHA256 of the body, made with a secret that we share. I calculate it again over the raw bytes and compare in constant time. Stripe also signs a timestamp, so I refuse messages older than five minutes.

**Trap:** Parsing the JSON first and writing it again changes the bytes, and the check fails.

### 9. The same webhook arrives three times. What happens?
*Depth 2*

**Say:** The event id has a unique constraint, so the second and third are stored nowhere and I still answer 200. Even if one got through, the handler only asks the provider for the current state and stores it, so repeating it changes nothing.

### 10. `payment.failed` arrives after `payment.captured`. What do you do?
*Depth 3*

**Say:** Providers do not guarantee the sequence. So I do not copy the event into my status. The event is only a signal to fetch the current state. In addition, a captured payment can never go back to an earlier status in my database.

**Follow-up:** *What does that cost?* One more API call per event. For a shop that is fine. With very high traffic I would use the payload plus strict state transitions.

### 11. Your handler needs 20 seconds. Is that a problem?
*Depth 2*

**Say:** Yes. Razorpay expects an answer within five seconds, otherwise it counts as failed and is sent again. After 24 hours of failures the webhook is disabled. So I verify, save the event with a job, answer 200, and a worker does the rest.

## Part 4: Consistency

### 12. Why are orders and payments separate tables?
*Depth 2*

**Say:** An order is what the customer wants, and a payment is one try to pay for it. One order can have an abandoned checkout, a successful one and even a second successful one that must be refunded. With one table I could not describe that.

### 13. What is an idempotency key?
*Depth 2*

**Say:** A unique name for one intention. I create it before the first try and send the same key with every retry. The provider does the work once and repeats the saved answer. In my project the database id of the refund is the key.

### 14. The refund request timed out. What now?
*Depth 3*

**Say:** A timeout means unknown, not failed. The refund may have happened. I keep it as queued and try again with the same key. Because keys expire, at Stripe possibly after 24 hours, I first look at the provider's list of refunds for one with my id. Only a clear refusal of an admin's refund sets it to failed, and even then the provider's own record wins if it later shows the refund.

### 15. How do you prevent overselling?
*Depth 2*

**Say:** With one statement: update the stock minus one where the stock is at least one. The database locks the row, so the second buyer gets zero rows. Reading first and writing later has a race. A check constraint on the column is the last guard.

**Follow-up:** *And several products?* Always lock them in the same sequence, or two baskets can deadlock.

### 16. Two webhooks for the same order at the same moment?
*Depth 2*

**Say:** Each one locks the order row with `SELECT FOR UPDATE` and reads the state again after getting the lock. The second one sees that the payment is already captured and does nothing. A partial unique index allows only one accepted payment per order, in case my code has a bug.

### 17. What is the outbox pattern?
*Depth 3*

**Say:** If I commit the order and then send the email, a crash between the two loses the email. If I send first, the commit can fail. So I save a job row in the same transaction as the order. A worker sends it afterwards. The price is at-least-once delivery, so handlers must be repeatable.

### 18. Why a queue in Postgres and not RabbitMQ or Redis?
*Depth 3*

**Say:** The job must commit together with the data, and that is simple only in the same database. `FOR UPDATE SKIP LOCKED` lets several workers share the table. For a shop the load is small. With a very high rate or many consumers I would add a broker and fill it from the outbox.

### 19. Can you get exactly-once processing?
*Depth 2*

**Say:** Not across two systems. I get at-least-once delivery plus idempotent handling, and the effect is the same as once.

### 20. Why not call the provider inside the database transaction?
*Depth 2*

**Say:** A slow provider would keep the lock and the connection for seconds. A few of those use up the pool, and the shop stops. I commit the intention, call, and save the answer in a second transaction.

**Follow-up:** *What is the danger in between?* The order can change during the call. So the second transaction locks the order and reads everything again before it writes.

## Part 5: Refunds and difficult cases

### 21. A customer paid twice. How?
*Depth 3*

**Say:** For example with two tabs, one at each provider. Both payments are real. The first one that gets the order lock pays the order. The second one finds an order that is already paid, so it is captured but not accepted, and the system queues a refund at once. The order itself does not become refunded.

### 22. The money arrives after the order was cancelled.
*Depth 2*

**Say:** With UPI this is normal, because the approval can come late. The stock may already be sold to somebody else, so I refund automatically and send an email. If the money is only authorized and capture is manual, I do not capture it, and it goes back by itself.

### 23. How do you stop two admins from refunding too much?
*Depth 2*

**Say:** I lock the order, add up all refunds that have not failed, including waiting ones, and allow only the rest. The form creates the refund id, so a double click is one refund.

### 24. What is reconciliation?
*Depth 2*

**Say:** Comparing my records with the provider's and explaining each difference. My system checks every open payment again for four days. Finance also needs to compare the settlement report with the bank statement, including fees and tax.

### 25. What is a chargeback?
*Depth 2*

**Say:** The buyer complains at the bank, and the bank takes the money back. I get a deadline to send evidence such as the receipt and proof of delivery. Clear statement names and easy refunds prevent most of them.

## Part 6: Security

### 26. A buyer sends you a valid signature of another payment. What happens?
*Depth 2*

**Say:** The Razorpay signature covers order id and payment id. I put in the order id from my database, not the one from the browser. A proof of another order then gives a different result and is refused.

### 27. Do you need PCI certification?
*Depth 2*

**Say:** Every merchant that takes cards has PCI duties, but they are small if card data never touches my systems. With a hosted page or popup I usually answer the short questionnaire, SAQ A. Since 2025, if I embed the provider's form, I must also confirm that my site is not open to script attacks. A strict Content Security Policy helps there. A plain redirect is not affected.

### 28. Can you save cards for the next purchase?
*Depth 2*

**Say:** Not the number. In India only issuers and card networks may store it. I may keep the last four digits and the issuer's name. For repeat payments the provider gives me a token.

### 29. The buyer changes the amount in the browser. What happens?
*Depth 1*

**Say:** Nothing useful. The server calculates the total from its own prices. When the money arrives, I also compare the captured amount with the order.

### 30. Which keys may the frontend know?
*Depth 1*

**Say:** Only the public one, for example the Razorpay key id. Key secrets and webhook secrets stay on the server. For Stripe I prefer a restricted key.

### 31. A live key was pushed to GitHub. What do you do?
*Depth 2*

**Say:** Replace the key at once; deleting the commit is not enough. Then read the provider's request log for calls I do not know, check refunds and payouts, and add a scanner that blocks keys before a commit.

## Part 7: Design and debugging

### 32. Design a checkout for a flash sale.
*Depth 4*

**Say:** The hard part is stock, not payment. I reserve with a single conditional update and a short deadline, limit units per person and put a waiting room in front if needed. The payment itself runs at the provider. Webhooks go into a queue, so a peak only makes them slower. When the deadline passes, a job releases the stock, and late money is refunded.

**Follow-up:** *One product row becomes hot?* All buyers wait for one row lock. I keep that transaction very short, or split the stock into several rows.

### 33. "I paid, but the order says pending."
*Depth 4*

**Say:** I search the order by its number or the buyer's email and read its events. Then I ask the provider for the state. If it is captured there, my side missed it, so I check three things: did the webhook arrive, was its signature accepted, and is the worker running? The next scheduled check repairs the order, or the buyer's next click on Pay. If the provider says authorized, capture is missing. If it says failed, the bank will return the money, and I tell the customer that.

### 34. The provider is down for an hour.
*Depth 3*

**Say:** New checkouts show a clear error, or the buyer uses the second provider. Nothing is lost: refunds and checks stay as jobs and are retried with growing pauses. Afterwards the scheduled checks find payments that finished in between. I must not cancel orders whose state I cannot ask, so the expiry job fails and retries too.

### 35. How do you test all this without money?
*Depth 3*

**Say:** Three levels. A local simulator with signed webhooks for races and lost answers, because a real sandbox cannot produce them on demand. The provider's test mode for the real contract. And one small real payment with a refund after going live.

### 36. How would you add subscriptions?
*Depth 3*

**Say:** I would let the provider run the schedule, because mandates and retries are regulated and complicated. I store the subscription, its state and the date until which it is paid. Renewals arrive as webhooks, and a scheduled check catches lost ones. New cases are failed renewals, plan changes and cancellation.

## Part 8: Quick questions

| Question | Answer |
|---|---|
| Unit of `amount` | Smallest unit: paise |
| Razorpay minimum | ₹1.00 |
| Razorpay signature message | `order_id\|payment_id` |
| Stripe signature message | `timestamp.body` |
| Hash used | HMAC-SHA256 |
| Is `success_url` a proof? | No |
| Is `authorized` paid? | No |
| Timeout means | Unknown, retry with the same key |
| Is Stripe's fee returned on a refund? | No |
| Webhook answer time at Razorpay | 5 seconds |
| Who may store card numbers in India? | Issuers and card networks |
| Two factors in India | Yes, one of them unique to the payment, with a few exceptions |

## Part 9: Tell me about your project

**Say:** I built a tea shop with a complete payment system in FastAPI, Postgres and React. It supports Razorpay with a popup and Stripe with a redirect behind one interface. The main idea is that browser, webhook and a scheduled check all call one function that asks the provider for the truth. Refunds and emails go through an outbox in Postgres. Payments that arrive twice or too late are refunded automatically. I tested races, lost answers and repeated webhooks with a simulator, and an independent review found problems that I then fixed.

**If they ask about the hardest bug:** A refund timed out, the retry was refused because the first one was still running, and my code stored "failed". The refund then went through, but "failed" was final in my status rules, so an admin could have refunded again. Now our own conclusion gives way when the provider knows the refund, and a "still running" answer means retry.

**If they ask about a security problem:** The settings check depended on `APP_ENV=production`. With live keys and that one variable forgotten, the demo sign-in stayed open and anyone could make refunds. Now live keys refuse to start outside production.
