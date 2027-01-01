import type { JSX } from "preact";
import { createContext } from "preact";
import { useContext } from "preact/hooks";

/** What to say by position where the person's team is at the league's limit (`limitNotes`). */
export const LimitsContext = createContext<Readonly<Record<string, string>>>({});

/** The quiet line under a player whose pick would pass the league's limit, else nothing. */
export function LimitNote({ position }: { readonly position: string | null }): JSX.Element | null {
  const note = useContext(LimitsContext)[position ?? ""];
  return note === undefined ? null : <span class="otc-limit-note">{note}</span>;
}
