#!/usr/bin/env node
// Frontend frame benchmark for the fire verification dashboard (fire/v1).
// Loads the production build against the bundled synthetic fire demo,
// selects the singleton-contradiction scan, and samples animation frames
// while scrolling the results column (desktop + mobile viewports).
import { chromium } from "@playwright/test";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";

const requireHardware = process.argv.includes("--require-hardware");
const port = Number(process.env.FRONTEND_BENCHMARK_PORT ?? 3020);
const baseURL = `http://127.0.0.1:${port}`;
const fireUrl = process.env.TITANSKIES_BENCHMARK_FIRE_URL?.trim() || "/demo/fire/latest.json";
const require = createRequire(import.meta.url);
const nextBin = require.resolve("next/dist/bin/next");
const server = spawn(process.execPath, [nextBin, "start", "-H", "127.0.0.1", "-p", String(port)], {
  env: { ...process.env, NEXT_PUBLIC_FIRE_URL: fireUrl },
  stdio: ["ignore", "pipe", "pipe"],
});
let serverOutput = "";
server.stdout.on("data", (chunk) => { serverOutput += chunk; });
server.stderr.on("data", (chunk) => { serverOutput += chunk; });

async function ready() {
  const deadline = Date.now() + 60_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${baseURL}${fireUrl.startsWith("http") ? "" : fireUrl}`, { cache: "no-store" });
      if (response.ok) return;
    } catch { /* server not up yet */ }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`frontend benchmark server did not become ready:\n${serverOutput}`);
}

async function sample(page, label, durationMs = 2500, interaction = null) {
  const sampling = page.evaluate(async (duration) => {
    const deltas = [];
    let longestTask = 0;
    let last = performance.now();
    const observer = typeof PerformanceObserver !== "undefined"
      ? new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) longestTask = Math.max(longestTask, entry.duration);
        })
      : null;
    try { observer?.observe({ entryTypes: ["longtask"] }); } catch { /* unsupported */ }
    await new Promise((resolve) => {
      const started = performance.now();
      const tick = (now) => {
        deltas.push(now - last);
        last = now;
        if (now - started < duration) requestAnimationFrame(tick);
        else resolve(null);
      };
      requestAnimationFrame(tick);
    });
    observer?.disconnect();
    deltas.sort((a, b) => a - b);
    const at = (fraction) => deltas[Math.min(deltas.length - 1, Math.floor(deltas.length * fraction))] ?? 0;
    return {
      frames: deltas.length,
      medianFrameMs: at(0.5),
      p95FrameMs: at(0.95),
      framesOver50Percent: deltas.length ? (deltas.filter((d) => d > 50).length / deltas.length) * 100 : 0,
      longestMainThreadTaskMs: longestTask,
    };
  }, durationMs);
  await page.waitForTimeout(300);
  const interactionPromise = interaction ? interaction() : Promise.resolve();
  const result = await sampling;
  await interactionPromise;
  if (!result.frames || result.frames < 10) throw new Error(`${label} sampled only ${result.frames ?? 0} frames; refusing to pass an empty measurement`);
  return { label, ...result };
}

async function scrollResults(page) {
  await page.evaluate(async () => {
    const scroller = document.querySelector(".fire-explorer");
    if (!scroller) throw new Error("fire explorer scroller not found");
    for (let step = 0; step < 6; step += 1) {
      scroller.scrollTop += 220;
      await new Promise((resolve) => setTimeout(resolve, 120));
    }
  });
}

async function openFirePage(page) {
  await page.goto(baseURL);
  await page.getByRole("region", { name: "Featured Result" }).getByText("1 of 2", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Explore Scans" }).click();
  await page.getByRole("group", { name: /by Scan/ }).getByRole("button", { name: /25 May 09:36 UTC/ }).click();
  const power = page.locator(".quantity").filter({ hasText: "Contradictory" });
  await power.locator("summary").click();
  await power.getByRole("table").waitFor();
  const metrics = await page.evaluate(() => {
    const root = document.querySelector(".fire-explorer");
    const downloads = performance.getEntriesByType("resource").map(entry => new URL(entry.name).pathname);
    return {
      overflow: root.scrollWidth - root.clientWidth,
      unexpected: downloads.filter(url => /\/(points-|evidence-|geo\/|history\.json)/.test(url)),
    };
  });
  if (metrics.overflow > 1 || metrics.unexpected.length) {
    throw new Error(`Unexpected dashboard layout or downloads: ${JSON.stringify(metrics)}`);
  }
}

let browser;
try {
  await ready();
  browser = await chromium.launch({ headless: !requireHardware });
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1.5 });
  await openFirePage(page);
  const renderer = await page.evaluate(() => {
    const gl = document.createElement("canvas").getContext("webgl2");
    if (!gl) return "unavailable";
    const debug = gl.getExtension("WEBGL_debug_renderer_info");
    return debug ? String(gl.getParameter(debug.UNMASKED_RENDERER_WEBGL)) : String(gl.getParameter(gl.RENDERER));
  });
  const softwareRenderer = /SwiftShader|llvmpipe|Microsoft Basic Render/i.test(renderer);
  if (requireHardware && softwareRenderer) throw new Error(`hardware benchmark rejected software renderer: ${renderer}`);

  const results = [];
  results.push(await sample(page, "fire-idle-desktop", 1500));
  results.push(await sample(page, "fire-scroll-desktop", 2500, () => scrollResults(page)));
  await page.close();

  const mobilePage = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 });
  await openFirePage(mobilePage);
  results.push(await sample(mobilePage, "fire-scroll-mobile", 2500, () => scrollResults(mobilePage)));
  await mobilePage.close();

  console.log(JSON.stringify({ renderer, rendererClass: softwareRenderer ? "software" : "hardware", requireHardware, fireUrl, results }, null, 2));
  for (const result of results) {
    if (result.medianFrameMs > 50) throw new Error(`${result.label} median frame ${result.medianFrameMs}ms exceeded 50ms`);
    if (result.p95FrameMs > 100) throw new Error(`${result.label} p95 frame ${result.p95FrameMs}ms exceeded 100ms`);
    if (result.longestMainThreadTaskMs > 200) throw new Error(`${result.label} longest main-thread task ${result.longestMainThreadTaskMs}ms exceeded 200ms`);
  }
} finally {
  await browser?.close();
  server.kill("SIGTERM");
}
