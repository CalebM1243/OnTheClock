import type { Plugin } from "vite";

export const FILE_COST: number;
export const OFTEN: number;
export const LENT: number;
export function gain(
    a: { size: number; users: bigint },
    b: { size: number; users: bigint },
    busy?: bigint,
): number;
export function plan(
    entries: string[],
    imports: (id: string) => string[],
    size: (id: string) => number,
    askedBy: (id: string) => string[],
    often?: (id: string) => boolean,
): string[][];
export function joinFilesPlugin(on?: boolean): Plugin;
