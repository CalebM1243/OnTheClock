import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SITE_PAGES, SiteNav } from "../src/ui/SiteNav";

afterEach(cleanup);

describe("SiteNav", () => {
  it.each(SITE_PAGES.map((p) => p.page))(
    "from %s reaches every page and marks itself",
    (current) => {
      render(<SiteNav current={current} />);
      const links = screen.getAllByRole("link");
      expect(links.map((a) => a.getAttribute("href"))).toEqual(SITE_PAGES.map((p) => p.href));
      const marked = links.filter((a) => a.getAttribute("aria-current") === "page");
      expect(marked).toHaveLength(1);
      expect(marked[0]?.getAttribute("href")).toBe(
        SITE_PAGES.find((p) => p.page === current)?.href,
      );
    },
  );

  it("lists every dashboard page once, all under /app/", () => {
    expect(new Set(SITE_PAGES.map((p) => p.href)).size).toBe(SITE_PAGES.length);
    expect(SITE_PAGES.every((p) => p.href.startsWith("/app/") && p.href.endsWith("/"))).toBe(true);
  });

  it("has one Menu button, closed by default, that opens and closes the list", () => {
    render(<SiteNav current="league" />);
    const button = screen.getByRole("button", { name: "Menu" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    const list = document.getElementById(button.getAttribute("aria-controls") ?? "");
    expect(list).not.toBeNull();
    expect(list?.classList.contains("is-open")).toBe(false);
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    expect(list?.classList.contains("is-open")).toBe(true);
    // The current page stays marked inside the open list.
    expect(list?.querySelector('a[aria-current="page"]')?.getAttribute("href")).toBe(
      "/app/league/",
    );
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("Escape closes the list and returns focus to the button", () => {
    render(<SiteNav current={null} />);
    const button = screen.getByRole("button", { name: "Menu" });
    fireEvent.click(button);
    screen.getAllByRole("link", { hidden: true })[2]?.focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(button);
  });

  it("once closed, Escape does nothing: focus is not pulled to the button", () => {
    render(
      <div>
        <SiteNav current="league" />
        <input aria-label="elsewhere" />
      </div>,
    );
    const button = screen.getByRole("button", { name: "Menu" });
    fireEvent.click(button);
    fireEvent.click(button);
    const field = screen.getByLabelText("elsewhere");
    field.focus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(document.activeElement).toBe(field);
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("stops listening for Escape when it is removed from the page", async () => {
    const { unmount } = render(<SiteNav current="league" />);
    fireEvent.click(screen.getByRole("button", { name: "Menu" }));
    const before = vi.spyOn(document, "removeEventListener");
    unmount();
    await waitFor(() => expect(before).toHaveBeenCalledWith("keydown", expect.any(Function)));
    before.mockRestore();
  });

  it("other keys, Enter included, leave an open list open", () => {
    render(<SiteNav current="league" />);
    const button = screen.getByRole("button", { name: "Menu" });
    fireEvent.click(button);
    for (const key of ["Enter", "Tab", " "]) fireEvent.keyDown(document, { key });
    expect(button.getAttribute("aria-expanded")).toBe("true");
  });

  it("is a plain button, so it never submits the form it sits in", () => {
    render(
      <form>
        <SiteNav current="panel" />
      </form>,
    );
    expect(screen.getByRole("button", { name: "Menu" }).getAttribute("type")).toBe("button");
  });
});
