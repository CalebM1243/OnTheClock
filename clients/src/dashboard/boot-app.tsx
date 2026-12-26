/** The draft page itself: glue between the browser and `App`. It is loaded only for
 * someone who is not a stranger (see main.tsx), so a stranger never downloads the
 * live-draft code. */
import { TAP_CSS } from "../player/Tap";
import { fetchTags } from "../core/tags";
import { loadSleeperLeague } from "../league/draft-state";
import { loadChoice, loadEspnLeagues, loadUserLeagues } from "../league/load";
import { readDraftReadings } from "../site/draft-reading";
import { PicturesFrom } from "../ui/pics";
import { endSession } from "../site/sign-out";
import { PAGE_PANEL_CSS } from "./sideways.styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { App, type Account } from "./app";
import { browserFeed } from "./page-feed";
import { DraftLink, strangersDraft } from "./draft-link";
import { DRAFT_NIGHT_CSS } from "./draft-night";
import { noteSignedIn } from "./front/stranger";
import { DASHBOARD_CSS } from "./styles";
import { render } from "../site/mount";
import { watchedFetch } from "./watched-fetch";

/** Who is signed in. The session is an HttpOnly cookie: this page never sees it. */
async function loadAccount(): Promise<Account> {
  const answer = await fetch("/auth/me", { credentials: "same-origin", cache: "no-store" });
  if (!answer.ok) throw new Error(`/auth/me answered ${answer.status}`);
  const body = (await answer.json()) as Record<string, unknown>;
  noteSignedIn(localStorage, body.signedIn === true);
  return {
    google: body.google === true,
    signedIn: body.signedIn === true,
    email: typeof body.email === "string" ? body.email : null,
  };
}

async function signOut(): Promise<void> {
  await endSession();
  noteSignedIn(localStorage, false);
}

const loadReadings = (token: string) =>
  readDraftReadings((url, init) => fetch(url, init), location.origin, token);

export function bootApp(host: HTMLElement): void {
  // The page head names the front page's product; this page keeps the name it has always had.
  document.title = "Handcuff";
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + DRAFT_NIGHT_CSS + PAGE_PANEL_CSS + SITE_NAV_CSS + TAP_CSS;
  document.head.append(style);
  const choice = loadChoice(localStorage);
  const page = (
    <PicturesFrom platform="sleeper">
      <App
        serverUrl={location.origin}
        sleeperFeed={browserFeed((url, init) => fetch(url, init))}
        storage={localStorage}
        draftFromAddress={new URLSearchParams(location.search).get("draft")}
        pasteFromAddress={new URLSearchParams(location.search).get("paste")}
        leagueId={choice?.leagueId ?? null}
        leagueUser={choice?.username ?? null}
        readLeague={(leagueId, token, user, onFail) =>
          loadSleeperLeague(
            watchedFetch(onFail),
            location.origin,
            token,
            leagueId,
            10_000,
            user ?? null,
          )
        }
        loadReadings={loadReadings}
        loadLeagues={(username, token) =>
          loadUserLeagues((url, init) => fetch(url, init), location.origin, token, username)
        }
        loadEspn={(token) =>
          loadEspnLeagues((url, init) => fetch(url, init), location.origin, token)
        }
        loadDay={(league, token) =>
          import("../league/draft-day").then(({ loadDraftDay }) =>
            loadDraftDay({
              fetch: (url, init) => fetch(url, init),
              serverUrl: location.origin,
              token,
              storage: localStorage,
              now: Date.now,
              league,
            }),
          )
        }
        loadAccount={loadAccount}
        signOut={signOut}
        loadTags={(token) =>
          fetchTags(
            (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
            location.origin,
            token,
          )
        }
      />
    </PicturesFrom>
  );
  const address = new URL(location.href);
  const shared = strangersDraft(localStorage, address);
  if (shared !== null) history.replaceState(null, "", address);
  render(
    shared === null ? (
      page
    ) : (
      <DraftLink store={localStorage} draftId={shared}>
        {page}
      </DraftLink>
    ),
    host,
  );
}
