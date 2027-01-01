export interface Described {
    readonly folder: string;
    readonly label: string;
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
    /** Two or three addresses "See also" offers at its foot. */
    readonly related?: readonly string[];
    readonly everything: {
        readonly group: string;
        readonly line: string;
        readonly icon?: string;
        readonly added?: string;
    } | null;
    readonly open?: boolean;
    readonly opens?: string;
    /** Its tile under More of the League page. */
    readonly more?: { readonly order: number; readonly when: readonly string[] };
}
export type MoreRow = readonly [string, string, string, string, readonly string[], boolean];
export function moreRows(pages: readonly Described[]): MoreRow[];
export type EverythingRow = readonly [
    string,
    string,
    string,
    string,
    string,
    string,
    boolean,
    boolean,
];
export function everythingRows(pages: readonly Described[]): EverythingRow[];
export type MenuRow = readonly [string, string, string];
export type FooterRow = readonly [string, string];
export type SearchRow = readonly [string, string, string, string, string];
export type ReportRow = readonly [string, string];
export type RelatedRow = readonly [string, string, readonly string[]];
export function relatedRows(pages: readonly Described[]): RelatedRow[];
export function menuRows(pages: readonly Described[]): MenuRow[];
export function footerRows(pages: readonly Described[]): FooterRow[];
export function searchRows(pages: readonly Described[]): SearchRow[];
export function reportRows(pages: readonly Described[]): ReportRow[];
