/** A League page shown with only some of its pages (the sample league, /app/sample/): More
 * lists just those, and a player's name opens nothing. Null everywhere else. */
import { createContext } from "preact";

export const OnlyPages = createContext<ReadonlySet<string> | null>(null);
