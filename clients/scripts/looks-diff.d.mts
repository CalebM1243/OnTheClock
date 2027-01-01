/** Types for looks-diff.mjs (a plain Node script, imported by the tests). */
export interface Picture {
    data: Uint8ClampedArray;
    width: number;
    height: number;
}
export interface Counted {
    changed: number;
    total: number;
}
export interface Shot extends Counted {
    name: string;
    device: string;
    scheme: string;
}
export function differences(
    before: Picture,
    after: Picture,
    limit: number,
): Counted & { width: number; height: number; mask: Uint8ClampedArray };
export function share(counted: Counted): number;
export function changedFirst<T extends Counted>(results: T[]): T[];
export function line(one: Shot): string;
