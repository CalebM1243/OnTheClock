/** The strategies page as the build draws it: what a reader without scripts gets, and the
 * script taking it over. */
import { cleanup, waitFor } from "@testing-library/preact";
import { render } from "preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { drawing, withDrawing } from "../scripts/drawn-page-plugin.mjs";
import file from "../../backend/src/ontheclock/showcase/strategies.json";
import type { Strategies } from "../src/core/api.gen";
import { DATA_ID, drawnData, start, type Drawing } from "../src/site/drawn";
import { fromFile } from "../src/strategies/draw";
import { StrategiesApp } from "../src/strategies/StrategiesApp";
import { effects, seen, SEEN_TEXT } from "../src/strategies/StrategiesPage";

const DATA = fromFile(file);
const SHELL =
  '<html lang="en"><head><title>x</title></head><body><main id="app"></main></body></html>';
const unused = {
  getItem: () => null,
  setItem: () => undefined,
  removeItem: () => undefined,
};

let drawn: Drawing;
let built: string;
beforeAll(async () => {
  drawn = await drawing("/strategies/index.html");
  built = withDrawing(SHELL, drawn);
});
afterEach(() => {
  cleanup();
  history.replaceState(null, "", "/");
  document.head.replaceChildren();
  document.body.replaceChildren();
});

const parsed = (): Document => new DOMParser().parseFromString(built, "text/html");

/** The built page as the browser has it before the script runs. */
function load(): void {
  const page = parsed();
  document.head.replaceChildren(...page.head.childNodes);
  document.body.replaceChildren(...page.body.childNodes);
}

describe("the built page", () => {
  it("has the answer, and each strategy's heading, verdict and points", () => {
    const page = parsed();
    expect(page.querySelector("h1")?.textContent).toBe("Which draft strategies work?");
    expect(page.querySelector("h2")?.textContent).toContain("clearly beat the advice");
    expect(DATA.strategies.length).toBeGreaterThan(10);
    for (const s of DATA.strategies) {
      const heading = page.getElementById(s.id);
      expect(heading?.tagName, s.id).toBe("H4");
      const summary = heading?.closest("summary")?.textContent ?? "";
      expect(summary).toContain(SEEN_TEXT[seen(s)]);
      expect(summary).toContain(effects(s));
    }
    expect(page.querySelectorAll(".otg-seasons").length).toBeGreaterThan(10);
  });

  it("uses no id twice", () => {
    const ids = [...parsed().querySelectorAll("[id]")].map((e) => e.id);
    expect(ids.filter((id, i) => ids.indexOf(id) !== i)).toEqual([]);
  });

  it("says how old the numbers are", () => {
    expect(parsed().querySelector(".otg-dated")?.textContent).toContain("16 December 2026");
  });

  it("carries the data it was drawn from, and nothing in it can end the tag", () => {
    const text = parsed().getElementById(DATA_ID)?.textContent ?? "";
    // (JSON writes -0 as 0.)
    expect(JSON.parse(text)).toEqual(JSON.parse(JSON.stringify(DATA)));
    expect(withDrawing(SHELL, { html: "", css: "", data: "</script>" })).toContain(
      "\\u003c/script>",
    );
  });
});

describe("the script taking over", () => {
  const open = (): HTMLElement => {
    const host = document.getElementById("app") as HTMLElement;
    let asked = 0;
    start(
      host,
      <StrategiesApp
        drawn={drawnData() as Strategies | null}
        serverUrl="https://otc.example"
        storage={unused}
        fetch={(url) => {
          if (url.includes("strategies")) asked += 1;
          return Promise.reject(new Error("offline"));
        }}
      />,
    );
    expect(asked).toBe(0);
    return host;
  };

  it("keeps the drawn elements, without asking the server for the data again", () => {
    load();
    const before = document.querySelector("h2");
    const host = open();
    expect(host.querySelectorAll(".otg-row")).toHaveLength(DATA.strategies.length);
    expect(host.querySelectorAll("h1")).toHaveLength(1);
    expect(document.querySelector("h2")).toBe(before);
    render(null, host);
  });

  it("opens the row a link names, on arriving and on a later jump", async () => {
    history.replaceState(null, "", "#zero-rb");
    load();
    const host = open();
    const row = (id: string): HTMLDetailsElement =>
      document.getElementById(id)?.closest("details") as HTMLDetailsElement;
    await waitFor(() => expect(row("zero-rb").open).toBe(true));
    expect(row("late-qb").open).toBe(false);
    history.replaceState(null, "", "#late-qb");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(row("late-qb").open).toBe(true);
    render(null, host);
  });
});
