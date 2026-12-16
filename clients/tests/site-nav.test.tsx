import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { SITE_PAGES, SiteNav, type SitePage } from "../src/ui/SiteNav";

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
});
