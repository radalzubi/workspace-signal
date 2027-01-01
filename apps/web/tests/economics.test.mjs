import assert from "node:assert/strict";
import test from "node:test";
import { act, createElement } from "react";
import { render } from "./dom.mjs";
import { Economics } from "../src/components/Economics.tsx";

const paid = {
  revenue: "245.70", gross_profit: "-84.30",
  break_even_cpc: "0.14", break_even_cpm: "2.46",
};

async function edit(input, value) {
  const { set } = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value");
  await act(async () => {
    set.call(input, value);
    input.dispatchEvent(new window.Event("input", { bubbles: true }));
  });
}

async function calculator(t, respond) {
  const fetch = t.mock.method(globalThis, "fetch", respond);
  const screen = await render(t, createElement(Economics));
  const form = screen.querySelector("form");
  const submit = () => act(async () => form.requestSubmit());
  return { screen, form, cpc: form.elements.namedItem("cpc"), submit, fetch };
}

test("a paid calculation keeps the submitted inputs beside its loss", async t => {
  const { screen, cpc, submit, fetch } = await calculator(t, async () => Response.json(paid));
  await edit(cpc, "0.15");
  await submit();
  const [path, request] = fetch.mock.calls[0].arguments;
  assert.equal(path, "/api/proxy/unit-economics");
  const input = JSON.parse(request.body);
  assert.equal(input.ad_cpc, 0.15);
  assert.ok(Math.abs(input.ctr - 0.018) < Number.EPSILON);
  assert.match(screen.textContent, /-\$84\.30/);
  assert.equal(cpc.value, "0.15");

  await edit(cpc, "0");
  assert.doesNotMatch(screen.textContent, /-\$84\.30/);
});

test("an old request cannot overwrite a newer scenario", async t => {
  const first = Promise.withResolvers();
  const { screen, cpc, submit } = await calculator(t, (_, request) =>
    JSON.parse(request.body).ad_cpc === 0
      ? first.promise
      : Promise.resolve(Response.json(paid))
  );
  await submit();
  await edit(cpc, "0.15");
  await submit();
  await act(async () => first.resolve(Response.json({ ...paid, gross_profit: "185.70" })));
  assert.match(screen.textContent, /-\$84\.30/);
  assert.doesNotMatch(screen.textContent, /185\.70/);
});

test("invalid percentages, fractional impressions and missing costs never reach the API", async t => {
  const { form, submit, fetch } = await calculator(t, async () => Response.json(paid));
  for (const [name, value] of [["ctr", "101"], ["impressions", "1.5"], ["cpc", ""], ["cpc", "-0.01"]]) {
    const field = form.elements.namedItem(name);
    await edit(field, value);
    assert.equal(field.checkValidity(), false, name);
    await submit();
    await edit(field, field.defaultValue);
  }
  assert.equal(fetch.mock.callCount(), 0);
});

test("invalid responses leave the inputs available for retry instead of displaying NaN", async t => {
  const replies = [
    async () => Response.json({ detail: "invalid" }, { status: 422 }),
    async () => Response.json({ ...paid, gross_profit: null }),
    async () => { throw new TypeError("offline"); },
    async () => Response.json(paid),
  ];
  const { screen, cpc, submit } = await calculator(t, () => replies.shift()());
  await edit(cpc, "0.15");
  for (let i = 0; i < 3; i++) {
    await submit();
    assert.ok(screen.querySelector('[role="alert"]'));
    assert.doesNotMatch(screen.textContent, /NaN|Gross profit/);
    assert.equal(cpc.value, "0.15");
  }
  await submit();
  assert.equal(screen.querySelector('[role="alert"]'), null);
  assert.match(screen.textContent, /-\$84\.30/);
});
