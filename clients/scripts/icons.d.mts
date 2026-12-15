/** Types for icons.mjs (a plain Node script, imported by the tests). */
export const ICON_SIZES: number[];
export const AMBER: [number, number, number];
export const DARK: [number, number, number];
export function paddingFor(size: number): number;
export function drawIcon(size: number): Buffer;
export function iconPng(size: number): Buffer;
