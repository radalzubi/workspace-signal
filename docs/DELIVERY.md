# What a missing response means

An editor can lose the connection to the dashboard. The worker can also lose its connection to Pinterest. Each failure leaves a different record.

| Failure | Evidence available | Next action |
| --- | --- | --- |
| The browser loses a publish response | The server might have saved the result. | Check status reads the queue. The client checks the content ID and status before displaying success. |
| Pinterest times out on a write or returns an unusable receipt | The post might exist. No usable provider ID came back. | Store `delivery_unknown` on the publication and variant. Block further changes with HTTP 409. Inspect the destination before manual reconciliation. |
| A worker reopens a recorded success | A receipt already exists for this content ID and platform. | Return it without another provider call. |
| The board list request times out | Reading the list has no publishing side effect. | Retry the read with backoff, up to four attempts. |

## Reproduce the decision

With the development dependencies installed, run these from the repository root.

```sh
python -m pytest -q tests/test_publication_delivery.py tests/test_content.py
npm run test:web
```

[The integration test](../tests/test_publication_delivery.py#L46-L92) replaces HTTP transport and uses an isolated SQLite database. It loses a response, attempts another write, runs the scheduled worker and then simulates a stale client rescheduling the item. The transport sees one POST. [The browser component tests](../apps/web/tests/queue.test.mjs) cover the lost reply, the follow-up read and malformed responses. These tests make no live posts.

## Recovery boundary

A local key can identify a saved receipt. It cannot prove what happened at the provider. Check the destination and preserve the hold if evidence is inconclusive. There is no automatic release or operator reconciliation screen. Concurrent first attempts and a process dying between remote acceptance and the local commit remain open failure cases.

For a rollback, pause scheduled publication and keep live publishing disabled. An older worker does not understand the hold. Preserve both records and resolve held items before resuming.
