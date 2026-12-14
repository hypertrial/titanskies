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
        <p className="eyebrow">TitanSkies Satellite Data Verification · 404</p>
        <h1 id="not-found-title">This page isn’t here.</h1>
        <p>The address may be outdated. Return to the satellite data verification dashboard to keep exploring current GOES-19 fire observation audits.</p>
        <Link className="fallback-action" href="/">Return to the verification dashboard</Link>
      </section>
    </main>
  );
}
