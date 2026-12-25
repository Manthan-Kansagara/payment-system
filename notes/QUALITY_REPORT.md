# Quality report

Checked on 25 December 2026.

| Check | Result |
|---|---|
| Source coverage | 38 topics in 85 places, 100% found in Markdown and PDF |
| Notes code blocks | 7 SQL and Python blocks: 1 pass (output compared), 4 ran (no output stated), 2 skipped (shortened excerpts of project code) |
| JavaScript block | Not run by the checker: excerpt of the frontend, which the browser tests use |
| `examples/*.py` | 6 of 6 ran, output matches the handbook |
| PDF layout | 4 PDFs, 0 faults, contact sheets viewed. One short page in the handbook (5.5) is left as it is |
| Independent fact check | 20 findings, all fixed |

## Most important corrections

| Before | After |
|---|---|
| Find a pending order by its payment id | The shop does not know that id yet: search by order number, email or the provider's order id |
| `stripe listen --forward-to ...` | Needs `--all-snapshot` since CLI 1.51 |
| Run `check_keys`, then get webhook secrets | Secrets first, the app refuses to start without them |
| Cheat sheet job query | `failed_at IS NULL` was missing |
| SAQ A script rule for everyone | Only for embedded forms, not for redirects |
| Webhooks are the only news about renewals | Also readable through the API |
| Buyer types a UPI id | UPI app or QR since 28 February 2026 |
| Signature diagram: rows explained the wrong way round | Rows are named instead |

## Remaining doubts

- Nothing was run against real Razorpay or Stripe accounts.
- The RBI directions and PCI FAQ 1588 were checked through summaries and secondary pages, not the full official text.
- Not looked up: legal requirements of a tax invoice (3.2), rules for holding other people's money (10.2), and whether "customer pays the fee" changes the captured amount (7.2).
- The Razorpay test UPI ids are documented, but a new account may no longer show the input field.
