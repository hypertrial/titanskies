import { afterEach, describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";
import { mkdtemp, mkdir, symlink, unlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";

import { installTempDataDir } from "../../tests/support/tempDataDir";
import { isLocalContextPointer, localManifestAssetsAvailable, readLocalDataFile } from "./localData";

const createDataDir = installTempDataDir();

afterEach(() => {
  vi.useRealTimers();
});

describe("local publication reader", () => {
  it("accepts only canonical local context pointers", () => {
    const manifestPath = "context/manifests/aaaaaaaaaaaaaaaaaaaa.json";
    const pointer = { version: 8, manifestPath, manifestUrl: `/data/${manifestPath}`, updatedAt: "2026-09-10T12:00:00Z" };
    expect(isLocalContextPointer(pointer)).toBe(true);
    expect(isLocalContextPointer({ ...pointer, manifestUrl: "https://example.invalid/manifest.json" })).toBe(false);
    expect(isLocalContextPointer({ ...pointer, manifestPath: "../manifest.json" })).toBe(false);
  });
  it("serves only allowlisted mutable and hashed publication paths", async () => {
    const directory = await createDataDir();
    const png = Buffer.from("89504e470d0a1a0a", "hex");
    const digest = createHash("sha256").update(png).digest("hex").slice(0, 20);
    await mkdir(path.join(directory, `context/assets/${digest}`), { recursive: true });
    await writeFile(path.join(directory, "context/latest.json"), "{}", "utf8");
    await writeFile(path.join(directory, `context/assets/${digest}/smoke.png`), png);

    await expect(readLocalDataFile(["context", "latest.json"])).resolves.toMatchObject({
      contentType: "application/json",
      immutable: false,
      value: {},
    });
    await expect(readLocalDataFile(["context", "assets", digest, "smoke.png"])).resolves.toMatchObject({
      contentType: "image/png",
      immutable: true,
    });
    await expect(readLocalDataFile(["context", "assets", "not-hashed", "smoke.png"])).resolves.toBeNull();
    await expect(readLocalDataFile(["context", "latest.xml"])).resolves.toBeNull();
  });

  it("enforces the 750KB json budget on manifests but the monitor budget on assets", async () => {
    const directory = await createDataDir();
    const oversized = JSON.stringify({ padding: "x".repeat(800_000) });
    const digest = createHash("sha256").update(oversized).digest("hex").slice(0, 20);
    await mkdir(path.join(directory, "context/manifests"), { recursive: true });
    await mkdir(path.join(directory, `context/assets/${digest}`), { recursive: true });
    await writeFile(path.join(directory, `context/manifests/${digest}.json`), oversized, "utf8");
    await writeFile(path.join(directory, `context/assets/${digest}/monitors.json`), oversized, "utf8");
    await expect(readLocalDataFile(["context", "manifests", `${digest}.json`])).resolves.toBeNull();
    await expect(readLocalDataFile(["context", "assets", digest, "monitors.json"])).resolves.toMatchObject({
      contentType: "application/json",
      immutable: true,
    });
  });

  it("rejects traversal, symlinks, directories, and oversized files", async () => {
    const directory = await createDataDir();
    await mkdir(path.join(directory, "context/manifests"), { recursive: true });
    const outside = path.join(await mkdtemp(path.join(tmpdir(), "titanskies-outside-")), "secret.json");
    await writeFile(outside, "{}", "utf8");
    await symlink(outside, path.join(directory, "context/manifests/aaaaaaaaaaaaaaaaaaaa.json"));
    await writeFile(path.join(directory, "context/manifests/bbbbbbbbbbbbbbbbbbbb.json"), Buffer.alloc(2 * 1024 * 1024 + 1));

    await expect(readLocalDataFile(["..", "secret.json"])).resolves.toBeNull();
    await expect(readLocalDataFile(["context", "manifests", "aaaaaaaaaaaaaaaaaaaa.json"])).resolves.toBeNull();
    await expect(readLocalDataFile(["context", "manifests", "bbbbbbbbbbbbbbbbbbbb.json"])).resolves.toBeNull();
    await expect(readLocalDataFile(["context", "manifests"])).resolves.toBeNull();
  });

  it("rejects invalid JSON, invalid PNG signatures, and mismatched content hashes", async () => {
    const directory = await createDataDir();
    await mkdir(path.join(directory, "context/assets/aaaaaaaaaaaaaaaaaaaa"), { recursive: true });
    await mkdir(path.join(directory, "context/assets/bbbbbbbbbbbbbbbbbbbb"), { recursive: true });
    await writeFile(path.join(directory, "context/status.json"), "not json", "utf8");
    await writeFile(path.join(directory, "context/assets/aaaaaaaaaaaaaaaaaaaa/smoke.png"), Buffer.from("not png"));
    await writeFile(path.join(directory, "context/assets/bbbbbbbbbbbbbbbbbbbb/data.json"), "{}", "utf8");

    await expect(readLocalDataFile(["context", "status.json"])).resolves.toBeNull();
    await expect(readLocalDataFile(["context", "assets", "aaaaaaaaaaaaaaaaaaaa", "smoke.png"])).resolves.toBeNull();
    await expect(readLocalDataFile(["context", "assets", "bbbbbbbbbbbbbbbbbbbb", "data.json"])).resolves.toBeNull();
  });

  it("deduplicates successful immutable-manifest asset verification", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-09-10T12:00:00Z"));
    const directory = await createDataDir();
    const body = Buffer.from("{}");
    const digest = createHash("sha256").update(body).digest("hex").slice(0, 20);
    const pathname = `context/assets/${digest}/data.json`;
    await mkdir(path.join(directory, `context/assets/${digest}`), { recursive: true });
    await writeFile(path.join(directory, pathname), body);
    const manifest = { dataUrl: `/data/${pathname}` };

    const first = localManifestAssetsAvailable("context/manifests/aaaaaaaaaaaaaaaaaaaa.json", manifest);
    const concurrent = localManifestAssetsAvailable("context/manifests/aaaaaaaaaaaaaaaaaaaa.json", manifest);
    expect(concurrent).toBe(first);
    await expect(first).resolves.toBe(true);
    expect(localManifestAssetsAvailable("context/manifests/aaaaaaaaaaaaaaaaaaaa.json", manifest)).toBe(first);
    await unlink(path.join(directory, pathname));
    await vi.advanceTimersByTimeAsync(59_999);
    expect(localManifestAssetsAvailable("context/manifests/aaaaaaaaaaaaaaaaaaaa.json", manifest)).toBe(first);
    await vi.advanceTimersByTimeAsync(1);
    const revalidated = localManifestAssetsAvailable("context/manifests/aaaaaaaaaaaaaaaaaaaa.json", manifest);
    expect(revalidated).not.toBe(first);
    await expect(revalidated).resolves.toBe(false);
  });
});
