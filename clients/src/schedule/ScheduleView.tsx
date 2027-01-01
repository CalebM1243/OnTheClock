/** The season once it is read: the choices, then the grid (a laptop) or one club or week
 * at a time (a phone). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { NflScheduleOut } from "../core/api.gen";
import { inAddress, oneOf, type Check } from "../site/keep-choice";
import { PHONE } from "../ui/SiteNav";
import { TeamList, type Yours } from "../teams/TeamList";
import type { PicSource } from "../ui/PlayerPic";
import type { Club } from "../teams/clubs";
import { Grid } from "./Grid";
import { ByWeek, ClubWeeks } from "./Lists";
import type { Mine } from "./mine";
import { weekLines } from "./week-lines";
import { SPANS, weeksOf, type Span } from "./words";

function usePhone(): boolean {
  const query = (): MediaQueryList | null =>
    typeof matchMedia === "function" ? matchMedia(PHONE) : null;
  const [phone, setPhone] = useState(() => query()?.matches ?? false);
  useEffect(() => {
    const asked = query();
    if (asked === null) return undefined;
    const changed = (): void => setPhone(asked.matches);
    asked.addEventListener("change", changed);
    return () => asked.removeEventListener("change", changed);
  }, []);
  return phone;
}

/** A choice the address keeps (`?weeks=playoffs`), so that the page can be sent to someone.
 * The ordinary one is left out. */
function useInAddress<T extends string>(
  name: string,
  check: Check<T>,
  ordinary: T,
): readonly [T, (value: T) => void] {
  const [value, setValue] = useState<T>(
    () => check(new URLSearchParams(location.search).get(name)) ?? ordinary,
  );
  const choose = (next: T): void => {
    setValue(next);
    inAddress({ [name]: next === ordinary ? null : next });
  };
  return [value, choose];
}

function Choice<T extends string>(props: {
  readonly label: string;
  readonly options: readonly (readonly [T, string])[];
  readonly value: T;
  readonly onChange: (value: T) => void;
}): JSX.Element {
  return (
    <div class="ons-choice">
      <span aria-hidden="true">{props.label}</span>
      <div class="ot-seg" role="group" aria-label={props.label}>
        {props.options.map(([value, words]) => (
          <button
            key={value}
            type="button"
            aria-pressed={value === props.value}
            onClick={() => props.onChange(value)}
          >
            {words}
          </button>
        ))}
      </div>
    </div>
  );
}

const CLUB_CHOICES = [
  ["all", "All"],
  ["mine", "My players'"],
] as const;
const PHONE_VIEWS = [
  ["club", "By club"],
  ["week", "By week"],
] as const;

function yoursOf(props: {
  readonly mine: Mine | null;
  readonly source?: PicSource;
  readonly reading?: boolean;
}): Yours {
  if (props.reading === true) return "reading";
  return props.mine === null ? null : { by: props.mine, source: props.source ?? "sleeper" };
}

export function ScheduleView(props: {
  readonly schedule: NflScheduleOut;
  /** The club the address names (`#team/LAR`). */
  readonly club: Club | null;
  /** `null` with no league chosen. */
  readonly mine: Mine | null;
  /** The site of the league chosen, for the faces. */
  readonly source?: PicSource;
  /** The league's rosters are still on their way. */
  readonly reading?: boolean;
}): JSX.Element {
  const { schedule, club } = props;
  const phone = usePhone();
  const [span, setSpan] = useInAddress<Span>("weeks", oneOf("all", "ahead", "playoffs"), "all");
  const [which, setWhich] = useInAddress<"all" | "mine">("clubs", oneOf("all", "mine"), "all");
  const [view, setView] = useInAddress<"club" | "week">("view", oneOf("club", "week"), "club");
  const now = schedule.week;
  const mine: Mine = props.mine ?? new Map();
  const onlyMine = which === "mine" && props.mine !== null;
  const clubs = onlyMine ? schedule.clubs.filter((c) => mine.has(c.team)) : schedule.clubs;
  const weeks = weeksOf(span, now);
  const chosen = schedule.clubs.find((c) => c.team === club?.code);
  const shared = { weeks, now, mine };
  return (
    <>
      <div class="ons-choices">
        <Choice label="Weeks" options={SPANS} value={span} onChange={setSpan} />
        {props.mine !== null && (
          <Choice label="Clubs" options={CLUB_CHOICES} value={which} onChange={setWhich} />
        )}
        {phone && <Choice label="View" options={PHONE_VIEWS} value={view} onChange={setView} />}
      </div>
      {onlyMine && clubs.length === 0 && <p>None of your players has an NFL club.</p>}
      {!phone ? (
        <Grid clubs={clubs} season={schedule.season} {...shared} />
      ) : view === "week" ? (
        <ByWeek clubs={clubs} {...shared} />
      ) : club !== null && chosen !== undefined ? (
        <ClubWeeks club={club} season={chosen} {...shared} />
      ) : (
        <TeamList
          only={onlyMine ? new Set(clubs.map((c) => c.team)) : null}
          lines={weekLines(schedule)}
          yours={yoursOf(props)}
        />
      )}
    </>
  );
}
