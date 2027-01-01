import type { Order } from "./words";

export interface Sorting {
  readonly order: Order;
  readonly reversed: boolean;
}

/** A second press on the order in use turns it round. */
export const pressed = (now: Sorting, order: Order): Sorting => ({
  order,
  reversed: now.order === order && !now.reversed,
});

/** Which way the numbers run, as a screen reader is told. */
export const ariaSort = (now: Sorting): "ascending" | "descending" =>
  (now.order === "points") !== now.reversed ? "descending" : "ascending";

export const arrow = (now: Sorting): string => (ariaSort(now) === "ascending" ? "▲" : "▼");
