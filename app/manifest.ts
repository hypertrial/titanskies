import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "TitanSkies Satellite Data Verification",
    short_name: "TitanSkies",
    description:
      "Continuous internal-consistency verification of NOAA GOES-19 ABI fire observations with reproducible formal evidence.",
    id: "/",
    start_url: "/",
    scope: "/",
    display: "standalone",
    orientation: "any",
    background_color: "#07121b",
    theme_color: "#07121b",
    icons: [
      { src: "/pwa-icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/pwa-icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}
