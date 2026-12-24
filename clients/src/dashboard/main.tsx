/** The dashboard page: glue between the browser and `App`. */
import { render } from "preact";

import { fetchTags } from "../core/tags";
import { loadSleeperLeague } from "../league/draft-state";
import { loadChoice, loadEspnLeagues, loadUserLeagues } from "../league/load";
import { PANEL_CSS } from "../ui/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { App, type Account } from "./app";
import { DRAFT_NIGHT_CSS } from "./draft-night";
import { DASHBOARD_CSS } from "./styles";

/** Who is signed in. The session is an HttpOnly cookie: this page never sees it. */
async function loadAccount(): Promise<Account> {
  const answer = await fetch("/auth/me", { credentials: "same-origin", cache: "no-store" });
  if (!answer.ok) throw new Error(`/auth/me answered ${answer.status}`);
  const body = (await answer.json()) as Record<string, unknown>;
  return {
    google: body.google === true,
    signedIn: body.signedIn === true,
    email: typeof body.email === "string" ? body.email : null,
  };
}

async function signOut(): Promise<void> {
  await fetch("/auth/signout", { method: "POST", credentials: "same-origin" });
}

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + DRAFT_NIGHT_CSS + PANEL_CSS + SITE_NAV_CSS;
  document.head.append(style);
  const choice = loadChoice(localStorage);
  render(
    <App
      serverUrl={location.origin}
      storage={localStorage}
      draftFromAddress={new URLSearchParams(location.search).get("draft")}
      pasteFromAddress={new URLSearchParams(location.search).get("paste")}
      leagueId={choice?.leagueId ?? null}
      leagueUser={choice?.username ?? null}
      readLeague={(leagueId, token, user) =>
        loadSleeperLeague(
          (url, init) => fetch(url, init),
          location.origin,
          token,
          leagueId,
          10_000,
          user ?? null,
        )
      }
      loadLeagues={(username, token) =>
        loadUserLeagues((url, init) => fetch(url, init), location.origin, token, username)
      }
      loadEspn={(token) => loadEspnLeagues((url, init) => fetch(url, init), location.origin, token)}
      loadAccount={loadAccount}
      signOut={signOut}
      loadTags={(token) =>
        fetchTags(
          (url, init) => fetch(url, { ...init, credentials: "same-origin", cache: "no-store" }),
          location.origin,
          token,
        )
      }
    />,
    host,
  );
}
