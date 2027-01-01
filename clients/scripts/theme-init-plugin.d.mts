import type { Plugin } from "vite";

export function themeInitScript(): string;
export function themeInitHash(script?: string): string;
export function withThemeInit(html: string): string;
export function themeInitPlugin(): Plugin;
