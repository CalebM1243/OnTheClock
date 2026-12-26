export const SCREENS: [number, number, number][];
export type SplashMode = "dark" | "light";
export const SPLASH_MODES: SplashMode[];
export function splashName(screen: [number, number, number], mode?: SplashMode): string;
export function withAppHead(html: string, path: string): string;
export function appHeadPlugin(): {
    name: string;
    transformIndexHtml: {
        order: "post";
        handler(html: string, context: { path: string }): string;
    };
};
