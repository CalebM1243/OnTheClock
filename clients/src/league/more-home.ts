/** What a page under More needs to send a person back to the first tab (more-loader.tsx
 * provides it; BeforeWeekOne.tsx reads it). */
import { createContext } from "preact";

import type { TabProps } from "./types";

export const MoreHome = createContext<Pick<TabProps, "onOpenTab" | "firstTab"> | null>(null);
