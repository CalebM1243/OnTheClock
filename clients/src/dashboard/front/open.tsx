/** Puts the front page into `host`. A signed-in person, or one who gives a key, goes on to
 * the draft page, and the front page's styles go. */
import { RESET_CSS, TOKENS_CSS } from "../../site/tokens";
import { SITE_NAV_CSS } from "../../ui/SiteNav";
import { loadRemembered, saveRemembered } from "../remembered";
import { Front, FRONT_CSS } from "./FrontPage";
import { takeEarly } from "./early";
import { noteSignedIn, peekLeagueOf, peekOf } from "./stranger";
import { mountPage } from "../../site/Guard";
import { browserStore } from "../../site/browser-store";

/** Shown when the draft page can't be fetched: what happened, and a way to try again. */
function failed(): HTMLElement {
  const box = document.createElement("p");
  box.className = "otf-failed";
  box.setAttribute("role", "alert");
  box.append("Couldn't open the app. Your signal may be weak. ");
  const link = document.createElement("a");
  link.href = "";
  link.textContent = "Reload";
  link.addEventListener("click", (event) => {
    event.preventDefault();
    location.reload();
  });
  box.append(link);
  return box;
}

export function openFront(host: HTMLElement): void {
  const style = document.createElement("style");
  style.textContent = TOKENS_CSS + RESET_CSS + FRONT_CSS + SITE_NAV_CSS;
  document.head.append(style);
  // Fetch the draft page first and take the front page's styles away only when it is here,
  // so a refused download leaves a working page, not a bare one. One more try, then say so.
  const toApp = async (): Promise<void> => {
    const piece = await import("../boot-app").catch(() => import("../boot-app")).catch(() => null);
    if (piece === null) {
      host.prepend(failed());
      return;
    }
    style.remove();
    piece.bootApp(host);
  };
  // Read before the app takes the first drawing's place.
  const early = takeEarly(host);
  mountPage(
    <Front
      picture="front-panel.jpg"
      early={early}
      peek={peekOf(location.hash) || undefined}
      peekLeague={peekLeagueOf(location.hash) || undefined}
      onSignedIn={() => {
        noteSignedIn(browserStore(), true);
        void toApp();
      }}
      onKey={(token) => {
        saveRemembered(browserStore(), { ...loadRemembered(browserStore()), token });
        // Where Google's sign-in comes back to as well: their own team, not a draft's link.
        location.assign("league/");
      }}
    />,
    host,
  );
}
