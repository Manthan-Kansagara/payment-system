# Plan and status

Read this first when resuming. Approved by the user on 2026-12-25: Razorpay + Stripe, plus a local demo gateway; the ten-chapter notes outline in `coverage.md`.

`../auth-system` belongs to another session: read only.

| # | Item | Status |
|---|---|---|
| 1 | Backend: models, gateways, services, worker, API | done |
| 2 | Demo gateway (Razorpay and Stripe subsets) | done |
| 3 | Backend tests, lint, types | done |
| 4 | Frontend: shop, checkout, orders, admin | done |
| 5 | Browser test of the full flow | done |
| 6 | Docker compose, CI, README, CLAUDE.md, skill, agent, hook | done |
| 7 | Independent code and security review, fixes | done |
| 8 | Real test with auth-system tokens | done |
| 9 | Notes: handbook, interview, visual, cheatsheet, examples | done |
| 10 | notes-check, final build, page check | done |

Still open for the user: a test with real Razorpay and Stripe test keys (`README.md`, "Use real test keys").

## Decisions

- Money is an integer in the smallest unit (paise).
- Three doors (browser, webhook, scheduled check) call one function, `payment_service.sync`, which asks the provider for the truth.
- One `jobs` table is the outbox: webhooks, refunds, checks, expiry and email are written in the same transaction as the change that causes them.
- A payment that cannot be used (order cancelled, already paid, wrong amount) is refunded automatically.
- Identity: demo sign-in locally, or `AUTH_MODE=authkit`, which asks auth-system `/api/me`.
- Not built: subscriptions, saved cards, coupons, shipping, tax invoices. Explained in the notes.
- Ports: API 8100, web 5174, demo gateway 8190, Postgres 5439, mail 8026.
