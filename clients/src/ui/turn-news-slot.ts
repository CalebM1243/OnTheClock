/** Where the Draft page puts the day's headlines about the players being chosen between
 * (#3267), on the card's top row. The website fills it; a draft room's own panel leaves
 * it empty. */
import { createContext, type JSX } from "preact";

import type { AdviceView } from "../core/view";

export type TurnNewsSlotValue = (advice: AdviceView, mine: boolean) => JSX.Element;

export const TurnNewsSlot = createContext<TurnNewsSlotValue | null>(null);
