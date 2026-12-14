export default async function globalSetup() {
  // Fetch-only warmup compiles the route without requiring any particular
  // browser binary (works for WebKit-only environments too).
  const port = Number(process.env.TITANSKIES_E2E_PORT ?? "3010");
  const url = `http://127.0.0.1:${port}/`;
  const deadline = Date.now() + 120_000;
  let lastError: unknown = null;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url, { redirect: "follow" });
      if (response.ok) {
        const body = await response.text();
        if (!body.includes("Satellite data verification")) {
          throw new Error("e2e homepage warmup returned unexpected content");
        }
        return;
      }
      lastError = new Error(`e2e homepage warmup failed: ${response.status}`);
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw lastError instanceof Error ? lastError : new Error("e2e homepage warmup timed out");
}
