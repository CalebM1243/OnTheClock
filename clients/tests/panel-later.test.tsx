/** The practice page's panel comes after the page (practice/PanelLater.tsx): a lost one is
 * said so, with a button that asks for it again. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, expect, it, vi } from "vitest";

const code = vi.hoisted(() => ({ lost: true }));
vi.mock("../src/ui/LivePanel", () => {
  if (code.lost) throw new Error("offline");
  return { LivePanel: () => <p>The panel</p> };
});

import { loadPanel, PanelLater } from "../src/practice/PanelLater";

afterEach(cleanup);

it("says when it didn't load, and loads it on the next try", async () => {
  await expect(loadPanel()).rejects.toThrow();
  const props = {} as Parameters<typeof PanelLater>[0];
  render(<PanelLater {...props} />);
  expect(screen.getByRole("status").textContent).toContain("Opening the draft panel…");
  expect((await screen.findByRole("alert")).textContent).toContain("Your draft is safe");
  code.lost = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("The panel");
});
