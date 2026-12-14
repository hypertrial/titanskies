import { describe, expect, it, vi } from "vitest";
import nextConfig from "../next.config";

describe("self-hosted Next configuration", () => {
  it("builds a standalone server and redirects the legacy fire route", async () => {
    expect(nextConfig.output).toBe("standalone");
    expect(nextConfig.agentRules).toBe(false);
    expect(nextConfig.headers).toBeUndefined();
    const redirects = typeof nextConfig.redirects === "function" ? await nextConfig.redirects() : [];
    expect(redirects).toEqual([{ source: "/fire", destination: "/", permanent: true }]);
  });

  it("lets Vercel produce its platform build output", async () => {
    vi.stubEnv("VERCEL", "1");
    vi.resetModules();

    const { default: vercelConfig } = await import("../next.config");

    expect(vercelConfig.output).toBeUndefined();
    vi.unstubAllEnvs();
  });
});
