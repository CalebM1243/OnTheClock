/** Test helper: open a League page tab by its button name, going through "More" for the
 * pages that live under it. */
import { fireEvent, screen, waitFor } from "@testing-library/preact";

import { expect } from "vitest";

import type { TabHistory } from "../src/league/tab-history";

export async function openTab(name: string): Promise<void> {
  const direct = screen.queryByRole("button", { name });
  if (direct !== null) {
    fireEvent.click(direct);
    return;
  }
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  // Rows that depend on the league's kind come once it is known.
  fireEvent.click(await screen.findByRole("button", { name }));
}

/** A tab history that only says which tab to open first, for tests that start on one. */
export function startOn(id: string): TabHistory {
  return {
    current: () => id,
    push: () => undefined,
    replace: () => undefined,
    listen: () => () => undefined,
  };
}

/** A tab history a test can go Back in, to the tab it names. */
export function backable(): TabHistory & { readonly back: (to: string) => void } {
  let changed: (tab: string | null) => void = () => undefined;
  return {
    current: () => null,
    push: () => undefined,
    replace: () => undefined,
    listen: (onChange) => {
      changed = onChange;
      return () => undefined;
    },
    back: (to) => changed(to),
  };
}

/** "Switch league", then "Add a league": the chooser with its sites, username and link.
 * With no league listed at all the chooser is there at once. */
export async function addLeague(): Promise<void> {
  fireEvent.click(screen.getByRole("button", { name: "Switch league" }));
  await waitFor(() =>
    expect(document.querySelector("[data-platform], [data-add-league]")).not.toBeNull(),
  );
  const add = screen.queryByRole("button", { name: "Add a league" });
  if (add !== null) fireEvent.click(add);
}
