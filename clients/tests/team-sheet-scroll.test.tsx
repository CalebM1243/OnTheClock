/** Opening "My team" (#1016): focus the sheet without scrolling the page around it, and
 * bring its title row into view the least it takes. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useTeamSheet } from "../src/ui/MyTeam";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function Harness() {
  const sheet = useTeamSheet("t-sheet", false, true);
  return (
    <div>
      <button type="button" onClick={sheet.toggle}>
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
