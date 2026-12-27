import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  CLEAR,
  CLEAR_FAILED,
  clock,
  MESSAGES_LABEL,
  MESSAGES_UNREAD,
  Messages,
  NO_MESSAGES,
  NOT_DELIVERED,
} from "../src/account/Messages";
import type { MessageOut } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const NOW = Date.parse("2027-10-03T12:00:00Z");
const message = (over: Partial<MessageOut> = {}): MessageOut => ({
  at: NOW / 1000 - 3600,
  kind: "kickoff",
  title: "Fix your lineup by 1:00 PM",
  body: "Player A is out.",
  url: "/app/league/#lineup/sleeper/1/jo",
  until: NOW / 1000 + 3600,
  sent: true,
  ...over,
});

/** `list` answers the read; a delete empties it unless `refuse`. */
function server(list: MessageOut[] | null, refuse = false) {
  const asked: string[] = [];
  const fetch: LeagueFetch = (url, init) => {
    const method = init.method ?? "GET";
    asked.push(`${method} ${new URL(url).pathname}`);
    const failed = list === null || (method === "DELETE" && refuse);
    return Promise.resolve({
      status: failed ? 500 : 200,
      json: () => Promise.resolve({ messages: method === "DELETE" ? [] : list }),
    });
  };
  return { fetch, asked };
}

async function open(fetch: LeagueFetch) {
  render(<Messages serverUrl="https://x.test" fetch={fetch} token="t" now={() => NOW} />);
  const row = document.querySelector("details") as HTMLDetailsElement;
  row.open = true;
  fireEvent(row, new Event("toggle"));
  await waitFor(() => expect(screen.queryByText("Loading…")).toBeNull());
}

describe("messages from the last two weeks", () => {
  it("asks only once the row is opened", () => {
    const { fetch, asked } = server([]);
    render(<Messages serverUrl="https://x.test" fetch={fetch} token="t" />);
    expect(screen.getByText(MESSAGES_LABEL)).toBeTruthy();
    expect(asked).toEqual([]);
  });

  it("lists title, text and where the tap leads", async () => {
    await open(server([message()]).fetch);
    const link = screen.getByRole("link");
    expect(link.getAttribute("href")).toBe("/app/league/#lineup/sleeper/1/jo");
    expect(link.textContent).toContain("Player A is out.");
    expect(link.textContent).toContain(clock(NOW / 1000 - 3600, true));
    expect(screen.queryByText(`${NOT_DELIVERED}.`)).toBeNull();
  });

  it("dims a past one and says what it was for instead of leading there", async () => {
    await open(server([message({ until: NOW / 1000 - 60 })]).fetch);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText(`before kickoff, ${clock(NOW / 1000 - 60)}`)).toBeTruthy();
    expect(document.querySelector("li")?.hasAttribute("data-past")).toBe(true);
  });

  it("marks one no phone took", async () => {
    await open(server([message({ sent: false })]).fetch);
    expect(screen.getByText(`${NOT_DELIVERED}.`)).toBeTruthy();
  });

  it("never links away from the site", async () => {
    await open(server([message({ url: "https://elsewhere.test/" })]).fetch);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("says so when there are none", async () => {
    await open(server([]).fetch);
    expect(screen.getByText(NO_MESSAGES)).toBeTruthy();
  });

  it("offers another try when they can't be read", async () => {
    const { fetch, asked } = server(null);
    await open(fetch);
    expect(screen.getByText(MESSAGES_UNREAD)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(asked).toHaveLength(2));
  });

  it("deletes them", async () => {
    const { fetch, asked } = server([message()]);
    await open(fetch);
    fireEvent.click(screen.getByRole("button", { name: CLEAR }));
    await screen.findByText(NO_MESSAGES);
    expect(asked).toContain("DELETE /api/v1/alerts/messages");
  });

  it("keeps them and says so when deleting fails", async () => {
    await open(server([message()], true).fetch);
    fireEvent.click(screen.getByRole("button", { name: CLEAR }));
    await screen.findByText(CLEAR_FAILED);
    expect(screen.getByRole("link")).toBeTruthy();
  });
});
