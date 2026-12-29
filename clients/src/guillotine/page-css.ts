/** Every style the guillotine calculator needs: the dashboard's, the menu's, its own. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { NEXT_STEP_CSS } from "../site/NextStep";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { GUILLOTINE_CSS } from "./styles";

export const PAGE_CSS = DASHBOARD_CSS + NEXT_STEP_CSS + SITE_NAV_CSS + GUILLOTINE_CSS;
