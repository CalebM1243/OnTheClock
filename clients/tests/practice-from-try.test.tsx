/** "Go on with your draft" on the Practice page (issue #1187). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FromTry } from "../src/practice/FromTry";
import type { Client, PracticeState } from "../src/practice/load";
import { currentPath, forgetAccountProbe, googleStartHref } from "../src/site/account-probe";
import { tryPlace } from "../src/try/link";
import { answer, PACK } from "./e2e/try-fixture.mjs";

const SEARCH = `?try=${PACK}.0000`;
const DRAFT = { draftId: "practice-1" } as PracticeState;

interface Asked {
  readonly url: string;
  readonly method: string;
  readonly body: unknown;
}

/** The server: the fixture's pack, and `post` for starting a draft. */
function server(post: { status: number; body: unknown } = { status: 201, body: DRAFT }) {
  const asked: Asked[] = [];
  const api: Client = {
    baseUrl: "https://example.test",
    token: "key",
    fetch: (url, init) => {
      const path = new URL(url).pathname;
      asked.push({ url: path, method: init.method ?? "GET", body: init.body });
      const made = init.method === "POST" ? post : null;
      const body = made === null ? answer(path) : made.body;
      const status = made === null ? (body === null ? 404 : 200) : made.status;
      return Promise.resolve({ status, json: () => Promise.resolve(body) });
    },
  };
  return { api, asked };
}

beforeEach(() => {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const goOn = () => screen.findByRole("button", { name: "Go on with my draft" });

describe("the card for a tried draft", () => {
  it("names the four picks and starts nothing until pressed", async () => {
    const { api, asked } = server();
    const started = vi.fn();
    render(<FromTry api={api} search={SEARCH} onStarted={started} />);
    const button = await goOn();
    expect(document.body.textContent).toContain(
      "you have Ash Barlow, Eli Farrow, Ira Jessop and Max Norwood. Round 5 is next.",
    );
    expect(asked.every((a) => a.method === "GET")).toBe(true);
    // Each of the four opens him, from his name and from his picture.
    expect(screen.getByRole("button", { name: "Ash Barlow" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ash Barlow, player details" })).toBeTruthy();
    fireEvent.click(button);
    await waitFor(() => expect(started).toHaveBeenCalledWith(DRAFT));
    const post = asked.find((a) => a.method === "POST");
    expect(post?.url).toBe("/api/v1/practice/from-try");
    expect(JSON.parse(post?.body as string)).toEqual({ pack: PACK, path: "0000" });
  });

  it("offers the same settings when the draft has expired", async () => {
    const { api, asked } = server();
    render(<FromTry api={api} search="?try=ffffffffffffffff.0000" onStarted={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Start one" }));
    await waitFor(() => expect(asked.some((a) => a.method === "POST")).toBe(true));
    const post = asked.find((a) => a.method === "POST");
    expect(post?.url).toBe("/api/v1/practice");
    expect(JSON.parse(post?.body as string)).toMatchObject({ teams: 12, scoring: "ppr", slot: 6 });
  });

  it("says it has expired when the server says so at the press", async () => {
    const { api } = server({ status: 410, body: { detail: "That draft has expired." } });
    render(<FromTry api={api} search={SEARCH} onStarted={() => undefined} />);
    fireEvent.click(await goOn());
    await screen.findByRole("button", { name: "Start one" });
  });

  it("says when the four picks didn't load, and reads them again", async () => {
    const { api } = server();
    let down = true;
    const fetch: Client["fetch"] = (url, init) =>
      down
        ? Promise.resolve({ status: 503, json: () => Promise.resolve({}) })
        : api.fetch(url, init);
    render(<FromTry api={{ ...api, fetch }} search={SEARCH} onStarted={() => undefined} />);
    await screen.findByText("The draft you tried didn't load.");
    down = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await goOn();
  });

  it("stays away when the feature is off for them", async () => {
    const asked: string[] = [];
    const api: Client = {
      baseUrl: "https://example.test",
      token: "key",
      fetch: (url) => {
        asked.push(url);
        return Promise.resolve({ status: 404, json: () => Promise.resolve({}) });
      },
    };
    render(<FromTry api={api} search={SEARCH} onStarted={() => undefined} />);
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(document.body.textContent).toBe("");
  });

  it("is not there without ?try=, or signed out", () => {
    const { api, asked } = server();
    render(<FromTry api={api} search="?try=nonsense" onStarted={() => undefined} />);
    render(<FromTry api={{ ...api, token: "" }} search={SEARCH} onStarted={() => undefined} />);
    expect(document.body.textContent).toBe("");
    expect(asked).toEqual([]);
  });
});

describe("the draft's place across a sign-in", () => {
  it("is kept in where Google comes back to", () => {
    window.history.replaceState(null, "", `/app/practice/?league=1&try=${PACK}.0123`);
    expect(currentPath()).toBe(`/app/practice/?try=${PACK}.0123`);
    expect(googleStartHref(currentPath())).toContain(encodeURIComponent(`?try=${PACK}.0123`));
    expect(googleStartHref("/app/practice/?try=x&next=//evil")).toContain("next=%2Fapp%2F");
    expect(tryPlace("?try=1.2")).toBeNull();
  });
});
