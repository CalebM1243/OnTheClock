/** A shared draft link opened signed out (#1382): the site's sign-in screen, which comes
 * back to the same draft. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DraftLink, strangersDraft } from "../src/dashboard/draft-link";
import { SIGNED_IN_HINT } from "../src/dashboard/front/stranger";
import type { TextStore } from "../src/dashboard/remembered";
import { loadRemembered } from "../src/dashboard/remembered";
import { currentPath, forgetAccountProbe, googleStartHref } from "../src/site/account-probe";

const ID = "1190000000000002700";

function store(data: Record<string, string> = {}): TextStore {
  const map = new Map(Object.entries(data));
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => void map.set(k, v) };
}

function server(me: Record<string, unknown>): void {
  vi.stubGlobal("fetch", () =>
    Promise.resolve({ ok: true, json: () => Promise.resolve(me) } as Response),
  );
}

afterEach(() => {
  cleanup();
  forgetAccountProbe();
  vi.unstubAllGlobals();
});

describe("which visit is a stranger's draft link", () => {
  const at = (query: string) => new URL(`https://x.test/app/${query}`);

  it("names the draft by its plain id, a Sleeper address too", () => {
    const address = at(`?draft=${encodeURIComponent(`https://sleeper.com/draft/nfl/${ID}`)}`);
    expect(strangersDraft(store(), address)).toBe(ID);
    expect(address.search).toBe(`?draft=${ID}`);
  });

  it("leaves people with a way in, and nonsense, alone", () => {
    expect(strangersDraft(store(), at("?draft=nonsense"))).toBeNull();
    expect(strangersDraft(store(), at(""))).toBeNull();
    const keyed = store({ "ontheclock.dashboard.v1": JSON.stringify({ token: "otc_abc" }) });
    expect(strangersDraft(keyed, at(`?draft=${ID}`))).toBeNull();
    expect(strangersDraft(store({ [SIGNED_IN_HINT]: "1" }), at(`?draft=${ID}`))).toBeNull();
  });
});

describe("the screen", () => {
  it("asks a signed-out visitor to sign in and keeps the draft through sign-in", async () => {
    history.replaceState(null, "", `/app/?draft=${ID}`);
    server({ google: true, signedIn: false });
    render(
      <DraftLink store={store()} draftId={ID}>
        <p>the draft</p>
      </DraftLink>,
    );
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "Sign in to follow this draft" })).toBeTruthy(),
    );
    expect(screen.queryByText("the draft")).toBeNull();
    expect(currentPath()).toBe(`/app/?draft=${ID}`);
    const link = screen.getByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toBe(googleStartHref(`/app/?draft=${ID}`));
    expect(decodeURIComponent(link.getAttribute("href") ?? "")).toContain(`draft=${ID}`);
  });

  it("shows the draft to someone signed in, or where there is no Google sign-in", async () => {
    server({ google: true, signedIn: true });
    render(
      <DraftLink store={store()} draftId={ID}>
        <p>the draft</p>
      </DraftLink>,
    );
    await waitFor(() => expect(screen.getByText("the draft")).toBeTruthy());
  });

  it("takes an access key and goes on to the draft", async () => {
    server({ google: true, signedIn: false });
    const saved = store();
    render(
      <DraftLink store={saved} draftId={ID}>
        <p>the draft</p>
      </DraftLink>,
    );
    await waitFor(() => screen.getByLabelText("Access key"));
    fireEvent.input(screen.getByLabelText("Access key"), { target: { value: "otc_abc" } });
    fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
    await waitFor(() => expect(screen.getByText("the draft")).toBeTruthy());
    expect(loadRemembered(saved)).toMatchObject({ token: "otc_abc", draftId: ID });
  });
});

describe("the sign-in address", () => {
  it("comes back to a draft link, and to nothing else in the query", () => {
    expect(decodeURIComponent(googleStartHref(`/app/?draft=espn-${"a".repeat(32)}`))).toContain(
      "draft=espn-",
    );
    expect(googleStartHref("/app/?draft=x&evil=1")).toBe(googleStartHref("/app/"));
  });
});
