/**
 * The road from the Super Bowl to the next draft season (#2706): what is on in the NFL, its
 * next date and what in the app fits it. Days are US Eastern, as the league published them.
 *
 * 2027's dates: the NFL's key dates of 24 December 2026, checked against
 * https://www.nfl.com/news/2026-27-national-football-league-important-dates and
 * https://www.steelers.com/news/2027-nfl-key-dates (both read 28 December 2026). A date the
 * league hasn't published (veterans' camps, preseason games, kickoff) is said as "late July",
 * never as a day. Each year from 1 February needs its own list here (tests/off-season-road).
 */
export interface RoadDate {
  /** YYYY-MM-DD, or null where the league hasn't named a day. */
  readonly day: string | null;
  readonly when: string;
  readonly what: string;
}

export interface Stretch {
  readonly from: string;
  readonly to: string;
  readonly title: string;
  readonly says: string;
  readonly dates: readonly RoadDate[];
  readonly links: readonly { readonly name: string; readonly href: string }[];
}

export interface Road {
  /** Where last season's news ends: later entries of What's new are since then. */
  readonly since: string;
  readonly stretches: readonly Stretch[];
}

const link = (name: string, folder: string) => ({ name, href: `/app/${folder}/` });

export const ROADS: Readonly<Record<string, Road>> = {
  "2027": {
    since: "2027-01-10",
    stretches: [
      {
        from: "2027-02-01",
        to: "2027-02-14",
        title: "Super Bowl",
        says: "The NFL season ends with the Super Bowl.",
        dates: [{ day: "2027-02-14", when: "Feb 14", what: "Super Bowl" }],
        links: [link("Best seasons since 1999", "seasons"), link("Your career", "career")],
      },
      {
        from: "2027-02-15",
        to: "2027-03-08",
        title: "Combine",
        says: "Clubs tag players they want to keep, and next year's rookies work out.",
        dates: [
          { day: "2027-02-17", when: "Feb 17", what: "Franchise tags open" },
          { day: "2027-03-01", when: "Mar 1", what: "Scouting Combine" },
        ],
        links: [link("The draft class", "draft-class"), link("Dynasty trades", "dynasty")],
      },
      {
        from: "2027-03-09",
        to: "2027-04-28",
        title: "Free agency",
        says: "Players whose deals ran out sign with clubs, and clubs trade.",
        dates: [
          { day: "2027-03-09", when: "Mar 9", what: "Talks with free agents" },
          { day: "2027-03-11", when: "Mar 11", what: "Free agency and trades open" },
          { day: "2027-04-05", when: "Apr 5", what: "First off-season workouts" },
          { day: "2027-04-29", when: "Apr 29", what: "NFL draft" },
        ],
        links: [link("See who changed clubs", "moves"), link("Dynasty trades", "dynasty")],
      },
      {
        from: "2027-04-29",
        to: "2027-05-31",
        title: "NFL draft",
        says: "Rookies learn which club they play for.",
        dates: [
          { day: "2027-04-29", when: "Apr 29 to May 1", what: "NFL draft" },
          { day: "2027-05-17", when: "May 17", what: "Rookie programs begin" },
        ],
        links: [link("The rookies", "rookies"), link("The draft class", "draft-class")],
      },
      {
        from: "2027-06-01",
        to: "2027-07-14",
        title: "Summer break",
        says: "Clubs are mostly quiet until camps open.",
        dates: [{ day: null, when: "Late July", what: "Camps open" }],
        links: [link("Next season", "next-season"), link("Player tiers", "board")],
      },
      {
        from: "2027-07-15",
        to: "2027-07-31",
        title: "Camps",
        says: "Rookies report first, then the veterans.",
        dates: [{ day: null, when: "Late July", what: "Veterans report to camp" }],
        links: [link("Player tiers", "board"), link("Practice a draft", "practice")],
      },
      {
        from: "2027-08-01",
        to: "2027-08-31",
        title: "Preseason",
        says: "Preseason games are on, and it is draft season.",
        dates: [{ day: null, when: "Early September", what: "Week 1" }],
        links: [
          link("Practice a draft", "practice"),
          link("Cheat sheet", "cheatsheet"),
          link("What each round gives", "rounds"),
        ],
      },
    ],
  },
};

/** The day it is in US Eastern, as YYYY-MM-DD. */
export function easternDay(now: number): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(now);
}

export interface Here {
  readonly road: Road;
  readonly today: string;
  /** Which stretch today is in. */
  readonly at: number;
}

/** Where on the road today is, or null outside it and in a year with no list. */
export function roadAt(now: number): Here | null {
  const today = easternDay(now);
  const road = ROADS[today.slice(0, 4)];
  if (road === undefined) return null;
  const at = road.stretches.findIndex((s) => s.from <= today && today <= s.to);
  return at < 0 ? null : { road, today, at };
}

/** The first date of a stretch that is not past. */
export function nextDate(stretch: Stretch, today: string): RoadDate | undefined {
  return stretch.dates.find((d) => d.day === null || d.day >= today);
}
