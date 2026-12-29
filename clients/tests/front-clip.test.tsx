import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Clip } from "../src/dashboard/front/Clip";

let seen: (on: boolean) => void;
const play = vi.fn(() => Promise.resolve());
const pause = vi.fn();

function visit(o: { reduce?: boolean; connection?: object } = {}): void {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: q.includes("reduce") && o.reduce === true,
  }));
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(tell: (e: { isIntersecting: boolean }[]) => void) {
        seen = (on) => {
          void act(() => {
            tell([{ isIntersecting: on }]);
          });
        };
      }
      observe(): void {}
      disconnect(): void {}
    },
  );
  Object.defineProperty(navigator, "connection", { value: o.connection, configurable: true });
  render(<Clip still="still.jpg" clip="clip.mp4" alt="The panel" />);
}
const clip = (): HTMLVideoElement | null => document.querySelector("video");

beforeEach(() => {
  HTMLMediaElement.prototype.play = play;
  HTMLMediaElement.prototype.pause = pause;
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("the front page's clip", () => {
  it("shows the still, and asks for the clip only once the picture is on screen", () => {
    visit();
    expect(screen.getByRole("img", { name: "The panel" }).getAttribute("src")).toBe("still.jpg");
    expect(clip()).toBeNull();
    seen(false);
    expect(clip()).toBeNull();
    seen(true);
    expect(clip()?.getAttribute("src")).toBe("clip.mp4");
    expect(clip()?.muted).toBe(true);
    expect(play).toHaveBeenCalled();
  });

  it.each([
    ["less motion", { reduce: true }],
    ["less data", { connection: { saveData: true } }],
    ["a slow connection", { connection: { effectiveType: "3g" } }],
  ])("keeps the still for someone with %s", (_, o) => {
    visit(o);
    seen(true);
    expect(clip()).toBeNull();
  });

  it("stops off screen, and the button pauses it and plays it again", () => {
    visit();
    seen(true);
    expect(screen.queryByRole("button")).toBeNull();
    fireEvent(clip()!, new Event("playing"));
    pause.mockClear();
    seen(false);
    expect(pause).toHaveBeenCalledTimes(1);
    seen(true);
    fireEvent.click(screen.getByRole("button", { name: "Pause the clip" }));
    expect(pause).toHaveBeenCalledTimes(2);
    play.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Play the clip" }));
    expect(play).toHaveBeenCalledTimes(1);
  });
});
