/** Types for checks.mjs (the Sleeper mock draft rehearsal's own checks). */
export const SLEEPER_LAG_LIMIT_SECONDS: number;
export const SOCKET_SHARE: number;
export const BLOCK_LIMIT_SECONDS: number;
export const UNNAMED_SHARE: number;
export interface Lot {
    readonly pickNo: number;
    readonly name: string;
    readonly seconds: number | null;
    readonly verdict: string;
    readonly unnamed?: boolean;
}
export interface Reads {
    readonly browser: { readonly picks: number };
    readonly server: { readonly picks: number };
}
export interface Sale {
    readonly pickNo: number;
    readonly amount: number | null;
}
export function socketProblems(
    announced: { readonly picks: number; readonly blocks: number },
    heard: { readonly hints: number; readonly blocks: number },
): string[];
export function feedProblems(reads: Reads, minutes: number, auction?: boolean): string[];
export function blockProblems(lots: readonly Lot[], limitSeconds?: number): string[];
export function priceProblems(truth: readonly Sale[], ours: readonly Sale[]): string[];
export function truthFromApi(raw: readonly unknown[]): {
    picks: { pickNo: number; name: string; position: string; slot: number }[];
    problems: string[];
};
