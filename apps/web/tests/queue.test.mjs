import assert from "node:assert/strict";
import test from "node:test";
import { act, createElement } from "react";
import { render } from "./dom.mjs";
import { Queue } from "../src/components/Queue.tsx";

const draft = {
  id: "first", template_key: "deal", caption: "Test item", media_uri: null,
  status: "draft", quality_report: { passed: true }, winner_state: "new",
};

function button(card, label) {
  return Array.from(card.querySelectorAll("button")).find(node => node.textContent === label);
}

async function click(card, label) {
  await act(async () => button(card, label).click());
}

const state = card => card.querySelector(".state").textContent;

for (const [name, failure] of [
  ["lost connection", () => { throw new TypeError("network unavailable"); }],
  ["HTML gateway error", () => new Response("<html>bad gateway</html>", { status: 502 })],
  ["missing status", () => Response.json({ content_id: draft.id })],
  ["wrong item", () => Response.json({ content_id: "second", status: "approved" })],
  ["wrong result", () => Response.json({ content_id: draft.id, status: "published" })],
]) {
  test(`approval recovers after ${name} without an optimistic status change`, async t => {
    const fetch = t.mock.method(globalThis, "fetch", async () =>
      Response.json({ content_id: draft.id, status: "approved" }));
    fetch.mock.mockImplementationOnce(failure);
    const card = await render(t, createElement(Queue, { initial: [draft] }));
    await click(card, "Approve");
    assert.equal(state(card), "draft");
    assert.match(card.querySelector('[role="alert"]').textContent, /confirm/i);
    assert.equal(button(card, "Approve").disabled, false);
    assert.equal(fetch.mock.callCount(), 1);
    await click(card, "Approve");
    assert.equal(state(card), "approved");
    assert.equal(card.querySelector('[role="alert"]'), null);
    assert.equal(fetch.mock.callCount(), 2);
  });
}

test("an explicit policy rejection preserves the server explanation and permits correction", async t => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json({ detail: "Approval required" }, { status: 409 }));
  const card = await render(t, createElement(Queue, { initial: [draft] }));
  await click(card, "Publish");
  assert.equal(state(card), "draft");
  assert.equal(card.querySelector('[role="alert"]').textContent, "Approval required");
  assert.equal(button(card, "Approve").disabled, false);
});

test("an ambiguous publish is reconciled by GET only, even after a failed status check", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => Response.json([
    { id: "another", status: "published" }, { id: draft.id, status: "dry_run" },
  ]));
  fetch.mock.mockImplementationOnce(async () => { throw new Error("response lost after send"); }, 0);
  fetch.mock.mockImplementationOnce(async () => Response.json([{ id: "another", status: "published" }]), 1);
  const card = await render(t, createElement(Queue, { initial: [{ ...draft, status: "approved" }] }));
  await click(card, "Publish");
  assert.equal(state(card), "approved");
  assert.equal(button(card, "Publish"), undefined);
  assert.equal(fetch.mock.callCount(), 1);
  await click(card, "Check status");
  assert.match(card.querySelector('[role="alert"]').textContent, /unconfirmed/i);
  assert.equal(state(card), "approved");
  await click(card, "Check status");
  assert.equal(state(card), "dry run");
  assert.equal(button(card, "Publish").disabled, true);
  assert.equal(card.querySelector('[role="alert"]'), null);
  assert.deepEqual(fetch.mock.calls.map(({ arguments: [url, init] }) => [init.method, url]), [
    ["PATCH", "/api/proxy/content/first"],
    ["GET", "/api/proxy/content"],
    ["GET", "/api/proxy/content"],
  ]);
  assert.equal(fetch.mock.calls[1].arguments[1].cache, "no-store");
});

test("one pending item does not lock unrelated cards or allow a second submit", async t => {
  const pending = Promise.withResolvers();
  const fetch = t.mock.method(globalThis, "fetch", () => pending.promise);
  const container = await render(t, createElement(Queue, { initial: [draft, { ...draft, id: "second" }] }));
  const [first, second] = container.querySelectorAll("article");
  await click(first, "Reject");
  assert.equal(button(first, "Reject").disabled, true);
  assert.equal(button(second, "Approve").disabled, false);
  await click(first, "Reject");
  assert.equal(fetch.mock.callCount(), 1);
  await act(async () => pending.resolve(Response.json({ content_id: draft.id, status: "rejected" })));
  assert.equal(state(first), "rejected");
  assert.equal(state(second), "draft");
  assert.equal(button(first, "Approve").disabled, false);
});

test("an uncertain provider delivery stays read-only until the API confirms resolution", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () =>
    Response.json([{ id: draft.id, status: "published" }]));
  fetch.mock.mockImplementationOnce(async () => Response.json({
    content_id: draft.id, status: "delivery_unknown", detail: "Provider response timed out",
  }, { status: 409 }), 0);
  fetch.mock.mockImplementationOnce(async () =>
    Response.json([{ id: draft.id, status: "delivery_unknown" }]), 1);
  const card = await render(t, createElement(Queue, { initial: [{ ...draft, status: "approved" }] }));
  await click(card, "Publish");
  assert.equal(state(card), "delivery unknown");
  assert.match(card.querySelector('[role="alert"]').textContent, /destination/);
  await click(card, "Check status");
  assert.equal(card.querySelectorAll("button").length, 1);
  assert.equal(button(card, "Publish"), undefined);
  await click(card, "Check status");
  assert.equal(state(card), "published");
  assert.equal(button(card, "Publish").disabled, true);
  assert.deepEqual(fetch.mock.calls.map(call => call.arguments[1].method), ["PATCH", "GET", "GET"]);
});

test("a reload and a malformed refresh cannot unlock an unresolved item", async t => {
  t.mock.method(globalThis, "fetch", async () =>
    Response.json([{ id: draft.id, status: "unexpected" }]));
  const card = await render(t, createElement(Queue, { initial: [{ ...draft, status: "delivery_unknown" }] }));
  assert.equal(button(card, "Publish"), undefined);
  await click(card, "Check status");
  assert.equal(state(card), "delivery unknown");
  assert.equal(button(card, "Check status").disabled, false);
  assert.equal(card.querySelectorAll("button").length, 1);
});
