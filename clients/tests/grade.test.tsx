import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { GradeOut, GradeTeam } from "../src/core/api.gen";
import { ESPN_DRAFTS, GradeApp, NOT_A_LINK } from "../src/grade/GradeApp";
import { asked } from "../src/grade/link";
import { OFFLINE, type GradeFetch } from "../src/grade/load";

afterEach(cleanup);

const team = (place: number, name: string, grade: string): GradeTeam => ({
  place,
  name,
  grade,
  points: 1500,
  winRate: 0.5,
  playoffs: 0.5,
  lineup: [],
  players: [
    {
      name: `Player ${place}`,
      position: "RB",
      nflTeam: "DET",
      playerId: String(place),
      pickNo: place,
      price: null,
    },
  ],
});

const GRADE: GradeOut = {
  season: "2027",
  kind: "snake",
  teams: [team(1, "<img src=x onerror=alert(1)>", "A"), team(2, "Second Team", "C")],
};

const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), { status });

/** A server: the season on GET, `answer` on POST. */
function server(answer: () => Response | Promise<Response>) {
  return vi.fn<GradeFetch>(async (_url, init) =>
    init?.method === "POST" ? answer() : json(200, { season: "2027" }),
  );
}

/** The paste box, once the server said the page is open. */
const opened = () => screen.findByLabelText("Paste your Sleeper draft or league link");

function paste(text: string): void {
  fireEvent.input(screen.getByLabelText("Paste your Sleeper draft or league link"), {
    target: { value: text },
  });
  fireEvent.click(screen.getByRole("button", { name: /Grade it|Grading/ }));
}

const posts = (get: ReturnType<typeof server>) =>
  get.mock.calls.filter(([, init]) => init?.method === "POST");

describe("what was pasted", () => {
  it.each([
    ["https://sleeper.com/draft/nfl/123456789012", "draft", "123456789012"],
    ["sleeper.app/draft/nfl/123?ref=x", "draft", "123"],
    ["  https://www.sleeper.com/leagues/987/matchup  ", "league", "987"],
    ["123456789012", "any", "123456789012"],
  ])("reads %s", (text, kind, id) => {
    expect(asked(text)).toEqual({ kind, id });
  });

  it.each([
    "hello",
    "https://evil.example/draft/nfl/1",
    "sleeper.com/draft/nfl/abc",
    "sleeper.com",
  ])("refuses %s", (text) => {
    expect(asked(text)).toEqual({ kind: "no" });
  });

  it("knows an ESPN address", () => {
    expect(asked("https://fantasy.espn.com/football/draft?leagueId=1")).toEqual({ kind: "espn" });
  });
});

describe("the grade page", () => {
  it("sends only the digits and shows every team, names as text", async () => {
    const get = server(() => json(200, GRADE));
    const { container } = render(<GradeApp get={get} />);
    expect(await screen.findByText("For finished 2027 drafts.")).toBeTruthy();
    paste("https://sleeper.com/leagues/987/team");
    expect(await screen.findByText("Draft grades")).toBeTruthy();
    expect(posts(get)[0]?.[1]?.body).toBe(JSON.stringify({ id: "987", kind: "league" }));
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(container.querySelector("img[src=x]")).toBeNull();
    expect(screen.getByText("Player 2")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Share this grade" })).toHaveLength(2);
  });

  it("says ESPN drafts need the extension, and asks the server nothing", async () => {
    const get = server(() => json(200, GRADE));
    render(<GradeApp get={get} />);
    await opened();
    paste("fantasy.espn.com/football/league?leagueId=1");
    expect(screen.getByRole("alert").textContent).toContain(ESPN_DRAFTS);
    paste("not a link");
    expect(screen.getByRole("alert").textContent).toBe(NOT_A_LINK);
    expect(posts(get)).toHaveLength(0);
  });

  it("shows the server's own words for a refusal", async () => {
    render(
      <GradeApp get={server(() => json(409, { detail: "That draft isn't finished yet." }))} />,
    );
    await opened();
    paste("123");
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe("That draft isn't finished yet."),
    );
  });

  it("says so when nothing came back, and asks once while waiting", async () => {
    let fail: (reason: Error) => void = () => undefined;
    const get = server(() => new Promise<Response>((_, reject) => (fail = reject)));
    render(<GradeApp get={get} />);
    await opened();
    paste("123");
    paste("123");
    expect(posts(get)).toHaveLength(1);
    fail(new Error("offline"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe(OFFLINE));
  });
});

describe("the grade page before it is open", () => {
  it("shows no form, only that grades aren't open and where to go", async () => {
    render(
      <GradeApp
        get={vi.fn<GradeFetch>(() => Promise.resolve(json(404, { detail: "Not Found" })))}
      />,
    );
    await screen.findByText("Draft grades aren't open yet.");
    const practice = screen.getByRole("link", { name: "Try a practice draft" });
    expect(practice.getAttribute("href")).toBe("/app/practice/");
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(document.body.textContent).not.toContain("Not Found");
  });

  it.each([
    ["no connection", () => Promise.reject(new Error("offline"))],
    ["a fault", () => Promise.resolve(json(500, {}))],
  ])("after %s offers to try again, and opens when it works", async (_name, first) => {
    const get = vi
      .fn<GradeFetch>(() => Promise.resolve(json(200, { season: "2027" })))
      .mockImplementationOnce(first);
    render(<GradeApp get={get} />);
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await opened();
    expect(screen.queryByText("Draft grades aren't open yet.")).toBeNull();
  });
});
