/** The Rivalries tab's own styles (the rows and cards come from the shared ones). */
import { GAME_CSS } from "./GameRows";

export const RIVALRIES_CSS = `${GAME_CSS}
/* Nobody picked yet: the two game lists sit side by side, not alone in the second column. */
@media (min-width: 900px) { [data-unpicked] > .otl-col { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr 1fr; gap: var(--ot-space-4); } [data-unpicked] > [aria-labelledby="otv-all-title"] { display: none; } }
.otv-pickteam { max-width: 360px; margin-bottom: var(--ot-space-4); }
`;
