/** Types for checks.mjs (the nightly ESPN mock draft test's checks). */
export const LAG_LIMIT_SECONDS: number;
export interface BoardPick {
    readonly pickNo: number;
    readonly name: string;
    readonly position?: string | null;
}
export interface Turn {
    readonly pickNo: number;
    readonly said: string;
    readonly best: string | null;
}
export function sameName(name: string): string;
export function namesMatch(espnName: string, ourName: string, ourPosition?: string | null): boolean;
export function compareBoards(
    espn: readonly BoardPick[],
    ours: readonly BoardPick[],
    limit?: number,
    platform?: string,
): string[];
export function lagReport(
    espnSeen: ReadonlyMap<number, number>,
    oursSeen: ReadonlyMap<number, number>,
    endMs: number,
    limitSeconds?: number,
    platform?: string,
): { problems: string[]; worstSeconds: number; medianSeconds: number };
export function turnProblems(turns: readonly Turn[], expected: number): string[];
export function rosterProblems(espnRoster: readonly string[], ours: readonly BoardPick[]): string[];
export function scrub(text: string, secrets?: readonly (string | undefined)[]): string;
export function verdict(found: { skipped?: string | null; problems: readonly string[] }): {
    result: "ok" | "failed" | "skipped";
    problems: string[];
    summary: string;
};
export interface LobbyRoom {
    readonly name: string;
    readonly draftType: string;
    readonly leagueType: string;
    readonly time?: string;
    readonly members: string;
    readonly link: string;
}
export function roomsToTry<T extends LobbyRoom>(rooms: readonly T[]): T[];
export function signedOut(rooms: readonly LobbyRoom[]): boolean;
export function clockWording(said: string): string;
export function secretForms(secret: string | undefined): string[];
