import { BrandCredit } from "@/components/BrandCredit";
import Link from "next/link";
import Image from "next/image";

export default function NotFound() {
  return (
    <main className="fire-explorer">
      <div className="fire-page reader-fill">
        <header className="masthead">
          <Link href="/" prefetch={false} className="brand">
            <Image priority src="/brand/logo-icon.png" width={38} height={38} alt="" />
            <strong>TitanSkies <BrandCredit /></strong>
          </Link>
          <Link href="/" prefetch={false}>
            Explore Live Scans
          </Link>
        </header>
        <section className="finding" aria-labelledby="not-found-title">
          <h1 id="not-found-title">Page Not Found</h1>
          <p>Check the address or return to the latest satellite observations.</p>
          <p>
            <Link href="/">Back to Dashboard</Link>
          </p>
        </section>
        <footer className="fire-footer">
          <nav aria-label="Footer">
            <Link href="/scans/goes-19/2026-05-25/093618" prefetch={false}>Inspect the May 25, 2026 Scan</Link>
            <a href="https://github.com/hypertrial/titanskies">GitHub</a>
          </nav>
          <a href="https://www.hypertrial.ai/">TitanSkies by Hypertrial Labs</a>
        </footer>
      </div>
    </main>
  );
}
