/** Types for icons.mjs (a plain Node script, imported by the tests). */
import type { SplashMode } from "./app-head-plugin.mjs";

export const ICON_SIZES: number[];
export const AMBER: [number, number, number];
export const CREAM: [number, number, number];
export const DARK: [number, number, number];
export function paddingFor(size: number): number;
export function drawIcon(size: number): Buffer;
export function iconPng(size: number): Buffer;
export declare const APP_ICON_SIZES: number[];
export declare function appIconPng(size: number, share?: number): Buffer;
export const PAGE: [number, number, number];
export const LIGHT_PAGE: [number, number, number];
export const LIGHT_STARTER: [number, number, number];
export const LIGHT_BACKUP: [number, number, number];
export const MASKABLE_SIZE: number;
export const BADGE_SIZE: number;
export function maskableIconPng(): Buffer;
export function badgePng(): Buffer;
export function splashPng(screen: [number, number, number], mode?: SplashMode): Buffer;
