import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { setOutbox } from "../src/core/reports";
import { reduce } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoDraftReport, demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { fakeContext } from "./share-canvas";
import { NOW, demo, demoState } from "./helpers";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "clipboard");
});

function over() {
  const [live] = demoMessages(demo());
  const snapshot = { ...live.snapshot, status: "complete" as const, onTheClock: null };
  const finished = reduce(demoState(), {
    kind: "message",
    message: { ...live, feed: "finished", snapshot },
  });
  return reduce(finished, { kind: "message", message: demoDraftReport() });
}

function open(state: ReturnType<typeof over>, slot: number | null = 7) {
  render(<Panel view={buildView(state, slot, NOW)} onChooseSlot={vi.fn()} onRetry={vi.fn()} />);
}

function canDraw(blob: Blob | null = new Blob(["png"])): void {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(fakeContext().context);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) => done(blob));
}

const press = async (name: string): Promise<void> => {
  fireEvent.click(await screen.findByRole("button", { name }));
};

describe("sharing the draft grade from the report tab", () => {
  it("has no button while the draft is on or when the team isn't known", () => {
    open(demoState());
    expect(screen.queryByRole("button", { name: "Share my grade" })).toBeNull();
    cleanup();
    open(over(), null);
    expect(screen.queryByRole("button", { name: "Share my grade" })).toBeNull();
  });

  it("opens the card in the tab, saves and copies it, and closes", async () => {
    canDraw();
    const write = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("ClipboardItem", class {});
    Object.defineProperty(navigator, "clipboard", { value: { write }, configurable: true });
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:x");
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    open(over());
    await press("Share my grade");
    expect((await screen.findByRole("img")).getAttribute("aria-label")).toContain("grade A");
    const card = screen.getByRole("region", { name: "Share my grade" });
    await waitFor(() => expect(document.activeElement).toBe(card));
    await press("Save picture");
    expect(clicked).toHaveBeenCalled();
    await press("Copy picture");
    await waitFor(() => expect(screen.getByText("Copied.")).toBeTruthy());
    expect(screen.queryByRole("button", { name: "Share" })).toBeNull();
    await press("Close");
    const again = screen.getByRole("button", { name: "Share my grade" });
    await waitFor(() => expect(document.activeElement).toBe(again));
  });

  it("points at Save when the site refuses the clipboard", async () => {
    canDraw();
    vi.stubGlobal("ClipboardItem", class {});
    const write = vi.fn().mockRejectedValue(new Error("refused"));
    Object.defineProperty(navigator, "clipboard", { value: { write }, configurable: true });
    open(over());
    await press("Share my grade");
    await press("Copy picture");
    expect(await screen.findByText("That didn't work. Use Save picture instead.")).toBeTruthy();
  });

  it("says so when the picture can't be made, and can still be closed", async () => {
    canDraw(null);
    open(over());
    await press("Share my grade");
    expect(await screen.findByText("This browser couldn't make the picture.")).toBeTruthy();
    await press("Close");
    expect(screen.getByRole("button", { name: "Share my grade" })).toBeTruthy();
  });
});

describe("counting a shared grade (#1182)", () => {
  it("counts a picture once it is saved, under the kind of draft it was", async () => {
    canDraw();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const shared = vi.fn();
    setOutbox({ base: "", page: () => "practice", pageError: () => undefined, shared });
    open(over());
    await press("Share my grade");
    await press("Save picture");
    expect(shared).toHaveBeenCalledWith(
      expect.stringMatching(/draft-grade|practice-grade/),
      "save",
    );
    setOutbox(null);
  });
});
