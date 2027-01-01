/** One set of line icons for the whole site: drawings copied from Lucide (ISC license,
 * `lucide-static` 1.96.0, see docs/THIRD_PARTY.md), inline so the pages' security rule needs
 * no file or font. 24 px grid, 2 px line, drawn in the text color. Only the drawings in use
 * are here; `tests/icon.test.tsx` fails when one is used nowhere. */
import type { JSX } from "preact";

const DRAWINGS: Record<string, readonly Part[]> = {
  search: ["m21 21-4.34-4.34", { tag: "circle", cx: "11", cy: "11", r: "8" }],
  "trending-up": ["M16 7h6v6", "m22 7-8.5 8.5-5-5L2 17"],
  "list-ordered": [
    "M11 5h10",
    "M11 12h10",
    "M11 19h10",
    "M4 4h1v5",
    "M4 9h2",
    "M6.5 20H3.4c0-1 2.6-1.925 2.6-3.5a1.5 1.5 0 0 0-2.6-1.02",
  ],
  clover: [
    "M16.17 7.83 2 22",
    "M4.02 12a2.827 2.827 0 1 1 3.81-4.17A2.827 2.827 0 1 1 12 4.02a2.827 2.827 0 1 1 4.17 3.81A2.827 2.827 0 1 1 19.98 12a2.827 2.827 0 1 1-3.81 4.17A2.827 2.827 0 1 1 12 19.98a2.827 2.827 0 1 1-4.17-3.81A1 1 0 1 1 4 12",
    "m7.83 7.83 8.34 8.34",
  ],
  swords: [
    "m13 19 6-6",
    "M14.5 17.5 3.586 6.586A2 2 0 0 1 3 5.172V3h2.172a2 2 0 0 1 1.414.586L17.5 14.5",
    "m14.828 6.172 2.586-2.586A2 2 0 0 1 18.828 3H21v2.172a2 2 0 0 1-.586 1.414l-2.586 2.586",
    "m16 16 4 4",
    "m19 21 2-2",
    "m5 14 4 4",
    "m5 21-2-2",
    "M7.5 16.5 4 20",
  ],
  star: [
    "M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z",
  ],
  "arrow-left-right": ["M8 3 4 7l4 4", "M4 7h16", "m16 21 4-4-4-4", "M20 17H4"],
  trophy: [
    "M6 9H4.5a2.5 2.5 0 0 1 0-5H6",
    "M18 9h1.5a2.5 2.5 0 0 0 0-5H18",
    "M4 22h16",
    "M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22",
    "M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22",
    "M18 2H6v7a6 6 0 0 0 12 0V2Z",
  ],
  award: [
    "m15.477 12.89 1.515 8.526a.5.5 0 0 1-.81.47l-3.58-2.687a1 1 0 0 0-1.197 0l-3.586 2.686a.5.5 0 0 1-.81-.469l1.514-8.526",
    { tag: "circle", cx: "12", cy: "8", r: "6" },
  ],
  "undo-2": ["M9 14 4 9l5-5", "M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5 5.5 5.5 0 0 1-5.5 5.5H11"],
  armchair: [
    "M19 9V6a2 2 0 0 0-2-2H7a2 2 0 0 0-2 2v3",
    "M3 16a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-5a2 2 0 0 0-4 0v1.5a.5.5 0 0 1-.5.5h-9a.5.5 0 0 1-.5-.5V11a2 2 0 0 0-4 0z",
    "M5 18v2",
    "M19 18v2",
  ],
  shirt: [
    "M20.38 3.46 16 2a4 4 0 0 1-8 0L3.62 3.46a2 2 0 0 0-1.34 2.23l.58 3.47a1 1 0 0 0 .99.84H6v10c0 1.1.9 2 2 2h8a2 2 0 0 0 2-2V10h2.15a1 1 0 0 0 .99-.84l.58-3.47a2 2 0 0 0-1.34-2.23",
  ],
  users: [
    "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2",
    "M16 3.128a4 4 0 0 1 0 7.744",
    "M22 21v-2a4 4 0 0 0-3-3.87",
    { tag: "circle", cx: "9", cy: "7", r: "4" },
  ],
  "book-open": [
    "M12 7v14",
    "M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z",
  ],
  "clipboard-list": [
    { tag: "rect", width: "8", height: "4", x: "8", y: "2", rx: "1", ry: "1" },
    "M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2",
    "M12 11h4",
    "M12 16h4",
    "M8 11h.01",
    "M8 16h.01",
  ],
  "chevron-right": ["m9 18 6-6-6-6"],
  "chevron-left": ["m15 18-6-6 6-6"],
  "chevron-down": ["m6 9 6 6 6-6"],
  x: ["M18 6 6 18", "m6 6 12 12"],
  plus: ["M5 12h14", "M12 5v14"],
  minus: ["M5 12h14"],
  clock: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z", "M12 7v5l3 2"],
  check: ["M20 6 9 17l-5-5"],
  share: ["M12 2v13", "m16 6-4-4-4 4", "M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"],
  circle: [{ tag: "circle", cx: "12", cy: "12", r: "10" }],
  "triangle-alert": [
    "m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3",
    "M12 9v4",
    "M12 17h.01",
  ],
  printer: [
    "M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2",
    "M6 9V3a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v6",
    { tag: "rect", x: "6", y: "14", width: "12", height: "8", rx: "1" },
  ],
  "arrow-up": ["m5 12 7-7 7 7", "M12 19V5"],
  "arrow-down": ["M12 5v14", "m19 12-7 7-7-7"],
  "grip-vertical": [
    { tag: "circle", cx: "9", cy: "12", r: "1" },
    { tag: "circle", cx: "9", cy: "5", r: "1" },
    { tag: "circle", cx: "9", cy: "19", r: "1" },
    { tag: "circle", cx: "15", cy: "12", r: "1" },
    { tag: "circle", cx: "15", cy: "5", r: "1" },
    { tag: "circle", cx: "15", cy: "19", r: "1" },
  ],
  timer: ["M10 2h4", "m12 14 3-3", { tag: "circle", cx: "12", cy: "14", r: "8" }],
} as const;

type Part = string | { readonly [attribute: string]: string };

export type IconName =
  | "search"
  | "trending-up"
  | "share"
  | "list-ordered"
  | "clover"
  | "swords"
  | "arrow-left-right"
  | "trophy"
  | "award"
  | "undo-2"
  | "armchair"
  | "shirt"
  | "users"
  | "clipboard-list"
  | "book-open"
  | "chevron-right"
  | "chevron-left"
  | "chevron-down"
  | "x"
  | "plus"
  | "minus"
  | "check"
  | "clock"
  | "circle"
  | "triangle-alert"
  | "printer"
  | "timer"
  | "arrow-up"
  | "arrow-down"
  | "grip-vertical"
  | "star";

export const ICON_NAMES = Object.keys(DRAWINGS) as readonly IconName[];

function Shape(props: { readonly part: Part }): JSX.Element {
  const { part } = props;
  if (typeof part === "string") return <path d={part} />;
  const { tag, ...rest } = part;
  const Tag = tag as "circle";
  return <Tag {...rest} />;
}

/** A decorative drawing: the words beside it carry the meaning, so it is hidden from
 * screen readers. */
export function Icon(props: { readonly name: IconName; readonly size?: number }): JSX.Element {
  const size = props.size ?? 20;
  return (
    <svg
      class="ots-icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {(DRAWINGS[props.name] ?? []).map((part, index) => (
        <Shape key={index} part={part} />
      ))}
    </svg>
  );
}
