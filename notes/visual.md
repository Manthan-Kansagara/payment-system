# Online Payments Visual Learning Guide

Diagrams, flowcharts and mind maps in the same order as the Online Payments Learning Handbook. Study the picture, then read "How to read it". Sections marked **extra** are not built in the project.

**Contents**

---

<!--pagebreak-->

## Roadmap

```mermaid
flowchart TB
    subgraph S1["Foundations"]
        direction LR
        A["1. How it works"] --> B["2. Architecture"] --> C["3. Money, stock"]
    end
    subgraph S2["Getting paid"]
        direction LR
        D["4. Checkout"] --> E["5. Webhooks"] --> F["6. Retries, jobs"]
    end
    subgraph S3["Real life"]
        direction LR
        G["7. Refunds"] --> H["8. Security"] --> I["9-10. Go live, extend"]
    end
    S1 --> S2 --> S3
```

<!--pagebreak-->

## 1. How online payments work

```mermaid
sequenceDiagram
    participant B as Buyer
    participant G as Gateway
    participant N as Network or UPI
    participant I as Buyer's bank
    B->>G: Card details, or UPI app
    G->>N: Charge ₹499
    N->>I: Is this allowed?
    I->>B: Please confirm (OTP, app, PIN)
    B->>I: Confirmed
    I-->>N: Yes
    N-->>G: Yes
    G-->>B: Payment successful
```

**How to read it:** Your shop is not in this picture. That is the point: the secret parts happen between the buyer, the gateway and the bank.

```mermaid
flowchart LR
    A["Authorized: reserved"] -->|"capture"| C["Captured: taken"] -->|"T+2 working days"| S["Settled: in your account"]
    A -->|"3 days without capture"| R["Back to the buyer"]
    C -->|"refund"| R
```

**How to read it:** Deliver at "Captured". The box before is too early, the box after is too late.

## 2. Architecture

```mermaid
flowchart LR
    U["Browser"] --> API["API: answers at once"]
    API --> DB[("PostgreSQL: data and jobs")]
    DB --> W["Worker: background"]
    API --> P["Razorpay, Stripe"]
    W --> P
    P -->|"webhook"| API
```

**How to read it:** The API writes down what must happen. The worker does it. They never call each other; the database connects them.

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> paid: captured
    pending --> cancelled: 30 minutes or buyer
    paid --> refunded: all sent back
    refunded --> paid: refund came back
```

**How to read it:** There is no "failed" state. A declined card is a failed attempt, and the order still waits.

## 3. Money and stock

```mermaid
flowchart TB
    subgraph W["Wrong: read, then write"]
        direction LR
        A1["Asha reads 1"] --> M1["Meera reads 1"] --> A2["Asha writes 0"] --> M2["Meera writes 0"]
    end
    subgraph R["Right: one statement"]
        direction LR
        B1["Asha subtracts if stock ≥ 1"] --> B2["1 row: hers"] --> N1["Meera does the same"] --> N2["0 rows: sold out"]
    end
    W --> R
```

**How to read it:** In the upper row both read before anyone writes, so one tin is sold twice. In the lower row the database does check and change together.

```mermaid
flowchart LR
    B["Browser: ids and quantities"] --> S["Server: own prices"] --> T{"Same total as the buyer saw?"}
    T -->|"yes"| O["Order"]
    T -->|"no"| E["Price has changed"]
```

**How to read it:** The browser's total is a question, never an answer.

## 4. Checkout

```mermaid
flowchart TB
    subgraph P["Popup: Razorpay"]
        P1["Server: create order"] --> P2["Popup over your page"] --> P3["Browser gets id and signature"]
    end
    subgraph R["Redirect: Stripe"]
        R1["Server: create session"] --> R2["Stripe's page"] --> R3["Browser returns to your address"]
    end
    P3 --> V["Server asks the provider"]
    R3 --> V
```

**How to read it:** The upper parts differ, the end is the same. That is why one interface is enough for both.

```mermaid
flowchart LR
    A["Browser"] --> S["sync"]
    B["Webhook"] --> S
    C["Scheduled check"] --> S
    S --> Q["1. Ask the provider"] --> L["2. Lock the order"] --> W["3. Store the truth"]
```

**How to read it:** Three doors into one room. If one door is closed, the money is still found.

## 5. Signatures and webhooks

```mermaid
flowchart LR
    M["Raw body"] --> H1["HMAC with shared secret"]
    H1 --> S1["Signature in the header"]
    M2["Raw body, received"] --> H2["HMAC with shared secret"]
    H2 --> C{"Equal?"}
    S1 --> C
    C -->|"yes"| OK["Genuine"]
    C -->|"no"| NO["400"]
```

**How to read it:** "Raw body" starts at the provider, "Raw body, received" is your server. Only somebody with the secret can make both ends equal.

```mermaid
flowchart LR
    A["Webhook"] --> B{"Signature good?"}
    B -->|"no"| X["400"]
    B -->|"yes"| C{"Seen before?"}
    C -->|"yes"| Y["200, nothing to do"]
    C -->|"no"| D["Save event and job"] --> Z["200"]
    D -.-> W["Worker: sync"]
```

**How to read it:** Everything on the solid path takes milliseconds. The slow part hangs on the dotted line.

## 6. Retries and jobs

```mermaid
flowchart TB
    A["Call the provider"] --> B{"Answer?"}
    B -->|"yes"| C["Save it"]
    B -->|"clear no"| D["Tell a person"]
    B -->|"none"| E["Unknown: wait"] --> G{"Did it happen?"}
    G -->|"yes"| C
    G -->|"no"| H["Same request, same key"]
```

**How to read it:** The path "Unknown" is the expensive one: no answer, a 5xx or a 429. People who treat it like "no" refund twice. After the last box, everything starts again at the top.

```mermaid
flowchart LR
    T["One transaction: order paid + job saved"] --> W["Worker takes the job"] --> M["Email"]
    W -->|"error"| R["Later: 10 s, 20 s, 40 s"] --> W
```

**How to read it:** Order and job are saved together or not at all. This is the outbox.

## 7. Refunds and late money

```mermaid
flowchart TB
    A["Money was captured"] --> B{"Right amount?"}
    B -->|"no"| R["Refund automatically"]
    B -->|"yes"| C{"Order state?"}
    C -->|"pending"| P["Order is paid"]
    C -->|"already paid"| R
    C -->|"cancelled"| R
```

**How to read it:** Every captured payment ends in one of two boxes. There is no third box called "nobody noticed".

```mermaid
sequenceDiagram
    participant A as Admin
    participant D as Database
    participant W as Worker
    participant P as Provider
    A->>D: Refund ₹200 (queued) and job
    W->>P: Refund ₹200, key = refund id
    P--xW: Answer is lost
    Note over W: 10 seconds later
    W->>P: Do you know my refund id?
    P-->>W: Yes, processed
    W->>D: Processed, order updated
```

**How to read it:** The second question is the important step. It works even when the provider has forgotten the key.

## 8. Security

```mermaid
flowchart LR
    subgraph PUB["Browser: everyone can read it"]
        K["Key id"]
    end
    subgraph PRIV["Server only"]
        S["Key secret"]
        H["Webhook secret"]
    end
    subgraph PROV["Provider only"]
        C["Card number"]
    end
    PUB --> PRIV --> PROV
```

**How to read it:** The further right, the more dangerous. Card numbers stay in the last box and never move left.

```mermaid
mindmap
  root((Attacks))
    Price
      Server total
      Compare captured amount
    Messages
      HMAC
      Raw body
      Event only once
    Access
      Owner check
      Second factor
    Abuse
      Limits per buyer
      Rate limits
    Mistakes
      Settings refuse to start
      Keys not in git
```

**How to read it:** Each branch is one kind of attack with its answers.

## 9. Testing and going live

```mermaid
flowchart LR
    A["Demo gateway: races, lost answers"] --> B["Test mode: the real contract"] --> C["Live: one payment of ₹19 and its refund"]
```

**How to read it:** Each step finds problems the one before cannot show. Do not skip the middle.

```mermaid
flowchart TB
    A["Buyer: I paid, order is pending"] --> B{"State at the provider?"}
    B -->|"captured"| C{"Did the webhook arrive?"}
    C -->|"no"| D["Check address, mode, disabled?"]
    C -->|"yes"| E["Is the worker running?"]
    B -->|"authorized"| F["Capture is missing"]
    B -->|"failed"| G["The bank returns the money"]
```

**How to read it:** Start with the provider, not with your own logs. It knows where the money is.

## 10. Extensions (extra)

```mermaid
flowchart LR
    S(["First payment"]) --> A["active"]
    A -->|"payment fails"| P["past_due"]
    P -->|"a retry works"| A
    P -->|"retries used up"| C["cancelled"]
    A -->|"customer stops"| C
```

**How to read it:** A simplified subscription. While it is active, a payment follows every month. After the first payment, news reaches you as webhooks, not through the browser.

## Everything on one page

```mermaid
mindmap
  root((Payments))
    Truth
      Provider decides
      Three doors
      One sync function
    Money
      Paise
      Server total
      GST inside
    Safety
      Signatures
      Keys on the server
      No card data
    Consistency
      Row locks
      Idempotency keys
      Outbox
    Trouble
      Paid twice
      Paid late
      Lost answer
```

**How to read it:** If you can explain each leaf in two sentences, you know the topic.
