/** Byes in the advice lists, and no rank numbers (issue #2804). */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ByeList } from "../src/core/byes";
import { buildView, type PanelView } from "../src/core/view";
import { ByesContext } from "../src/ui/MyTeam";
import { Panel } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";

afterEach(cleanup);

const onClock = (): PanelView => buildView(demoState(), 7, NOW);

/** Every club in the view off in week 11. */
function listFor(view: PanelView, season = view.me!.season): ByeList {
  const clubs = [
    ...view.advice.listed.map((row) => row.nflTeam),
    view.advice.best!.nflTeam,
    "JAX",
    "WAS",
    "LAR",
  ];
  return { season, byes: Object.fromEntries(clubs.map((club) => [club ?? "", 11])) };
}

const draw = (view: PanelView, list: ByeList | null) =>
  render(
    <ByesContext.Provider value={list}>
      <Panel view={view} onChooseSlot={() => undefined} onRetry={() => undefined} />
    </ByesContext.Provider>,
  ).container;

const lines = (page: Element): string[] =>
  [...page.querySelectorAll(".otc-player-sub, .otc-best-meta")].map((el) => el.textContent ?? "");

/** A starter of the person's at the best pick's position, off in the given club's week. */
function withStarter(view: PanelView, name: string, where: "rows" | "bench"): PanelView {
  const row = {
    slot: "WR",
    name,
    position: view.advice.best!.position,
    pick: "1.07",
    playerId: "sleeper:999",
    nflTeam: "JAX",
  };
  const sheet = { ...view.me!.sheet, rows: [], bench: [], byPosition: false, [where]: [row] };
  return { ...view, me: { ...view.me!, sheet } };
}

describe("byes in the advice lists", () => {
  it("says each one between the club and the role", () => {
    const view = onClock();
    const page = draw(view, listFor(view));
    const table = screen.getByRole("table", { name: "Other options" });
    for (const row of within(table).getAllByRole("row").slice(1)) {
      expect(row.querySelector(".otc-player-sub")?.textContent).toContain("· Bye 11");
    }
    expect(page.querySelector(".otc-best-meta")?.textContent).toContain("· Bye 11 ·");
  });

  it.each(["JAX", "WAS", "LAR"])("takes the club code %s as My team does", (club) => {
    const view = onClock();
    const best = { ...view.advice.best!, nflTeam: club };
    const page = draw(
      { ...view, advice: { ...view.advice, best } },
      { season: view.me!.season, byes: { [club]: 6 } },
    );
    expect(page.querySelector(".otc-best-meta")?.textContent).toContain(`${club} · Bye 6`);
  });

  it("says them in who lasts", () => {
    const view = onClock();
    draw(view, listFor(view));
    fireEvent.click(screen.getByRole("tab", { name: /Who lasts/ }));
    const table = screen.getByRole("table", { name: "Chance each player is still available" });
    expect(table.textContent).toContain("· Bye 11");
  });

  it("says nothing without a list, for another season, or in a rookie or dynasty draft", () => {
    const view = onClock();
    const said = (other: PanelView, list: ByeList | null) => {
      const text = lines(draw(other, list)).join();
      cleanup();
      return text;
    };
    const banner = { title: "Dynasty startup" } as PanelView["advice"]["dynasty"];
    expect(said(view, null)).not.toContain("Bye");
    expect(said(view, listFor(view, "1999"))).not.toContain("Bye");
    expect(said({ ...view, me: { ...view.me!, rookie: true } }, listFor(view))).not.toContain(
      "Bye",
    );
    expect(
      said({ ...view, advice: { ...view.advice, dynasty: banner } }, listFor(view)),
    ).not.toContain("Bye");
  });
});

describe("a bye shared with a starter", () => {
  it("is one line on the best pick", () => {
    const view = withStarter(onClock(), "Nico Collins", "rows");
    draw(view, listFor(view));
    expect(screen.getAllByText("Same bye as Nico Collins")).toHaveLength(1);
  });

  it("is not said for a player on the bench", () => {
    const view = withStarter(onClock(), "Nico Collins", "bench");
    draw(view, listFor(view));
    expect(screen.queryByText(/Same bye as/)).toBeNull();
  });
});

describe("rank numbers", () => {
  it("are drawn in no advice list", () => {
    const page = draw(onClock(), null);
    expect(page.querySelector(".otc-rank")).toBeNull();
    expect(page.textContent).not.toContain("Rank");
  });
});
