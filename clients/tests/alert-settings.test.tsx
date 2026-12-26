import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ALL_LABEL,
  ALL_OFF,
  AlertSettings,
  DRAFTS_LABEL,
  KICKOFF_LABEL,
  leagueNames,
  NO_LEAGUE,
  ONE_OFF,
  RECAP_LABEL,
  THIS_OFF,
  UNREAD,
  UNSURE_PHONE,
  UNSURE_SAVED,
  WAIVERS_LABEL,
} from "../src/account/AlertSettings";
import type { LeagueFetch } from "../src/league/load";
import { BLOCKED_ON_A_COMPUTER, TEST_SENT } from "../src/league/phone-alerts";
import type { Device, PushBrowser } from "../src/league/phone-alerts";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const DEVICE: Device = {
  endpoint: "https://web.push.apple.com/abc",
  keys: { p256dh: "p", auth: "a" },
};
const league = (leagueId: string, over: object = {}) => ({
  platform: "sleeper" as const,
  leagueId,
  found: false,
  name: `League ${leagueId}`,
  waivers: false,
  recap: false,
  kickoff: true,
  muted: false,
  ...over,
});

/** A server that keeps what it is told. `refuse` and `lose` are by path ("" is the read). */
function server(start: object = {}) {
  const held = {
    available: true,
    reason: null,
    publicKey: "key",
    devices: 1,
    leagues: [league("1"), league("2", { waivers: true })],
    allLeagues: false as boolean | null,
    allWaivers: false,
    allKickoff: true,
    allRecap: false,
    draftReminders: false,
    leftOut: [] as object[],
    ...start,
  };
  const sent: { path: string; body: Record<string, unknown> }[] = [];
  const refuse = new Map<string, string>();
  const lose = new Set<string>();
  const fetch: LeagueFetch = (url, init) => {
    const path = url.replace("https://s/api/v1/alerts", "");
    if (lose.has(path)) return Promise.reject(new Error("lost"));
    const no = refuse.get(path);
    if (no !== undefined) {
      return Promise.resolve({ status: 409, json: () => Promise.resolve({ detail: no }) });
    }
    if (init.method === "POST") {
      const body = JSON.parse(init.body ?? "null") as Record<string, unknown>;
      sent.push({ path, body });
      if (path === "/devices/check") {
        const kept = held.devices > 0;
        return Promise.resolve({ status: 200, json: () => Promise.resolve({ kept }) });
      }
      if (path === "/kinds") {
        const kind = body["kind"] as "kickoff" | "waivers" | "recap";
        held.leagues = held.leagues.map((l) => ({ ...l, [kind]: body["on"] === true }));
      }
      if (path === "/leagues/leave") {
        held.leagues = held.leagues.map((l) =>
          l.leagueId === body["leagueId"] ? { ...l, muted: body["out"] === true } : l,
        );
      }
      if (path === "/devices") held.devices = Math.max(held.devices, 1);
      if (path === "/drafts") held.draftReminders = body["on"] === true;
      if (path === "/all") held.allLeagues = body["on"] === true;
      if (path === "/off" || path === "/devices/remove") held.devices = 0;
    }
    const answer = structuredClone(held);
    return Promise.resolve({ status: 200, json: () => Promise.resolve(answer) });
  };
  return { fetch, sent, held, refuse, lose };
}

function phone(start: Device | null = DEVICE, over: Partial<PushBrowser> = {}): PushBrowser {
  let held = start;
  return {
    ios: false,
    installed: false,
    supported: true,
    blocked: () => false,
    current: () => Promise.resolve(held),
    subscribe: () => Promise.resolve((held = DEVICE)),
    unsubscribe: () => {
      held = null;
      return Promise.resolve();
    },
    ...over,
  };
}

function card(fetch: LeagueFetch, push: PushBrowser = phone(), onChange = vi.fn()) {
  return render(
    <AlertSettings
      serverUrl="https://s"
      fetch={fetch}
      token="t"
      storage={{ getItem: () => null, setItem: () => undefined }}
      browser={push}
      onChange={onChange}
    />,
  );
}

const box = (name: string) => screen.findByRole<HTMLInputElement>("checkbox", { name });
async function press(element: HTMLElement): Promise<void> {
  await waitFor(() => expect(element.getAttribute("aria-disabled")).toBeNull());
  fireEvent.click(element);
}

describe("the account page's phone alerts", () => {
  it("has one switch for each kind, on when any league has it", async () => {
    const s = server();
    card(s.fetch);
    expect((await box(KICKOFF_LABEL)).checked).toBe(true);
    expect((await box(WAIVERS_LABEL)).checked).toBe(true);
    expect((await box(RECAP_LABEL)).checked).toBe(false);
    expect((await box(DRAFTS_LABEL)).checked).toBe(false);
    screen.getByText("On for 1 of 2 leagues.");
    await press(await box(RECAP_LABEL));
    await screen.findByText("Saved.");
    expect(s.sent.at(-2)).toEqual({ path: "/kinds", body: { kind: "recap", on: true } });
    expect((await box(RECAP_LABEL)).checked).toBe(true);
    await press(await box(DRAFTS_LABEL));
    await waitFor(() => expect(s.held.draftReminders).toBe(true));
  });

  it("shows what was chosen for later leagues when there is none", async () => {
    const s = server({ leagues: [], allKickoff: false, allRecap: true });
    card(s.fetch);
    expect((await box(KICKOFF_LABEL)).checked).toBe(false);
    expect((await box(RECAP_LABEL)).checked).toBe(true);
    screen.getByText(NO_LEAGUE);
  });

  it("leaves a league out and puts it back", async () => {
    const s = server();
    card(s.fetch);
    const one = await box("League 1");
    await press(one);
    await waitFor(() => expect(s.held.leagues[0]?.muted).toBe(true));
    expect(one.checked).toBe(false);
    await press(one);
    await waitFor(() => expect(s.held.leagues[0]?.muted).toBe(false));
  });

  it("switches all my leagues, keeping the waiver choice", async () => {
    const s = server({ allWaivers: true, leftOut: [{ platform: "sleeper", name: "Late" }] });
    card(s.fetch);
    await press(await box(ALL_LABEL));
    await screen.findByText(/Left out: Late/);
    expect(s.sent.find((x) => x.path === "/all")?.body).toMatchObject({ on: true, waivers: true });
  });

  it("turns this phone off in one tap when it is the only one", async () => {
    const s = server();
    const changed = vi.fn();
    card(s.fetch, phone(), changed);
    const off = await screen.findByText(ONE_OFF);
    expect(document.activeElement).toBe(document.body); // not taken as the page opens
    off.focus();
    await press(off);
    await screen.findByText("Turn on alerts");
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Phone alerts"));
    expect(s.sent.some((x) => x.path === "/devices/remove")).toBe(true);
    expect(screen.queryByText(ALL_OFF)).toBeNull();
    expect(changed).toHaveBeenCalled();
  });

  it("turns every phone off in one tap", async () => {
    const s = server({ devices: 3 });
    const unsubscribe = vi.fn(() => Promise.resolve());
    card(s.fetch, phone(DEVICE, { unsubscribe }));
    await screen.findByText(THIS_OFF);
    await press(screen.getByText(ALL_OFF));
    await waitFor(() => expect(s.sent.some((x) => x.path === "/off")).toBe(true));
    await waitFor(() => expect(unsubscribe).toHaveBeenCalled());
  });

  it("lets another computer change the switches and turn the phones off", async () => {
    const s = server();
    card(s.fetch, phone(null, { supported: false }));
    await box(KICKOFF_LABEL);
    screen.getByText(ALL_OFF);
  });

  it("turns this phone on, covering every league the first time, and sends a test", async () => {
    const s = server({ devices: 0, leagues: [], allLeagues: null });
    card(s.fetch, phone(null));
    await press(await screen.findByText("Turn on alerts"));
    await screen.findByText("Alerts are on for this device.", { selector: ".ots-meaning" });
    expect(s.sent.map((x) => x.path)).toContain("/all");
    s.held.devices = 1;
    await press(await screen.findByText("Send a test alert"));
    await screen.findByText(TEST_SENT);
  });

  it("shows a phone turned off elsewhere as off, without saving it again", async () => {
    const s = server({ devices: 0 });
    card(s.fetch, phone(DEVICE));
    await screen.findByText("Turn on alerts");
    expect(s.sent.map((x) => x.path)).toEqual(["/devices/check"]);
  });

  it("says how to unblock notifications", async () => {
    const s = server({ devices: 0 });
    card(s.fetch, phone(null, { blocked: () => true, subscribe: () => Promise.resolve(null) }));
    await press(await screen.findByText("Turn on alerts"));
    await screen.findByText(BLOCKED_ON_A_COMPUTER);
  });

  it("shows the Home Screen steps on an iPhone without the app", async () => {
    card(server({ devices: 0 }).fetch, phone(null, { ios: true }));
    await screen.findByText(/only sends alerts to apps on your Home Screen/);
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("puts a box back and says why when the server refuses", async () => {
    const s = server();
    s.refuse.set("/kinds", "Too many.");
    card(s.fetch);
    const recap = await box(RECAP_LABEL);
    await press(recap);
    await screen.findByText("Too many.");
    expect(recap.checked).toBe(false);
  });

  it("reads again after a lost save, and says so when it can't", async () => {
    const s = server();
    card(s.fetch);
    const recap = await box(RECAP_LABEL);
    s.lose.add("/kinds");
    s.lose.add("");
    await press(recap);
    await screen.findByText(UNSURE_SAVED);
  });

  it("says when it can't be read or the server has no alerts", async () => {
    const s = server();
    s.lose.add("");
    card(s.fetch);
    await screen.findByText(UNREAD);
    s.lose.clear();
    fireEvent.click(screen.getByText("Try again"));
    await box(KICKOFF_LABEL);
    cleanup();
    card(server({ available: false, reason: "Not set up here." }).fetch);
    await screen.findByText("Not set up here.");
    cleanup();
    const refused = server();
    refused.refuse.set("/devices/check", "Paused.");
    card(refused.fetch);
    await screen.findByText(UNSURE_PHONE);
  });

  it("names a league not read yet by its platform", () => {
    const unread = (platform: "sleeper" | "espn") => ({ ...league("1"), platform, name: "" });
    expect(leagueNames([unread("espn"), unread("sleeper"), unread("sleeper")])).toEqual([
      "ESPN league",
      "Sleeper league",
      "Sleeper league 2",
    ]);
  });
});
