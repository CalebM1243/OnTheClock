/** The product name people read is Handcuff; step 1 of the rename leaves no old name in view. */
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { cleanup, render } from "@testing-library/preact";
import { describe, expect, it } from "vitest";

import { rename } from "../scripts/rename-handcuff.mjs";
import { Logo } from "../src/ui/common";

describe("the rename script", () => {
  it("swaps the brand, fixes the article, and leaves the address, settings and code names", () => {
    expect(rename("Sign in to OnTheClock")).toBe("Sign in to Handcuff");
    expect(rename("an OnTheClock account, An OnTheClock note")).toBe(
      "a Handcuff account, A Handcuff note",
    );
    expect(rename("https://github.com/CalebM1243/OnTheClock/blob/main/")).toBe(
      "https://github.com/CalebM1243/OnTheClock/blob/main/",
    );
    expect(rename("ONTHECLOCK_DATA_KEY and row.onTheClock")).toBe(
      "ONTHECLOCK_DATA_KEY and row.onTheClock",
    );
  });

  it("is already applied: no page, script or test says OnTheClock except the repository address", () => {
    const root = resolve(__dirname, "..");
    const files = execFileSync(
      "git",
      [
        "ls-files",
        "src",
        "scripts",
        "tests",
        "README.md",
        "../README.md",
        "../docs/STORE_LISTING.md",
      ],
      {
        cwd: root,
        encoding: "utf8",
      },
    )
      .split("\n")
      .filter((f) => /\.(ts|tsx|mjs|html|md|json|webmanifest)$/.test(f))
      .filter((f) => !f.endsWith("rename-handcuff.mjs") && !f.endsWith("rename-handcuff.test.tsx"));
    const left = files.flatMap((file) =>
      readFileSync(resolve(root, file), "utf8")
        .split("\n")
        .filter((line) =>
          line.replaceAll("github.com/CalebM1243/OnTheClock", "").includes("OnTheClock"),
        )
        .map((line) => `${file}: ${line.trim()}`),
    );
    expect(left).toEqual([]);
  });
});

describe("the logo", () => {
  it("draws the two posts and the football, with laces only above 32 px", () => {
    const big = render(<Logo size={40} />).container.querySelector("svg");
    expect(big?.getAttribute("viewBox")).toBe("12 12 72 72");
    expect(big?.querySelectorAll("rect[rx='8.5']").length).toBe(2);
    expect(big?.querySelectorAll("mask").length).toBe(2); // the cut, and the laces
    cleanup();
    const small = render(<Logo size={24} />).container.querySelector("svg");
    expect(small?.querySelectorAll("mask").length).toBe(1); // the cut only
    expect(small?.getAttribute("aria-hidden")).toBe("true");
  });
});
