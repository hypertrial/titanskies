import Link from "next/link";
import Image from "next/image";

export default function NotFound() {
  return (
    <main className="fallback-shell not-found-shell">
      <section className="fallback-card panel" aria-labelledby="not-found-title">
        <div className="fallback-brand" aria-label="TitanSkies Satellite Data Verification">
          <Image src="/brand/logo-icon.png" alt="" width={28} height={28} priority unoptimized />
          <span><strong>TitanSkies</strong><small>Data Verification</small></span>
        </div>
        <p className="eyebrow">Error 404</p>
        <h1 id="not-found-title">Page Not Found</h1>
        <p>Check the address or return to the latest satellite observations.</p>
        <Link className="fallback-action" href="/">Back to Dashboard</Link>
      </section>
    </main>
  );
}
