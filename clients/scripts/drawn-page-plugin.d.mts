import type { Plugin } from "vite";

import type { Drawing } from "../src/site/drawn";

export declare const DRAWN: Readonly<Record<string, string>>;
export declare const START: string;
export declare const END: string;
export declare function withDrawing(html: string, drawing: Drawing): string;
export declare function drawing(path: string): Promise<Drawing>;
export declare function drawnPagePlugin(): Plugin;
