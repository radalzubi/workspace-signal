"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { money } from "@/lib/api";

const fields = [
  { name: "impressions", label: "Impressions", value: 100000, step: 1 },
  { name: "ctr", label: "CTR %", value: 1.8, max: 100 },
  { name: "conversion", label: "Conversion %", value: 3.5, max: 100 },
  { name: "aov", label: "Average order value", value: 65 },
  { name: "commission", label: "Commission %", value: 6, max: 100 },
  { name: "cpc", label: "Ad CPC", value: 0 },
  { name: "ai", label: "AI cost", value: 15 },
  { name: "infra", label: "Infrastructure", value: 45 },
];

// FastAPI serializes Decimal amounts as strings. Reject missing fields instead
// of rendering a failed calculation as $0.00 or $NaN.
function parseResult(body: unknown) {
  if (!body || typeof body !== "object") throw new Error("Missing result");
  function amount(key: string) {
    const value: unknown = (body as Record<string, unknown>)[key];
    if ((typeof value !== "string" || !value.trim()) && typeof value !== "number") {
      throw new Error("Missing amount");
    }
    const number = Number(value);
    if (!Number.isFinite(number)) throw new Error("Invalid amount");
    return number;
  }
  return {
    revenue: amount("revenue"),
    profit: amount("gross_profit"),
    cpc: amount("break_even_cpc"),
    cpm: amount("break_even_cpm"),
  };
}

type Scenario =
  | { status: "idle" | "pending" | "failed" }
  | { status: "ready"; result: ReturnType<typeof parseResult> };

export function Economics() {
  const [scenario, setScenario] = useState<Scenario>({ status: "idle" });
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  function invalidate() {
    request.current?.abort();
    setScenario({ status: "idle" });
  }

  async function calculate(event: FormEvent<HTMLFormElement>) {
    // An action on this form would reset the inputs after every successful submit.
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const number = (key: string) => Number(form.get(key));
    const payload = {
      impressions: number("impressions"),
      ctr: number("ctr") / 100,
      conversion_rate: number("conversion") / 100,
      average_order_value: number("aov"),
      commission_rate: number("commission") / 100,
      ad_cpc: number("cpc"),
      ad_cpm: 0,
      ai_cost: number("ai"),
      infrastructure_cost: number("infra"),
    };

    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setScenario({ status: "pending" });
    try {
      const response = await fetch("/api/proxy/unit-economics", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("Calculation failed");
      const result = parseResult(await response.json());
      if (!controller.signal.aborted) setScenario({ status: "ready", result });
    } catch {
      if (!controller.signal.aborted) setScenario({ status: "failed" });
    }
  }

  const pending = scenario.status === "pending";
  const result = scenario.status === "ready" ? scenario.result : null;
  return (
    <section className="panel economics">
      <div className="panel-head">
        <div>
          <p className="eyebrow">SCENARIO MODEL</p>
          <h2>Unit economics calculator</h2>
        </div>
      </div>
      <form className="economics-form" onSubmit={calculate} onInput={invalidate}>
        {fields.map(({ name, label, value, step, max }) => (
          <label key={name}>
            {label}
            <input name={name} type="number" min="0" max={max} step={step ?? "0.01"} defaultValue={value} required />
          </label>
        ))}
        <button className="primary" type="submit" disabled={pending}>
          {pending ? "Calculating…" : "Calculate economics"}
        </button>
      </form>
      {scenario.status === "failed" && (
        <p role="alert">Couldn’t calculate this scenario. Check your inputs and try again.</p>
      )}
      <div aria-live="polite" aria-busy={pending}>
        {result && (
          <div className="economics-result">
            <div><span>Revenue</span><b>{money(result.revenue)}</b></div>
            <div><span>Gross profit</span><b className={result.profit >= 0 ? "positive" : "negative"}>{money(result.profit)}</b></div>
            <div><span>Break-even CPC</span><b>{money(result.cpc)}</b></div>
            <div><span>Break-even CPM</span><b>{money(result.cpm)}</b></div>
          </div>
        )}
      </div>
    </section>
  );
}
