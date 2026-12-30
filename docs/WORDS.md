# Words the app uses

One name for each thing, so every page sounds like the same person wrote it. The reader
may be in their first league: friendly, short, sure of itself, never cute.
`clients/tests/one-voice.test.ts` reads the *Never* column below and fails when a page,
the panel or the extension uses one of those words. To change a word, change the table
first, then the pages.

What we may say about results is in [CLAIMS.md](CLAIMS.md), which wins over this file. The
privacy policy and the terms keep their own wording.

## Names

| Say | Never | Notes |
| --- | --- | --- |
| Avg pick, average pick | `ADP` | The Board's "About" text, the guide and the results pages may say once that experts call it ADP |
| team | `seat`, `seats` | A person's place in the draft order is their **draft spot** |
| draft spot, lineup spot | `draft slot`, `lineup slot`, `roster slot` | |
| other managers, your league | `the room`, `this room` | ESPN's page for a draft is still the **draft room** |
| computer teams | `CPU teams`, `bots` | |
| Board | `tier list`, `prep board`, `Prep board` | The page's name. A tier is a thing on it |
| draft panel | `overlay`, `widget` | The box beside the draft on Sleeper and ESPN |
| the Handcuff extension | `browser extension`, `plugin`, `add-on` | "Chrome extension" where a person gets it |
| pickup, claim, add | `waiver wire`, `the wire` | A **pickup** is anyone you add. A **claim** is a pickup that waits for waivers. The button says **Add** |
| free agent, free in your league | `available on waivers` | |
| waiver money (FAAB) | `FAAB budget`, `FAAB left` | |
| a defense for the week | `stream`, `streaming`, `streamer` | |
| bargain, overpriced | `overvalued`, `undervalued` | "Sleeper" means the site. A person's own tag is **My bargain** |
| against everyone, vs everyone | `all-play` | Your record if you had played every team, every week |
| points added | `value over replacement`, `VORP`, `VOR` | |
| a free pickup | `replacement level`, `replacement-level` | What an open spot counts as |
| Player news | `News alerts` | The card on Waivers. **Phone alerts** are messages to your phone |
| chance | `probability`, `likelihood` | **Playoff odds** is the page's name; a percentage is a chance |
| sign in, sign out | `log in`, `login`, `log out`, `sign on` | For Handcuff, ESPN and Sleeper alike |
| access key | `API key`, `token` | |
| Superflex, Half PPR, TE premium | `super flex`, `half-PPR`, `TEP` | |
| My list, on my list | `your target` | Your own players: the tab, the tag and the star. The extension says Target until its next release |
| leaguemates | `league mates`, `league-mates`, `opponents in your league` | |

## Things people should never read

| Say | Never |
| --- | --- |
| We can't connect. Check your internet, then try again. | `server`, `servers`, `backend` |
| Something went wrong on our side. | `invalid`, `malformed`, `unexpected`, `timed out`, `failed to` |
| Too many tries. Wait a minute, then try again. | `too many requests`, `rate limit` |
| (say it straight) | `please`, `simply`, `in order to`, `via`, `utilize`, `currently` |
| couldn't, can't, didn't, doesn't | `could not`, `cannot`, `did not`, `does not` |
| We haven't read this league yet. | `ESPN read`, `snapshot` |

Errors come from one file, `clients/src/core/words.ts`. An error says what happened and
what to do next. A number in brackets at the end is kept for screenshots people send us.

## Numbers, dates and scores

| What | How | Example |
| --- | --- | --- |
| Chance | whole percent; the ends in words | 64%, under 1%, over 99% |
| Points | one decimal; "pts" in a table or tag, "points" in a sentence | 12.4 pts |
| A gain or a loss | always with its sign | +2.1 points a week |
| Money | whole dollars | $12 |
| Week | capital when it has a number; "Wk" only on a chart | Week 5, this week |
| Record | wins-losses(-ties) | 8-3 |
| Draft pick | round, then pick in it, then overall | Round 2, pick 6 (18 overall) |
| Date and time | short day and month, the reader's own clock | Sun, Dec 27, 12:00 PM |
| How old | words, not a time stamp | just now, 5 min ago, 2 hours ago, 3 days ago |
| Browser tab | the page's name, then ours | Cheat sheet - Handcuff |
| Between two sides | "vs", no full stop | Aces vs Bolts |

## How each piece sounds

* **Button**: a verb and what the person gets, sentence case, no full stop. "See my
  lineup", not "Run analysis". After an error it is **Try again**, on an empty page **Look
  again**, on a page that shows something **Refresh**.
* **Waiting**: what we are getting, ending in "…". "Loading your lineup…"
* **Empty page**: what will be here, then the one thing that fills it. Never "No data".
* **Error**: what happened, then what to do. Never whose code did it.
* **The fold with the method**: "How this works", or "How trades are graded" when a page
  has more than one.
* **We** is the people behind Handcuff; **Handcuff** is the app. Neither is "the tool",
  "the model" or "the system".
* Plain punctuation: no exclamation marks, no dashes in the middle of a sentence, "…"
  and not three dots.
