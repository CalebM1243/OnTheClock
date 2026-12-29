/** Every style the strategies page needs: the dashboard's for the key form, the stats
 * page's for the cards and charts, then this page's own. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { STRATEGIES_CSS } from "./styles";

export const PAGE_CSS = DASHBOARD_CSS + STATS_CSS + STRATEGIES_CSS + NEXT_STEP_CSS + SITE_NAV_CSS;
