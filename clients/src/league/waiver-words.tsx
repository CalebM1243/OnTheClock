/** What the Waivers tab says that This week says too. This week loads without the tab
 * (later-tabs.tsx), so nothing it uses may come from ./Waivers. */
import type { WaiverAdvice } from "../core/api.gen";
import { siteName } from "./platform-link";

/** How long the page waits before asking again on its own: only in a news window,
 * once the server would read the news again; never more often than once a minute. */
export function autoRefreshMs(advice: WaiverAdvice): number | null {
  if (advice.newsWindow === null || advice.refreshSeconds === null) return null;
  return Math.max(60, advice.refreshSeconds) * 1000;
}

/** "Look again Sunday from 11 AM", in the reader's time zone. */
export function lookAgainText(at: string): string {
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  const day = when.toLocaleDateString("en-US", { weekday: "long" });
  const time = when.toLocaleTimeString("en-US", {
    hour: "numeric",
    ...(when.getMinutes() === 0 ? {} : { minute: "2-digit" }),
  });
  return `Look again ${day} from ${time}.`;
}

/** A league site locks a roster spot once that player's game starts: say so when it is why
 * there is no move. */
export function LockNote(props: {
  hold: WaiverAdvice["lockHold"];
  platform: "sleeper" | "espn" | "yahoo" | undefined;
}) {
  const site = siteName(props.platform ?? "espn");
  if (props.hold === "ir") {
    return (
      <p>
        A player in injured reserve has to come out before you can add anyone, and {site} has them
        locked because their game has started. Look again on Tuesday.
      </p>
    );
  }
  if (props.hold === "open") {
    return (
      <p>
        The players you would drop have games that have started, so {site} keeps them locked. You
        could drop one who can't score this week, on {site}.
      </p>
    );
  }
  if (props.hold === "drops") {
    return (
      <p>
        The players you would drop have games that have started, so {site} keeps them locked. Look
        again on Tuesday.
      </p>
    );
  }
  return null;
}
