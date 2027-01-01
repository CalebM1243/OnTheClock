/**
 * "Send as a link" in Week recap (issue #2151): the server keeps a copy of this week's
 * recap that anyone with the address can read. It says so before it makes one.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { SharedLink } from "../core/api.gen";
import { ask, unanswered } from "../core/ask";
import type { LeagueFetch, Platform } from "../league/load";
import { loadChoice } from "../league/choice";
import { useAccountProbe } from "../site/account-probe";
import type { TextStore } from "../dashboard/remembered";

export const WARNING = "Anyone with the link can read it. It has your league's team names.";
export const NOT_MADE = "The link couldn't be made. Try again in a minute.";

export interface RecapLinkProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly week: number;
  readonly storage?: TextStore | undefined;
}

/** `w` only lets a chat's preview say which week. */
export const linkTo = (id: string, week: number): string =>
  `${location.origin}/app/recap/?id=${id}&w=${week}`;

async function make(
  props: RecapLinkProps,
  leagueName: string | null,
): Promise<{ readonly id: string } | { readonly said: string }> {
  const path = `/api/v1/${props.platform}/leagues/${encodeURIComponent(props.leagueId)}/recaps`;
  const got = await ask(
    props.fetch,
    props.serverUrl,
    props.token,
    path,
    { method: "POST", body: JSON.stringify({ week: props.week, leagueName }) },
    30_000,
    async (answer) => {
      const body = (await answer.json().catch(() => null)) as Partial<SharedLink> | null;
      if (answer.status === 200 && typeof body?.id === "string") return { id: body.id };
      const detail = (body as { detail?: unknown } | null)?.detail;
      // The server's own words for too many links.
      return { said: answer.status === 409 && typeof detail === "string" ? detail : NOT_MADE };
    },
  );
  return unanswered(got) ? { said: NOT_MADE } : got;
}

/** Nothing for a Yahoo league, or while the switch is off for this account. */
export function RecapLink(props: RecapLinkProps): JSX.Element | null {
  const on = useAccountProbe()?.recapLink === true;
  const [open, setOpen] = useState(false);
  if (!on || props.platform === "yahoo") return null;
  return (
    <>
      <button type="button" class="otl-refresh" aria-expanded={open} onClick={() => setOpen(!open)}>
        Send as a link
      </button>
      {open && <Making key={props.week} {...props} />}
    </>
  );
}

function Making(props: RecapLinkProps): JSX.Element {
  const choice = props.storage && loadChoice(props.storage);
  const name = choice?.leagueId === props.leagueId ? choice.name : undefined;
  const [named, setNamed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const start = (): void => {
    setBusy(true);
    setSaid("");
    void make(props, named && name ? name.slice(0, 60) : null).then((result) => {
      setBusy(false);
      if ("id" in result) {
        setMade(linkTo(result.id, props.week));
        setSaid("Link made.");
      } else setSaid(result.said);
    });
  };
  const copy = (link: string): void => {
    void navigator.clipboard?.writeText(link).then(
      () => setSaid("Copied the link."),
      () => setSaid("Your browser didn't allow copying."),
    );
  };
  return (
    <div class="otw-link">
      <p>{WARNING}</p>
      {made === null ? (
        <>
          {name !== undefined && (
            <label>
              <input type="checkbox" checked={named} onChange={() => setNamed(!named)} /> Show the
              league's name, {name}
            </label>
          )}
          <button type="button" class="otl-refresh" disabled={busy} onClick={start}>
            {busy ? "Making the link…" : "Make the link"}
          </button>
        </>
      ) : (
        <>
          <input type="text" readOnly value={made} aria-label="Link to this recap" />
          <button type="button" class="otl-refresh" onClick={() => copy(made)}>
            Copy the link
          </button>
          <p class="otl-note">
            It ends after 60 days. You can take it back on the{" "}
            <a href="/app/account/">Account page</a>.
          </p>
        </>
      )}
      <span role="status">{said}</span>
    </div>
  );
}
