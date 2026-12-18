import { BrandCredit } from "@/components/BrandCredit";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import Image from "next/image";
import Link from "next/link";
import contract from "@/../shared/fire-contract-v1.json";
import "./historic.css";

export const metadata = {
  title: "May 25, 2026 GOES-19 Scan | TitanSkies by Hypertrial Labs",
  description:
    "A reproducible comparison of reported and calculated fire radiative power in a GOES-19 scan.",
};

const repository = "https://github.com/hypertrial/titanskies";
const revision = "6c1c850e852a0343297735bdac2d50febd692ef5";
const docs = `${repository}/blob/${revision}`;
const counter = readFileSync(join(process.cwd(), "scripts/count_power_minima.py"), "base64");
const commands = `uv sync --frozen
out=$(mktemp -d)
scripts/run_python.sh scripts/fire.py fetch --regression \\
  --dest "$out/regression.nc"
scripts/run_python.sh scripts/fire.py audit "$out/regression.nc" \\
  --out "$out"
for record in "$out"/evidence/evidence-*.json; do
  scripts/run_python.sh scripts/fire.py replay "$record"
done`;

export default function HistoricScan() {
  return (
    <main className="historic">
      <header className="masthead">
        <Link href="/" prefetch={false} className="brand">
          <Image priority src="/brand/logo-icon.png" width={38} height={38} alt="" />
          <strong>TitanSkies <BrandCredit /></strong>
        </Link>
        <Link href="/" prefetch={false}>
          Explore Live Scans
        </Link>
      </header>
      <article>
        <div className="historic-kicker">
          GOES-19 / ABI-L2-FDCC <span>·</span> Historic Scan
        </div>
        <h1>One Reading, Two Different Minimums</h1>
        <p className="historic-date">
          May 25, 2026 <span>·</span> 09:36:18.3 UTC
        </p>
        <p className="historic-intro">
          Only one pixel qualified for the fire power calculation. It measured
          65.22 megawatts (MW), yet the file reports a minimum of zero.
        </p>
        <section
          className="historic-comparison"
          aria-label="Reported and Calculated Minimum"
        >
          <div>
            <p>Reported Minimum</p>
            <strong>
              0 <small>MW</small>
            </strong>
            <span>In the NOAA File</span>
          </div>
          <div>
            <p>Calculated Minimum</p>
            <strong>
              65.22 <small>MW</small>
            </strong>
            <span>From One Pixel</span>
          </div>
        </section>
        <p className="historic-explanation">
          With one reading, the minimum, mean and maximum must all equal{" "}
          <b>65.22 MW</b>. The reported mean and maximum agree. The minimum
          alone conflicts. This check cannot tell us why or whether a fire occurred.
        </p>
        <details className="historic-details">
          <summary>How This Comparison Works</summary>
          <div>
            <p>
              The pixel at row 1204, column 421 has a decoded power of
              65.22267150878906 MW, with Mask 30 and DQF 0. Call that value x.
            </p>
            <p className="historic-math">
              <code>minimum = maximum = x</code>
              <code>mean = x ÷ 1 = x</code>
            </p>
            <p>
              The file allows a minimum between 0 and 200,000 MW, so TitanSkies
              treats zero as a number. Even allowing for rounding and clipping
              at the limits of the pixel encoding, zero cannot match this reading.
            </p>
            <p>
              TitanSkies uses valid power readings with a quality flag (DQF) of
              0 and a fire classification (Mask) of 10, 13, 14, 30, 33 or 34.
              We assume the surrounding area had enough clear, non-fire pixels.
              This file alone cannot verify that condition.
            </p>
          </div>
        </details>
        <section id="weekly-comparison" className="historic-section">
          <div className="historic-kicker">A Wider View</div>
          <h2>A Week of Scans</h2>
          <p>
            From May 25–31, 2026 UTC, 2,016 scans were audited. Of those, 69 had
            no eligible power readings and were excluded from this comparison.
          </p>
          <div className="week-stats">
            <div>
              <strong>
                1,947 <small>/ 1,947</small>
              </strong>
              <span>Reported a Zero Minimum</span>
            </div>
            <div>
              <strong>
                0 <small>/ 1,947</small>
              </strong>
              <span>Had a Zero Minimum from Eligible Pixels</span>
            </div>
          </div>
          <p>
            A filter for scans with a minimum of zero would select all 1,947
            comparable scans using the file summaries. Using the eligible pixel
            readings, it would select none.{" "}
            <a href={`${docs}/docs/FIRE_VERIFICATION.md#historical-benchmark`}>
              Read the Historical Benchmark
            </a>
          </p>
          <details className="historic-details">
            <summary>Reproduce the Week</summary>
            <div>
              <p>
                Save the counting script as <code>scripts/count_power_minima.py</code>{" "}
                in the linked source checkout. Run these commands from its root
                with Python 3.12 and uv. The first run downloads about 1 GB.
                The script counts both minima for the same scans, excluding
                empty, unavailable and inconclusive results.
              </p>
              <p>
                <a href={`${repository}/tree/${revision}`}>Pinned Source Code</a> ·{" "}
                <a href={`data:text/plain;base64,${counter}`} download="count_power_minima.py">
                  Download Counting Script
                </a>
              </p>
              <pre>
                <code>{`uv sync --frozen
scripts/run_python.sh scripts/fire.py backfill \\
  --start 2026-05-25T00:00:00Z \\
  --end 2026-05-31T23:59:59Z \\
  --cache-dir .cache/fire/may-2026 \\
  --out .cache/fire/may-2026/report.json
scripts/run_python.sh scripts/count_power_minima.py .cache/fire/may-2026/report.json`}</code>
              </pre>
            </div>
          </details>
        </section>
        <section className="historic-section">
          <div className="historic-kicker">Inspect the Source</div>
          <h2>Follow the Evidence</h2>
          <p>
            From the root of the <a href={repository}>TitanSkies</a> repository,
            use Python 3.12 and uv to fetch the original NOAA file, check its
            checksum, and replay the evidence locally.
          </p>
          <pre>
            <code>{commands}</code>
          </pre>
          <p>
            <a href={contract.regression.url}>
              Download the Original NOAA File
            </a>
          </p>
          <p className="checksum">
            SHA-256 <code>{contract.regression.sha256}</code>
          </p>
          <p>
            <a href={`${docs}/README.md`}>Pinned Instructions</a> ·{" "}
            <a href={`${docs}/docs/FIRE_VERIFICATION.md`}>
              Verification Method
            </a>
          </p>
        </section>
      </article>
      <footer className="fire-footer">
        <nav aria-label="Footer">
          <Link href="/" prefetch={false}>Explore Live Scans</Link>
          <a href={repository}>GitHub</a>
        </nav>
        <a href="https://www.hypertrial.ai/">TitanSkies by Hypertrial Labs</a>
      </footer>
    </main>
  );
}
