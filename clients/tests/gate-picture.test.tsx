/** Issue #2532: a sign-in card shows a picture of the page behind it. */
import { readFileSync, statSync } from "node:fs";

import { cleanup, fireEvent, render, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { GatePicture } from "../src/site/GatePicture";
import Body, { PICTURES } from "../src/site/gate-picture-body";
import type { GatedPage } from "../src/site/SignInGate";

afterEach(cleanup);

/** Pages with nothing to show (the preseason has games one month a year), and one whose
 * look isn't settled: they keep the door. */
const WITHOUT = [
  "panel",
  "away",
  "monday",
  "account",
  "next-season",
  "past-year",
  "player-stats",
  "preseason",
  "who-is-it",
  "yearbook",
];

const gated = (): string[] => {
  const source = readFileSync("src/site/SignInGate.tsx", "utf8");
  const words = source.slice(source.indexOf("const WORDS = {"), source.indexOf("} as const;"));
  return [...words.matchAll(/^ {2}"?([\w-]+)"?:/gm)].map((found) => found[1] ?? "");
};

describe("the sign-in pictures", () => {
  it("has one for every gated page, or names it as without", () => {
    const names = gated();
    expect(names.length).toBeGreaterThan(15);
    expect(names.filter((n) => !(n in PICTURES) && !WITHOUT.includes(n))).toEqual([]);
    expect(Object.keys(PICTURES).filter((n) => !names.includes(n))).toEqual([]);
  });

  it("has both looks on disk, each small", () => {
    for (const page of Object.keys(PICTURES)) {
      for (const look of ["light", "dark"]) {
        const { size } = statSync(`src/dashboard/public/gate/${page}-${look}.webp`);
        expect(size, `${page}-${look}`).toBeGreaterThan(1000);
        expect(size, `${page}-${look}`).toBeLessThanOrEqual(25_000);
      }
    }
  });

  it("says what the page answers, that the players are made up, and shows both looks", () => {
    const { container } = render(<Body page="touchdowns" />);
    expect(container.querySelectorAll("li")).toHaveLength(3);
    expect(container.textContent).toContain("Who scored more than his chances were worth");
    expect(container.textContent).toContain("made-up players");
    expect([...container.querySelectorAll("img")].map((i) => i.getAttribute("src"))).toEqual([
      "../gate/touchdowns-light.webp",
      "../gate/touchdowns-dark.webp",
    ]);
  });

  it("asks for nothing after a sign-in ended, or on a page without one", async () => {
    const ended = render(<GatePicture page="league" ended />);
    const without = render(<Body page={"account" satisfies GatedPage} />);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(ended.container.querySelector("img")).toBeNull();
    expect(without.container.querySelector("img")).toBeNull();
  });

  it("is drawn in the card once it has loaded", async () => {
    const { container } = render(<GatePicture page="league" ended={false} />);
    await waitFor(() => expect(container.querySelector("img")).not.toBeNull());
  });

  it("leaves the door when a picture fails", () => {
    const { container } = render(<Body page="board" />);
    fireEvent.error(container.querySelector("img")!);
    expect(container.querySelector("figure")).toBeNull();
    expect(container.querySelectorAll("li")).toHaveLength(3);
  });
});
