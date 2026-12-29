/** The league row's form is a script of its own: the row works without it, the field the
 * to-do list names gets the focus once it is here, and a lost one can be asked for again. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { LeagueBarProps } from "../src/site/LeagueBar";

let online = true;

/** A fresh row whose form arrives only while `online`. */
async function row(choose = 0): Promise<void> {
  vi.resetModules();
  vi.doMock("../src/site/LeagueForm", async (original) => {
    if (!online) throw new Error("Failed to fetch dynamically imported module");
    return original();
  });
  const { LeagueBar } = await import("../src/site/LeagueBar");
  const { loadSetup } = await import("../src/site/league-setup");
  const storage = { getItem: () => null, setItem: () => undefined };
  const props: LeagueBarProps = {
    setup: loadSetup(storage),
    onChange: () => undefined,
    storage,
    serverUrl: "https://x.test",
    token: "league-token-0123456789",
    fetch: () => Promise.resolve({ status: 404, json: () => Promise.resolve({}) }),
    choose,
  };
  render(<LeagueBar {...props} />);
}

beforeEach(() => {
  online = true;
});
afterEach(() => {
  cleanup();
  vi.doUnmock("../src/site/LeagueForm");
});

it("opens with Change, once its script is here", async () => {
  await row();
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect(await screen.findByRole("spinbutton", { name: "Teams" })).toBeTruthy();
});

it("takes the focus to the part that was asked for, when that part arrives", async () => {
  await row(1);
  const link = await screen.findByRole("textbox", { name: "Sleeper league link" });
  await waitFor(() => expect(document.activeElement).toBe(link));
});

it("says when it didn't load, and gets it on the next try", async () => {
  online = false;
  await row();
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  expect((await screen.findByRole("alert")).textContent).toContain("The settings didn't load");
  online = true;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("spinbutton", { name: "Teams" })).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
});
