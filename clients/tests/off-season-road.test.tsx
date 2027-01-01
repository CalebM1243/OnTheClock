/** The road from the Super Bowl to draft season (#2706). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { readPages } from "../scripts/pages.mjs";
import { RoadLater } from "../src/dashboard/Lobby";
import { easternDay, nextDate, roadAt, ROADS } from "../src/site/off-season-road";
import { RoadToDraft } from "../src/site/RoadToDraft";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const noon = (day: string): number => Date.parse(`${day}T17:00:00Z`);
const dayAfter = (day: string): string =>
  new Date(noon(day) + 86_400_000).toISOString().slice(0, 10);
const all = Object.entries(ROADS);

describe("the road's list", () => {
  it.each(all)("%s runs from 1 February to 31 August with no gap", (year, road) => {
    expect(road.stretches[0]?.from).toBe(`${year}-02-01`);
    expect(road.stretches.at(-1)?.to).toBe(`${year}-08-31`);
    road.stretches.slice(1).forEach((stretch, i) => {
      expect(stretch.from).toBe(dayAfter(road.stretches[i]?.to ?? ""));
    });
  });

  it.each(all)("finds each stretch of %s on its first and last day", (_year, road) => {
    road.stretches.forEach((stretch, i) => {
      expect(roadAt(noon(stretch.from))?.at).toBe(i);
      expect(roadAt(noon(stretch.to))?.at).toBe(i);
      expect(stretch.links.length).toBeGreaterThan(0);
      expect(stretch.links.length).toBeLessThanOrEqual(3);
    });
  });

  it.each(all)("links only to pages that exist (%s)", (_year, road) => {
    const pages = new Set(readPages().map((page) => page.address));
    for (const link of road.stretches.flatMap((s) => s.links)) expect(pages).toContain(link.href);
  });

  it("has a list for the season coming, from 1 February", () => {
    const today = easternDay(Date.now());
    const year = today.slice(0, 4);
    // Outside the road's months there is nothing to show; inside them a list is due.
    if (today >= `${year}-02-01` && today <= `${year}-08-31`) expect(ROADS).toHaveProperty(year);
  });

  it("is away before February, after August, over New Year and in a year with no list", () => {
    for (const day of ["2027-01-31", "2027-09-01", "2026-12-31", "2027-01-01", "2028-03-15"])
      expect(roadAt(noon(day))).toBeNull();
  });

  it("goes by the day in US Eastern", () => {
    // 03:00 UTC on 1 February is still 31 January in New York.
    expect(roadAt(Date.parse("2027-02-01T03:00:00Z"))).toBeNull();
    expect(roadAt(Date.parse("2027-02-01T05:00:00Z"))?.at).toBe(0);
  });

  it("names the next date that isn't past", () => {
    const freeAgency = ROADS["2027"]!.stretches[2]!;
    expect(nextDate(freeAgency, "2027-03-09")?.what).toBe("Talks with free agents");
    expect(nextDate(freeAgency, "2027-03-12")?.what).toBe("First off-season workouts");
    expect(nextDate(ROADS["2027"]!.stretches[4]!, "2027-07-01")?.when).toBe("Late July");
  });
});

describe("the road's card", () => {
  it("opens the stretch that is on, ticks the earlier ones and opens a later one at a tap", () => {
    render(<RoadToDraft now={noon("2027-03-15")} />);
    screen.getByRole("heading", { name: "Road to the draft" });
    expect(screen.getByRole("button", { name: "Free agency" }).getAttribute("aria-current")).toBe(
      "step",
    );
    screen.getByText("Next: First off-season workouts, Apr 5");
    expect(screen.getByRole("link", { name: "See who changed clubs" }).getAttribute("href")).toBe(
      "/app/moves/",
    );
    screen.getByRole("button", { name: "Super Bowl (done)" });
    fireEvent.click(screen.getByRole("button", { name: "Preseason" }));
    screen.getByRole("link", { name: "Cheat sheet" });
    expect(screen.queryByRole("link", { name: "See who changed clubs" })).toBeNull();
  });

  it("lists at most three changes since last season, and a way to all of them", () => {
    const { container } = render(<RoadToDraft now={noon("2027-06-01")} />);
    const items = container.querySelectorAll(".ots-road-news li");
    expect(items.length).toBeLessThanOrEqual(3);
    for (const item of items) expect(item.querySelector("a")?.getAttribute("href")).toBeTruthy();
  });

  it("is nothing outside the road", () => {
    const { container } = render(<RoadToDraft now={noon("2027-11-01")} />);
    expect(container.textContent).toBe("");
  });

  it("keeps the road's room on the Draft page from the first draw, in its months", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(noon("2027-06-01"));
    const room = () => document.querySelector(".otd-road-room");
    render(<RoadLater night={{ kind: "reading" }} />);
    expect(room()?.textContent).toBe("");
    cleanup();
    render(<RoadLater night={{ kind: "form", dated: true }} />);
    expect(room()).toBeNull();
    cleanup();
    vi.setSystemTime(noon("2027-10-01"));
    render(<RoadLater night={{ kind: "reading" }} />);
    expect(room()).toBeNull();
  });

  it("is fetched for the Draft page in the road's months only", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(noon("2027-06-01"));
    render(<RoadLater night={{ kind: "form" }} />);
    await screen.findByRole("heading", { name: "Road to the draft" });
    cleanup();
    vi.setSystemTime(noon("2027-10-01"));
    const { container } = render(<RoadLater night={{ kind: "form" }} />);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(container.textContent).toBe("");
  });

  it("offers what each round gives in draft season", () => {
    const { container } = render(<RoadToDraft now={noon("2027-08-10")} />);
    expect(container.querySelector('a[href="/app/rounds/"]')?.textContent).toBe(
      "What each round gives",
    );
  });
});
