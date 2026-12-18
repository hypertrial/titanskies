import type { Metadata, Viewport } from "next";
import "@fontsource-variable/inter";
import "@fontsource-variable/manrope";
import "./globals.css";
import "./fire.css";

export const metadata: Metadata = {
  metadataBase: new URL("http://127.0.0.1:8080"),
  title: "TitanSkies by Hypertrial Labs",
  description:
    "Continuous internal-consistency verification of NOAA GOES-19 ABI fire observations with reproducible formal evidence.",
};

export const viewport: Viewport = {
  colorScheme: "dark",
  themeColor: "#07121b",
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
