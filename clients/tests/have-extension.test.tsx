/** An account the extension has signed in to is told what is left to do, never to get it
 * (#2465). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { EspnDrafts } from "../src/dashboard/espn-drafts";
import { DoneCard } from "../src/dashboard/draft-night";
import { NoLeague } from "../src/league/Moves";
import { GetExtension, OPEN_ON_COMPUTER } from "../src/ui/GetExtension";
import { browserStore } from "../src/site/browser-store";
import { forgetAccountProbe, probeAccount } from "../src/site/account-probe";
import { EXTENSION_NOTE, noteExtension } from "../src/site/signed-in-note";
import { forgetOnDevice } from "../src/site/sign-out";

const answering = (body: object) => () =>
  Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

afterEach(() => {
  cleanup();
  forgetAccountProbe();
  localStorage.clear();
});

describe("GetExtension", () => {
  it("offers the extension to an account that never had it", async () => {
    await probeAccount(answering({ signedIn: true, extension: false }));
    render(<GetExtension />);
    expect(screen.getByRole("link", { name: "Get the extension" })).toBeTruthy();
    expect(screen.queryByText(OPEN_ON_COMPUTER, { exact: false })).toBeNull();
  });

  it.each([false, true])("says the one thing left once it has (link only: %s)", async (only) => {
    await probeAccount(answering({ signedIn: true, extension: true }));
    const { container } = render(<GetExtension linkOnly={only} />);
    expect(container.textContent?.trim()).toBe(OPEN_ON_COMPUTER);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("says it at once from what this browser kept", () => {
    noteExtension(browserStore(), true);
    render(<GetExtension />);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("forgets it when the server says nobody is signed in, and on sign-out", async () => {
    noteExtension(browserStore(), true);
    await probeAccount(answering({ signedIn: false }));
    expect(localStorage.getItem(EXTENSION_NOTE)).toBeNull();
    noteExtension(browserStore(), true);
    forgetOnDevice(browserStore());
    expect(localStorage.getItem(EXTENSION_NOTE)).toBeNull();
  });
});

describe.each([false, true])("the places that send someone to the extension (%s)", (has) => {
  const said = async () => probeAccount(answering({ signedIn: true, extension: has }));
  const text = () => document.body.textContent?.replace(/\s+/g, " ") ?? "";

  it("the League tabs with no ESPN league", async () => {
    await said();
    render(<NoLeague leagueId={null} platform="espn" />);
    expect(text()).toContain(
      has
        ? `No ESPN league yet. ${OPEN_ON_COMPUTER}`
        : "open your league on ESPN with the extension. ESPN leagues are read by",
    );
  });

  it("the Draft page with no draft to follow", async () => {
    await said();
    render(
      <EspnDrafts
        serverUrl="https://draft.example"
        token=""
        ready
        read={() => Promise.resolve(new Response(JSON.stringify({ feeds: [] })))}
        onFollow={() => undefined}
      />,
    );
    await screen.findByText(/shows up here/);
    expect(text()).toContain(
      has
        ? `Your draft shows up here. ${OPEN_ON_COMPUTER}`
        : "once our Chrome extension is on your computer. Get the extension",
    );
  });
});

describe("the Draft page's card once the draft is done", () => {
  it("leads an ESPN draft to the new team", () => {
    const espnTeam = "/app/league/#lineup/espn/77";
    render(<DoneCard done="drafted" renewed={false} name="Office" espnTeam={espnTeam} />);
    expect(screen.getByText("Your ESPN draft is done")).toBeTruthy();
    expect(screen.getByRole("link", { name: "See your team" }).getAttribute("href")).toBe(espnTeam);
    expect(screen.getAllByRole("link")).toHaveLength(1);
  });

  it("says as before of a Sleeper draft", () => {
    render(<DoneCard done="drafted" renewed={false} name="Office" />);
    expect(screen.getByText("Your draft is done")).toBeTruthy();
    expect(screen.getByRole("link", { name: "See your week" })).toBeTruthy();
  });
});
