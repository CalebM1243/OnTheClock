/** A week recap as a link (issue #2151): the open page, the button and "Take back". */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RecapLinks } from "../src/account/RecapLinks";
import type { SharedRecap } from "../src/core/api.gen";
import { GONE, RecapApp } from "../src/recap/RecapApp";
import { RecapLink, WARNING } from "../src/share/RecapLink";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";

afterEach(() => {
  cleanup();
  forgetAccountProbe();
});
beforeEach(() => {
  localStorage.clear();
});

const json = (status: number, body: unknown) => ({
  status,
  ok: status < 300,
  json: () => Promise.resolve(body),
});

const RECAP: SharedRecap = {
  season: 2027,
  week: 14,
  playoff: false,
  leagueName: null,
  headline: "A close one",
  lead: null,
  games: [
    {
      headline: "By a hair",
      text: "It was close.",
      first: "<img src=x onerror=alert(1)>",
      second: "Sunday Best",
      firstPoints: 101.5,
      secondPoints: 101,
    },
  ],
  awards: ["High score: Sunday Best"],
  table: [{ name: "Sunday Best", rank: 1, previousRank: 3, record: null }],
};

/** The server says which switches are on for whoever is signed in. */
async function signedInWith(features: string[]): Promise<void> {
  await probeAccount(() =>
    Promise.resolve(json(200, { google: true, signedIn: true, features }) as unknown as Response),
  );
}

describe("the shared page", () => {
  const open = (status: number, body: unknown, id = "abc") => {
    const fetchFn = vi.fn(() => Promise.resolve(json(status, body) as unknown as Response));
    render(<RecapApp serverUrl="https://s" fetch={fetchFn} id={id} />);
    return fetchFn;
  };

  it("shows the week to anyone, a team's name as text", async () => {
    const fetchFn = open(200, RECAP);
    await screen.findByText("A close one");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Week 14 recap");
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(document.querySelector("img[src=x]")).toBeNull();
    expect(screen.getByText("Up 2")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Handcuff" }).getAttribute("href")).toBe("/app/");
    expect(fetchFn).toHaveBeenCalledWith("https://s/api/v1/recaps/abc", expect.anything());
  });

  it("says the same of a wrong, ended or taken-back address", async () => {
    open(404, { detail: GONE });
    expect(await screen.findByText(GONE)).toBeTruthy();
    cleanup();
    open(200, RECAP, "");
    expect(await screen.findByText(GONE)).toBeTruthy();
  });

  it("offers another try when the server fails", async () => {
    open(500, {});
    expect(await screen.findByRole("button", { name: "Try again" })).toBeTruthy();
  });
});

describe("Send as a link", () => {
  const button = (answer = json(200, { id: "xyz" })) => {
    const fetchFn = vi.fn((_url: string, _init: object) => Promise.resolve(answer));
    render(
      <RecapLink
        serverUrl="https://s"
        fetch={fetchFn}
        token=""
        platform="sleeper"
        leagueId="123"
        week={14}
      />,
    );
    return fetchFn;
  };

  it("isn't there while the switch is off", async () => {
    await signedInWith([]);
    button();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("warns before it makes a link", async () => {
    await signedInWith(["recap_link"]);
    const fetchFn = button();
    fireEvent.click(await screen.findByRole("button", { name: "Send as a link" }));
    expect(screen.getByText(WARNING)).toBeTruthy();
    expect(fetchFn).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Make the link" }));
    const box = await screen.findByRole<HTMLInputElement>("textbox", {
      name: "Link to this recap",
    });
    expect(box.value).toBe(`${location.origin}/app/recap/?id=xyz&w=14`);
    const [url, init] = fetchFn.mock.calls[0] ?? [];
    expect(url).toBe("https://s/api/v1/sleeper/leagues/123/recaps");
    expect(init).toMatchObject({ method: "POST", body: '{"week":14,"leagueName":null}' });
  });

  it("passes on the server's words when there are too many", async () => {
    await signedInWith(["recap_link"]);
    button(json(409, { detail: "Take one back first." }) as never);
    fireEvent.click(await screen.findByRole("button", { name: "Send as a link" }));
    fireEvent.click(screen.getByRole("button", { name: "Make the link" }));
    expect(await screen.findByText("Take one back first.")).toBeTruthy();
  });
});

describe("Links you shared", () => {
  it("takes a link back", async () => {
    await signedInWith(["recap_link"]);
    const link = {
      id: "xyz",
      season: 2027,
      week: 14,
      leagueName: null,
      made: "2027-12-20T00:00:00Z",
      expires: "2028-02-18T00:00:00Z",
    };
    const fetchFn = vi.fn((_url: string, init: { method?: string }) =>
      Promise.resolve(init.method === "DELETE" ? json(204, null) : json(200, { links: [link] })),
    );
    const changed = vi.fn();
    render(<RecapLinks serverUrl="https://s" fetch={fetchFn} token="" onChange={changed} />);
    fireEvent.click(await screen.findByRole("button", { name: "Take back" }));
    await waitFor(() => expect(changed).toHaveBeenCalled());
    expect(screen.getByText(/None\./)).toBeTruthy();
    expect(fetchFn.mock.calls.at(-1)?.[0]).toBe("https://s/api/v1/recaps/xyz");
  });
});
