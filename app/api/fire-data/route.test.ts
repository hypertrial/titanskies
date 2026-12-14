import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

import { afterEach, expect, it, vi } from "vitest";

import { installTempDataDir } from "../../../tests/support/tempDataDir";
import { GET } from "./route";

const createDataDir = installTempDataDir();

afterEach(() => {
  vi.unstubAllEnvs();
});

it("redirects Blob mode only to an approved Vercel Blob fire pointer", async () => {
  vi.stubEnv("STORAGE_BACKEND", "blob");
  vi.stubEnv("PUBLIC_BLOB_BASE_URL", "https://store.public.blob.vercel-storage.com/");
  const response = await GET();
  expect(response.status).toBe(307);
  expect(response.headers.get("location")).toBe("https://store.public.blob.vercel-storage.com/fire/v2/latest.json");
  const legacy = await GET(new Request("https://example.org/api/fire-data?version=1"));
  expect(legacy.headers.get("location")).toBe("https://store.public.blob.vercel-storage.com/fire/latest.json");
});

it("fails closed for an invalid Blob origin", async () => {
  vi.stubEnv("STORAGE_BACKEND", "blob");
  vi.stubEnv("PUBLIC_BLOB_BASE_URL", "https://blob.vercel-storage.com.attacker.example");
  expect((await GET()).status).toBe(503);
});

it("returns the validated local fire pointer", async () => {
  vi.stubEnv("STORAGE_BACKEND", "local");
  vi.stubEnv("PUBLIC_BLOB_BASE_URL", "");
  const root = await createDataDir("titanskies-fire-data-");
  await mkdir(path.join(root, "fire"));
  const pointer = {
    version: "fire/v1",
    manifestPath: "fire/manifests/0123456789abcdef0123.json",
    manifestUrl: "/data/fire/manifests/0123456789abcdef0123.json",
    updatedAt: "2026-12-14T00:00:00Z",
  };
  await writeFile(path.join(root, "fire/latest.json"), JSON.stringify(pointer));
  const response = await GET();
  expect(response.status).toBe(200);
  await expect(response.json()).resolves.toEqual(pointer);
});

it("fails closed when no local fire pointer exists", async () => {
  vi.stubEnv("STORAGE_BACKEND", "local");
  vi.stubEnv("PUBLIC_BLOB_BASE_URL", "");
  await createDataDir("titanskies-fire-data-empty-");
  expect((await GET()).status).toBe(503);
});
