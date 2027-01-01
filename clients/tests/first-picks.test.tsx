import { cleanup, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { FirstPick, LeaguemateReport, ScoutingReport } from "../src/core/api.gen";
import { Report } from "../src/scouting/ScoutingApp";
import REPORT_JSON from "./fixtures/scouting-report.json";

const REPORT = REPORT_JSON as ScoutingReport;

const pick = (season: string, pickNo: number, name: string, price: number | null): FirstPick => ({
  season,
  pickNo,
  round: 1,
  playerId: String(pickNo),
  name,
  position: "RB",
  price,
});

const withFirst = (mate: Partial<LeaguemateReport>): ScoutingReport => ({
  ...REPORT,
  openPicks: [],
  leaguemates: [{ ...REPORT.leaguemates[0]!, earlyPicks: [], ...mate }],
});

describe("first picks", () => {
  afterEach(cleanup);

  it("lists each season's picks, newest first, with where they went or what they cost", () => {
    const pastFirsts = [
      pick("2025", 3, "Bijan Robinson", null),
      pick("2024", 7, "Jahmyr Gibbs", 54),
    ];
    render(<Report report={withFirst({ pastFirsts })} />);

    const name = REPORT.leaguemates[0]!.teamName;
    expect(screen.getByText("First picks")).toBeDefined();
    const newest = screen.getByRole("region", { name: `${name}, 2025`, hidden: true });
    within(newest).getByText("Bijan Robinson");
    within(newest).getByText("3rd pick");
    const older = screen.getByRole("region", { name: `${name}, 2024`, hidden: true });
    within(older).getByText("$54");
    expect(newest.compareDocumentPosition(older)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("opens for a manager with only auction seasons", () => {
    const pastFirsts = [pick("2025", 7, "Jahmyr Gibbs", 54)];
    const { container } = render(
      <Report report={withFirst({ seasons: 0, habits: [], pastFirsts })} />,
    );
    expect(container.querySelector(".osc-mate details")).not.toBeNull();
    screen.getByText("Jahmyr Gibbs");
  });

  it("is left out with no past, and in a kept answer from before the field", () => {
    const report = withFirst({ pastFirsts: [] });
    const { unmount } = render(<Report report={report} />);
    expect(screen.queryByText("First picks")).toBeNull();
    unmount();

    const older: Record<string, unknown> = { ...report.leaguemates[0] };
    delete older["pastFirsts"];
    render(<Report report={{ ...report, leaguemates: [older as unknown as LeaguemateReport] }} />);
    expect(screen.queryByText("First picks")).toBeNull();
  });
});
