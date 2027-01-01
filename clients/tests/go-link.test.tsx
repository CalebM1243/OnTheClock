import { act, cleanup, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GoLink } from "../src/league/GoLink";

/** The observer the button makes, answered by hand. */
let watching: { row: Element; margin: string; tell: (whole: boolean) => void }[] = [];

beforeEach(() => {
  watching = [];
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(
        private readonly told: (entries: { intersectionRatio: number }[]) => void,
        private readonly options: { rootMargin: string },
      ) {}
      observe(row: Element): void {
        watching.push({
          row,
          margin: this.options.rootMargin,
          tell: (whole) => this.told([{ intersectionRatio: whole ? 1 : 0.4 }]),
        });
      }
      unobserve(): void {}
      disconnect(): void {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const GO = { platform: "sleeper", leagueId: "1190000000000000500" } as const;

function show(bottom: string, height = 60): HTMLElement {
  const real = globalThis.getComputedStyle.bind(globalThis);
  vi.spyOn(globalThis, "getComputedStyle").mockImplementation((element) =>
    element.classList.contains("otl-go") ? ({ bottom } as CSSStyleDeclaration) : real(element),
  );
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(height);
  const { container } = render(
    <div>
      <ul class="otl-jobs otl-alert-list">
        <li>News</li>
      </ul>
      <ul class="otl-jobs">
        <li>First</li>
        <li>Second</li>
      </ul>
      <GoLink go={GO} changes={2} />
    </div>,
  );
  return container.querySelector<HTMLElement>(".otl-go")!;
}

describe("the button to the league's page (#1527)", () => {
  it("stays in view only while the first change ends above it", () => {
    const go = show("68px");
    expect(go.dataset["sticking"]).toBe("false");
    expect(watching.at(-1)?.row.textContent).toBe("First");
    // The bottom bar's 68 px and its own 60.
    expect(watching.at(-1)?.margin).toBe("99999px 0px -128px 0px");
    void act(() => watching.at(-1)?.tell(true));
    expect(go.dataset["sticking"]).toBe("true");
    void act(() => watching.at(-1)?.tell(false));
    expect(go.dataset["sticking"]).toBe("false");
  });

  it("doesn't come loose while the first change is still on its way up", async () => {
    const go = show("68px");
    void act(() => watching.at(-1)?.tell(true));
    let arrive = (): void => undefined;
    const target = go.parentElement?.querySelectorAll(".otl-jobs")[1]?.firstElementChild;
    const finished = new Promise<void>((resolve) => (arrive = resolve));
    const running = [{ effect: { target }, finished }] as unknown as Animation[];
    document.getAnimations = () => running;
    void act(() => watching.at(-1)?.tell(false));
    expect(go.dataset["sticking"]).toBe("true");

    // Once it stands, it is looked at again, and what is so then counts.
    const before = watching.length;
    running.length = 0;
    arrive();
    await vi.waitFor(() => expect(watching.length).toBe(before + 1));
    void act(() => watching.at(-1)?.tell(false));
    expect(go.dataset["sticking"]).toBe("false");
    delete (document as { getAnimations?: unknown }).getAnimations;
  });

  it("stays in its place on a laptop, and when it would take over a quarter of the screen", () => {
    show("auto");
    expect(watching).toEqual([]);
    cleanup();
    show("68px", innerHeight / 4 + 1);
    expect(watching).toEqual([]);
  });

  it("stays in its place in a browser that can't tell", () => {
    vi.stubGlobal("IntersectionObserver", undefined);
    expect(show("68px").dataset["sticking"]).toBe("false");
  });
});
