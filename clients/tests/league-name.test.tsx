/** The live draft page names the league it follows (#1483). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { shownLeagueName, turnTitle } from "../src/core/turn-signal";
import type { PanelView } from "../src/core/view";
import { DraftStore } from "../src/core/state";
import { demoMessages } from "../src/demo/scenario";
import { LivePanel, type LivePanelProps } from "../src/ui/LivePanel";
import { NOW, demo } from "./helpers";

afterEach(() => {
  cleanup();
  document.title = "";
});

function show(
  extra: Partial<LivePanelProps> = {},
  leagueName: string | null = "Sunday Crew",
  picksMade = 20,
) {
  const store = new DraftStore();
  for (const message of demoMessages(demo({ picksMade }))) {
    const named =
      message.type === "live"
        ? {
            ...message,
            snapshot: {
              ...message.snapshot,
              context: { ...message.snapshot.context, leagueName },
            },
          }
        : message;
    store.dispatch({ kind: "message", message: named, heardAt: NOW });
  }
  return render(
    <LivePanel
      store={store}
      slot={7}
      onChooseSlot={vi.fn()}
      onRetry={vi.fn()}
      onOpenSettings={vi.fn()}
      now={() => NOW}
      {...extra}
    />,
  );
}

const brand = (): string => document.querySelector(".otc-brand")?.textContent?.trim() ?? "";

describe("the header", () => {
  it("names the league on the website", () => {
    show({ ownPage: true });
    expect(brand()).toBe("Sunday Crew");
    expect(screen.getByTitle("Sunday Crew")).toBeTruthy();
  });

  it("says Handcuff with no name", () => {
    show({ ownPage: true }, null);
    expect(brand()).toBe("Handcuff");
  });

  it("keeps a very long and a right-to-left name whole in the title", () => {
    const long = "The Longest League Name ".repeat(20).trim();
    show({ ownPage: true }, long);
    expect(screen.getByTitle(long)).toBeTruthy();
    cleanup();
    show({ ownPage: true }, "דוגמה <b>x</b>");
    const name = screen.getByTitle("דוגמה <b>x</b>");
    expect(name.getAttribute("dir")).toBe("auto");
    expect(name.querySelector("b")).toBeNull();
  });

  it("leaves the extension's panel as it was", () => {
    show();
    expect(brand()).toBe("Handcuff");
    expect(screen.getByRole("button", { name: "Settings" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Your drafts" })).toBeNull();
  });

  it("calls the website's way out Your drafts, and it still leaves", () => {
    const leave = vi.fn();
    show({ ownPage: true, onOpenSettings: leave });
    expect(screen.queryByRole("button", { name: "Settings" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Your drafts" }));
    expect(leave).toHaveBeenCalledTimes(1);
  });
});

describe("the tab title", () => {
  const view = (clock: object): PanelView =>
    ({ connection: { tone: "live" }, boardBehind: false, clock }) as unknown as PanelView;

  it("is the league between turns and ends with it on a turn", () => {
    const waiting = view({ mode: "waiting", picksBefore: 9 });
    expect(turnTitle(waiting, "Draft", "Sunday Crew")).toBe("Sunday Crew - Handcuff");
    const mine = view({ mode: "mine", headline: "", secondsLeft: 37 });
    expect(turnTitle(mine, "Draft", "Sunday Crew")).toBe("Your pick! 0:35 - Sunday Crew");
    const near = view({ mode: "waiting", picksBefore: 2 });
    expect(turnTitle(near, "Draft", "Sunday Crew")).toBe("2 picks away - Sunday Crew");
  });

  it("is set by the website's page only", () => {
    document.title = "Draft";
    show({ turnSignal: {} });
    expect(document.title).not.toContain("Sunday Crew");
    cleanup();
    show({ turnSignal: {}, ownPage: true });
    expect(document.title).toContain("Sunday Crew");
    cleanup();
    expect(document.title).toBe("Draft");
  });

  it("drops control characters and nothing else", () => {
    expect(shownLeagueName("Sun\u0007day\nCrew 🏈 <x>")).toBe("Sun day Crew 🏈 <x>");
    expect(shownLeagueName(" \u0000 ")).toBeNull();
    expect(shownLeagueName(undefined)).toBeNull();
  });
});
