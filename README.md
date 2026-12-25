# Payment system

A small tea shop with a complete checkout: basket, order, payment with **Razorpay** (popup) or **Stripe** (redirect), webhooks, emails, refunds, an admin area and automatic repair of lost or late payments.

It runs without any account: a local **demo gateway** stands in for both providers. It has not been run against real Razorpay or Stripe accounts yet; that needs your own test keys.

## Run it

With Docker only:

```bash
docker compose --profile app up -d --build --wait
```

Shop: http://localhost:8180 · Emails: http://localhost:8026

For development (needs [uv](https://docs.astral.sh/uv/) and Node 22). Stop the Docker app first with `docker compose --profile app down`, because both use port 8190:

```bash
docker compose up -d --wait db mail
cd backend && uv sync && uv run alembic upgrade head && uv run python -m scripts.seed
```

Then four terminals:

| Folder | Command |
|---|---|
| `backend` | `uv run uvicorn app.main:app --port 8100 --reload` |
| `backend` | `uv run python -m app.worker` |
| `backend` | `uv run uvicorn scripts.demo_gateway:app --port 8190` |
| `frontend` | `npm ci`, then `npm run dev` and open http://localhost:5174 |

Sign in as Asha or Meera (buyers) or Ravi (admin). Try the buttons on the demo payment page: decline, lost connection, slow bank.

## Use real test keys

The app refuses a provider without its webhook secret, so start with the webhooks. Port 8100 is for development; with Docker use 8180.

1. Get the webhook secrets:
   - Stripe (CLI 1.51 or newer) prints it: `stripe listen --all-snapshot --forward-to localhost:8100/api/webhooks/stripe`
   - Razorpay: you choose it when you add the webhook in the dashboard. The address must be public and end in `/api/webhooks/razorpay`. `localhost` is not accepted.
2. Copy `.env.example` to `.env`. Set `PAYMENT_BACKEND=real` and the keys and secrets of one or both providers. With Docker, also set `PAYMENT_ORIGINS=https://*.razorpay.com`.
3. In `backend`: `uv run python -m scripts.check_keys`
4. Events for Razorpay: `payment.authorized`, `payment.captured`, `payment.failed`, `order.paid`, `refund.processed`, `refund.failed`. For Stripe: `checkout.session.completed`, `.async_payment_succeeded`, `.async_payment_failed`, `.expired`, and `refund.created`, `.updated`, `.failed`.

Stripe accepts businesses in India by invitation only.

## Checks

| What | Where | Command |
|---|---|---|
| Lint and types | `backend` | `uv run ruff check . && uv run mypy app scripts` |
| Tests | `backend` | `uv run pytest -n 4` |
| Frontend | `frontend` | `npm run lint && npm test && npm run build` |
| Browser, app must run | `frontend` | `npx playwright test` (Docker: `BASE_URL=http://localhost:8180`) |

## Sign-in with auth-system

Set `AUTH_MODE=authkit` and `AUTHKIT_URL`. The API then accepts access tokens from `../auth-system` and asks it who the user is. Admins need the permission named in `AUTHKIT_ADMIN_PERMISSION` (default `payments:manage`, which auth-system does not define yet) and a login with a second factor. The web app has no login page for this mode yet.

## Where to read

- `docs/architecture.md`: design and decisions
- `notes/`: handbook, interview guide, visual guide, cheat sheet (Markdown, DOCX, PDF)
- `examples/`: one idea per file, plain Python
- `CLAUDE.md` and `.claude/`: rules, a `/verify-payments` skill, a review agent and a hook that blocks keys in files

## Limits

No subscriptions, saved cards, coupons, shipping, tax invoices, dispute handling or settlement reports. Only currencies with two decimals. Razorpay's option "customer pays the fee" changes the amount and would be refunded as a wrong amount, so leave it off.
