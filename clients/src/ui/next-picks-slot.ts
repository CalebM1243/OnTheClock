/** Where the best-pick card says whom the person would probably get next. The website
 * and a draft room's panel each fill it with their own (ui/NextPicks.tsx). */
import { createContext, type ComponentType } from "preact";

import type { NextView } from "../core/next-picks";

export const NextPicksSlot = createContext<ComponentType<{ readonly next: NextView }> | null>(null);
