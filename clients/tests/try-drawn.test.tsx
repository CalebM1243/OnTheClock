/** The try-a-draft page as the build draws it: fixed words for a reader without scripts,
 * and the script taking it over. */
import { cleanup, screen } from "@testing-library/preact";
import { readFileSync } from "node:fs";
import { render } from "preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { DRAWN, drawing, withDrawing } from "../scripts/drawn-page-plugin.mjs";
import { DESCRIPTIONS } from "../scripts/search-head-plugin.mjs";
import { start, type Drawing } from "../src/site/drawn";
import { TryApp } from "../src/try/TryApp";
import { answer, PACK } from "./e2e/try-fixture.mjs";

let drawn: Drawing;
let built: string;
beforeAll(async () => {
  drawn = await drawing("/try/index.html");
  built = withDrawing('<html><head></head><body><main id="app"></main></body></html>', drawn);
});
afterEach(() => {
  cleanup();
  document.head.replaceChildren();
  document.body.replaceChildren();
  history.replaceState(null, "", "/");
});

const parsed = (): Document => new DOMParser().parseFromString(built, "text/html");

describe("every page the build draws", () => {
  // `mountPage` takes away the first element marked `data-boot`: here that is the app itself.
  it.each(Object.values(DRAWN))("starts with `start`, which keeps what is drawn: %s", (draw) => {
    const main = readFileSync(`src/${draw.replace("draw.tsx", "main.tsx")}`, "utf8");
    expect(main).toMatch(/\bstart\(/);
    expect(main).not.toContain("mountPage");
  });
});

describe("the built page", () => {
  it("says what it is and links to the guide, with no player in it", () => {
    const page = parsed();
    expect(page.querySelector("h2")?.textContent).toBe("Try a mock draft");
    expect(page.body.textContent).toContain("Four picks, no account.");
    expect(page.querySelectorAll(".try-intro li")).toHaveLength(3);
    expect(page.querySelector('.try-intro a[href="../guide/"]')).not.toBeNull();
    for (const name of ["Ash Barlow", PACK]) expect(built).not.toContain(name);
  });

  it("is described as four picks, not a whole mock draft", () => {
    expect(DESCRIPTIONS["/try/index.html"]).toContain("mock draft, no sign-up");
    expect(DESCRIPTIONS["/try/index.html"]).toContain("four picks");
  });

  it("is taken over by the script: the words give way to the first board", async () => {
    history.replaceState(null, "", "/app/try/");
    const page = parsed();
    document.body.replaceChildren(...page.body.childNodes);
    const host = document.getElementById("app") as HTMLElement;
    expect(host.querySelector(":scope > [data-boot]:only-child")).not.toBeNull();
    start(
      host,
      <TryApp
        fetch={(url) => Promise.resolve(new Response(JSON.stringify(answer(url))))}
        probe={() => Promise.resolve(null)}
        reducedMotion={true}
      />,
    );
    await screen.findByText("Round 1, pick 6. Take your time.");
    expect(document.querySelector("[data-boot], .try-intro")).toBeNull();
    expect(document.querySelectorAll("header")).toHaveLength(1);
    render(null, host);
  });
});
