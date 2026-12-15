/** Types for png.mjs (a plain Node script, imported by the tests). */
export function encodePng(width: number, height: number, rgba: Uint8Array): Buffer;
export function readPng(bytes: Buffer): {
    width: number;
    height: number;
    bits: number;
    color: number;
    rgba: Buffer | null;
};
