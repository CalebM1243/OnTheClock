/**
 * What each page shows before its own code has arrived: its real header, title and line, over
 * the grey shapes of what is coming. The build (scripts/first-screen-plugin.mjs) draws these
 * into every page's HTML once, so on a slow phone the page is there with the first answer
 * from the server, and its links already work. The app replaces it when it starts, with the
 * same header in the same place (tests/e2e/first-screen.e2e.mjs compares the two).
 *
 * Built only from the shared pieces the pages use, so a change to the header or the menu
 * shows here by itself. A page's own title and line are repeated here: the e2e finds a
 * difference. Nothing here may depend on the visitor: the same HTML goes to everyone.
 */
import type { ComponentChildren, JSX } from "preact";

import { Front, FRONT_CSS } from "../dashboard/front/FrontPage";
import { ACCOUNT_CSS } from "../account/styles";
import { VIEWS as BOARD_VIEWS } from "../board/BoardApp";
import { BOARD_CSS } from "../board/styles";
import { LOBBY_CSS } from "../dashboard/lobby.styles";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { VIEWS as DYNASTY_VIEWS } from "../dynasty/views";
import { OFF_SEASON } from "../league/off-season";
import { AFTER_TAB_LABELS, MAIN_TAB_LABELS } from "../league/tab-labels";
import { LEAGUE_CSS } from "../league/styles";
import { PRACTICE_CSS } from "../practice/styles";
import { PROBLEM_CSS } from "../problem/styles";
import { RECAP_CSS } from "../recap/styles";
import { LeagueLineSpace } from "./LeagueLine";
import { TOUCHDOWNS_CSS } from "../touchdowns/styles";
import { TouchdownsIntro } from "../touchdowns/Intro";
import { sectionOf, SiteBar, type SitePage } from "../ui/SiteNav";
import { SITE_CSS } from "./base";
import { FindPlayer } from "./FindPlayer";
import { Icon } from "./Icon";
import { PageHeader, saidAbove } from "./PageHeader";
import { PageTitle } from "./PageTitle";
import { gateTitle, headerOf, type GatedPage } from "./SignInGate";
import { Skeleton } from "./Skeleton";

export interface FirstScreen {
  readonly view: JSX.Element;
  /** The styles it is drawn with; the build keeps only the rules it uses. */
  readonly css: string;
}

/** The height of the waiting sentence, which the app writes there: the shapes under it are then
 * in their place from the start. */
const SENTENCE = (
  <p class="otc-first-say" aria-hidden="true">
    {"\u00a0"}
  </p>
);

/** The shapes, where the app's own will be (league/Loading.tsx). */
function Shapes({ shape = "both" }: { readonly shape?: Shape | undefined }): JSX.Element {
  return <Skeleton shape={shape}>{SENTENCE}</Skeleton>;
}
type Shape = "card" | "rows" | "both" | "tab";

/** The place of "Your league" (site/LeagueBar.tsx). */
function LeagueLine({ chip = false }: { readonly chip?: boolean }): JSX.Element {
  return (
    <section class={`ots-league ${chip ? "ots-leaguechip " : ""}otc-first-line`} aria-hidden="true">
      <div class="ots-league-line">
        <span class="ots-skel-bar" />
      </div>
    </section>
  );
}

const STREAMERS_LINE = "Four weeks at once, so you can pick up one that is good now and next week.";

/** A page's own views, as it opens: the first one chosen. */
function ViewRow(props: {
  readonly class: string;
  readonly labels: readonly string[];
}): JSX.Element {
  return (
    <div class={props.class} inert>
      {props.labels.map((label, i) => (
        <button key={label} type="button" aria-pressed={i === 0}>
          {label}
        </button>
      ))}
    </div>
  );
}

/** With the bar at the bottom of a phone, so it is there from the start too. */
function Frame(props: {
  readonly page: SitePage | null;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <div class="ots-frame">
      {props.children}
      <SiteBar page={props.page} />
    </div>
  );
}

/** The League page. Its title is the open tab's name, which the page's first script reads
 * from the address or the browser's history (`data-tab`, theme-init.js): all are drawn and
 * the styles show the one. A page under More, and the league's own name, are shapes. On an
 * upright phone the title isn't drawn: the marked tab says it. Someone in several leagues
 * (`data-several`) sees the way back to them, or their page itself. */
function LeagueFirst(): JSX.Element {
  return (
    <Frame page="league">
      <PageHeader page="league" heading={null} />
      <div class="otl-bar otc-first-league">
        <span class="ot-btn otl-back otc-first-all" aria-hidden="true">
          <Icon name="chevron-left" />
          All leagues
        </span>
        <div class="otl-bar-line">
          <div class="otl-bar-text">
            {[
              ...MAIN_TAB_LABELS,
              ["leagues", "Your leagues"] as const,
              ["over", OFF_SEASON] as const,
            ].map(([id, label]) => (
              <div key={id} class="otc-first-title" data-for={id}>
                <PageTitle>{label}</PageTitle>
              </div>
            ))}
            <span class="ots-skel-bar otc-first-other" />
            <span class="ots-skel-bar" />
          </div>
        </div>
      </div>
      <div class="ot-tabbar otl-tabs" aria-hidden="true">
        {[["over", OFF_SEASON] as const, ...AFTER_TAB_LABELS].map(([id, label]) => (
          <button key={`after-${id}`} type="button" disabled data-after={id}>
            {label}
          </button>
        ))}
        {MAIN_TAB_LABELS.map(([id, label]) => (
          <button key={id} type="button" disabled data-in={id === "more" ? undefined : ""}>
            {label}
          </button>
        ))}
      </div>
      <div class="ots-loading otc-first-tab">
        <Shapes shape="tab" />
      </div>
      <div class="ots-loading otc-first-list">
        <Shapes shape="rows" />
      </div>
    </Frame>
  );
}

/** "Find a player", on the pages of Players. */
const underOf = (page: SitePage | null): JSX.Element | undefined =>
  sectionOf(page)?.label === "Players" ? <FindPlayer /> : undefined;

/** Header, title and shapes: the pages whose top is the same for everyone. */
function plain(
  page: SitePage | null,
  title: string | null,
  line?: string,
  shape: Shape = "both",
  above?: JSX.Element,
  back = false,
): FirstScreen {
  return {
    view: (
      <Frame page={page}>
        <PageHeader
          page={page}
          under={underOf(page)}
          heading={back ? title : null}
          back={back}
          {...(line === undefined ? {} : { line })}
        />
        {!back && title !== null && (
          <PageTitle line={line} said={saidAbove(page, title)}>
            {title}
          </PageTitle>
        )}
        {above}
        <Shapes shape={shape} />
      </Frame>
    ),
    css: SITE_CSS,
  };
}

/** The pages that hand their title to the header, which puts it above the group's links. */
function titled(
  page: SitePage | null,
  title: string,
  line: string | undefined,
  more: {
    readonly hide?: readonly SitePage[];
    readonly shape?: Shape;
    readonly above?: JSX.Element;
    readonly back?: boolean;
    /** In place of the shapes. */
    readonly body?: JSX.Element;
  } = {},
): FirstScreen {
  return {
    view: (
      <Frame page={page}>
        <PageHeader
          page={page}
          heading={title}
          back={more.back === true}
          hide={more.hide ?? []}
          {...(line === undefined ? {} : { line })}
        />
        {more.above}
        {more.body ?? <Shapes shape={more.shape} />}
      </Frame>
    ),
    css: SITE_CSS,
  };
}

/** Practice: the league's line, then the form. */
function PracticeForm(): JSX.Element {
  return (
    <div class="otp-setup-wrap">
      <LeagueLine />
      <div class="otd-setup otp-setup">
        <div class="ots-card otp-go">
          <h2>{"\u00a0"}</h2>
          <p>{"\u00a0"}</p>
          <Shapes shape="card" />
        </div>
      </div>
    </div>
  );
}

/** A page that asks for a sign-in: someone new here sees the top of the sign-in screen, never
 * a page that then vanishes (#1304); a browser with something saved sees the page's own. */
function gated(page: GatedPage, screen: FirstScreen): FirstScreen {
  return {
    view: (
      <>
        <div class="otc-first-new">
          <Frame page={headerOf(page)}>
            <PageHeader page={headerOf(page)} heading={null} />
            <PageTitle said={saidAbove(headerOf(page), gateTitle(page))}>
              {gateTitle(page)}
            </PageTitle>
            <Skeleton shape="card" />
          </Frame>
        </div>
        <div class="otc-first-known">{screen.view}</div>
      </>
    ),
    css: screen.css,
  };
}

/** `/app/` opens two ways: the front page for someone new, the draft page for the rest. The
 * page's first script (theme-init.js) marks a browser that has something saved. */
const HOME: FirstScreen = {
  view: (
    <>
      <div class="otc-first-new">
        <Front picture="front-panel.jpg" onSignedIn={() => undefined} onKey={() => undefined} />
      </div>
      <div class="otc-first-known">
        <Frame page="panel">
          <PageHeader page="panel" heading="Draft" />
          <div class="otd-setup otd-lobby">
            <p>Follow a draft from this device: who to take, and who will still be there.</p>
            <Skeleton shape="card" />
          </div>
        </Frame>
      </div>
    </>
  ),
  css: DASHBOARD_CSS + LOBBY_CSS + FRONT_CSS,
};

/** By the page's place in the built folder. A page left out opens with the plain words. */
export const FIRST_SCREENS: Readonly<Record<string, FirstScreen>> = {
  "/index.html": HOME,
  "/league/index.html": gated("league", {
    view: <LeagueFirst />,
    css: SITE_CSS + LEAGUE_CSS,
  }),
  "/board/index.html": gated("board", {
    ...titled("board", "Board", undefined, {
      shape: "rows",
      above: (
        <div class="otb-top">
          <ViewRow class="otl-platforms otb-views" labels={BOARD_VIEWS.map((v) => v.label)} />
          <LeagueLine />
        </div>
      ),
    }),
    css: SITE_CSS + BOARD_CSS,
  }),
  "/rookies/index.html": gated(
    "rookies",
    plain(
      "rookies",
      "Rookies",
      "Where this year's rookies stand, and where they go.",
      "rows",
      <LeagueLine />,
    ),
  ),
  "/new/index.html": titled(null, "What's new", "What changed that you might notice.", {
    shape: "rows",
  }),
  "/all/index.html": titled(null, "Everything", "Every page, by what you want to know.", {
    shape: "rows",
  }),
  "/draft-class/index.html": titled(null, "Draft class", "Combine numbers and draft places.", {
    shape: "rows",
  }),
  "/player-stats/index.html": gated(
    "player-stats",
    plain(
      "player-stats",
      "Player stats",
      "Every player's numbers, for any season since 1999.",
      "rows",
    ),
  ),
  "/this-or-that/index.html": titled(
    null,
    "This or that",
    "Tap the player you'd rather have. Your list makes itself.",
    { shape: "card" },
  ),
  "/cheatsheet/index.html": titled("cheatsheet", "Cheat sheet", undefined),
  "/season-values/index.html": titled(
    "season-values",
    "Steals and busts",
    "Who gave more or less than his usual pick.",
    { shape: "rows" },
  ),
  "/season/index.html": gated("season", titled(null, "Your season", undefined, { shape: "card" })),
  "/yearbook/index.html": gated(
    "yearbook",
    titled(null, "Yearbook", undefined, { shape: "card", back: true }),
  ),
  "/milestones/index.html": titled(
    null,
    "Milestones",
    "Who is close to a round number, or to passing their own best season.",
    { shape: "rows" },
  ),
  "/record/index.html": gated(
    "record",
    titled(null, "Lineup record", "Every swap we advised, and how it came out.", {
      shape: "rows",
      back: true,
    }),
  ),
  "/practice/index.html": {
    ...titled("practice", "Practice", "Draft against teams that pick the way real people do.", {
      body: <PracticeForm />,
    }),
    css: DASHBOARD_CSS + PRACTICE_CSS,
  },
  "/today/index.html": gated(
    "today",
    plain("today", "Player news", "What changed, your players first.", "rows"),
  ),
  "/depth-watch/index.html": gated(
    "depth",
    plain(null, "Depth chart watch", "Who moved up or down.", "rows"),
  ),
  "/moves/index.html": gated(
    "moves",
    plain(null, "Who went where", "Since we started looking.", "rows"),
  ),
  "/touchdowns/index.html": gated("touchdowns", {
    ...plain(
      null,
      "Touchdown luck",
      "Scored against chances.",
      "rows",
      <>
        <LeagueLineSpace />
        <div inert>
          <TouchdownsIntro group="all" weeks="season" />
        </div>
      </>,
      true,
    ),
    css: SITE_CSS + TOUCHDOWNS_CSS,
  }),
  "/streamers/index.html": {
    ...titled(null, "Defenses and kickers", STREAMERS_LINE, {
      back: true,
      body: (
        <>
          <LeagueLineSpace />
          <div class="ots-page">
            <ViewRow class="ot-seg" labels={["Defenses", "Kickers"]} />
            <Shapes shape="card" />
          </div>
        </>
      ),
    }),
    css: SITE_CSS + LEAGUE_CSS,
  },
  "/hindsight/index.html": gated(
    "rewind",
    titled(
      "rewind",
      "Your best possible draft",
      "The team you could have had from your picks, if you had known.",
      { shape: "card", back: true },
    ),
  ),
  "/start/index.html": gated("start", plain(null, "Who to start", "No league needed.", "card")),
  "/keepers/index.html": plain(
    "keepers",
    "Keepers",
    "For leagues where you keep players from last season.",
    "both",
    <LeagueLine />,
  ),
  "/picks/index.html": gated(
    "picks",
    plain(
      null,
      "Pick the winners",
      "Pick every NFL game. A pick can change until kickoff.",
      "rows",
    ),
  ),
  "/trade-check/index.html": plain(
    null,
    "Trade check",
    "No league needed: name the players and see who gets more.",
    "card",
    <LeagueLine />,
  ),
  "/steady/index.html": plain(
    null,
    "Steady or up and down",
    "How often each player has given a good week so far.",
    "rows",
  ),
  "/trade-chart/index.html": plain(
    null,
    "Trade values",
    "One number for every player, and who gets more in a trade.",
    "card",
    <LeagueLine />,
  ),
  "/scouting/index.html": gated(
    "scouting",
    plain(
      "scouting",
      "Scouting",
      "How the people in your league draft, and who they may take first.",
      "card",
      <LeagueLine />,
    ),
  ),
  "/survivor/index.html": gated(
    "survivor",
    plain("survivor", "Survivor pool", "Use each club once: where the good weeks are.", "rows"),
  ),
  "/seasons/index.html": gated(
    "seasons",
    plain(null, "Best seasons", "The best fantasy seasons of every year since 1999.", "rows"),
  ),
  "/rounds/index.html": gated(
    "rounds",
    plain(null, "What each round gives", "How often a pick paid off, round by round.", "rows"),
  ),
  "/away/index.html": gated(
    "away",
    plain(null, "Can't make your draft", "Your list to type in before the draft.", "card"),
  ),
  "/monday/index.html": gated(
    "monday",
    plain(
      null,
      "Monday mock",
      "Your league, drafted once a week with the newest rankings.",
      "card",
    ),
  ),
  "/ages/index.html": gated(
    "ages",
    plain(null, "How old the best are", "The ages of the best players since 1999.", "rows"),
  ),
  "/who-is-it/index.html": gated(
    "who-is-it",
    // No "?": the small cut of the headline font has no such letter.
    plain(null, "Who is it", "One great fantasy player a day. Six guesses.", "card"),
  ),
  "/past-year/index.html": gated(
    "past-year",
    plain(null, "Draft a past year", "Draft an old season, then see how your team did.", "card"),
  ),
  "/leaders/index.html": gated(
    "leaders",
    plain(
      "leaders",
      "Best of the week",
      "The best team anyone could have started, and the leaders.",
      "card",
      <LeagueLine chip />,
      true,
    ),
  ),
  "/corrections/index.html": gated(
    "corrections",
    plain(
      "corrections",
      "Score corrections",
      "What the NFL changed after a week was over.",
      "card",
      undefined,
      true,
    ),
  ),
  "/career/index.html": gated(
    "career",
    plain("career", "Your career", "Your leagues, season by season.", "card"),
  ),
  "/schedule/index.html": gated(
    "schedule",
    plain(
      "schedule",
      "Schedule",
      "Every club's opponents, byes and weeks 15 to 17.",
      "card",
      <LeagueLine chip />,
      true,
    ),
  ),
  "/teams/index.html": gated(
    "teams",
    plain(
      "teams",
      "Depth charts",
      "This week's games. Tap a team for who is hurt and next up.",
      "rows",
      <LeagueLine chip />,
      true,
    ),
  ),
  "/scoring/index.html": gated(
    "scoring",
    plain(
      "scoring",
      "Your scoring",
      "Who is worth more or less in your league than usual.",
      "card",
      <LeagueLine chip />,
      true,
    ),
  ),
  "/standings/index.html": gated(
    "standings",
    plain(
      "standings",
      "Standings",
      "The NFL's eight divisions.",
      "card",
      <LeagueLineSpace />,
      true,
    ),
  ),
  "/stats/index.html": titled(
    "stats",
    "How it did",
    "What the advice would have done in past drafts, and how that was measured.",
    { hide: ["rewind"] },
  ),
  // Not the strategies, handcuffs, guillotine and team names pages: the build draws those whole
  // (scripts/drawn-page-plugin.mjs).
  "/sunday-plan/index.html": gated(
    "sunday",
    plain("league", "Your Sunday", "Which game to turn on, over all your leagues.", "rows"),
  ),
  "/rewind/index.html": gated(
    "rewind",
    plain(
      "rewind",
      "Your past draft",
      "Replay one of your drafts with Handcuff picking for you.",
      "card",
    ),
  ),
  "/nfl-playoffs/index.html": gated(
    "nfl-playoffs",
    plain("nfl-playoffs", "Playoffs", "Every round, its scores and its best players.", "rows"),
  ),
  "/playoff-pool/index.html": gated(
    "playoff-pool",
    plain(
      "playoff-pool",
      "Playoff pool",
      "Who will score most over the whole NFL playoffs.",
      "rows",
    ),
  ),
  "/draft-order/index.html": plain(
    "draft-order",
    "Draft order",
    "Draw your league's order in front of everyone.",
    "card",
  ),
  "/outlook/index.html": gated(
    "outlook",
    plain(
      null,
      "Game weather",
      "Rain, temperature and the points each club is expected to score.",
      "rows",
      <LeagueLineSpace />,
      true,
    ),
  ),
  "/injuries/index.html": gated(
    "injuries",
    plain("injuries", "Practice report", "Who practiced on which day, and who plays.", "rows"),
  ),
  "/preseason/index.html": gated(
    "preseason",
    plain(null, "Preseason", "Who played with the starters, and who got the ball.", "rows"),
  ),
  "/dynasty/index.html": gated(
    "dynasty",
    plain(
      "dynasty",
      "Dynasty values",
      undefined,
      "rows",
      <ViewRow class="ot-seg" labels={DYNASTY_VIEWS.map(([, label]) => label)} />,
    ),
  ),
  "/next-season/index.html": gated(
    "next-season",
    plain(
      "next-season",
      "Draft picks",
      "From early drafts on Sleeper. It will move a lot.",
      "rows",
    ),
  ),
  "/roles/index.html": gated(
    "roles",
    titled(null, "Playing time", "Who played more, or less, in his last two games than before.", {
      back: true,
      body: (
        <>
          <LeagueLineSpace />
          <Shapes shape="both" />
        </>
      ),
    }),
  ),
  "/near-the-goal/index.html": gated(
    "near-the-goal",
    titled(
      null,
      "Chances near the goal line",
      "Carries and targets inside the 20, the 10 and the 5.",
      { shape: "card" },
    ),
  ),
  "/offenses/index.html": gated(
    "offenses",
    titled(null, "How offenses play", "Fast or slow, pass or run, and who gets the ball.", {
      shape: "card",
    }),
  ),
  "/rankings/index.html": gated(
    "rankings",
    plain(
      "rankings",
      "Rankings",
      "This week. Sleeper's projections with our injury changes.",
      "rows",
    ),
  ),
  "/with-without/index.html": gated(
    "with-without",
    titled(null, "With and without", "How a player does when a teammate is out.", {
      shape: "rows",
    }),
  ),
  "/how-long-out/index.html": gated("timeout", plain(null, "How long out", undefined, "rows")),
  "/trending/index.html": gated(
    "trending",
    plain("trending", "Trending", "Whom everybody is adding and dropping today.", "card"),
  ),
  "/account/index.html": gated("account", {
    ...titled("account", "Account", undefined, { shape: "card" }),
    css: SITE_CSS + ACCOUNT_CSS,
  }),
  "/problem/index.html": {
    ...plain(null, null, undefined, "card"),
    css: SITE_CSS + PROBLEM_CSS,
  },
  "/extension/index.html": plain(null, null, undefined, "card"),
  "/sample/index.html": plain(null, null, undefined, "card"),
  "/recap/index.html": {
    ...plain(null, "Week recap", undefined, "card"),
    css: SITE_CSS + RECAP_CSS,
  },
};
