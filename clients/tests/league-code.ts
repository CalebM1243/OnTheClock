/** The League page's own parts, here before a test draws it: as main.tsx waits for the one a
 * visit opens on. Use as `beforeAll(leagueCode)`. */
import { loadTabs } from "../src/league/later-tabs";
import { loadStartPage } from "../src/league/more-loader";

export async function leagueCode(): Promise<void> {
  await Promise.all([loadTabs(), loadStartPage()]);
}
