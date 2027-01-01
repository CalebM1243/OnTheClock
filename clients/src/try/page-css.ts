/** Every style the try-a-draft page needs. The build puts it in the page's HTML. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { TRY_CSS } from "./styles";

export const PAGE_CSS = DASHBOARD_CSS + PLAYER_PIC_CSS + TRY_CSS;
