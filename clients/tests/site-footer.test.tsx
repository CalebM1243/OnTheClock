/** The one footer of every page (#1382), and how it folds on a phone for someone signed in. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";
import { SITE_FOOTER, SiteFooter, SiteNav } from "../src/ui/SiteNav";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});

const folded = () => document.querySelector("footer.ot-sitefoot-fold:not([data-open])") !== null;

describe("the footer", () => {
  it("has the name, then every link in the shared list", () => {
    render(<SiteFooter />);
    const foot = screen.getByRole("contentinfo", { name: "More Handcuff pages" });
    expect(foot.querySelector(".ot-sitefoot-mark")?.textContent?.trim()).toBe("Handcuff");
    const links = [...foot.querySelectorAll("a")].map((a) => a.textContent);
    expect(links).toEqual(SITE_FOOTER.map((f) => f.label));
  });

  it("lists the redraft pages before Dynasty trades (#2535)", () => {
    const labels = SITE_FOOTER.map((f) => f.label);
    for (const redraft of ["Playoffs", "NFL teams", "Rankings"]) {
      expect(labels.indexOf(redraft)).toBeLessThan(labels.indexOf("Dynasty trades"));
    }
  });

  it("stays whole for someone signed out", () => {
    render(<SiteFooter />);
    expect(screen.queryByRole("button", { name: "More links" })).toBeNull();
    expect(folded()).toBe(false);
  });

  it("keeps Everything and Report a problem in sight for someone signed in (#2820)", () => {
    localStorage.setItem(SIGNED_IN_NOTE, "1");
    render(<SiteFooter />);
    expect(folded()).toBe(true);
    const away = [...document.querySelectorAll("footer a[data-folds]")].map((a) => a.textContent);
    expect(away).toContain("Guide");
    expect(away).toEqual(
      SITE_FOOTER.map((f) => f.label).filter(
        (label) => label !== "Everything" && label !== "Report a problem",
      ),
    );
  });

  it("opens the rest in place, with focus on the first of them, and shuts again", async () => {
    localStorage.setItem(SIGNED_IN_NOTE, "1");
    render(<SiteFooter />);
    const more = screen.getByRole("button", { name: "More links" });
    expect(more.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(more);
    await vi.waitFor(() => expect(document.activeElement?.textContent).toBe("Guide"));
    expect(more.getAttribute("aria-expanded")).toBe("true");
    expect(folded()).toBe(false);
    fireEvent.click(more);
    await vi.waitFor(() => expect(folded()).toBe(true));
  });

  it("is drawn whole, with no dot, where saved data is blocked", () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
      throw new Error("blocked");
    });
    render(
      <>
        <SiteNav current="league" />
        <SiteFooter />
      </>,
    );
    expect(folded()).toBe(false);
    expect(screen.queryByRole("img", { name: "Something new" })).toBeNull();
  });
});
