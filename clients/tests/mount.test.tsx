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

it("waits for the old page to leave before drawing over the first screen (#1503)", async () => {
  let left = (): void => undefined;
  const finished = new Promise<void>((resolve) => {
    left = resolve;
  });
  const fade = { effect: { pseudoElement: "::view-transition-old(root)" }, finished };
  Object.defineProperty(document, "getAnimations", { configurable: true, value: () => [fade] });
  try {
    const host = page();
    render(<h1>League</h1>, host);
    expect(host.querySelector("h1")).toBeNull();
    left();
    await finished;
    await new Promise((done) => setTimeout(done, 0));
    expect(host.querySelector("h1")).not.toBeNull();
    expect(host.querySelector("[data-boot]")).toBeNull();
  } finally {
    Reflect.deleteProperty(document, "getAnimations");
  }
});

it("draws all the same when the old page never says it has left (#1503)", async () => {
  const fade = {
    effect: { pseudoElement: "::view-transition-old(root)" },
    finished: new Promise(() => undefined),
  };
  Object.defineProperty(document, "getAnimations", { configurable: true, value: () => [fade] });
  try {
    const host = page();
    render(<h1>League</h1>, host);
    await new Promise((done) => setTimeout(done, 150));
    expect(host.querySelector("h1")).not.toBeNull();
  } finally {
    Reflect.deleteProperty(document, "getAnimations");
  }
});
