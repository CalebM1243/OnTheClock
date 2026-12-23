/** Test helper: open a League page tab by its button name, going through "More" for the
 * pages that live under it. */
import { fireEvent, screen } from "@testing-library/preact";

import type { TabHistory } from "../src/league/tab-history";

export function openTab(name: string): void {
  const direct = screen.queryByRole("button", { name });
  if (direct !== null) {
    fireEvent.click(direct);
    return;
  }
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  fireEvent.click(screen.getByRole("button", { name }));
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
