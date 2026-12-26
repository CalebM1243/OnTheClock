import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { WeekStory, WrittenOut } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { LeagueFetch } from "../src/league/load";
import { Story } from "../src/league/Story";
import { overlaid } from "../src/league/story-written";
import fixture from "./fixtures/story-week.json";

afterEach(cleanup);

const STORY = fixture as unknown as WeekStory;
const lead = STORY.recap.games[0]!;

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const none: WrittenOut = {
  state: "none",
  style: null,
  headline: null,
  games: [],
  watch: null,
  chat: null,
};
const ready: WrittenOut = {
  state: "ready",
  style: "roast",
  headline: "A written week",
  games: [{ game: lead.game, headline: "Written headline", text: "Written words." }],
  watch: null,
  chat: "Written chat.",
};

/** A server that writes: `answers` are given, in order, to each request for a style. */
function server(answers: WrittenOut[], urls: string[] = []): LeagueFetch {
  return (url) => {
    urls.push(url);
    const written = url.includes("style=") ? answers.shift() : none;
    return Promise.resolve({
      status: 200,
      json: () => Promise.resolve({ ...STORY, written }),
    });
  };
}

function show(fetch: LeagueFetch, storage = new Store()) {
  render(
    <Story
      serverUrl="https://example.test"
      fetch={fetch}
      token="league-token-0123456789"
      platform="sleeper"
      leagueId="1180208371531350016"
      username=""
      storage={storage}
    />,
  );
  return storage;
}

describe("Claude's version of the week recap", () => {
  it("is not offered when the server writes none", async () => {
    show(() =>
      Promise.resolve({ status: 200, json: () => Promise.resolve({ ...STORY, written: null }) }),
    );
    await screen.findByRole("heading", { name: lead.headline });
    expect(screen.queryByRole("button", { name: "Roast" })).toBeNull();
  });

  it("asks for nothing until a voice is picked", async () => {
    const urls: string[] = [];
    show(server([], urls));
    await screen.findByRole("button", { name: "Roast" });
    expect(urls).toHaveLength(1);
    expect(urls[0]).not.toContain("style=");
  });

  it("shows the built-in words while it is written, then the written ones, and keeps the choice", async () => {
    const urls: string[] = [];
    const storage = show(server([{ ...none, state: "writing", style: "roast" }, ready], urls));
    fireEvent.click(await screen.findByRole("button", { name: "Roast" }));
    expect(await screen.findByText(/AI is writing this version/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: lead.headline })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByRole("heading", { name: "Written headline" })).toBeTruthy();
    expect(screen.getByText(/Written by AI/)).toBeTruthy();
    expect(document.querySelector(".otw-chat")?.textContent).toBe("Written chat.");
    expect(urls.at(-1)).toContain(`week=${STORY.week}&style=roast`);
    expect(storage.data.get("ontheclock.recap-voice")).toBe("roast");
    fireEvent.click(screen.getByRole("button", { name: "Built-in" }));
    expect(await screen.findByRole("heading", { name: lead.headline })).toBeTruthy();
  });

  it.each([
    ["failed", /No AI version of this week/],
    ["limit", /AI writing is busy or used up for now/],
  ] as const)("says why the built-in recap stays: %s", async (state, words) => {
    show(server([{ ...none, state, style: "friendly" }]));
    fireEvent.click(await screen.findByRole("button", { name: "Friendly" }));
    expect(await screen.findByText(words)).toBeTruthy();
    expect(screen.getByRole("heading", { name: lead.headline })).toBeTruthy();
  });

  it("keeps the built-in part wherever nothing was written", () => {
    const shown = overlaid(STORY, { ...ready, headline: null, chat: null, games: [] });
    expect(shown.recap).toEqual(STORY.recap);
  });
});
