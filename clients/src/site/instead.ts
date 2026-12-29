/** What stands in place of a failed read when nothing is wrong: a drafted ESPN league has
 * nothing to read until ESPN opens week 1 (league/DraftGate.tsx). `null`, or an answer of
 * `null`: the page says what it always says. */
import { createContext } from "preact";
import type { JSX } from "preact";

export const Instead = createContext<((message: string) => JSX.Element | null) | null>(null);
