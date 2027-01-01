import type { Plugin } from "vite";

export const FILE_COST: number;
export const OFTEN: number;
export const LENT: number;
type Shared = { size: number; users: bigint; has: bigint; uses: Set<Shared> };
export function gain(a: Shared, b: Shared, busy?: bigint): number;
export function plan(
    entries: string[],
    imports: (id: string) => string[],
    size: (id: string) => number,
    askedBy: (id: string) => string[],
    often?: (id: string) => boolean,
): string[][];
export function joinFilesPlugin(on?: boolean): Plugin;
