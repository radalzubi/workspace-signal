// Exercise the built server with disposable settings and no external accounts.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { once } from "node:events";
import { existsSync } from "node:fs";
import { createServer } from "node:net";
import { setTimeout as delay } from "node:timers/promises";

const bundle = [
  "apps/web/.next/standalone/apps/web/server.js",
  "apps/web/.next/standalone/server.js",
  "apps/web/server.js", // Web container.
].find(file => existsSync(file));
assert.ok(bundle, "Run npm run build:web first");
const host = "127.0.0.1";

async function checkAccess(configured) {
  const socket = createServer().listen(0, host);
  await once(socket, "listening");
  const {port} = socket.address();
  await new Promise(resolve => socket.close(resolve));
  const base = "http://" + host + ":" + port;
  const server = spawn(process.execPath, [bundle], {
    env: {
      NODE_ENV: "production", HOSTNAME: host, PORT: String(port),
      NEXT_TELEMETRY_DISABLED: "1",
      DASHBOARD_USER: configured ? "editor" : "",
      DASHBOARD_PASSWORD: configured ? randomBytes(24).toString("hex") : "",
    },
    stdio: "inherit",
  });
  const stopped = once(server, "exit");
  const get = path => fetch(base + path, {redirect: "manual",signal: AbortSignal.timeout(5000)});
  try {
    let homepage;
    const deadline = Date.now() + 15000;
    while (Date.now() < deadline && server.exitCode === null) {
      try {
        homepage = await get("/");
        break;
      } catch (error) {
        if (error.cause?.code !== "ECONNREFUSED") throw error;
        await delay(100);
      }
    }
    assert.equal(homepage?.status, 200);
    assert.match(await homepage.text(), /Workspace Signal/);
    for (const route of ["/overview", "/content-queue", "/api/proxy/overview"]) {
      const response = await get(route);
      assert.equal(response.status, configured ? 401 : 503, route);
      assert.match(response.headers.get("cache-control") ?? "", /no-store/);
      assert.match(response.headers.get("x-robots-tag") ?? "", /noindex/);
      if (configured) assert.match(response.headers.get("www-authenticate") ?? "", /^Basic /);
      await response.body?.cancel();
    }
    console.log("Public homepage OK, private routes " + (configured ? "require sign-in" : "disabled"));
  } finally {
    if (server.exitCode === null) server.kill("SIGTERM");
    await stopped;
  }
}
await checkAccess(false);
await checkAccess(true);
