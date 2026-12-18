import { describe, expect, it } from "vitest";
import {
  IMERG_PUBLICATION,
  LANDSAT_PUBLICATION,
  NASA_PUBLICATIONS,
  VIIRS_PUBLICATION,
  isNasaPointer,
} from "./nasaPublicationContract";

const HASH = "0123456789abcdef0123";

function pointer(product: (typeof NASA_PUBLICATIONS)[number]) {
  const manifestPath = `${product.id}/manifests/${HASH}.json`;
  return {
    version: product.version,
    product: product.id,
    manifestPath,
    manifestUrl: `https://store.example/${manifestPath}`,
    updatedAt: "2026-12-18T00:00:00Z",
  };
}

describe("NASA publication pointers", () => {
  it("lists the three promoted products", () => {
    expect(NASA_PUBLICATIONS.map((p) => p.id)).toEqual(["landsat", "viirs", "imerg"]);
    expect(LANDSAT_PUBLICATION.latestPath).toBe("landsat/latest.json");
    expect(VIIRS_PUBLICATION.statusPath).toBe("viirs/status.json");
    expect(IMERG_PUBLICATION.manifestPath.test(`imerg/manifests/${HASH}.json`)).toBe(true);
  });

  it.each(NASA_PUBLICATIONS)("accepts a well-formed $id pointer", (product) => {
    expect(isNasaPointer(pointer(product), product, (p) => `https://store.example/${p}`)).toBe(true);
  });

  it("rejects wrong origin, version, and product", () => {
    const good = pointer(LANDSAT_PUBLICATION);
    const urlFor = (p: string) => `https://store.example/${p}`;
    expect(isNasaPointer({ ...good, manifestUrl: `https://evil.example/${good.manifestPath}` }, LANDSAT_PUBLICATION, urlFor)).toBe(false);
    expect(isNasaPointer({ ...good, version: "landsat/v9" }, LANDSAT_PUBLICATION, urlFor)).toBe(false);
    expect(isNasaPointer({ ...good, product: "viirs" }, LANDSAT_PUBLICATION, urlFor)).toBe(false);
    expect(isNasaPointer({ ...good, manifestPath: `viirs/manifests/${HASH}.json` }, LANDSAT_PUBLICATION, urlFor)).toBe(false);
  });
});
