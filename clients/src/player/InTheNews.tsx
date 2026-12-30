/** "In the news" in the player view (#3107): the newest three headlines that name him, up to
 * ten on request. Asked for only once this part comes near the screen; when nothing is
 * written about him, or it can't be read, there is no part at all. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { HeadlineOut } from "../core/api.gen";
import { loadHeadlines } from "../today/headlines";
import { FoundBy, Headline, HEADLINE_CSS } from "../ui/Headline";
import type { HurtPlace } from "./InjuryHistory";

const FIRST = 3;
const MOST = 10;
const DAYS = 14;

// Here, not with the sheet's styles: it comes with this script.
const CSS = `${HEADLINE_CSS}
.otv .otv-news ul { margin: 0; padding: 0; list-style: none; }
.otv-news li { padding: var(--ot-space-1) 0 var(--ot-space-2); border-top: 1px solid var(--ot-line); }
.otv-news li:first-child { border-top: 0; }
`;

/** True once `part` has come near the screen; at once where the browser can't watch. */
function useNear(part: { readonly current: Element | null }): boolean {
  const [near, setNear] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (near || part.current === null) return undefined;
    const watch = new IntersectionObserver(
      (entries) => entries.some((entry) => entry.isIntersecting) && setNear(true),
      { rootMargin: "300px" },
    );
    watch.observe(part.current);
    return () => watch.disconnect();
  }, [near]);
  return near;
}

function List(props: { readonly headlines: readonly HeadlineOut[] }): JSX.Element {
  const [all, setAll] = useState(false);
  const { headlines } = props;
  const now = Date.now();
  return (
    <section class="otv-news" aria-labelledby="otv-news">
      <style>{CSS}</style>
      <h3 id="otv-news">In the news</h3>
      <ul>
        {headlines.slice(0, all ? MOST : FIRST).map((headline) => (
          <li key={headline.url}>
            <Headline headline={headline} now={now} />
          </li>
        ))}
      </ul>
      {!all && headlines.length > FIRST && (
        <button type="button" class="ot-head-more" onClick={() => setAll(true)}>
          Show more
        </button>
      )}
      <p>
        <FoundBy />
      </p>
    </section>
  );
}

export function InTheNews(props: {
  readonly at: HurtPlace;
  readonly playerId: string;
}): JSX.Element | null {
  const { at, playerId } = props;
  const part = useRef<HTMLDivElement>(null);
  const near = useNear(part);
  const [headlines, setHeadlines] = useState<readonly HeadlineOut[] | null>(null);
  useEffect(() => {
    if (!near) return undefined;
    let live = true;
    // Without a league the ids are Sleeper's.
    const platform = at.leagueId !== "" && at.platform === "espn" ? "espn" : "sleeper";
    void loadHeadlines(at.fetch, at.serverUrl, at.token, {
      players: [playerId],
      platform,
      days: DAYS,
    }).then((got) => {
      if (live && got !== null && got !== "off") setHeadlines(got.headlines);
    });
    return () => {
      live = false;
    };
  }, [near]);
  if (headlines === null) return near ? null : <div ref={part} />;
  return headlines.length === 0 ? null : <List headlines={headlines} />;
}
