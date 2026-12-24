import type { Plugin } from "vite";

export function fontTags(path: string): string;
export function withFonts(html: string, path: string): string;
export function fontsPlugin(): Plugin;
