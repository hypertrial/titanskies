import landsatContract from "../../shared/landsat-contract-v1.json";
import viirsContract from "../../shared/viirs-contract-v1.json";
import imergContract from "../../shared/imerg-contract-v1.json";
import { fireShortSha256 } from "./firePublicationContract";

export { fireShortSha256 as nasaShortSha256 };

export const NASA_ASSET_HASH = "[0-9a-f]{20}";
export const NASA_ASSET_NAME = "[a-z0-9][a-z0-9-]*";

export type NasaProductId = "landsat" | "viirs" | "imerg";

export type NasaProductContract = {
  id: NasaProductId;
  version: string;
  manifestPath: RegExp;
  assetPath: RegExp;
  latestPath: string;
  statusPath: string;
  jsonMaxBytes: number;
  manifestMaxBytes: number;
  scanMaxBytes: number;
};

export type PublishedNasaPointer<P extends NasaProductId = NasaProductId> = {
  version: string;
  product: P;
  manifestPath: string;
  manifestUrl: string;
  updatedAt: string;
};

type Budgets = { jsonBytes: number; manifestJsonBytes: number; scanJsonBytes: number };

function nasaProduct(id: NasaProductId, version: string, budgets: Budgets): NasaProductContract {
  return {
    id,
    version,
    manifestPath: new RegExp(`^${id}/manifests/(${NASA_ASSET_HASH})\\.json$`),
    assetPath: new RegExp(`^${id}/assets/${NASA_ASSET_HASH}/${NASA_ASSET_NAME}\\.json$`),
    latestPath: `${id}/latest.json`,
    statusPath: `${id}/status.json`,
    jsonMaxBytes: budgets.jsonBytes,
    manifestMaxBytes: budgets.manifestJsonBytes,
    scanMaxBytes: budgets.scanJsonBytes,
  };
}

export const LANDSAT_PUBLICATION = nasaProduct("landsat", "landsat/v1", landsatContract.assetBudgets);
export const VIIRS_PUBLICATION = nasaProduct("viirs", "viirs/v1", viirsContract.assetBudgets);
export const IMERG_PUBLICATION = nasaProduct("imerg", "imerg/v1", imergContract.assetBudgets);

export const NASA_PUBLICATIONS: readonly NasaProductContract[] = [
  LANDSAT_PUBLICATION,
  VIIRS_PUBLICATION,
  IMERG_PUBLICATION,
];

export function isNasaPointer<P extends NasaProductId>(
  value: unknown,
  product: NasaProductContract & { id: P },
  manifestUrlFor: (manifestPath: string) => string,
): value is PublishedNasaPointer<P> {
  if (!value || typeof value !== "object") return false;
  const pointer = value as Partial<PublishedNasaPointer<P>>;
  return pointer.version === product.version
    && pointer.product === product.id
    && typeof pointer.manifestPath === "string"
    && product.manifestPath.test(pointer.manifestPath)
    && pointer.manifestUrl === manifestUrlFor(pointer.manifestPath)
    && typeof pointer.updatedAt === "string"
    && Number.isFinite(Date.parse(pointer.updatedAt));
}
