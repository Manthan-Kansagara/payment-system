# Payment examples

One idea per file. They need only Python 3.11 or newer: no packages, keys or network.

| File | Shows |
|---|---|
| `01_money.py` | Floats lose paise; GST inside a price |
| `02_signatures.py` | Razorpay checkout, Razorpay webhook and Stripe webhook signatures |
| `03_idempotency.py` | Retrying after a lost answer, with and without a key |
| `04_last_item.py` | Overselling, and the one-statement fix |
| `05_webhook_order.py` | Repeated and shuffled webhooks |
| `06_outbox.py` | Why jobs are saved together with the data |

```bash
python 02_signatures.py
```

The complete application is in `../backend` and `../frontend`.
