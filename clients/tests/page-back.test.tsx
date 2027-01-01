import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { cameFromOurs, PageBack } from "../src/site/PageBack";

afterEach(cleanup);

describe("the way back of a page beside League", () => {
  const here = { origin: "https://otc.example", pathname: "/app/teams/" };

  it("goes back only to another page of ours", () => {
    expect(cameFromOurs("https://otc.example/app/league/", here, 2)).toBe(true);
    expect(cameFromOurs("https://otc.example/app/league/", here, 1)).toBe(false);
    expect(cameFromOurs("https://otc.example/app/teams/", here, 3)).toBe(false);
    expect(cameFromOurs("https://elsewhere.example/app/league/", here, 3)).toBe(false);
    expect(cameFromOurs("", here, 3)).toBe(false);
    expect(cameFromOurs("not an address", here, 3)).toBe(false);
  });

  it("leads to League for someone who came from nowhere of ours", () => {
    render(<PageBack />);
    expect(screen.getByRole("link", { name: "Back to League" }).getAttribute("href")).toBe(
      "/app/league/",
    );
  });

  it("leads to the Season recap from a page that was opened there", () => {
    window.history.replaceState(null, "", "/app/yearbook/#from-recap");
    render(<PageBack />);
    const back = screen.getByRole("link", { name: "Back to Season recap" });
    expect(back.getAttribute("href")).toBe("/app/league/#recap");
    window.history.replaceState(null, "", "/");
  });
});
