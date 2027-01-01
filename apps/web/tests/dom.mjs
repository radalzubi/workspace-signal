import { JSDOM } from "jsdom";
import { act } from "react";

// Node runs each test file in a separate process. Install the DOM before
// React DOM checks for browser event support.
const { window } = new JSDOM("<!doctype html>", { url: "http://localhost/" });
Object.assign(globalThis, {
  window,
  document: window.document,
  FormData: window.FormData,
  IS_REACT_ACT_ENVIRONMENT: true,
});
const { createRoot } = await import("react-dom/client");

export async function render(t, element) {
  const container = document.body.appendChild(document.createElement("main"));
  const root = createRoot(container);
  t.after(async () => {
    await act(async () => root.unmount());
    container.remove();
  });
  await act(async () => root.render(element));
  return container;
}
