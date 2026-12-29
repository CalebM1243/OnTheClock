import type { Plugin } from "vite";

export const TITLE_LETTERS: string;
export function fontTags(path: string): string;
export function fontPreload(path: string): string;
export function withFonts(html: string, path: string): string;
export function fontsPlugin(): Plugin;
