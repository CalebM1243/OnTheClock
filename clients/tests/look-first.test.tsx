/** "See your own league first" on the League page's sign-in card (#3217): the name goes to the
 * front page after the #, which no browser sends to our server. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SIGNED_IN_HINT } from "../src/dashboard/front/stranger";
import { LookLater } from "../src/league/LookLater";
import { TYPED_USER_KEY } from "../src/league/load";
import { FRONT_PEEK_KEY } from "../src/site/saved-league";
import { LookFirst } from "../src/site/LookFirst";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.clear();
});

const field = () => screen.getByLabelText<HTMLInputElement>("See your own league first");
const press = () => fireEvent.click(screen.getByRole("button", { name: "See my league" }));

function draw() {
  const asked = vi.fn();
  vi.stubGlobal("fetch", asked);
  const go = vi.fn();
  render(<LookFirst go={go} />);
  return { go, asked };
}

describe("the box on the sign-in card", () => {
  it("opens the front page on that name's league, and asks nobody itself", () => {
    const { go, asked } = draw();
    fireEvent.input(field(), { target: { value: " @made_up " } });
    press();
    expect(go.mock.calls).toEqual([["/app/#peek=made_up"]]);
    expect(asked).not.toHaveBeenCalled();
  });

  it("has the name typed before, here or on the front page", () => {
    localStorage.setItem(FRONT_PEEK_KEY, "front_name");
    draw();
    expect(field().value).toBe("front_name");
    cleanup();
    localStorage.setItem(TYPED_USER_KEY, "league_name");
    draw();
    expect(field().value).toBe("league_name");
  });

  it("says what is wrong with a name, and stays", () => {
    const { go } = draw();
    press();
    expect(screen.getByRole("alert").textContent).not.toBe("");
    fireEvent.input(field(), { target: { value: "https://fantasy.espn.com/football/league" } });
    press();
    const way = screen.getByRole("link", { name: "our Chrome extension" });
    expect(way.getAttribute("href")).toBe("/app/extension/");
    expect(go).not.toHaveBeenCalled();
  });

  it("isn't there for someone the front page would send on to the Draft page", async () => {
    const { container, unmount } = render(<LookLater />);
    expect(await screen.findByRole("button", { name: "See my league" })).toBeTruthy();
    unmount();
    localStorage.setItem(SIGNED_IN_HINT, "1");
    render(<LookLater />, { container });
    expect(container.childElementCount).toBe(0);
  });
});
