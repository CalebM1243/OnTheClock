/** The code of this page under More: its script, fetched when it is opened, and its styles,
 * which arrive with every other page's. What is said about it is in whatif.json. */
import { WHATIF_CSS } from "../whatif.styles";

export const css = WHATIF_CSS;
export const load = () => import("../WhatIfTab").then((code) => code.whatifTab);
