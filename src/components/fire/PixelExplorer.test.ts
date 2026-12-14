import { describe, expect, it } from "vitest";

import type { FirePoint } from "@/data/fire/types";
import { FIRE_INTERPRETATION } from "@/data/fire/schema";

import { isPlottable } from "./FireMap";
import { pixelEligibility } from "./PixelExplorer";

const pixel: FirePoint = { row: 1, col: 2, lat: 30, lon: -100, mask: 30, dqf: 0,
  values: { temperature: "1000/2", area: "25000/2", power: "0" } };

describe("individual measurement eligibility", () => {
  it("uses the quantity-specific mask and preserves a valid zero", () => {
    expect(pixelEligibility(pixel, "power", FIRE_INTERPRETATION)).toBe("eligible");
    const probableFire = { ...pixel, mask: 33 };
    expect(pixelEligibility(probableFire, "power", FIRE_INTERPRETATION)).toBe("eligible");
    expect(pixelEligibility(probableFire, "temperature", FIRE_INTERPRETATION)).toBe("excluded");
    expect(pixelEligibility(probableFire, "area", FIRE_INTERPRETATION)).toBe("excluded");
    expect(pixelEligibility({ ...pixel, dqf: 1 }, "power", FIRE_INTERPRETATION)).toBe("excluded");
  });

  it("distinguishes missing measurements from excluded or unknown policy", () => {
    expect(pixelEligibility({ ...pixel, values: { ...pixel.values, area: null } }, "area", FIRE_INTERPRETATION)).toBe("unavailable");
    expect(pixelEligibility(pixel, "power", "fire-interpretation-v1")).toBe("unknown");
  });

  it("only plots finite geographic coordinates inside the published bounds", () => {
    expect(isPlottable(pixel)).toBe(true);
    expect(isPlottable({ ...pixel, lon: -145, lat: 72 })).toBe(true);
    expect(isPlottable({ ...pixel, lon: -145.1 })).toBe(false);
    expect(isPlottable({ ...pixel, lat: null })).toBe(false);
    expect(isPlottable({ ...pixel, lon: Number.NaN })).toBe(false);
  });
});
