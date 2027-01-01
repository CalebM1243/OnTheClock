// Faces on the TV and every team's lineup on screen (issue #2647).
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { HostApp } from "../src/host/HostApp";
import { HOST_KEY } from "../src/host/keep";
import { type Draft, enter, newDraft, type Player, trade, undo } from "../src/host/model";
import { byHand, type PlayersFetch } from "../src/host/players";
import { benchLine, Teams } from "../src/host/Teams";
import { teamList } from "../src/host/exports";

const offline: PlayersFetch = () => Promise.reject(new Error("offline"));
const lineup = { QB: 1, RB: 1, WR: 0, TE: 1, FLEX: 1, K: 0, DEF: 1, BN: 1 };
const TEAMS = ["Aces", "Bears", "Cats", "Dogs"];

const fresh = (rounds = 3): Draft =>
  newDraft({ teams: TEAMS, rounds, snake: false, lineup, seconds: 0 }, 0);

const man = (id: string, name: string, position = "RB", team: string | null = "CHI"): Player => ({
  id,
  name,
  position,
  team,
});

function memory(draft?: Draft) {
  const data = new Map<string, string>();
  if (draft !== undefined) data.set(HOST_KEY, JSON.stringify(draft));
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}

/** What the hosting window wrote, as the TV's window hears it. */
function wrote(storage: ReturnType<typeof memory>, draft: Draft): void {
  storage.setItem(HOST_KEY, JSON.stringify(draft));
  window.dispatchEvent(
    new StorageEvent("storage", { key: HOST_KEY, newValue: JSON.stringify(draft) }),
  );
}

const open = (storage: ReturnType<typeof memory>, tv = false) =>
  render(<HostApp storage={storage} fetch={offline} tv={tv} now={() => 0} />);

/** Every pick of a two-round draft made but the last `short`. */
function filled(short = 0): Draft {
  let draft = fresh(2);
  for (let n = 1; n <= 8 - short; n += 1) {
    draft = enter(draft, n, man(String(n), `Made Up${n}`), false, 0);
  }
  return draft;
}

const teams = () => within(document.querySelector<HTMLElement>(".oth-teams")!);
const team = (name: string): HTMLElement =>
  teams().getByRole("heading", { name }).closest("section")!;

afterEach(cleanup);

describe("every team's lineup", () => {
  it("fills spots, flex and bench, with traded and kept players, and names the empty", () => {
    let draft = fresh(5);
    draft = enter(draft, 1, man("1", "Al Back"), false, 0);
    draft = enter(draft, 5, man("2", "Bo Back"), true, 0);
    // Pick 6 is traded to the Aces; their bench takes a third back.
    draft = trade(draft, 6, 0, 0);
    draft = enter(draft, 6, man("3", "Cy Back"), false, 0);
    draft = enter(draft, 2, man("4", "Di Wide", "WR"), false, 0);
    render(<Teams draft={draft} />);
    const aces = within(team("Aces"));
    expect(aces.getByText("A. Back")).toBeTruthy();
    expect(aces.getByText("B. Back")).toBeTruthy(); // the flex
    expect(aces.getByText(/C\. Back/)).toBeTruthy(); // the bench
    expect(aces.getAllByText("Empty")).toHaveLength(3); // QB, TE, DEF
    expect(within(team("Bears")).getByText("Flex")).toBeTruthy();
    expect(within(team("Bears")).queryByText("C. Back")).toBeNull();
    expect(benchLine(teamList(draft, 0))).toBe("C. Back");
    expect(benchLine(teamList(draft, 2))).toBe("1 open");
  });

  it("lists a full bench by name", () => {
    let draft = fresh(5);
    for (const [n, name] of [1, 5, 9, 13].map((n, i) => [n, `Back ${"ABCD"[i]!}`] as const)) {
      draft = enter(draft, n, man(String(n), name), false, 0);
    }
    expect(benchLine(teamList(draft, 0))).toBe("B. C, B. D");
  });

  it("is one tap from the board, and where a finished draft opens", () => {
    open(memory(filled(1)));
    expect(screen.getByRole("table")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Teams" }));
    expect(screen.queryByRole("table")).toBeNull();
    expect(team("Aces")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Board" }));
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("opens a finished draft on the teams, files first; undo brings the board back", () => {
    open(memory(filled()));
    expect(screen.queryByRole("table")).toBeNull();
    const labels = screen.getAllByRole("button").map((b) => b.textContent);
    expect(labels.indexOf("Picture of the board")).toBeLessThan(labels.indexOf("Save a file"));
    expect(labels.indexOf("Print team lists")).toBeLessThan(labels.indexOf("Teams"));
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getByRole("table")).toBeTruthy();
  });

  it("is the TV's screen once every pick is in, and the board again after an undo", async () => {
    const storage = memory(filled());
    const tv = open(storage, true);
    expect(screen.queryByRole("table")).toBeNull();
    expect(team("Dogs")).toBeTruthy();
    wrote(storage, undo(filled(), 0));
    await waitFor(() => expect(screen.getByRole("table")).toBeTruthy());
    tv.unmount();
  });
});

describe("the pick card and the search", () => {
  const card = async (player: Player) => {
    const storage = memory(fresh());
    open(storage, true);
    wrote(storage, enter(fresh(), 1, player, false, 0));
    return await waitFor(() => {
      const found = document.querySelector<HTMLElement>(".oth-card");
      expect(found).not.toBeNull();
      return found!;
    });
  };
  const srcs = (at: HTMLElement) =>
    [...at.querySelectorAll("img")].map((img) => img.getAttribute("src") ?? "");

  it("shows his photo and club, and his letters when the photo fails", async () => {
    const at = await card(man("4046", "Made Up"));
    const photo = at.querySelector<HTMLImageElement>("img.op-head")!;
    expect(photo.src).toContain("sleepercdn.com/content/nfl/players/thumb/4046.jpg");
    fireEvent.error(photo);
    expect(at.querySelector("[data-letters]")?.getAttribute("data-letters")).toBe("MU");
  });

  it("shows a defense's logo", async () => {
    const at = await card(man("CHI", "Chicago Bears", "DEF"));
    expect(srcs(at)).toEqual([expect.stringContaining("teamlogos/nfl/500/chi.png")]);
  });

  it("asks for nothing for a player typed in by hand", async () => {
    const at = await card(byHand("Made Up", "RB"));
    expect(srcs(at)).toEqual([]);
    expect(document.querySelectorAll(".oth-club")).toHaveLength(0);
  });

  it("marks a filled cell with the club, and drops a logo that fails", () => {
    open(memory(enter(fresh(), 1, man("1", "Al Back", "RB", "WAS"), false, 0)));
    const logo = document.querySelector<HTMLImageElement>(".oth-club img")!;
    expect(logo.src).toContain("500/wsh.png");
    fireEvent.error(logo);
    expect(document.querySelector(".oth-club")).toBeNull();
  });
});
