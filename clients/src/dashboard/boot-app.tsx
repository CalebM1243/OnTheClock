/** The draft page itself: glue between the browser and `App`. It is loaded only for
 * someone who is not a stranger (see main.tsx), so a stranger never downloads the
 * live-draft code. */
import { fetchEarly } from "../core/early";
import { TAP_CSS } from "../player/Tap";
import { fetchPlacedTags } from "../core/list-order";
import { loadSleeperLeague } from "../league/draft-state";
import { loadChoice, loadUserLeagues } from "../league/load";
import { loadListedEspn } from "../league/espn-listed";
import { readDraftReadings } from "../site/draft-reading";
import { PicturesFrom } from "../ui/pics";
import { endSession } from "../site/sign-out";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { App, type Account } from "./app";
import { DraftLink, strangersDraft } from "./draft-link";
import { browserFeed } from "./page-feed";
import { DRAFT_NIGHT_CSS } from "./draft-night";
import { loadLive } from "./live-later";
import { noteSignedIn } from "./front/stranger";
import { noteExtension } from "../site/signed-in-note";
import { markFor } from "../site/account-probe";
import { PLAYER_PIC_CSS } from "../ui/player-pic.styles";
import { DASHBOARD_CSS } from "./styles";
import { mountPage } from "../site/Guard";
import { watchedFetch } from "./watched-fetch";
import { browserStore } from "../site/browser-store";
import type { LoadYahoo } from "./yahoo-night";

/** Who is signed in. The session is an HttpOnly cookie: this page never sees it. */
async function loadAccount(): Promise<Account> {
  const answer = await fetchEarly("/auth/me", { credentials: "same-origin", cache: "no-store" });
  if (!answer.ok) throw new Error(`/auth/me answered ${answer.status}`);
  const body = (await answer.json()) as Record<string, unknown>;
  const signedIn = body.signedIn === true;
  noteSignedIn(browserStore(), signedIn, signedIn ? markFor(body.email) : null);
  noteExtension(browserStore(), body.extension === true);
  return {
    google: body.google === true,
    signedIn: body.signedIn === true,
    email: typeof body.email === "string" ? body.email : null,
  };
}

async function signOut(): Promise<void> {
  await endSession();
  noteSignedIn(browserStore(), false);
}

const loadReadings = (token: string, league?: string) =>
  readDraftReadings((url, init) => fetch(url, init), location.origin, token, league);

/** The page's own styles, with a place between them for the panel's, which come with it. */
function addStyles(): void {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + DRAFT_NIGHT_CSS + PLAYER_PIC_CSS;
  const panel = document.createElement("style");
  panel.dataset.later = "panel";
  const last = document.createElement("style");
  last.textContent = SITE_NAV_CSS + TAP_CSS;
  document.head.append(style, panel, last);
}

const loadYahoo: LoadYahoo = (leagueId, name, token) =>
  import("./yahoo-night").then(({ readYahooNight }) =>
    readYahooNight(
      {
        fetch: (url, init) => fetch(url, init),
        serverUrl: location.origin,
        token,
        storage: browserStore(),
        now: Date.now,
      },
      leagueId,
      name,
    ),
  );

/** A draft reminder tapped for an ESPN league names it after the `#`. */
const followTap = (): Promise<void> =>
  import("./draft-tap")
    .then(({ followDraftTap }) =>
      followDraftTap(window, browserStore(), (url, init) => fetch(url, init)),
    )
    .catch(() => undefined);

export function bootApp(host: HTMLElement): void {
  // Tapped with the page already open: only the `#` changes, so the page starts over.
  addEventListener("hashchange", () => {
    if (location.hash.startsWith("#draft/")) void followTap().then(() => location.reload());
  });
  if (location.hash.startsWith("#draft/")) void followTap().then(() => openApp(host));
  else openApp(host);
}

function openApp(host: HTMLElement): void {
  // The page head names the front page's product; this page keeps the name it has always had.
  document.title = "Handcuff";
  addStyles();
  const choice = loadChoice(browserStore());
  const page = (
    <PicturesFrom platform="sleeper">
      <App
        serverUrl={location.origin}
        sleeperFeed={browserFeed((url, init) => fetch(url, init))}
        storage={browserStore()}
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
          loadListedEspn((url, init) => fetch(url, init), location.origin, token)
        }
        loadDay={(league, token) =>
          import("../league/draft-day").then(({ loadDraftDay }) =>
            loadDraftDay({
              fetch: (url, init) => fetch(url, init),
              serverUrl: location.origin,
              token,
              storage: browserStore(),
              now: Date.now,
              league,
            }),
          )
        }
        loadYahoo={loadYahoo}
        sinceFetch={(url, init) => fetch(url, init)}
        loadAccount={loadAccount}
        signOut={signOut}
        loadTags={(token) =>
          fetchPlacedTags(
            (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
            location.origin,
            token,
          )
        }
      />
    </PicturesFrom>
  );
  const address = new URL(location.href);
  const shared = strangersDraft(browserStore(), address);
  if (shared !== null) history.replaceState(null, "", address);
  const mount = (): void =>
    mountPage(
      shared === null ? (
        page
      ) : (
        <DraftLink store={browserStore()} draftId={shared}>
          {page}
        </DraftLink>
      ),
      host,
    );
  // A lost script is asked for again, and said, by the panel's own place.
  const panelHere = loadLive().then(
    () => undefined,
    () => undefined,
  );
  // A page opened on a draft opens with its panel; the first screen stands until then.
  if (/[?&]draft=./.test(location.search)) void panelHere.then(mount);
  else mount();
}
