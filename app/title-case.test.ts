import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";
import type { QuantitySummary } from "@/data/fire/types";
import { featuredExample } from "@/components/fire/featured";
import { brief, verdict, comparisonIssue, finding, labels, metric, outcomeLabels, quantities, statistics } from "@/components/fire/presentation";

// Chicago 18. Check display text without transforming names, units or scientific data.
const minor = new Set("a an the and but or nor for as at by down from in into like of off on onto over past per than to up upon via vs with".split(" "));
const particles = new Set(["sign in", "log in", "sign up", "look up", "zoom in", "turn on", "turn off", "timed out"]);
const spellings = new Map(["TitanSkies", "GitHub", "GOES", "NOAA", "ABI", "UTC", "JSON", "SMT", "LIB", "SHA", "FDCC", "L2", "MW", "K", "m²", "NASA", "VIIRS", "IMERG"]
  .map(word => [word.toLowerCase(), word]));

function expectedTitle(title: string) {
  return title.split(/([:·—])/).map(part => {
    const token = /[A-Za-z0-9²]+(?:[’'][A-Za-z]+)?/g;
    const words = part.toLowerCase().match(token) ?? [];
    let index = 0;
    return part.replace(token, word => {
      const inner = index++ > 0 && index < words.length;
      const lower = word.toLowerCase();
      if (spellings.has(lower)) return spellings.get(lower)!;
      if (inner && minor.has(lower) && !particles.has(words[index - 2] + " " + lower)) return lower;
      return word[0].toUpperCase() + lower.slice(1);
    });
  }).join("");
}

// Unknown expressions occupy a word position. Never evaluate code or inspect
// conditions, event handlers, data keys or URLs as if they were display text.
function variants(node: ts.Node): string[] {
  if (ts.isJsxText(node) || ts.isStringLiteralLike(node)) return [node.text];
  if (ts.isJsxExpression(node) && node.expression) return variants(node.expression);
  if (ts.isConditionalExpression(node)) return [...variants(node.whenTrue), ...variants(node.whenFalse)];
  if (ts.isTemplateExpression(node)) return [node.head.text + node.templateSpans.map(s => "0" + s.literal.text).join("")];
  if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken) {
    return variants(node.left).flatMap(a => variants(node.right).map(b => a + b));
  }
  return ["0"];
}

const tags = new Set("h1 h2 h3 h4 h5 h6 title summary label select option button a Link legend caption th strong span small".split(" "));
const attrs = new Set(["aria-label", "title", "data-label", "data-field", "placeholder"]);

function issues(path: string, source: string) {
  const file = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true);
  const errors: string[] = [];
  function check(node: ts.Node, text: string) {
    // Captions and accessible names can end with a sentence of instructions.
    const title = text.trim().split(/\.\s/)[0];
    const expected = expectedTitle(title);
    if (expected !== title) errors.push(path + ":" + (file.getLineAndCharacterOfPosition(node.getStart()).line + 1)
      + " — expected “" + expected + "”, received “" + title + "”");
  }
  function visit(node: ts.Node) {
    if (ts.isJsxElement(node)) {
      const tag = node.openingElement.tagName.getText();
      if (tags.has(tag) || /className="(freshness|example-label|indicator-key|chart-empty)"/.test(node.openingElement.getText())) {
        let texts = [""];
        for (const child of node.children) {
          const parts = variants(child);
          texts = texts.flatMap(a => parts.map(b => a + b));
        }
        for (const text of texts) {
          if (tag === "span" && /[.!?]$/.test(text.trim())) continue;
          check(node, text);
        }
      }
    }
    if (ts.isJsxAttribute(node) && node.initializer && attrs.has(node.name.getText())) {
      for (const text of variants(node.initializer)) check(node, text);
    }
    if (ts.isPropertyAssignment(node) && ["title", "name", "short_name"].includes(node.name.getText())
        && /^app\/(layout|manifest)\.tsx?$/.test(path)) {
      for (const text of variants(node.initializer)) check(node, text);
    }
    ts.forEachChild(node, visit);
  }
  visit(file);
  return errors;
}

it("enforces Chicago title case in app and component markup", () => {
  const paths = ["app", "src"].flatMap(root => readdirSync(root, { recursive: true, encoding: "utf8" })
    .filter(name => name.endsWith(".tsx") && !name.endsWith(".test.tsx")).map(name => join(root, name)));
  paths.push("app/manifest.ts");
  expect(paths.flatMap(path => issues(path, readFileSync(path, "utf8")))).toEqual([]);
});

it("checks generated metric names, findings and history labels", () => {
  const titles = [...Object.values(labels), ...outcomeLabels];
  for (const quantity of quantities) for (const stat of statistics) {
    const sample = {
      version: 1, interpretation: "fire-interpretation-v2", quantity, stat, pending: 0,
      findings: [{ quantity, stat, comparable: 28, failed: 28 }], rows: [[0, "UUU", "f", 0, 20]],
    } satisfies Parameters<typeof finding>[0];
    titles.push(metric(quantity, stat), finding(sample).title, featuredExample(sample, [])!.title);
  }
  for (const code of ["NNN", "XNN", "???", "USS", "SSS", "ITE", "TII", "EII"]) {
    const row: [number, string, string, null, null] = [0, code, code === "???" ? "?" : "u", null, null];
    const reason = comparisonIssue(row, "power");
    if (reason) titles.push(reason);
    titles.push(finding({
      version: 1, interpretation: "fire-interpretation-v2", quantity: "power", stat: "minimum",
      pending: code === "???" ? 1 : 0, findings: [], rows: [row],
    }).title);
  }
  for (const title of titles) expect(title).toBe(expectedTitle(title));
});

it("checks generated scan summaries and verdicts", () => {
  for (const verification of ["SAT", "UNSAT", "UNKNOWN", "TIMEOUT", "ERROR"]) {
    for (const count of [0, 1, 2]) {
      const sample: QuantitySummary = {
        verification, verificationReduction: "aggregate", units: "MW",
        reported: { count: 2, minimum: "0", mean: null, maximum: null },
        recomputed: { count, minimum: count ? "2" : null, mean: null, maximum: null },
        validation: { count: count === 2 ? "pass" : "fail", minimum: "unknown", mean: "unknown", maximum: "unknown" },
      };
      for (const title of [brief(sample, "MW"), verdict(sample)]) expect(title).toBe(expectedTitle(title));
    }
  }
});

it("rejects sentence-cased labels and overcapitalized minor words while preserving instructions", () => {
  expect(issues("sample.tsx", '<h2>Fire power</h2>')).toHaveLength(1);
  expect(issues("sample.tsx", '<button aria-label="Go To Latest">{busy ? "Try again" : "Retry"}</button>')).toHaveLength(2);
  expect(issues("sample.tsx", '<p>Choose an hour to inspect its scans.</p>')).toEqual([]);
  expect(expectedTitle("a five-minute scan without data from NOAA")).toBe("A Five-Minute Scan Without Data from NOAA");
  expect(expectedTitle("FIRE PoWER")).toBe("Fire Power");
  expect(expectedTitle("sign in now")).toBe("Sign In Now");
  expect(expectedTitle("what to look for")).toBe("What to Look For");
  expect(expectedTitle("TitanSkies · GOES-19 Power in MW")).toBe("TitanSkies · GOES-19 Power in MW");
});
