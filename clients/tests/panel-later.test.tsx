/** The practice page's panel comes after the page (practice/PanelLater.tsx): a lost one is
 * said so, with a button that asks for it again. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, expect, it, vi } from "vitest";

const code = vi.hoisted(() => ({ lost: true }));
vi.mock("../src/practice/Advice", () => {
  if (code.lost) throw new Error("offline");
  return { ActiveDraft: () => <p>The panel</p>, PANEL_CSS: "" };
});

import { loadPanel, DraftLater } from "../src/practice/PanelLater";

afterEach(cleanup);

it("says when it didn't load, and loads it on the next try", async () => {
  await expect(loadPanel()).rejects.toThrow();
  const props = {} as Parameters<typeof DraftLater>[0];
  render(<DraftLater {...props} />);
  expect(screen.getByRole("status").textContent).toContain("Opening your draft…");
  expect((await screen.findByRole("alert")).textContent).toContain("Your draft is safe");
  code.lost = false;
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("The panel");
});
