export interface LeaguePage {
    /** The file's name, which the app's code calls the page by. */
    readonly key: string;
    readonly id: string;
    readonly label: string;
    readonly needsOpponents: boolean;
    /** Its place in the More list; `null` for a page the list places by itself. */
    readonly order: number | null;
    readonly group: "now" | "race" | "back" | null;
    /** The group of More it stands in (more-layout.ts). */
    readonly section: string;
    readonly about: string | null;
    readonly icon: string | null;
    readonly search: {
        readonly order: number;
        readonly icon: string;
        readonly words: string;
        readonly group: string;
        readonly line: string;
    } | null;
    readonly linked: boolean;
    /** The platforms whose More list has the row. */
    readonly on: "all" | "not-yahoo" | "sleeper";
    readonly what: string;
    readonly before: string | null;
    /** What "See also" offers at its foot. */
    readonly related?: readonly string[];
}
export interface MoreMeta {
    readonly id: string;
    readonly label: string;
    readonly needsOpponents?: boolean;
}
export type ListRow = readonly [
    string,
    LeaguePage["group"],
    string | null,
    string | null,
    LeaguePage["on"],
    string,
];
export type LeagueSearchRow = readonly [string, string, string, string, string, string];
export function metaRows(pages: readonly LeaguePage[]): Record<string, MoreMeta>;
export function listRows(pages: readonly LeaguePage[]): ListRow[];
export function searchRows(pages: readonly LeaguePage[]): LeagueSearchRow[];
export function whatRows(pages: readonly LeaguePage[]): Record<string, string>;
export function beforeRows(pages: readonly LeaguePage[]): Record<string, string>;
export function linkRows(pages: readonly LeaguePage[]): string[];
export function nameRows(pages: readonly LeaguePage[]): string[];
export function relatedRows(pages: readonly LeaguePage[]): Record<string, readonly string[]>;
