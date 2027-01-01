/** Every "Sign in with Google" on the site is the one button, drawn Google's way (#1589). */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { GoogleButton } from "../src/ui/GoogleButton";
import { GOOGLE_CSS } from "../src/ui/google-button.styles";

afterEach(cleanup);

const src = join(__dirname, "..", "src");
/** The website's source: the extension's own settings page is not part of it. */
const sources = readdirSync(src, { recursive: true, encoding: "utf8" }).filter(
  (file) =>
    /\.tsx?$/.test(file) && !file.startsWith("extension") && !file.endsWith("GoogleButton.tsx"),
);

describe("the Google sign-in button", () => {
  it("is a link with the words and nothing else, the four-colour mark beside them", () => {
    const { container } = render(<GoogleButton href="/auth/google/start" />);
    const link = container.querySelector("a");
    expect(link?.textContent).toBe("Sign in with Google");
    expect(link?.getAttribute("href")).toBe("/auth/google/start");
    const colours = [...(link?.querySelectorAll("path") ?? [])].map((p) => p.getAttribute("fill"));
    expect(colours).toEqual(["#EA4335", "#4285F4", "#FBBC05", "#34A853"]);
    expect(link?.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("is white with a grey edge and dark words, whatever the page's colours", () => {
    for (const rule of ["background: #fff", "1px solid #747775", "color: #1f1f1f", "48px"])
      expect(GOOGLE_CSS).toContain(rule);
  });

  it("is the only thing on the website that draws those words as a button", () => {
    const own = sources.filter((file) => {
      const text = readFileSync(join(src, file), "utf8");
      return />\s*Sign in with Google\s*<|button: "Sign in with Google/.test(text);
    });
    expect(own).toEqual([]);
  });
});
