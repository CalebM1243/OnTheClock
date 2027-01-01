/** Reading and tapping the draft spot buttons of the practice setup form. */
import { fireEvent, screen, within } from "@testing-library/preact";

export const spotGroup = () => screen.queryByRole("radiogroup", { name: "Draft spot" });

export const spotRadios = (): HTMLInputElement[] =>
  within(screen.getByRole("radiogroup", { name: "Draft spot" })).getAllByRole("radio");

/** The chosen spot's value ("0": the league's own, or random). */
export const spotValue = (): string | undefined => spotRadios().find((r) => r.checked)?.value;

export const tapSpot = (value: number): void => {
  const radio = spotRadios().find((r) => r.value === String(value));
  if (radio === undefined) throw new Error(`no spot ${value}`);
  fireEvent.click(radio);
};

export const spotNames = (): (string | null)[] =>
  spotRadios().map((r) => r.getAttribute("aria-label"));
