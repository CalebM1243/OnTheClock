/**
 * Every page says a thing the same way: the *Never* columns of docs/WORDS.md, checked
 * against all the words a person can see or hear on the pages, the panel and the
 * extension. Add a word there, not here.
 */
import { readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { visibleText, walk } from "./visible-text";

const ROOT = resolve(import.meta.dirname, "../..");
const SRC = join(ROOT, "clients/src");

/** Rows of a table in WORDS.md with a Never column: what to say, and the words to avoid. */
function rules(doc: string): { say: string; never: RegExp; word: string }[] {
  let at = -1;
  return doc.split("\n").flatMap((line) => {
    const cells = line.split("|").map((c) => c.trim());
    if (!line.startsWith("|")) at = -1;
    if (at < 0) {
      at = cells.indexOf("Never");
      return [];
    }
    return [...(cells[at] ?? "").matchAll(/`([^`]+)`/g)].map(([, word]) => ({
      say: cells[1] ?? "",
      word: word ?? "",
      never: new RegExp(`(?<![\\w-])${word ?? ""}(?![\\w-])`, "i"),
    }));
  });
}

const RULES = rules(readFileSync(join(ROOT, "docs/WORDS.md"), "utf8"));

/** Files whose words nobody outside the project reads, or that keep their own wording. */
const SKIPPED = [
  /\.gen\.ts$/,
  /(^|\/)styles?\.ts$/,
  /^demo\//,
  /^dashboard\/(privacy|terms)\//,
  // Checks on what was sent: their text goes to the diagnostics and the console.
  /^core\/(messages|message-repair|diagnostics|channel|sleeper-feed)\.ts$/,
  // The address of a server of one's own: only its owner types it.
  /^core\/server-url\.ts$/,
  // The extension's own words change with its next release (issue #1197). Take this line out
  // with it, and put back the exceptions its worker's answers need.
  /^extension\//,
];

/** Where a word from the list is right. Keep each to one file and say why. */
const ALLOWED: readonly { file: RegExp; text: RegExp; why: string }[] = [
  {
    file: /^board\/BoardApp\.tsx$|^dashboard\/guide\//,
    text: /also called ADP|experts call it ADP/,
    why: "said once, for the people who search for it",
  },
  {
    file: /^site\/search-also\.ts$/,
    text: /,/,
    why: "never shown: the words people type into search",
  },
  {
    file: /^dashboard\/guide\//,
    text: /"round kept minus ADP"/,
    why: "the name of the rule the keeper numbers were tested against",
  },
  {
    file: /^dashboard\/guide\//,
    text: /"Another server, or an access key"|makes sure the server answers/,
    why: "quotes the extension's settings page (issue #1197)",
  },
  { file: /^core\/turn-signal\.ts$/, text: /^Your pick!/, why: "calls you back from another tab" },
  {
    file: /^extension\/(background|espn-league(-note)?)\.ts$|^core\/host-answer\.ts$/,
    text: /^(waivers|history|\{\}): |^the server is switched off$|^couldn't reach the server$/,
    why: "the worker's own answers, which the page reads and never shows",
  },
  {
    file: /^scouting\/ScoutingApp\.tsx$/,
    text: /^Past seasons could not be read$/,
    why: "the server's own note, which the page looks for and never shows",
  },
];

const allowed = (file: string, text: string): boolean =>
  ALLOWED.some((a) => a.file.test(file) && a.text.test(text));

/** The words of an HTML page, one entry for each line that has any. */
function htmlText(source: string): { line: number; text: string }[] {
  const blank = (m: string): string => m.replace(/[^\n]/g, " ");
  const words = source
    .replace(/<!--[\s\S]*?-->|<(script|style)[\s\S]*?<\/\1>/g, blank)
    .replace(/<[^>]*>/g, (tag) => {
      const spoken = [...tag.matchAll(/\s(?:alt|aria-label|title|placeholder|content)="([^"]*)"/g)];
      const lines = tag.replace(/[^\n]/g, "");
      return ` ${spoken.map((m) => (m[1] ?? "").replace(/\n/g, " ")).join(" ")} ${lines}`;
    });
  return words
    .split("\n")
    .map((text, i) => ({ line: i + 1, text: text.replace(/\s+/g, " ").trim() }))
    .filter((t) => t.text !== "");
}

function everything(): { file: string; line: number; text: string }[] {
  return walk(SRC, (n) => /\.(tsx?|html)$/.test(n)).flatMap((path) => {
    const file = relative(SRC, path);
    if (SKIPPED.some((s) => s.test(file))) return [];
    const found = path.endsWith(".html") ? htmlText(readFileSync(path, "utf8")) : visibleText(path);
    return found.map((v) => ({ file, ...v }));
  });
}

describe("one voice", () => {
  const all = everything();

  it("reads the word list and the pages", () => {
    expect(RULES.length).toBeGreaterThan(30);
    expect(all.length).toBeGreaterThan(2000);
    expect(all.some((v) => v.file.endsWith("guide/index.html"))).toBe(true);
  });

  it("no page uses a word from the Never column", () => {
    const wrong = all.flatMap(({ file, line, text }) =>
      RULES.filter((r) => r.never.test(text) && !allowed(file, text)).map(
        (r) => `${file}:${String(line)} "${text}": not "${r.word}", say: ${r.say}`,
      ),
    );
    expect(wrong).toEqual([]);
  });

  it("punctuation stays plain", () => {
    const wrong = all
      .filter(
        ({ file, text }) =>
          /[a-z]!(\s|$)|[a-z)] (?:—|–|-) [a-z]|[a-z]\.\.\./i.test(text) && !allowed(file, text),
      )
      .map(({ file, line, text }) => `${file}:${String(line)} "${text}"`);
    expect(wrong).toEqual([]);
  });

  it("every exception is still needed", () => {
    const idle = ALLOWED.filter(
      (a) => !all.some(({ file, text }) => a.file.test(file) && a.text.test(text)),
    );
    expect(idle.map((a) => a.why)).toEqual([]);
  });
});

describe("the collector", () => {
  const seen = (source: string): string[] => visibleText("x.tsx", source).map((v) => v.text);

  it("joins a sentence across tags and values", () => {
    expect(seen("const a = <p>You have <b>{n}</b> players\n  left.</p>;")).toEqual([
      "You have {} players left.",
    ]);
  });
  it("sees both arms of a choice, labels and templates", () => {
    const got = seen('const a = <p aria-label="Your team">Now {x ? "sit him" : `start ${b}`}</p>;');
    expect(got).toEqual(expect.arrayContaining(["Your team", "sit him", "start {}"]));
  });
  it("leaves code words out", () => {
    expect(seen('const a = <div class="one two" id="Main">{get("a b c")}</div>;')).not.toContain(
      "one two",
    );
    expect(seen('el.querySelector("div .a b"); import x from "Some Thing";')).toEqual([]);
  });
});
