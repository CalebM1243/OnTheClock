/** The handcuffs page: what the build draws, what the script shows, and that every number
 * on it is one docs/CLAIMS.md lists. */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { cleanup, render, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { drawing, withDrawing } from "../scripts/drawn-page-plugin.mjs";
import type { Handcuffs } from "../src/core/api.gen";
import { HandcuffsApp } from "../src/handcuffs/HandcuffsApp";
import { ANSWER, HandcuffsPage, HEADING, NO_LIST } from "../src/handcuffs/HandcuffsPage";
import { loadList, looksLikeList } from "../src/handcuffs/load";

afterEach(cleanup);

const LIST: Handcuffs = {
  line: "Depth charts as of 24 December 2026.",
  teams: [
    { team: "SEA", name: "Seattle Seahawks", logo: "sea", starter: "Al Able", backup: "Bo Baker" },
  ],
};
const answering =
  (body: unknown, status = 200) =>
  () =>
    Promise.resolve(new Response(JSON.stringify(body), { status }));

describe("the built page", () => {
  it("has the heading, the answer, both costs and a row to fill, without scripts", async () => {
    const drawn = await drawing("/handcuffs/index.html");
    const html = withDrawing(
      '<html><head></head><body><main id="app"></main></body></html>',
      drawn,
    );
    const page = new DOMParser().parseFromString(html, "text/html");
    expect(page.querySelector("h1")?.textContent).toBe(HEADING);
    const text = page.querySelector("main")?.textContent ?? "";
    for (const said of [ANSWER, "−13.2", "−4.6", "68%", NO_LIST]) expect(text).toContain(said);
    const { row } = drawn.data as { row: string };
    for (const mark of ["__NAME__", "__STARTER__", "__BACKUP__", "qqq.png", "QQQ"])
      expect(row).toContain(mark);
  });
});

describe("the numbers", () => {
  it("each has a row in docs/CLAIMS.md", () => {
    const claims = readFileSync(resolve(import.meta.dirname, "../../docs/CLAIMS.md"), "utf8");
    const { container } = render(<HandcuffsPage list={null} />);
    const text = [...container.querySelectorAll(".oth-lead, .oth-card")]
      .map((part) => part.textContent)
      .join(" ");
    // Years, and the licence's number, are not claims.
    const numbers = text.match(/\d+(\.\d+)?%?/g)?.filter((n) => !/^(20\d\d|4\.0)$/.test(n)) ?? [];
    expect(numbers.length).toBeGreaterThan(12);
    const section = claims.slice(claims.indexOf("## Handcuffs page"));
    for (const number of numbers) expect(section, number).toContain(number);
  });
});

describe("the list", () => {
  it("shows the drawn list without asking again", () => {
    let asked = 0;
    const { container } = render(
      <HandcuffsApp
        drawn={LIST}
        serverUrl=""
        fetch={() => {
          asked += 1;
          return answering(LIST)();
        }}
      />,
    );
    expect(container.querySelector(".oth-who")?.textContent).toContain("Al Able");
    expect(container.querySelector(".oth-date")?.textContent).toBe(LIST.line);
    expect(asked).toBe(0);
  });

  it("reads it when the page came without one", async () => {
    const { container } = render(<HandcuffsApp serverUrl="" fetch={answering(LIST)} />);
    await waitFor(() => expect(container.querySelectorAll(".oth-row")).toHaveLength(1));
  });

  it("takes only a whole answer", async () => {
    expect(looksLikeList(LIST)).toBe(true);
    expect(looksLikeList({ row: "<li></li>" })).toBe(false);
    expect(looksLikeList({ line: null, teams: [{ team: "SEA" }] })).toBe(false);
    expect(await loadList(answering(LIST), "")).toEqual(LIST);
    expect(await loadList(answering(LIST, 500), "")).toBeNull();
    expect(await loadList(() => Promise.reject(new Error("offline")), "")).toBeNull();
  });
});
