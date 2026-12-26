/** Every page's footer ends with "Report a problem", naming the page it is on. */
import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { SITE_FOOTER, SiteFooter } from "../src/ui/SiteNav";

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
});

const reportLink = (): HTMLAnchorElement => {
  const links = [...document.querySelectorAll<HTMLAnchorElement>("footer.ot-sitefoot a")];
  const last = links.at(-1);
  if (last === undefined) throw new Error("no footer");
  return last;
};

describe("the footer's report link", () => {
  it("is the last link, in the shared list, with the same words everywhere", () => {
    expect(SITE_FOOTER.at(-1)).toEqual({ href: "/app/problem/", label: "Report a problem" });
    render(<SiteFooter />);
    expect(reportLink().textContent).toBe("Report a problem");
  });

  it.each([
    ["/app/", "panel"],
    ["/app/stats/", "stats"],
    ["/app/practice/", "practice"],
    ["/app/dynasty/", "dynasty"],
    ["/app/league/", "league"],
    ["/app/unlisted/", "unlisted"],
  ])("names the folder of %s", (path, name) => {
    window.history.replaceState(null, "", path);
    render(<SiteFooter />);
    expect(reportLink().getAttribute("href")).toBe(`/app/problem/?from=${name}`);
  });

  it("never reads the query or the # part of the address", () => {
    window.history.replaceState(null, "", "/app/league/?x=1#league=1180000000000000101&user=dana");
    render(<SiteFooter />);
    expect(reportLink().getAttribute("href")).toBe("/app/problem/?from=league");
  });

  it("takes the League tab's name from the page", () => {
    window.history.replaceState(null, "", "/app/league/#league=118&user=dana");
    render(<SiteFooter from="league-waivers" />);
    expect(reportLink().getAttribute("href")).toBe("/app/problem/?from=league-waivers");
  });

  it("is marked current on the report page itself", () => {
    window.history.replaceState(null, "", "/app/problem/");
    render(<SiteFooter current="/app/problem/" />);
    expect(reportLink().getAttribute("aria-current")).toBe("page");
    expect(reportLink().getAttribute("href")).toBe("/app/problem/?from=problem");
  });
});
