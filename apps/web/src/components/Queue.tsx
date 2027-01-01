"use client";

import { useState } from "react";
import Image from "next/image";
import { API_PUBLIC_URL } from "@/lib/api";

export type QueueItem = {
  id: string;
  template_key: string;
  caption: string;
  media_uri: string | null;
  status: string;
  quality_report: { passed?: boolean; errors?: string[] };
  winner_state: string;
};

const knownStatuses = new Set([
  "draft", "approved", "rejected", "scheduled", "regeneration_requested",
  "blocked", "published", "dry_run", "delivery_unknown",
]);
const expected = { approve: ["approved"], reject: ["rejected"], publish: ["published", "dry_run"] };
type Action = keyof typeof expected;
type Operation = Action | "check";

function confirmedStatus(data: unknown, id: string, operation: Operation): string | undefined {
  if (operation === "check") {
    if (!Array.isArray(data)) return;
    const record = data.find(item => item?.id === id);
    return knownStatuses.has(record?.status) ? record.status : undefined;
  }
  if (!data || typeof data !== "object" || !("content_id" in data) || data.content_id !== id) return;
  if ("status" in data && typeof data.status === "string" && expected[operation].includes(data.status)) {
    return data.status;
  }
}

function QueueCard({ item }: { item: QueueItem }) {
  const [status, setStatus] = useState(item.status);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const readOnly = uncertain || status === "delivery_unknown";
  const notice = message || (status === "delivery_unknown"
    ? "Delivery is unresolved. Verify the post at its destination before reconciling this item."
    : "");

  async function act(operation: Operation) {
    if (busy || (readOnly && operation !== "check")) return;
    setBusy(true);
    setMessage("");
    try {
      // A timeout can occur after the provider accepted the post. Reconcile
      // with a read, never a second PATCH triggered by the first request.
      const signal = AbortSignal.timeout(20_000);
      const response = operation === "check"
        ? await fetch("/api/proxy/content", { method: "GET", cache: "no-store", signal })
        : await fetch(`/api/proxy/content/${encodeURIComponent(item.id)}`, {
            method: "PATCH",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ action: operation }),
            signal,
          });
      const result = await response.json();
      if (operation !== "check" && response.status === 409 && result?.status === "delivery_unknown") {
        if (result.content_id !== item.id) throw new Error("Mismatched queue item");
        setStatus("delivery_unknown");
        return;
      }
      if (operation !== "check" && response.status >= 400 && response.status < 500) {
        const detail = typeof result?.detail === "string" ? result.detail.trim() : "";
        setMessage(detail || `Request declined (HTTP ${response.status}).`);
        return;
      }
      const next = response.ok && confirmedStatus(result, item.id, operation);
      if (!next) throw new Error("Unconfirmed queue state");
      setStatus(next);
      setUncertain(false);
      if (operation === "check" && next !== "delivery_unknown" && !expected.publish.includes(next)) {
        setMessage("The queue has no completed post. Check the destination before publishing again.");
      }
    } catch {
      if (operation === "publish" || operation === "check") {
        setUncertain(true);
        setMessage("Publication unconfirmed. Check the saved status before taking another action.");
      } else {
        setMessage("Couldn’t confirm the change. Refresh the queue or try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="content-card" aria-busy={busy}>
      <div className="preview">
        {item.media_uri
          ? <Image src={`${API_PUBLIC_URL}${item.media_uri}`} alt="Generated affiliate Pin preview" width={1000} height={1500} unoptimized />
          : <div className="empty">Render pending</div>}
        <span className={`state ${status}`}>{status.replaceAll("_", " ")}</span>
      </div>
      <div className="content-card-body">
        <p className="eyebrow">{item.template_key.replaceAll("_", " ")} • PINTEREST</p>
        <p className="caption">{item.caption}</p>
        <div className="quality">
          {item.quality_report?.passed ? "✓ Quality checks passed" : `⚠ ${(item.quality_report?.errors ?? []).join(", ")}`}
        </div>
        {notice && <p role="alert">{notice}</p>}
        <div className="actions">
          {readOnly ? (
            <button type="button" onClick={() => act("check")} disabled={busy}>Check status</button>
          ) : (
            <>
              <button type="button" onClick={() => act("approve")} disabled={busy}>Approve</button>
              <button type="button" onClick={() => act("publish")} disabled={busy || expected.publish.includes(status)}>Publish</button>
              <button type="button" className="ghost" onClick={() => act("reject")} disabled={busy}>Reject</button>
            </>
          )}
        </div>
      </div>
    </article>
  );
}

export function Queue({ initial }: { initial: QueueItem[] }) {
  return <div className="queue-grid">{initial.map(item => <QueueCard key={item.id} item={item} />)}</div>;
}
