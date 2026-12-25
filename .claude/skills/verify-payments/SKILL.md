---
name: verify-payments
description: Prove that the payment system still works. Runs linters, types, backend tests, frontend checks and the browser flow against the demo gateway. Use after any change to payments, webhooks, refunds or orders, and before saying such a change is done.
---
1. `docker compose up -d --wait db mail`
2. Run these at the same time:
   - in `backend`: `uv run ruff check . && uv run mypy app scripts/demo_gateway.py`
   - in `backend`: `uv run pytest -q -n 4`
   - in `frontend`: `npm run lint && npm test && npm run build`
3. Browser flow. Start the four programs listed in README "Run it" in the background if ports 8100, 8190 and 5174 are free, then run `npx playwright test` in `frontend`.
4. If a model changed: `uv run alembic revision --autogenerate -m "..."`. Never edit a migration that others may have run.
5. If a file under `backend/app/services` or `backend/app/gateways` changed, ask the `payment-reviewer` agent to look at the change.

Report real output. A test may only be changed when the intended behaviour changed, and then say so.
