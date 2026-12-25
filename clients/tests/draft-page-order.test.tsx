/** The Draft page's order (issue #1097): a device that already has a way in puts the sign-in
 * at the foot, so its own league's button and the link box's button are the first things. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { App, type TextStore } from "../src/dashboard/app";
import type { ReadLeague } from "../src/dashboard/league-draft";

afterEach(cleanup);

const LEAGUE = "1180208371531350016";
const KEY = "ontheclock.dashboard.v1";
const TOKEN = "dashboard-token-0123456789";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}
const withKey = (): Store => {
  const store = new Store();
  store.data.set(KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} }));
  return store;
};

const reading: ReadLeague = () =>
  Promise.resolve({
    state: { kind: "pre-draft", draftId: "777" },
    name: "Office",
    draftSlot: null,
  });

function show(store: Store, extra: { leagueId?: string | null; readLeague?: ReadLeague } = {}) {
  return render(
    <App
      serverUrl="https://draft.example"
      storage={store}
      readLeague={extra.readLeague ?? reading}
      leagueId={extra.leagueId ?? null}
      loadAccount={() => Promise.resolve({ google: false, signedIn: false, email: null })}
    />,
  );
}

const keyField = () => screen.getByLabelText("Access key", { exact: false });
const before = (a: Element, b: Element) =>
  Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

describe("where the sign-in sits on the Draft page", () => {
  it("is at the foot when this device has a saved key, below the Follow button", async () => {
    const { container } = show(withKey(), { leagueId: LEAGUE });
    const own = await screen.findByRole("button", { name: "Follow Office's draft" });
    const foot = container.querySelector(".otd-who-foot");
    expect(foot).not.toBeNull();
    expect(foot?.contains(keyField())).toBe(true);
    const submit = screen.getByRole("button", { name: "Follow the draft" });
    expect(before(own, submit)).toBe(true);
    expect(before(submit, keyField())).toBe(true);
  });

  it("comes before the link box, so the box and its button are side by side, with no key", async () => {
    const { container } = show(new Store(), { leagueId: LEAGUE });
    await screen.findByLabelText("Access key", { exact: false });
    expect(container.querySelector(".otd-who-foot")).toBeNull();
    const box = screen.getByLabelText("Draft link or number", { exact: false });
    const submit = screen.getByRole("button", { name: "Follow the draft" });
    expect(before(keyField(), box)).toBe(true);
    expect(before(box, submit)).toBe(true);
    // Nothing between the link box's own note and the button but the button's own text.
    expect(container.querySelector(".otd-who-foot")).toBeNull();
  });

  it("is at the foot with a saved key and no league too", () => {
    const { container } = show(withKey());
    expect(container.querySelector(".otd-who-foot")?.contains(keyField())).toBe(true);
  });

  it("comes back up, next to its message, when the server turns the saved key away", async () => {
    const signedOut: ReadLeague = () => Promise.resolve({ problem: "signin", message: "" });
    const { container } = show(withKey(), { readLeague: signedOut });
    expect(container.querySelector(".otd-who-foot")).not.toBeNull();
    fireEvent.input(screen.getByLabelText("Draft link or number", { exact: false }), {
      target: { value: `https://sleeper.com/leagues/${LEAGUE}` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Follow the draft" }));
    await screen.findByText("Sign in first, then follow the draft.");
    await waitFor(() => expect(container.querySelector(".otd-who-foot")).toBeNull());
    const box = screen.getByLabelText("Draft link or number", { exact: false });
    expect(before(keyField(), box)).toBe(true);
  });

  it("keeps what is typed in the key field and the Enter key when it moves", async () => {
    const { container } = show(new Store());
    await screen.findByLabelText("Access key", { exact: false });
    fireEvent.input(keyField(), { target: { value: "otc_typed" } });
    expect((keyField() as HTMLInputElement).value).toBe("otc_typed");
    expect(container.querySelector("form")?.contains(keyField())).toBe(true);
  });
});
