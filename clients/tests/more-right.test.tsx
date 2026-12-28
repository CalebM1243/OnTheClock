/** A table that goes on to the right says so with a soft edge (#2266). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { NARROW_CSS } from "../src/site/narrow.styles";
import { moreRight, MoreRight } from "../src/site/MoreRight";

afterEach(cleanup);

describe("the soft edge", () => {
  it("shows while there is more to the right, and goes at the end", () => {
    expect(moreRight({ scrollLeft: 0, clientWidth: 300, scrollWidth: 600 })).toBe(true);
    expect(moreRight({ scrollLeft: 300, clientWidth: 300, scrollWidth: 600 })).toBe(false);
    expect(moreRight({ scrollLeft: 299.5, clientWidth: 300, scrollWidth: 600 })).toBe(false);
    expect(moreRight({ scrollLeft: 0, clientWidth: 300, scrollWidth: 300 })).toBe(false);
  });

  it("wraps a named box a keyboard can reach", () => {
    render(
      <MoreRight scroll="x-scroll" label="Weeks ahead">
        <table />
      </MoreRight>,
    );
    const box = screen.getByRole("region", { name: "Weeks ahead" });
    expect(box.getAttribute("tabindex")).toBe("0");
    expect(box.className).toBe("x-scroll");
    expect(box.parentElement?.dataset["more"]).toBe("false");
  });

  it("cuts nothing once the text is large", () => {
    expect(NARROW_CSS).toContain("@media (max-width: 17em)");
    expect(NARROW_CSS).toContain("white-space: normal");
  });
});
