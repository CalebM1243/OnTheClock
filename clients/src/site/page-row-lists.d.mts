export interface Described {
    readonly folder: string;
    readonly label: string;
    readonly report: string;
    readonly menu: { readonly section: string | null; readonly order: number } | null;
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
    readonly open?: boolean;
}
export type EverythingRow = readonly [string, string, string, string, string, string, boolean];
export function everythingRows(pages: readonly Described[]): EverythingRow[];
export type MenuRow = readonly [string, string, string];
export type FooterRow = readonly [string, string];
export type SearchRow = readonly [string, string, string, string, string];
export type ReportRow = readonly [string, string];
export function menuRows(pages: readonly Described[]): MenuRow[];
export function footerRows(pages: readonly Described[]): FooterRow[];
export function searchRows(pages: readonly Described[]): SearchRow[];
export function reportRows(pages: readonly Described[]): ReportRow[];
