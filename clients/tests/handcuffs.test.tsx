/** The handcuffs page: what the build draws, what the script shows, and that every number
 * on it is one docs/CLAIMS.md lists. */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { drawing, withDrawing } from "../scripts/drawn-page-plugin.mjs";
import type { Handcuffs } from "../src/core/api.gen";
import { HandcuffsApp } from "../src/handcuffs/HandcuffsApp";
import {
  ANSWER,
  FIND,
  HandcuffsPage,
  HEADING,
  NO_LIST,
  NO_MATCH,
  SAY_COUNT_MS,
  teamsFound,
} from "../src/handcuffs/HandcuffsPage";
import { loadList, looksLikeList } from "../src/handcuffs/load";

/** Nobody signed in, no league chosen. */
const STORE = { getItem: () => null, setItem: () => undefined };

afterEach(cleanup);

const LIST: Handcuffs = {
  line: "Depth charts as of 24 December 2026.",
  teams: [
    {
      team: "SEA",
      name: "Seattle Seahawks",
      logo: "sea",
      starter: "Al Able",
      backup: "Bo Baker",
      starterId: null,
      backupId: null,
      starterSleeperId: null,
      backupSleeperId: null,
    },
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
        storage={STORE}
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
    const { container } = render(
      <HandcuffsApp storage={STORE} serverUrl="" fetch={answering(LIST)} />,
    );
    await waitFor(() => expect(container.querySelectorAll(".oth-row")).toHaveLength(1));
  });

  it("keeps the search box's room while it reads, and lets it go when no list comes", async () => {
    let fail: (reason: Error) => void = () => undefined;
    const pending = new Promise<Response>((_, reject) => (fail = reject));
    const { container } = render(
      <HandcuffsApp storage={STORE} serverUrl="" fetch={() => pending} />,
    );
    expect(container.querySelector(".oth-find")).not.toBeNull();
    fail(new Error("offline"));
    await waitFor(() => expect(container.querySelector(".oth-find")).toBeNull());
    expect(container.textContent).toContain(NO_LIST);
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

const TEAMS: Handcuffs["teams"] = [
  {
    team: "SF",
    name: "San Francisco 49ers",
    logo: "sf",
    starter: "José Núñez",
    backup: "Cy Cole",
    starterId: null,
    backupId: null,
    starterSleeperId: null,
    backupSleeperId: null,
  },
  {
    team: "JAX",
    name: "Jacksonville Jaguars",
    logo: "jax",
    starter: "Travis Etienne Jr.",
    backup: "Dee Dunn",
    starterId: null,
    backupId: null,
    starterSleeperId: null,
    backupSleeperId: null,
  },
];
const found = (query: string): string[] => teamsFound(TEAMS, query).map((t) => t.team);

describe("finding your running back", () => {
  it("matches the starter, the backup, the team and its letters", () => {
    expect(found("etien")).toEqual(["JAX"]);
    expect(found("cole")).toEqual(["SF"]);
    expect(found("jaguars")).toEqual(["JAX"]);
    expect(found("sf")).toEqual(["SF"]);
    expect(found("jax")).toEqual(["JAX"]);
  });

  it("takes accents and Jr. as the app's other searches do", () => {
    expect(found("jose nunez")).toEqual(["SF"]);
    expect(found("travis etienne")).toEqual(["JAX"]);
    expect(found("Etienne Jr")).toEqual(["JAX"]);
  });

  it("keeps every team for an empty box, and none for a stranger", () => {
    expect(found("  ")).toEqual(["SF", "JAX"]);
    expect(found("zzz")).toEqual([]);
  });

  it("shows what is found under the box, says so, and leaves the full list whole", () => {
    vi.useFakeTimers();
    try {
      const { container } = render(<HandcuffsPage list={{ line: null, teams: TEAMS }} />);
      void act(() => {});
      const box = screen.getByRole("searchbox", { name: FIND });
      const hits = (): number => container.querySelectorAll(".oth-hits .oth-row").length;
      const all = (): number => container.querySelectorAll(".oth-card .oth-list .oth-row").length;
      const said = (): string => screen.getByRole("status").textContent;
      const type = (value: string): void => {
        fireEvent.input(box, { target: { value } });
      };
      type("z");
      type("zz");
      expect(said()).toBe("");
      expect(hits()).toBe(0);
      expect(container.querySelector(".oth-nomatch")?.textContent).toBe(NO_MATCH);
      void act(() => void vi.advanceTimersByTime(SAY_COUNT_MS));
      expect(said()).toBe(NO_MATCH);
      type("cole");
      expect(hits()).toBe(1);
      expect(all()).toBe(2);
      void act(() => void vi.advanceTimersByTime(SAY_COUNT_MS));
      expect(said()).toBe("1 team");
      type("");
      expect(hits()).toBe(0);
      expect(said()).toBe("");
      expect(container.querySelector(".oth-nomatch")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("stands above the answer, and has no box without scripts", async () => {
    const drawn = await drawing("/handcuffs/index.html");
    expect(drawn.html).not.toContain('type="search"');
    expect(drawn.html.indexOf('class="oth-find"')).toBeGreaterThan(-1);
    expect(drawn.html.indexOf('class="oth-find"')).toBeLessThan(drawn.html.indexOf(ANSWER));
  });
});
