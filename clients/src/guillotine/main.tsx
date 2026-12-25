/** The guillotine calculator: the script takes over the drawn page. */
import { start } from "../site/drawn";
import { guarded } from "../site/Guard";
import { GuillotinePage } from "./GuillotinePage";

const host = document.getElementById("app");
if (host !== null) start(host, guarded(<GuillotinePage />));
