/** A saved league with no name is given one from the user's list. A link to another league
 * followed just before the list answers must not be undone by it: it was, on a slow page,
 * and the person stayed in the league they had. */
import { cleanup, render, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { LeagueApp } from "../src/league/LeagueApp";
import type { LeagueFetch } from "../src/league/load";

afterEach(cleanup);

const SAVED = "1180208371531350016";
const LINKED = "1180208371531350099";

describe("the saved league's name, arriving late", () => {
  it("does not put the saved league back over a link just followed", async () => {
    const data = new Map([
      ["ontheclock.dashboard.v1", JSON.stringify({ token: "league-token-0123456789" })],
      ["ontheclock.league.v1", JSON.stringify({ leagueId: SAVED, username: "someone" })],
    ]);
    const store: TextStore = {
      getItem: (key) => data.get(key) ?? null,
      setItem: (key, value) => void data.set(key, value),
    };
    const chosen = (): unknown => JSON.parse(data.get("ontheclock.league.v1") ?? "{}");
    let answerList: (() => void) | null = null;
    const fetch: LeagueFetch = (url) => {
      if (!url.endsWith("/users/someone/leagues")) return new Promise(() => {});
      return new Promise((done) => {
        answerList = () =>
          done({
            status: 200,
            json: () => Promise.resolve([{ leagueId: SAVED, name: "Office League", season: 2026 }]),
          });
      });
    };
    let follow: ((hash: string) => void) | null = null;
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={store}
        fetch={fetch}
        now={() => Date.parse("2026-11-08T19:00:00Z")}
        links={(open) => {
          follow = open;
          return () => {};
        }}
      />,
    );
    await waitFor(() => expect(follow !== null && answerList !== null).toBe(true));
    // The answer lands before the page has drawn the league the link chose.
    follow!(`#lineup/sleeper/${LINKED}/someone`);
    answerList!();
    await new Promise((done) => setTimeout(done, 100));
    expect(chosen()).toMatchObject({ leagueId: LINKED });
  });
});
