import type { Plugin } from "vite";

export declare const HEAD_MARK: string;
export declare const FOOT_MARK: string;
export interface Chrome {
    readonly head: string;
    readonly foot: string;
    readonly css: string;
}
export declare function chromeDrawing(name: string): Promise<Chrome>;
export declare function withChrome(html: string, name: string, chrome: Chrome): string;
export declare function siteChromePlugin(): Plugin;
