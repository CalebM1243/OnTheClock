import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { installOffer, type InstallWindow } from "../src/league/install";
import { gamesOn, KeepOnPhone, MENU_STEPS, NOT_NOW_KEY } from "../src/league/KeepOnPhone";
import { clearSavedLeague } from "../src/site/saved-league";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const HELD = "(hover: none) and (pointer: coarse)";

/** A window of one kind of device; `send` delivers a browser event. */
function device(over: { agent?: string; held?: boolean; standalone?: boolean } = {}) {
  const listeners = new Map<string, (event: unknown) => void>();
  const win: InstallWindow = {
    navigator: {
      userAgent: over.agent ?? "Mozilla (Linux; Android 16)",
      ...(over.standalone === undefined ? {} : { standalone: over.standalone }),
    },
    matchMedia: (query) => ({ matches: query === HELD && (over.held ?? true) }),
    addEventListener: (type, listener) =>
      void listeners.set(type, listener as (event: unknown) => void),
  };
  return { win, send: (type: string, event?: unknown) => listeners.get(type)?.(event) };
}

function installEvent(outcome: "accepted" | "dismissed") {
  return {
    preventDefault: vi.fn(),
    prompt: vi.fn(() => Promise.resolve()),
    userChoice: Promise.resolve({ outcome }),
  };
}

function storage() {
  const held = new Map<string, string>();
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
    removeItem: (key: string) => void held.delete(key),
  };
}

/** A Friday noon in December, Eastern. */
const FRIDAY = Date.parse("2026-12-18T17:00:00Z");

function card(win: InstallWindow, store = storage(), now = FRIDAY) {
  const install = installOffer(win);
  const shown = render(
    <main>
      <h1>League</h1>
      <KeepOnPhone
        install={install}
        storage={store}
        platform="sleeper"
        leagueId="1179000000000000001"
        username="me"
        withKey={false}
        now={now}
      />
    </main>,
  );
  return { install, store, shown };
}

const title = () => screen.queryByRole("heading", { name: "Add it to your Home Screen" });
const row = () => screen.queryByRole("button", { name: "Add it to your Home Screen" });
const add = () => screen.queryByRole("button", { name: "Add" });

describe("when the card shows", () => {
  it("never on a computer", () => {
    card(device({ held: false }).win);
    expect(title()).toBeNull();
  });

  it("never in the app opened from the home screen", () => {
    card(device({ standalone: true }).win);
    expect(title()).toBeNull();
  });

  it("is one row on an iPhone; a tap opens the steps and keeps the league for the app", async () => {
    const written: string[] = [];
    vi.spyOn(document, "cookie", "set").mockImplementation((line) => void written.push(line));
    card(device({ agent: "Mozilla (iPhone)" }).win);
    expect(title()).not.toBeNull();
    expect(document.body.textContent).toContain("Needed for kickoff alerts");
    expect(screen.queryByRole("list")).toBeNull();
    expect(row()?.getAttribute("aria-expanded")).toBe("false");
    expect(add()).toBeNull();
    await new Promise((later) => setTimeout(later, 20));
    expect(written).toEqual([]);
    fireEvent.click(row() as HTMLElement);
    await waitFor(() => expect(screen.getByRole("list")).toBeTruthy());
    expect(row()?.getAttribute("aria-expanded")).toBe("true");
    expect(document.body.textContent).toContain("Don't see Share?");
    await waitFor(() => expect(written[0]).toContain("otc_carry=lineup%2Fsleeper%2F"));
    fireEvent.click(row() as HTMLElement);
    await waitFor(() => expect(screen.queryByRole("list")).toBeNull());
  });

  it("says where the menu is on an Android browser that can't ask, once open", async () => {
    const written = vi.spyOn(document, "cookie", "set");
    card(device().win);
    expect(document.body.textContent).not.toContain(MENU_STEPS);
    expect(document.body.textContent).not.toContain("kickoff alerts");
    fireEvent.click(row() as HTMLElement);
    await screen.findByText(MENU_STEPS);
    expect(add()).toBeNull();
    expect(written).not.toHaveBeenCalled();
  });

  it.each([
    ["Sunday 12:59 PM Eastern", "2026-12-20T17:59:00Z", false],
    ["Sunday 1 PM Eastern", "2026-12-20T18:00:00Z", true],
    ["Monday", "2026-12-21T12:00:00Z", true],
    ["Tuesday 5:59 AM Eastern", "2026-12-22T10:59:00Z", true],
    ["Tuesday 6 AM Eastern", "2026-12-22T11:00:00Z", false],
    ["Sunday 1 PM in September", "2026-09-20T17:00:00Z", true],
    ["Thursday night", "2026-12-18T02:00:00Z", false],
  ])("%s: games on is told", (_, when, on) => {
    expect(gamesOn(Date.parse(when))).toBe(on);
    card(device().win, storage(), Date.parse(when));
    expect(title() === null).toBe(on);
  });
});

describe("a browser that can ask", () => {
  it.each(["accepted", "dismissed"] as const)("asks once, and goes when %s", async (outcome) => {
    const phone = device();
    const event = installEvent(outcome);
    const { store } = card(phone.win);
    phone.send("beforeinstallprompt", event);
    expect(event.preventDefault).toHaveBeenCalled();
    await waitFor(() => expect(add()).not.toBeNull());
    expect(row()).toBeNull();
    fireEvent.click(add() as HTMLElement);
    await waitFor(() => expect(title()).toBeNull());
    expect(event.prompt).toHaveBeenCalledTimes(1);
    expect(store.getItem(NOT_NOW_KEY)).toBe(outcome === "dismissed" ? "1" : null);
  });

  it("keeps an event that came before the card", () => {
    const phone = device();
    const install = installOffer(phone.win);
    phone.send("beforeinstallprompt", installEvent("accepted"));
    expect(install.canAsk()).toBe(true);
  });

  it("goes when the browser says it was added", async () => {
    const phone = device();
    card(phone.win);
    phone.send("appinstalled");
    await waitFor(() => expect(title()).toBeNull());
  });

  it("counts a browser that fails to ask as a no", async () => {
    const phone = device();
    const install = installOffer(phone.win);
    phone.send("beforeinstallprompt", {
      ...installEvent("accepted"),
      prompt: () => Promise.reject(new Error("not allowed")),
    });
    expect(await install.ask()).toBe(false);
    expect(install.canAsk()).toBe(false);
  });
});

describe("the x", () => {
  it("hides it for good, also after signing out", async () => {
    const phone = device();
    const { store, shown } = card(phone.win);
    const x = screen.getByRole("button", { name: "Don't show this again" });
    x.focus();
    fireEvent.click(x);
    await waitFor(() => expect(title()).toBeNull());
    expect(document.activeElement?.textContent).toBe("League"); // the keyboard stays on the page
    shown.unmount();
    clearSavedLeague(store);
    card(phone.win, store);
    expect(title()).toBeNull();
  });
});
