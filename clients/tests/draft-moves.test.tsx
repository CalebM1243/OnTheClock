/** The live draft's small movements, and what Back closes on the website (#1693). */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildView, type PanelView } from "../src/core/view";
import { OverContext, type Over } from "../src/ui/back-closes";
import { Panel } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";

const props = { onChooseSlot: vi.fn(), onRetry: vi.fn() };
const viewAt = (picksMade: number, now = NOW): PanelView =>
  buildView(demoState({ picksMade }), 7, now);

describe("what moves", () => {
  let moved: Element[] = [];
  beforeEach(() => {
    moved = [];
    Element.prototype.animate = function (this: Element) {
      moved.push(this);
      return {} as Animation;
    };
  });
  afterEach(() => {
    cleanup();
    Reflect.deleteProperty(Element.prototype, "animate");
  });
  const movedAt = (selector: string) => moved.filter((one) => one.matches(selector));

  /** The clock with `seconds` left, on the person's own turn or on another's. */
  const clockAt = (seconds: number, mode: "mine" | "waiting", view = viewAt(30)): PanelView => ({
    ...view,
    clock: { ...view.clock!, mode, secondsLeft: seconds },
  });

  it("beats the clock in the last ten seconds of your own turn only", () => {
    const { rerender } = render(<Panel view={clockAt(12, "mine")} {...props} />);
    rerender(<Panel view={clockAt(11, "mine")} {...props} />);
    expect(movedAt(".otc-clock-time")).toHaveLength(0);
    rerender(<Panel view={clockAt(10, "mine")} {...props} />);
    rerender(<Panel view={clockAt(9, "mine")} {...props} />);
    expect(movedAt(".otc-clock-time")).toHaveLength(2);
    rerender(<Panel view={clockAt(8, "waiting")} {...props} />);
    rerender(<Panel view={clockAt(7, "waiting")} {...props} />);
    expect(movedAt(".otc-clock-time")).toHaveLength(2);
  });

  it("moves only the spot a new player took, and nothing as the page opens", () => {
    const { rerender } = render(<Panel view={viewAt(26)} {...props} />);
    expect(movedAt(".otc-strip i")).toHaveLength(0);
    rerender(<Panel view={viewAt(31)} {...props} />);
    const filled = movedAt(".otc-strip i");
    expect(filled).toHaveLength(1);
    expect(filled[0]?.getAttribute("data-open")).toBe("false");
  });
});

describe("Back on the website", () => {
  afterEach(cleanup);

  /** A page that counts the steps it was given and can go back past the newest. */
  function steps() {
    const open: (() => void)[] = [];
    const drop = vi.fn(() => void open.pop());
    const over: Over = (onGone) => {
      open.push(onGone);
      return { back: vi.fn(), stop: vi.fn(), drop };
    };
    return { open, drop, over, back: () => act(() => open.at(-1)?.()) };
  }
  const draw = (over: Over, view: PanelView) => (
    <OverContext.Provider value={over}>
      <Panel view={view} {...props} />
    </OverContext.Provider>
  );
  const sheet = () => screen.queryByRole("region", { name: "My team" });

  it("closes My team", async () => {
    const page = steps();
    render(draw(page.over, viewAt(26)));
    expect(page.open).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: /My team:/ }));
    expect(page.open).toHaveLength(1);
    await page.back();
    expect(sheet()).toBeNull();
    expect(page.open).toHaveLength(0);
  });

  it("leaves no step behind when your turn closes My team", () => {
    const page = steps();
    const { rerender } = render(draw(page.over, viewAt(29)));
    fireEvent.click(screen.getByRole("button", { name: /My team:/ }));
    rerender(draw(page.over, viewAt(30)));
    expect(sheet()).toBeNull();
    expect(page.drop).toHaveBeenCalledOnce();
    expect(page.open).toHaveLength(0);
  });

  it("closes Find", async () => {
    const page = steps();
    render(draw(page.over, viewAt(26)));
    const find = screen.getAllByRole("button", { name: "Find a player" })[0]!;
    fireEvent.click(find);
    expect(page.open).toHaveLength(1);
    await page.back();
    expect(find.getAttribute("aria-expanded")).toBe("false");
    expect(page.open).toHaveLength(0);
  });
});
