/**
 * The colour choice of the website: "Same as device" (the default), "Light" or "Dark".
 *
 * It is one word in this browser's `localStorage` (`ontheclock.theme.v1`: `light` or
 * `dark`; "Same as device" removes the key), never sent to the server and kept when the
 * person signs out. Anything else found there counts as "Same as device". The saved
 * word reaches `<html data-theme>` before the first paint through the tiny inline
 * script in `theme-init.js` (allowed by its hash in the content security policy); this
 * module keeps the attribute, the phone's top bar colour and other open tabs in step
 * when the person changes the choice.
 */
export type ThemeChoice = "device" | "light" | "dark";

export const THEME_KEY = "ontheclock.theme.v1";

/** The top bar colour of each set (`theme-color`), the page colour of the set. */
export const THEME_COLOR = { dark: "#1a1210", light: "#f5efe3" } as const;

export const THEME_CHOICES: readonly { readonly value: ThemeChoice; readonly label: string }[] = [
  { value: "device", label: "Same as device" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

/** The least of `Storage` that is used (a private window may refuse all of it). */
interface Store {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

const store = (): Store | null => {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
};

/** The word kept in storage as a choice; anything unknown is "device". */
export function parseChoice(raw: string | null | undefined): ThemeChoice {
  return raw === "light" || raw === "dark" ? raw : "device";
}

export function readChoice(from: Store | null = store()): ThemeChoice {
  try {
    return parseChoice(from?.getItem(THEME_KEY));
  } catch {
    return "device";
  }
}

/** Keeps the choice; false when the browser would not (the open page still changes). */
export function saveChoice(choice: ThemeChoice, to: Store | null = store()): boolean {
  try {
    if (to === null) return false;
    if (choice === "device") to.removeItem(THEME_KEY);
    else to.setItem(THEME_KEY, choice);
    return true;
  } catch {
    return false;
  }
}

/** Puts the choice on the page: `data-theme` on `<html>` (none for "device") and both
 * `theme-color` tags, so the phone's top bar matches. */
export function applyChoice(choice: ThemeChoice, doc: Document = document): void {
  const root = doc.documentElement;
  if (choice === "device") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", choice);
  for (const tag of doc.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
    const own = tag.getAttribute("media")?.includes("light") ? "light" : "dark";
    tag.setAttribute("content", THEME_COLOR[choice === "device" ? own : choice]);
  }
}

type Listener = (choice: ThemeChoice) => void;
const listeners = new Set<Listener>();
let watching = false;

function watchOtherTabs(): void {
  if (watching || typeof window === "undefined") return;
  watching = true;
  window.addEventListener("storage", (event) => {
    if (event.key !== THEME_KEY && event.key !== null) return;
    const choice = readChoice();
    applyChoice(choice);
    for (const listener of listeners) listener(choice);
  });
}

/** Changes the choice everywhere on this page, and keeps it for next time. */
export function setChoice(choice: ThemeChoice): void {
  saveChoice(choice);
  applyChoice(choice);
  for (const listener of listeners) listener(choice);
}

/** Calls `listener` whenever the choice changes here or in another tab. */
export function onChoice(listener: Listener): () => void {
  watchOtherTabs();
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** What the page currently shows, for a component's first draw. The build draws the first
 * screen where there is no page (first-screen.tsx): the device's own colors. */
export function currentChoice(
  doc: Document | undefined = typeof document === "undefined" ? undefined : document,
): ThemeChoice {
  return parseChoice(doc?.documentElement.getAttribute("data-theme"));
}
