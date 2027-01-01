/** The three shared page pieces (#1231): one `h1` naming the page, loading shapes that are
 * silent to screen readers, and an empty page with exactly one amber button. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { Loading } from "../src/league/Loading";
import { Empty } from "../src/site/Empty";
import { PageHeader } from "../src/site/PageHeader";
import { PageTitle } from "../src/site/PageTitle";

afterEach(cleanup);

describe("the page title", () => {
  it("is the header's only h1, and the logo line is not a heading", () => {
    const { container } = render(<PageHeader page="stats" />);
    const headings = screen.getAllByRole("heading", { level: 1 });
    expect(headings.map((h) => h.textContent)).toEqual(["How it did"]);
    expect(container.querySelector(".ots-logoline")?.tagName).toBe("P");
  });

  it("can be left to the page itself", () => {
    render(<PageHeader page="league" heading={null} />);
    expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
  });

  it("is drawn by the shared header on every page but League and the extension's", () => {
    const pages = Object.entries(
      import.meta.glob("../src/*/*App.tsx", { query: "?raw", import: "default", eager: true }),
    );
    expect(pages.length).toBeGreaterThan(8);
    const own = pages.filter(([, code]) => code.includes("<PageTitle"));
    // The extension's page has its title beside the drawing, in the same piece.
    expect(own.map(([file]) => file).sort()).toEqual([
      "../src/getext/GetExtensionApp.tsx",
      "../src/league/LeagueApp.tsx",
    ]);
  });

  it("has at most one line under it", () => {
    const { container } = render(<PageTitle line="One line.">Title</PageTitle>);
    expect(container.querySelectorAll("p")).toHaveLength(1);
  });
});

describe("loading", () => {
  it("draws shapes hidden from screen readers and announces only the sentence", () => {
    const { container } = render(<Loading>Reading the league…</Loading>);
    const shapes = container.querySelectorAll(".ots-skel-bar, .ots-skel-disc");
    expect(shapes.length).toBeGreaterThan(0);
    for (const shape of shapes) expect(shape.closest("[aria-hidden='true']")).not.toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Reading the league…");
  });
});

describe("an empty page", () => {
  it("has a heading, one amber button and at most one link", () => {
    const { container } = render(
      <Empty
        heading="Nothing yet"
        action={{ label: "Practice", href: "/app/practice/" }}
        link={{ label: "Live draft", href: "/app/" }}
      >
        Soon.
      </Empty>,
    );
    expect(screen.getByRole("heading", { name: "Nothing yet" })).toBeTruthy();
    expect(container.querySelectorAll('[data-kind="primary"]')).toHaveLength(1);
    expect(screen.getAllByRole("link")).toHaveLength(2);
    expect(container.querySelector("svg")?.getAttribute("aria-hidden")).toBe("true");
  });
});
