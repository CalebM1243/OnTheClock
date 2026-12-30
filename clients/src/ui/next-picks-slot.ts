/** Where the best-pick card says whom the person would probably get next. The website's
 * draft page fills it; a draft room's own panel leaves it empty. */
import { createContext, type ComponentType } from "preact";

import type { NextView } from "../core/next-picks";

export const NextPicksSlot = createContext<ComponentType<{ readonly next: NextView }> | null>(null);
