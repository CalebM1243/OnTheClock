/** A person signed in by cookie has an empty key, so an empty key alone stops no read
 * (issue #2570). */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "..", "src");

/** Where an empty key is rightly the end of it, with why. */
const RIGHT: readonly (readonly [string, string])[] = [
  // Asks whether this key may use Yahoo; a cookie sign-in asks the account probe instead.
  ["league/LeagueChooser.tsx", 'if (token === "") return undefined;'],
];

const STOPS = /(\btoken === ""|!token\b).*\breturn\b/;

function stops(): [string, string][] {
  const files = readdirSync(SRC, { recursive: true, encoding: "utf8" });
  return files
    .map((file) => file.replaceAll("\\", "/"))
    .filter((file) => /\.tsx?$/.test(file) && !file.startsWith("extension/"))
    .flatMap((file) =>
      readFileSync(join(SRC, file), "utf8")
        .split("\n")
        .filter((line) => STOPS.test(line) && !line.includes("wasSignedIn("))
        .map((line): [string, string] => [file, line.trim()]),
    );
}

describe("an empty key", () => {
  it("stops a read only where that is right", () => {
    expect(stops()).toEqual(RIGHT);
  });
});
