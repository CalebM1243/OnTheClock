import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PageHeader } from "../src/site/PageHeader";
import {
  ALL_PAGES,
  SITE_ACCOUNT,
  SITE_FOOTER,
  SITE_PAGES,
  SiteNav,
  sectionOf,
} from "../src/ui/SiteNav";

afterEach(cleanup);

describe("SiteNav", () => {
  it("has five links: League, Draft, Prep, Results, Guide", () => {
    expect(SITE_PAGES.map((s) => s.label)).toEqual(["League", "Draft", "Prep", "Results", "Guide"]);
    render(<SiteNav current={null} />);
    const links = screen.getAllByRole("link", { hidden: true });
    // The five page links, then Account set apart at the end.
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      ...SITE_PAGES.map((s) => s.href),
      SITE_ACCOUNT.href,
    ]);
    expect(links.filter((a) => a.getAttribute("aria-current") === "page")).toHaveLength(0);
  });

  it.each(ALL_PAGES.filter((p) => p.page !== "dynasty").map((p) => p.page))(
    "from %s marks its own section",
    (current) => {
      render(<SiteNav current={current} />);
      const marked = screen
        .getAllByRole("link", { hidden: true })
        .filter((a) => a.getAttribute("aria-current") === "page");
      expect(marked).toHaveLength(1);
      expect(marked[0]?.getAttribute("href")).toBe(
        current === "account" ? SITE_ACCOUNT.href : sectionOf(current)?.href,
      );
    },
  );

  it("is in no section on Dynasty (a footer page)", () => {
    expect(sectionOf("dynasty")).toBeNull();
    expect(sectionOf(null)).toBeNull();
  });

  it("lists every page once, all under /app/, each in one place", () => {
    const hrefs = ALL_PAGES.map((p) => p.href);
    expect(new Set(hrefs).size).toBe(hrefs.length);
    expect(hrefs.every((h) => h.startsWith("/app/") && h.endsWith("/"))).toBe(true);
    // Every footer page is a page of the site and in no section; the rest are in one.
    for (const f of SITE_FOOTER.filter((f) => !/account|privacy|terms|problem/.test(f.href)))
      expect(ALL_PAGES.find((p) => p.href === f.href)).toBeDefined();
    expect(SITE_PAGES.find((s) => s.label === "Prep")?.pages.map((p) => p.label)).toEqual([
      "Board",
      "Practice",
      "Keepers",
      "Scouting",
      "Sheet",
    ]);
    expect(SITE_PAGES.find((s) => s.label === "Results")?.pages.map((p) => p.label)).toEqual([
      "How it did",
      "Strategies",
      "Your past draft",
    ]);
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

describe("PageHeader", () => {
  it("titles a page with its own name and shows the row with its page marked", () => {
    render(<PageHeader page="keepers" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Keepers");
    const row = screen.getByRole("navigation", { name: "Prep pages" });
    const links = [...row.querySelectorAll("a")];
    expect(links.map((a) => a.textContent)).toEqual([
      "Board",
      "Practice",
      "Keepers",
      "Scouting",
      "Sheet",
    ]);
    expect(links.filter((a) => a.getAttribute("aria-current") === "page")).toHaveLength(1);
    expect(links.find((a) => a.getAttribute("aria-current") === "page")?.textContent).toBe(
      "Keepers",
    );
    // The menu marks the section.
    const menu = screen.getByRole("navigation", { name: "Handcuff pages" });
    expect(menu.querySelector('[aria-current="page"]')?.textContent).toBe("Prep");
  });

  it("does the same for Results, including the past-draft page", () => {
    render(<PageHeader page="rewind" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Your past draft");
    const row = screen.getByRole("navigation", { name: "Results pages" });
    expect(row.querySelector('[aria-current="page"]')?.textContent).toBe("Your past draft");
  });

  it("has no row for a single-page section or a footer page, and uses its own title", () => {
    render(<PageHeader page="dynasty" heading="Dynasty trades" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Dynasty trades");
    expect(screen.queryByRole("navigation", { name: /pages$/ })?.getAttribute("aria-label")).toBe(
      "Handcuff pages",
    );
  });
});
