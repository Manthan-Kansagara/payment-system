# Coverage

Every source topic and where it is. Checked by machine in the Markdown and the PDFs (`notes/coverage.json`, `notes/QUALITY_REPORT.md`). Web sources were read as documentation pages; there are no video sources. The two RBI directions were checked through search summaries and secondary pages, not by reading the full legal text.

| Topic | Source | Handbook | Other files |
|---|---|---|---|
| Order, popup, signature check | Razorpay docs: Standard Checkout | 4.2, 5.2 | Cheat sheet, Visual |
| Many attempts per order | Razorpay docs: Orders | 4.2 | - |
| Receipt length, minimum amount | Razorpay docs: Orders | 1.5 | Cheat sheet |
| Authorize, capture, automatic refund after 3 days | Razorpay docs: Capture settings | 1.2 | Cheat sheet, Visual |
| Refunds, states, idempotency header | Razorpay docs: Refunds | 7.1, 6.2 | Cheat sheet |
| Webhook validation, 5 s, 24 h, no localhost | Razorpay docs: Webhooks | 5.4 | Cheat sheet, Interview |
| Duplicate and unordered events | Razorpay docs: Webhooks | 5.4 | Cheat sheet |
| Events to subscribe | Razorpay docs: Webhooks | 5.5 | - |
| Settlement cycle and fees | Razorpay docs: Settlements, Pricing | 1.4 | Cheat sheet |
| Disputes | Razorpay docs: Disputes | 7.5 | Cheat sheet, Interview |
| Test cards and UPI ids | Razorpay docs: Test data | 9.3 | Cheat sheet |
| Checkout Session, payment_status | Stripe docs: Fulfill orders | 4.3 | Cheat sheet, Interview |
| Session expiry | Stripe docs: Checkout Sessions | 7.2 | Cheat sheet |
| Webhook signature with timestamp | Stripe docs: Webhooks | 5.2 | Cheat sheet |
| Idempotent requests | Stripe docs: Idempotent requests | 6.2 | Cheat sheet |
| Refund states, fee not returned | Stripe docs: Refunds | 1.4 | Cheat sheet |
| Disputes | Stripe docs: Disputes | 7.5 | - |
| Test cards | Stripe docs: Testing | 9.3 | Cheat sheet |
| Invitation only in India | Stripe docs: India | 1.5 | Cheat sheet |
| Restricted keys | Stripe docs: Keys | 8.3 | Interview |
| Subscriptions | Razorpay and Stripe docs: Subscriptions | 10.1 | Visual |
| Marketplaces | Razorpay Route, Stripe Connect | 10.2 | - |
| Two factors from 1 April 2026 | RBI directions, 25 September 2025 | 1.3 | Cheat sheet, Interview |
| Card storage | RBI directions, card data | 8.1 | Cheat sheet, Interview |
| SAQ A change | PCI SSC, January 2025 | 8.1 | Cheat sheet |
| Integer money | backend/app/core/money.py, examples/01 | 3.1 | Cheat sheet |
| GST inside the price | backend/app/core/money.py, examples/01 | 3.2 | Cheat sheet |
| Stock and last item | order_service.py, examples/04 | 3.4 | Cheat sheet, Visual |
| Limits per buyer | order_service.py | 3.5 | - |
| Three doors, one sync | payment_service.py | 4.4 | Visual, Cheat sheet, Interview |
| Outbox and SKIP LOCKED | jobs.py, examples/06 | 6.4 | Cheat sheet, Visual, Interview |
| Commit before calling | payment_service.py | 6.3 | Cheat sheet |
| Paid twice or late | payment_service.py | 7.2 | Cheat sheet, Visual |
| Reconciliation | worker.py | 7.4 | Interview |
| Settings that refuse to start | core/config.py | 8.4 | - |
| Sign-in through auth-system | core/identity.py | 8.6 | - |
| Demo gateway | scripts/demo_gateway.py | 9.2 | Visual |
| Changes during a network call | payment_service.py, tests/test_races.py | 6.6 | Cheat sheet, Interview |
