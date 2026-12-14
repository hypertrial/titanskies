import { createHash } from "node:crypto";

import contract from "../../shared/fire-contract-v1.json";

export const FIRE_ASSET_HASH = "[0-9a-f]{20}";
export const FIRE_ASSET_NAME = "[a-z0-9][a-z0-9-]*";
export const FIRE_MANIFEST_PATH = new RegExp(`^fire/manifests/(${FIRE_ASSET_HASH})\\.json$`);
export const FIRE_ASSET_PATH = new RegExp(`^fire/assets/(${FIRE_ASSET_HASH})/${FIRE_ASSET_NAME}\\.json$`);
export const FIRE_LATEST_PATH = "fire/latest.json";
export const FIRE_STATUS_PATH = "fire/status.json";

export const FIRE_JSON_MAX_BYTES = contract.assetBudgets.jsonBytes;
export const FIRE_MANIFEST_MAX_BYTES = contract.assetBudgets.manifestJsonBytes;
export const FIRE_SCAN_MAX_BYTES = contract.assetBudgets.scanJsonBytes;

export type PublishedFirePointer = {
  version: "fire/v1";
  manifestPath: string;
  manifestUrl: string;
  updatedAt: string;
};

export function fireShortSha256(bytes: Uint8Array): string {
  return createHash("sha256").update(bytes).digest("hex").slice(0, 20);
}

export function isFirePointer(
  value: unknown,
  manifestUrlFor: (manifestPath: string) => string,
): value is PublishedFirePointer {
  if (!value || typeof value !== "object") return false;
  const pointer = value as Partial<PublishedFirePointer>;
  return pointer.version === "fire/v1"
    && typeof pointer.manifestPath === "string"
    && FIRE_MANIFEST_PATH.test(pointer.manifestPath)
    && pointer.manifestUrl === manifestUrlFor(pointer.manifestPath)
    && typeof pointer.updatedAt === "string"
    && Number.isFinite(Date.parse(pointer.updatedAt));
}
