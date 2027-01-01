/** The website's "whom you'd get next" (ui/NextPicks.tsx): a name opens the player's page,
 * and the fold stays as the person left it for the rest of the draft on this device. */
import { TapName } from "../player/Tap";
import { browserStore } from "../site/browser-store";
import { nextPicks, type NameOf } from "../ui/NextPicks";

export { NEXT_PICKS_CSS } from "../ui/NextPicks";

const OPEN_KEY = "otc.next-picks.open";

const Name: NameOf = ({ player, position, children }) => (
  <TapName
    player={{
      playerId: player.playerId,
      name: player.name,
      position,
      team: player.nflTeam ?? null,
      facts: { tiles: [] },
    }}
  >
    {children}
  </TapName>
);

export const NextPicks = nextPicks(Name, {
  read: () => browserStore().getItem(OPEN_KEY),
  write: (draftId) => browserStore().setItem(OPEN_KEY, draftId),
});
