/** The Sleeper username typed on the front page's box, and on the League page's sign-in card. */
import { usernameProblem } from "../../core/username";
import { FRONT_PEEK_KEY } from "../../site/saved-league";
import type { TextStore } from "../remembered";
import { ESPN_TYPED, LINK_TYPED } from "./peek-words";

/** What is wrong with what was typed, or null when it can be a Sleeper username. */
export function typedProblem(input: string): string | null {
  const text = input.trim().replace(/^@/, "");
  if (/espn\.com/i.test(text)) return ESPN_TYPED;
  if (/[./]/.test(text) && !text.includes("@")) return LINK_TYPED;
  return usernameProblem(text)?.message ?? null;
}

/** The name a visitor's leagues were last found under here ("" if none, or storage is off). */
export function keptName(store: Pick<TextStore, "getItem">): string {
  try {
    const kept = store.getItem(FRONT_PEEK_KEY) ?? "";
    return /^[A-Za-z0-9_]{1,40}$/.test(kept) ? kept : "";
  } catch {
    return "";
  }
}
