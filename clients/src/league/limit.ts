/** A League page shown with only some of its pages (the sample league, /app/sample/): More
 * lists just those, and what there is no answer for is left out. Null everywhere else. */
import { createContext } from "preact";

export const OnlyPages = createContext<ReadonlySet<string> | null>(null);
