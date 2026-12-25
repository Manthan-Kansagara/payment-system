# Payment system

Shop checkout with Razorpay and Stripe. FastAPI, Postgres, a worker, React. `README.md` has the commands, `docs/architecture.md` the design. After payment changes, use the `verify-payments` skill.

## Rules that protect money

- Amounts are integers in paise. No floats, no `Decimal`, nothing from the browser.
- Only `payment_service.sync` marks an order as paid, and it reads the state from the provider. Webhooks and the browser only trigger it.
- Change orders, payments and refunds only after `order_service.lock(order)`. Lock products in id order.
- Commit before a network call. Never hold a transaction or lock during one.
- Anything that must happen after a commit goes through `jobs.enqueue` in the same transaction. Handlers may run twice.
- `GatewayUnavailable` means "maybe it happened": retry with the same idempotency key. `GatewayRejected` means no.
- Provider names appear only in `app/gateways`.
- Check webhook signatures on the raw bytes.

## Conventions

- Python: ruff, strict mypy. Services raise `AppError(status, code, message)`; the frontend reacts to `code`.
- Use `127.0.0.1`, not `localhost`, in server settings: on Windows `localhost` costs two seconds per connection.
- `../auth-system` is a separate project. Do not change it from here.
- Never read `.env` or write keys into files.
