/** Opening "My team" (#1016): focus the sheet without scrolling the page around it, and
 * bring its title row into view the least it takes. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OverContext, type Over } from "../src/ui/back-closes";
import { useTeamSheet } from "../src/ui/MyTeam";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function Harness() {
  const sheet = useTeamSheet("t-sheet", false, true);
  return (
    <div>
      <button type="button" ref={sheet.footerRef} onClick={sheet.toggle}>
        open
      </button>
      {sheet.open ? (
        <section ref={sheet.sheetRef} tabIndex={-1} data-testid="sheet">
          <div class="otc-sheet-head">title</div>
        </section>
      ) : null}
    </div>
  );
}

describe("opening the team sheet", () => {
  it("focuses it with preventScroll and scrolls only its title row, to the nearest edge", () => {
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    const scrolled: { element: Element; options: unknown }[] = [];
    Element.prototype.scrollIntoView = function (this: Element, options?: unknown) {
      scrolled.push({ element: this, options });
    };
    render(<Harness />);
    fireEvent.click(screen.getByText("open"));
    const sheet = screen.getByTestId("sheet");
    expect(focus.mock.instances).toContain(sheet);
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    expect(scrolled).toHaveLength(1);
    expect(scrolled[0]?.element.className).toBe("otc-sheet-head");
    expect(scrolled[0]?.options).toEqual({ block: "nearest" });
  });
});

describe("Back over the team sheet", () => {
  it("closes it and gives the keyboard back to the button that opened it", () => {
    const gone: (() => void)[] = [];
    const over: Over = (onGone) => {
      gone.push(onGone);
      return { back: () => {}, stop: () => {}, drop: () => {} };
    };
    render(
      <OverContext.Provider value={over}>
        <Harness />
      </OverContext.Provider>,
    );
    fireEvent.click(screen.getByText("open"));
    expect(document.activeElement).toBe(screen.getByTestId("sheet"));
    void act(() => gone.at(-1)?.());
    expect(screen.queryByTestId("sheet")).toBeNull();
    expect(document.activeElement).toBe(screen.getByText("open"));
  });
});
