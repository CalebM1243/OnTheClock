/** Every style the handcuffs page needs. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { STATS_CSS } from "../stats/styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TAP_CSS } from "../player/Tap";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { HANDCUFFS_CSS } from "./styles";

export const PAGE_CSS =
  DASHBOARD_CSS +
  STATS_CSS +
  HANDCUFFS_CSS +
  NEXT_STEP_CSS +
  PLAYER_PIC_CSS +
  SITE_NAV_CSS +
  TAP_CSS;
