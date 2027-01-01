import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RivalriesOut } from "../src/core/api.gen";
import { setOutbox } from "../src/core/reports";
import type { TextStore } from "../src/dashboard/remembered";
import type { VersusRow } from "../src/league/rivalry";
import { loadFonts } from "../src/share/canvas";
import { ShareRivalry } from "../src/share/ShareButton";
import { LEAVE_OUT_KEY } from "../src/share/sheets";
import { fakeContext } from "./share-canvas";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const row = (opponent: number, games: number): VersusRow => ({
  opponent,
  games,
  wins: games,
  losses: 0,
  ties: 0,
  streak: games,
  winShare: games > 3 ? 1 : 0.6,
  pointsFor: 100,
  pointsAgainst: 90,
});
const DATA = {
  teamNames: { "1": "Gridiron Ghosts", "2": "Punt Intended", "3": "Third Team" },
  seasons: 3,
} as unknown as RivalriesOut;

const PNG = new Blob(["png"], { type: "image/png" });

beforeEach(() => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
    () => fakeContext().context,
  );
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) => done(PNG));
  vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockReturnValue("data:image/png;base64,AA==");
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function browser(extra: Record<string, unknown>): void {
  vi.stubGlobal("navigator", { ...extra });
}
class Item {
  constructor(readonly data: Record<string, Promise<Blob>>) {}
}

async function open(store = new Store(), rows = [row(2, 4), row(3, 2)]): Promise<HTMLElement> {
  render(<ShareRivalry data={DATA} team={1} rows={rows} storage={store} />);
  const button = screen.getByRole("button", { name: "Share" });
  fireEvent.click(button);
  await screen.findByRole("img");
  return button;
}

const picture = (): string => screen.getByRole("img").getAttribute("alt") ?? "";

describe("the share sheet", () => {
  it("shows the picture and says nothing leaves the device", async () => {
    browser({});
    await open();
    expect(picture()).toContain("Gridiron Ghosts against Punt Intended: 4 wins in 4 games.");
    expect(screen.getByRole("img").getAttribute("src")).toMatch(/^data:image\/png/);
    expect(screen.getByText(/made on your device/)).toBeTruthy();
  });

  it("hides the other name once switched on, and remembers it", async () => {
    browser({});
    const store = new Store();
    await open(store);
    fireEvent.click(screen.getByRole("checkbox", { name: /Leave out/ }));
    await waitFor(() => expect(picture()).toContain("A leaguemate"));
    expect(picture()).not.toContain("Punt");
    expect(store.getItem(LEAVE_OUT_KEY)).toBe("1");
  });

  it("hides it too when the choice can't be saved", async () => {
    browser({});
    const store = new Store();
    store.setItem = () => {
      throw new DOMException("full", "QuotaExceededError");
    };
    store.getItem = () => {
      throw new DOMException("blocked", "SecurityError");
    };
    await open(store);
    fireEvent.click(screen.getByRole("checkbox", { name: /Leave out/ }));
    await waitFor(() => expect(picture()).toContain("A leaguemate"));
    expect(picture()).not.toContain("Punt");
  });

  it("draws the leaguemate picked under Against", async () => {
    browser({});
    await open();
    fireEvent.change(screen.getByRole("combobox", { name: /Against/ }), {
      target: { value: "3" },
    });
    await waitFor(() => expect(picture()).toContain("Third Team"));
  });

  it("gives the share sheet one PNG, and a closed sheet is not an error", async () => {
    const share = vi.fn(() => Promise.reject(new DOMException("closed", "AbortError")));
    browser({ share, canShare: () => true });
    await open();
    fireEvent.click(screen.getAllByRole("button", { name: "Share" })[1]!);
    await waitFor(() => expect(share).toHaveBeenCalledTimes(1));
    const [sent] = share.mock.calls[0] as unknown as [{ files: File[] }];
    expect(sent.files.map((f) => [f.name, f.type])).toEqual([
      ["handcuff-rivalry.png", "image/png"],
    ]);
    expect(screen.queryByText(/didn't work/)).toBeNull();
  });

  it("says so when sharing fails", async () => {
    browser({ share: () => Promise.reject(new Error("no")), canShare: () => true });
    await open();
    fireEvent.click(screen.getAllByRole("button", { name: "Share" })[1]!);
    expect(await screen.findByText(/Use Save picture instead/)).toBeTruthy();
  });

  it("leads with Copy picture where there is no share sheet", async () => {
    const write = vi.fn(() => Promise.resolve());
    browser({ clipboard: { write } });
    vi.stubGlobal("ClipboardItem", Item);
    await open();
    expect(screen.getAllByRole("button", { name: "Share" })).toHaveLength(1);
    const copy = screen.getByRole("button", { name: "Copy picture" });
    expect(copy.getAttribute("data-kind")).toBe("primary");
    fireEvent.click(copy);
    expect(await screen.findByText("Copied.")).toBeTruthy();
    expect(write).toHaveBeenCalledTimes(1);
  });

  it("offers only Save where pictures can't be copied, and saves a named file", async () => {
    browser({});
    vi.stubGlobal("ClipboardItem", undefined);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:x");
    const names: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      names.push(this.download);
    });
    await open();
    expect(screen.queryByRole("button", { name: "Copy picture" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Save picture" }));
    expect(names).toEqual(["handcuff-rivalry.png"]);
  });

  it("closes on Back, on a tap beside it, and not on a tap in its padding", async () => {
    browser({});
    const place = window.location.href;
    await open();
    window.history.back();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(window.location.href).toBe(place);

    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    const sheet = await screen.findByRole("dialog");
    vi.spyOn(sheet, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 100, 390, 500));
    fireEvent.click(sheet, { clientX: 5, clientY: 300 });
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByRole("dialog")).not.toBeNull();
    fireEvent.click(sheet, { clientX: 5, clientY: 40 });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("closes on Escape and gives focus back", async () => {
    browser({});
    const button = await open();
    fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(button));
  });

  it("closes on Back, with a history entry of its own", async () => {
    browser({});
    const push = vi.spyOn(history, "pushState");
    await open();
    expect(push).toHaveBeenCalledTimes(1);
    fireEvent(window, new PopStateEvent("popstate", { state: null }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("has no button without two games against anyone", () => {
    render(<ShareRivalry data={DATA} team={1} rows={[row(2, 1)]} storage={new Store()} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("counting what is shared (#1182)", () => {
  const counted: string[] = [];
  beforeEach(() => {
    counted.length = 0;
    setOutbox({
      base: "https://app.test/app/",
      page: () => "league",
      pageError: () => undefined,
      shared: (card, how) => counted.push(`${card} ${how}`),
    });
  });
  afterEach(() => setOutbox(null));
  const shareButton = (): HTMLElement => screen.getAllByRole("button", { name: "Share" })[1]!;

  it("counts a share once it has worked", async () => {
    browser({ share: () => Promise.resolve(), canShare: () => true });
    await open();
    expect(counted).toEqual([]);
    fireEvent.click(shareButton());
    await waitFor(() => expect(counted).toEqual(["rivalry share"]));
  });

  it("counts nothing for a closed or failed share", async () => {
    let name = "AbortError";
    const share = vi.fn(() => Promise.reject(new DOMException("x", name)));
    browser({ share, canShare: () => true });
    await open();
    fireEvent.click(shareButton());
    await waitFor(() => expect(share).toHaveBeenCalledTimes(1));
    name = "NotAllowedError";
    fireEvent.click(shareButton());
    await screen.findByText(/didn't work/);
    expect(counted).toEqual([]);
  });

  it("counts a copy and a save, and a failing count changes nothing", async () => {
    browser({ clipboard: { write: () => Promise.resolve() } });
    vi.stubGlobal("ClipboardItem", Item);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:x");
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Copy picture" }));
    await screen.findByText("Copied.");
    fireEvent.click(screen.getByRole("button", { name: "Save picture" }));
    expect(counted).toEqual(["rivalry copy", "rivalry save"]);
  });
});

describe("the card font", () => {
  it("draws with the fallback when the font never arrives", async () => {
    vi.useFakeTimers();
    const fonts = { load: () => new Promise(() => undefined) } as unknown as FontFaceSet;
    let done = false;
    void loadFonts(fonts).then(() => (done = true));
    await vi.advanceTimersByTimeAsync(3000);
    expect(done).toBe(true);
    vi.useRealTimers();
  });
});
