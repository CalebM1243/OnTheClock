/**
 * The league on screen's team pictures, by team number (issue #1454). The League page puts
 * them here and every team disc under it draws its own over its letters.
 */
import { createContext } from "preact";

/** Team number -> a checked picture address (`core/team-pictures.ts`). */
export const TeamPictures = createContext<ReadonlyMap<number, string>>(new Map());
