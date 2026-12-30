export interface PageFacts {
    readonly id: string;
    readonly folder: string;
    readonly address: string;
    readonly file: string;
    readonly label: string;
    readonly sharePicture?: string;
    readonly related?: readonly string[];
    readonly report: string;
    readonly menu: {
        readonly section: string | null;
        readonly order: number;
        readonly label?: string;
    } | null;
    readonly footer: { readonly order: number } | null;
    readonly search: {
        readonly order: number;
        readonly icon: string;
        readonly words: string;
        readonly label?: string;
        readonly where?: string;
    } | null;
    readonly everything: {
        readonly group: string;
        readonly line: string;
        readonly icon?: string;
        readonly added?: string;
    } | null;
    readonly description?: string;
    readonly open?: boolean;
    readonly opens?: string;
    readonly early?: readonly string[];
}
export const PAGES_ROOT: string;
export const SECTIONS: readonly string[];
export const GROUPS: readonly string[];
export function readPages(root?: string): PageFacts[];
export function pageInputs(root?: string): Record<string, string>;
export function checkedPages(check: "phone" | "a11y", root?: string): string[];
export function serverList(pages: PageFacts[]): {
    id: string;
    file: string;
    report: string;
    listed: unknown;
    preview: boolean;
}[];
export function pageListPlugin(): { name: string };
export function pageRowsPlugin(): { name: string };
export function rowsModule(name: string, pages?: PageFacts[]): string;
export const LEAGUE_ROOT: string;
export const LEAGUE_SECTIONS: string[];
export function readLeaguePages(
    root?: string,
): import("../src/site/league-row-lists.mjs").LeaguePage[];
export function leagueScripts(root?: string): Record<string, string>;
export function leagueAsks(root?: string): Record<string, readonly string[]>;
