// @vitest-environment happy-dom
import { cleanup, render } from "@testing-library/preact";
import { afterEach, expect, it } from "vitest";

import { LINEUP_CSS } from "../src/league/lineup.styles";
import { Loading } from "../src/league/Loading";
import { LEAGUE_CSS } from "../src/league/styles";
import { WEEK_CSS } from "../src/league/week.styles";

afterEach(cleanup);

const columnsWhileLoading = (view: string): string | undefined =>
  new RegExp(
    `\\.ots-frame\\[data-view="${view}"\\] \\.ots-skel-tab,[^{]*\\{[^}]*--skel-two: ([^;]+);`,
  ).exec(LEAGUE_CSS)?.[1];
const columnsOf = (css: string, page: string): string | undefined => {
  const from = css.indexOf(`${page} { display: grid;`);
  return from < 0 ? undefined : /grid-template-columns: ([^;]+);/.exec(css.slice(from))?.[1];
};

it("a tab's wait asks for the second column, any other wait doesn't", () => {
  const tab = render(<Loading shape="tab">Reading…</Loading>);
  expect(
    tab.container.querySelector(".ots-skel-tab .ots-skel-card + .ots-skel-rows"),
  ).not.toBeNull();
  cleanup();
  const other = render(<Loading>Reading…</Loading>);
  expect(other.container.querySelector(".ots-skel-tab")).toBeNull();
});

it("the grey shapes stand in the columns of the page that arrives", () => {
  for (const [view, css, page] of [
    ["week", WEEK_CSS, '.otl-weekpage[data-wide="true"]'],
    ["lineup", LINEUP_CSS, '.otl-lineup[data-wide="true"]'],
    ["waivers", LINEUP_CSS, ".otl-wv"],
  ] as const) {
    const real = columnsOf(css, page);
    expect(real).toMatch(/fr/);
    expect(columnsWhileLoading(view)).toBe(real);
  }
});
