/** The League page's tab buttons, id and words, for the first screen the build draws
 * (site/first-screen.tsx), which can't load the tabs themselves. tests/first-screen.test.tsx
 * compares them with the real tabs. */
export const MAIN_TAB_LABELS: readonly (readonly [id: string, label: string])[] = [
  ["week", "This week"],
  ["lineup", "Lineup"],
  ["waivers", "Waivers"],
  ["trade", "Trades"],
  ["more", "More"],
];
