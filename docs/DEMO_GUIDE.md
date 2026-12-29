# Demonstration scripts

## Five-minute architecture walkthrough

| Minute | Show and explain |
|---|---|
| 1 | Open README and trace browser → API → PostgreSQL. Explain why Redis loss cannot authorize a sale. |
| 2 | Show app/core.py transaction and app/auth.py session. Contrast an access JWT with a refresh digest. |
| 3 | Open the checkout function and inventory move. Draw stock 1, reserved 0, then stock 1, reserved 1. |
| 4 | Open settle and release. Show the event uniqueness constraint, invoice and encrypted outbox. Explain a delayed capture. |
| 5 | Show test_reservation_race, the actual performance CSV and why a queued sandbox refund still needs provider confirmation. |

## Ten-minute live script

1. **0–1 min** Open readiness, Swagger, Mailpit and two separate browser sessions. Keep .env out of the screen share.
2. **1–2 min** Register using a synthetic email or use buyer1@example.com. Verify the emailed code. The browser keeps an access token in memory.
3. **2–3 min** Search laptop, set a maximum of ₹60,000 and save a variant. Add it and another product to the bag.
4. **3–4 min** Apply SAVE10. Select express and compare the new total. Use the seeded address or create a fictional one.
5. **4–5 min** Reserve, capture with the simulator and download the invoice. Identify the pending and confirmed timestamps.
6. **5–6 min** In the administrator window open Manage, show monthly sales and choose Manage orders. Match the order number.
7. **6–7 min** Mark processing, shipped and delivered. Reopen the order in the buyer window and identify tracking and estimated delivery.
8. **7–8 min** Review the purchased product, then request a return from the order.
9. **8–9 min** In the admin window reopen the order, approve, pick up and receive. Reopen the buyer order and verify the refund and email.
10. **9–10 min** Show the PostgreSQL concurrency test and performance report. Explain the difference between the measured demo and external production validation.

If the UI is unavailable, use the Postman environment and collection or run scripts/acceptance.py. Keep your API and mail worker on the same database and Redis URL.
