import { expect, it } from "vitest";

import { render } from "../src/site/mount";

function page(): HTMLElement {
  const host = document.createElement("main");
  const first = document.createElement("otc-boot");
  first.dataset.boot = "";
  first.append("Reload");
  host.append(first);
  return host;
}

it("the first screen goes when the page is drawn", () => {
  const host = page();
  render(<h1>League</h1>, host);
  expect(host.childNodes).toHaveLength(1);
  render(<h2>Again</h2>, host);
  expect(host.childNodes).toHaveLength(1);
  expect(host.firstElementChild?.tagName).toBe("H2");
});

it("a page that can't be drawn leaves it, with its Reload button", () => {
  const host = page();
  const Broken = (): never => {
    throw new Error("broken");
  };
  expect(() => render(<Broken />, host)).toThrow("broken");
  expect(host.querySelector("[data-boot]")?.textContent).toBe("Reload");
});
