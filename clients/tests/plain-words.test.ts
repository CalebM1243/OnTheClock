import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..", "src");

/** Files whose words are for whoever runs the app, or for a diagnostic report. */
const NOT_FOR_PEOPLE_USING_IT = new Set([
  "extension/options-logic.ts", // the settings page, with its "Another server" box
  "extension/options.ts",
  "extension/espn-league.ts", // results espn-league-note.ts reads and turns into words
  "extension/espn-league-note.ts",
  "core/diagnostics.ts",
  // Reasons written to the log and the diagnostics, never drawn.
  "core/channel.ts",
  "core/sleeper-feed.ts",
  "core/host-answer.ts", // the same kind of result text
  "core/server-url.ts", // checks the address typed on the settings page
]);

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

/** Every sentence in a file that says "server": string and template text, and page text.
 * One word with no space is a name in the code, not something a person reads. */
function sentencesSayingServer(path: string): string[] {
  const found: string[] = [];
  const file = ts.createSourceFile(path, readFileSync(path, "utf8"), ts.ScriptTarget.Latest, true);
  const walk = (node: ts.Node): void => {
    const text =
      ts.isStringLiteralLike(node) ||
      ts.isJsxText(node) ||
      ts.isTemplateHead(node) ||
      ts.isTemplateMiddle(node) ||
      ts.isTemplateTail(node)
        ? node.text.trim()
        : "";
    if (/\bservers?\b/i.test(text) && /\s/.test(text)) found.push(text);
    ts.forEachChild(node, walk);
  };
  walk(file);
  return found;
}

describe("the words people see", () => {
  // Reads every source file, which takes over ten seconds when the runner is busy.
  it('never speak of a "server"', { timeout: 40_000 }, () => {
    const said = sources(SRC)
      .map((path) => [relative(SRC, path).replaceAll("\\", "/"), path] as const)
      .filter(([name]) => !NOT_FOR_PEOPLE_USING_IT.has(name))
      .flatMap(([name, path]) =>
        sentencesSayingServer(path).map((sentence) => `${name}: ${sentence}`),
      );
    expect(said).toEqual([]);
  });
});
