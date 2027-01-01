# What a missing response means

Before contacting Pinterest, the worker conditionally updates the queue row and checks the publication record again under the database lock. It commits a hold on both rows and releases the lock before the network call. Only the claimant proceeds. A second worker sees either an unresolved hold or a completed receipt.

An editor can lose the connection to the dashboard. The worker can also lose its connection to Pinterest. Each failure leaves a different record.

| Failure | Evidence available | Next action |
| --- | --- | --- |
| The browser loses a publish response | The server might have saved the result. | Check status reads the queue. The client checks the content ID and status before displaying success. |
| Pinterest times out on a write or returns an unusable receipt | The post might exist. No usable provider ID came back. | Keep `delivery_unknown` on the publication and variant. Block further changes with HTTP 409. Inspect the destination before manual reconciliation. |
| A worker reopens a recorded success | A receipt already exists for this content ID and platform. | Return it without another provider call. |
| The board list request times out | Reading the list has no publishing side effect. | Retry the read with backoff, up to four attempts. |

An explicit 400 or 401 response blocks the item until a new approval. If the worker exits at the point of acceptance, the next run sees the hold. That choice can also flag a post that was never sent, for example when a process dies immediately before the HTTP request.

## Reproduce the decision

With the development dependencies installed, run these from the repository root.

```sh
python -m pytest -q tests/test_publication_delivery.py tests/test_content.py
npm run test:web
```

[The integration test](../tests/test_publication_delivery.py#L63-L107) replaces HTTP transport and uses an isolated SQLite database. It loses a response, attempts another write, runs the scheduled worker and then simulates a stale client rescheduling the item. The transport sees one POST. [The browser component tests](../apps/web/tests/queue.test.mjs) cover the lost reply, the follow-up read and malformed responses. These tests make no live posts.

## Concurrency and restart

[Two independent sessions](../tests/test_publication_delivery.py#L135-L175) reach a barrier after validation. The mock provider withholds its acknowledgment until the second caller observes the hold. The test counts calls to the transport, since one database row alone could hide two outbound writes.

[A second test](../tests/test_publication_delivery.py#L177-L204) raises SystemExit after a simulated 201 and before the local receipt commit. A fresh session finds the hold and cannot send again. It simulates the transaction boundary, without killing a real worker.

CI runs the same file on SQLite and PostgreSQL 17. To repeat the PostgreSQL run, start a disposable local PostgreSQL instance with an empty dealforge_test database, set DATABASE_URL to its SQLAlchemy connection URL, and run `PUBLICATION_TEST_POSTGRES=1 pytest -v tests/test_publication_delivery.py`. Each test creates and removes a uniquely named schema.

## Recovery boundary

A local key can identify a saved receipt. It cannot prove what happened at the provider. Check the destination and preserve the hold if evidence is inconclusive. There is no automatic release or operator reconciliation screen. This strategy can leave a missed post. It does not guarantee delivery.

For a rollback, pause scheduled publication and keep live publishing disabled. An older worker does not understand the hold. Preserve both records and resolve held items before resuming.
