/** The report page (`/app/problem/`, issue #1162): what is sent is exactly the list it
 * shows, a refusal keeps the text, and nothing about the page it came from is read. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ProblemIn } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { ProblemApp } from "../src/problem/ProblemApp";
import { buildReport, sentRows, type Context, type ProblemFetch } from "../src/problem/load";
import { clientFacts } from "../src/site/problem-from";

afterEach(cleanup);

const BASE = "https://x.test";
const CHROME =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36";
const KEY_NAME = "ontheclock.dashboard.v1";

interface Server {
  readonly fetch: ProblemFetch;
  readonly sent: { body: ProblemIn; headers: Record<string, string> }[];
  readonly calls: string[];
}

/** A server that answers the page's calls. `post` answers the report. */
function server(options: {
  about?: { status: number; body: unknown } | "down";
  access?: number;
  accessName?: string;
  me?: unknown;
  post?: { status: number; body: unknown } | "down";
  mine?: { status: number; body: unknown } | "down";
}): Server {
  const sent: Server["sent"] = [];
  const calls: string[] = [];
  const answer = (status: number, body: unknown) =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });
  const fetchFn: ProblemFetch = (url, init) => {
    const path = url.replace(BASE, "");
    calls.push(`${init.method ?? "GET"} ${path}`);
    if (path === "/api/v1/problems/about") {
      const about = options.about ?? { status: 200, body: { version: "3f2a91c", on: true } };
      return about === "down"
        ? Promise.reject(new Error("offline"))
        : answer(about.status, about.body);
    }
    if (path === "/api/v1/access")
      return answer(options.access ?? 401, { account: options.accessName ?? null, version: "x" });
    if (path === "/auth/me")
      return answer(200, options.me ?? { signedIn: false, google: true, email: null });
    if (path === "/api/v1/problems/mine") {
      const mine = options.mine ?? { status: 200, body: { reports: [] } };
      return mine === "down"
        ? Promise.reject(new Error("offline"))
        : answer(mine.status, mine.body);
    }
    if (path === "/api/v1/problems" && init.method === "POST") {
      sent.push({ body: JSON.parse(init.body ?? "{}") as ProblemIn, headers: init.headers });
      const post = options.post ?? { status: 201, body: { sent: true } };
      return post === "down"
        ? Promise.reject(new Error("offline"))
        : answer(post.status, post.body);
    }
    return answer(404, {});
  };
  return { fetch: fetchFn, sent, calls };
}

function store(token = ""): TextStore {
  const data = new Map<string, string>();
  if (token !== "") data.set(KEY_NAME, JSON.stringify({ token }));
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}

function page(fake: Server, extra: { search?: string; token?: string; agent?: string } = {}) {
  return render(
    <ProblemApp
      serverUrl={BASE}
      storage={store(extra.token)}
      fetch={fake.fetch}
      search={extra.search ?? "?from=league-waivers&ext=0.1.2"}
      userAgent={extra.agent ?? CHROME}
    />,
  );
}

const listed = (): Record<string, string> => {
  const list = screen.getByTestId("sent-list");
  const names = [...list.querySelectorAll("dt")].map((n) => n.textContent ?? "");
  const values = [...list.querySelectorAll("dd")].map((n) => n.textContent ?? "");
  return Object.fromEntries(names.map((name, i) => [name, values[i] ?? ""]));
};

async function ready(): Promise<void> {
  await waitFor(() => expect(listed().Version).toContain("3f2a91c"));
}

const write = (text: string): void => {
  fireEvent.input(screen.getByLabelText("What happened?"), { target: { value: text } });
};
const send = (): void => {
  fireEvent.click(screen.getByRole("button", { name: "Send report" }));
};

describe("the form", () => {
  it("has three kinds, the first chosen, and a counter", async () => {
    page(server({}));
    await ready();
    const kinds = screen.getAllByRole("button", { pressed: true });
    expect(kinds.map((k) => k.textContent)).toEqual(["Wrong"]);
    expect(
      within(screen.getByRole("group", { name: "What is it?" }))
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Wrong", "Looks off", "An idea"]);
    expect(screen.getByText("0 / 2,000")).toBeTruthy();
    write("héllo");
    expect(screen.getByText("5 / 2,000")).toBeTruthy();
    expect(screen.getByText("Please leave out other people's names.")).toBeTruthy();
  });

  it("can't be sent empty", async () => {
    page(server({}));
    await ready();
    write("   \n ");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Send report" }).disabled).toBe(
      true,
    );
  });
});

describe("the keyboard", () => {
  const press = async (): Promise<void> => {
    await ready();
    write("It is broken");
    const button = screen.getByRole<HTMLButtonElement>("button", { name: "Send report" });
    button.focus();
    fireEvent.click(button);
    expect(button.disabled).toBe(false);
    expect(button.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(button);
  };

  it("goes to the thanks once the form is gone, and a second press sends nothing", async () => {
    const fake = server({});
    page(fake);
    await press();
    const thanks = await screen.findByText("Thank you. Your report was sent.");
    expect(document.activeElement).toBe(thanks);
    expect(fake.sent).toHaveLength(1);
  });

  it("stays on the button when the report was refused", async () => {
    page(server({ post: { status: 500, body: { detail: "No." } } }));
    await press();
    await screen.findByRole("alert");
    expect(document.activeElement?.textContent).toBe("Send report");
  });
});

describe("what is sent and what is listed", () => {
  it("are the same values, and nothing extra goes", async () => {
    const fake = server({});
    page(fake);
    await ready();
    fireEvent.click(screen.getByRole("button", { name: "Looks off" }));
    write("  The waiver list showed a player twice.  ");
    expect(listed()).toEqual({
      Page: "League, Waivers",
      Version: "3f2a91c (extension 0.1.2)",
      Browser: "Chrome 143 on Windows",
      Window: `${Math.round(window.innerWidth)} x ${Math.round(window.innerHeight)}`,
    });
    send();
    await screen.findByText("Thank you. Your report was sent.");
    const [one] = fake.sent;
    expect(fake.sent).toHaveLength(1);
    const body = one?.body as ProblemIn;
    expect(Object.keys(body).sort()).toEqual(
      [
        "browser",
        "browserVersion",
        "extension",
        "from",
        "height",
        "kind",
        "mayEmail",
        "system",
        "text",
        "version",
        "width",
      ].sort(),
    );
    expect(body).toMatchObject({
      kind: "off",
      text: "The waiver list showed a player twice.",
      from: "league-waivers",
      mayEmail: false,
      version: "3f2a91c",
      extension: "0.1.2",
      browser: "Chrome",
      browserVersion: 143,
      system: "Windows",
    });
    // The list is drawn from the same object that was sent.
    const shown = sentRows(body, false);
    expect(shown.map((r) => r.value)).toEqual(
      shown.map((r) => (r.label === "Window" ? `${body.width} x ${body.height}` : r.value)),
    );
    expect(JSON.stringify(body)).not.toContain("Mozilla");
  });

  it("builds the request and the list from one object", () => {
    const context: Context = {
      from: "league-waivers",
      version: "abc1234",
      extension: "",
      client: clientFacts(CHROME),
      width: 390,
      height: 844,
    };
    const report = buildReport({ kind: "idea", text: " hi ", mayEmail: true }, context, false);
    expect(report.mayEmail).toBe(false); // a signed-out person can't be emailed
    expect(report.text).toBe("hi");
    expect(sentRows(report, true)).toEqual([
      { label: "Page", value: "League, Waivers" },
      { label: "Version", value: "abc1234" },
      { label: "Browser", value: "Chrome 143 on Windows" },
      { label: "Window", value: "390 x 844" },
      { label: "Account", value: "yours, so we can delete the report with it" },
    ]);
    expect(buildReport({ kind: "idea", text: "x", mayEmail: true }, context, true).mayEmail).toBe(
      true,
    );
  });

  it("says other for a made-up name and never reads the address", async () => {
    const fake = server({});
    page(fake, { search: "?from=https://evil.example/&ext=<script>&league=118&user=dana" });
    await ready();
    write("x");
    send();
    await screen.findByText("Thank you. Your report was sent.");
    const body = fake.sent[0]?.body as ProblemIn;
    expect(body.from).toBe("other");
    expect(body.extension).toBe("");
    expect(JSON.stringify(body)).not.toContain("dana");
    expect(JSON.stringify(body)).not.toContain("118");
  });
});

describe("who is signed in", () => {
  it("offers the email tick only with an email, off at first, and says the account is sent", async () => {
    const fake = server({
      access: 200,
      accessName: "jake",
      me: { signedIn: true, google: true, email: "jake@example.com" },
    });
    page(fake, { token: "otc_key" });
    await waitFor(() =>
      expect(listed().Account).toBe("yours, so we can delete the report with it"),
    );
    const tick = screen.getByLabelText<HTMLInputElement>(
      "You may email me about this, at the address I sign in with",
    );
    expect(tick.checked).toBe(false);
    fireEvent.click(tick);
    write("it broke");
    send();
    await screen.findByText(/Thank you\. Your report was sent\./);
    expect(fake.sent[0]?.body.mayEmail).toBe(true);
    expect(fake.sent[0]?.headers.Authorization).toBe("Bearer otc_key");
  });

  it("shows no tick signed out, and sends no key", async () => {
    const fake = server({});
    page(fake);
    await ready();
    expect(screen.queryByLabelText(/You may email me/)).toBeNull();
    expect(listed().Account).toBeUndefined();
    write("it broke");
    send();
    await screen.findByText("Thank you. Your report was sent.");
    expect(fake.sent[0]?.headers.Authorization).toBeUndefined();
    expect(fake.sent[0]?.body.mayEmail).toBe(false);
  });

  it("leaves out a saved key the server turns away, so a signed-in browser still counts", async () => {
    const fake = server({ access: 401 });
    page(fake, { token: "otc_old_key" });
    await ready();
    write("it broke");
    send();
    await screen.findByText("Thank you. Your report was sent.");
    expect(fake.sent[0]?.headers.Authorization).toBeUndefined();
  });

  it("a key-only account is sent with its account but can't be emailed", async () => {
    const fake = server({ access: 200, accessName: "jake" });
    page(fake, { token: "otc_key" });
    await waitFor(() => expect(listed().Account).toBeDefined());
    expect(screen.queryByLabelText(/You may email me/)).toBeNull();
  });
});

describe("when it goes wrong", () => {
  it("keeps the text, says why, and can be pressed again", async () => {
    const fake = server({
      post: { status: 429, body: { detail: "You have sent 5 reports in the last day." } },
    });
    page(fake);
    await ready();
    write("long thing I wrote");
    send();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("You have sent 5 reports in the last day.");
    expect(screen.getByLabelText<HTMLTextAreaElement>("What happened?").value).toBe(
      "long thing I wrote",
    );
    const again = screen.getByRole<HTMLButtonElement>("button", { name: "Send report" });
    expect(again.disabled).toBe(false);
    send();
    await waitFor(() => expect(fake.sent).toHaveLength(2));
  });

  it.each([
    [
      { status: 422, body: { detail: [{ loc: ["text"], msg: "x", type: "y" }] } },
      /check what you wrote/,
    ],
    [{ status: 413, body: null }, /too big/],
    [
      { status: 403, body: { detail: "Cross-site request refused." } },
      /Cross-site request refused/,
    ],
    [{ status: 500, body: null }, /error 500/],
    [{ status: 503, body: { detail: "Reports are switched off here." } }, /switched off/],
  ])("says what happened for %j", async (post, words) => {
    page(server({ post }));
    await ready();
    write("hi");
    send();
    expect((await screen.findByRole("alert")).textContent).toMatch(words);
  });

  it("says so when the server can't be reached, and keeps the text", async () => {
    page(server({ post: "down" }));
    await ready();
    write("hi");
    send();
    expect((await screen.findByRole("alert")).textContent).toMatch(/We can't connect/);
    expect(screen.getByLabelText<HTMLTextAreaElement>("What happened?").value).toBe("hi");
  });

  it("still lets a report go when the version can't be read, saying unknown", async () => {
    const fake = server({ about: "down" });
    page(fake);
    await waitFor(() => expect(listed().Version).toContain("unknown"));
    write("hi");
    send();
    await screen.findByText("Thank you. Your report was sent.");
    expect(fake.sent[0]?.body.version).toBe("unknown");
  });

  it("says reports are switched off, with no form", async () => {
    page(server({ about: { status: 200, body: { version: "3f2a91c", on: false } } }));
    await screen.findByText("Reports are switched off here.");
    expect(screen.queryByLabelText("What happened?")).toBeNull();
  });

  it("does not keep the text anywhere in the browser", async () => {
    const keeper = store();
    const writes: string[] = [];
    const spy: TextStore = {
      getItem: (k) => keeper.getItem(k),
      setItem: (k, v) => {
        writes.push(v);
        keeper.setItem(k, v);
      },
    };
    render(
      <ProblemApp
        serverUrl={BASE}
        storage={spy}
        fetch={server({}).fetch}
        search="?from=stats"
        userAgent={CHROME}
      />,
    );
    await ready();
    write("a private thought");
    expect(writes).toEqual([]);
    expect(window.localStorage.length).toBe(0);
  });
});

describe("after sending", () => {
  it("thanks the person in a status line and leads back to the page it came from", async () => {
    page(server({}), { search: "?from=stats" });
    await ready();
    write("hi");
    send();
    const thanks = await screen.findByText("Thank you. Your report was sent.");
    expect(thanks.getAttribute("role")).toBe("status");
    expect(screen.getByRole("link", { name: "Back to where you were" }).getAttribute("href")).toBe(
      "/app/stats/",
    );
    expect(screen.queryByLabelText("What happened?")).toBeNull();
  });

  it("has no link back from the extension, only a word", async () => {
    page(server({}), { search: "?from=panel-espn&ext=0.1.2" });
    await ready();
    write("hi");
    send();
    await screen.findByText("Thank you. Your report was sent.");
    expect(screen.queryByText("Back to where you were")).toBeNull();
    expect(screen.getByText("You can close this tab.")).toBeTruthy();
  });
});

describe("your reports", () => {
  const mine = {
    reports: [
      { at: "2027-01-11T15:00:00Z", kind: "wrong", text: "<b>twice</b>", handledAt: null },
      {
        at: "2027-01-02T15:00:00Z",
        kind: "idea",
        text: "A wider list",
        handledAt: "2027-01-12T15:00:00Z",
      },
    ],
  };
  const signedIn = { access: 200, accessName: "jake" };
  const card = () => screen.queryByRole("region", { name: "Your reports" });

  it("lists them with their state, as plain text", async () => {
    page(server({ ...signedIn, mine: { status: 200, body: mine } }));
    await waitFor(() => expect(card()).not.toBeNull());
    const rows = within(card() as HTMLElement).getAllByRole("listitem");
    expect(rows.map((row) => row.textContent)).toEqual([
      "Jan 11Sent<b>twice</b>",
      "Jan 2Done on Jan 12A wider list",
    ]);
    expect((card() as HTMLElement).querySelector("b")).toBeNull();
  });

  it("is taken down when the key changes to one that isn't signed in", async () => {
    const reply = { status: 200, body: mine };
    const { rerender } = page(server({ ...signedIn, mine: reply }));
    await waitFor(() => expect(card()).not.toBeNull());
    rerender(
      <ProblemApp
        serverUrl={BASE}
        storage={store("another-key")}
        fetch={server({ mine: reply }).fetch}
        search=""
        userAgent={CHROME}
      />,
    );
    await waitFor(() => expect(card()).toBeNull());
  });

  it("is not asked for when signed out", async () => {
    const fake = server({ mine: { status: 200, body: mine } });
    page(fake);
    await ready();
    expect(card()).toBeNull();
    expect(fake.calls).not.toContain("GET /api/v1/problems/mine");
  });

  it.each([
    ["none", { status: 200, body: { reports: [] } }],
    ["a refusal", { status: 503, body: { detail: "no" } }],
    ["junk", { status: 200, body: { reports: [{ at: "soon" }, 7] } }],
    ["no connection", "down" as const],
  ])("shows no card and no error with %s", async (_name, answer) => {
    const fake = server({ ...signedIn, mine: answer });
    page(fake);
    await ready();
    await waitFor(() => expect(fake.calls).toContain("GET /api/v1/problems/mine"));
    expect(card()).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Send report" })).not.toBeNull();
  });

  it("is read again after a report is sent, and the thanks line says to look here", async () => {
    const fake = server({ ...signedIn, mine: { status: 200, body: { reports: [] } } });
    page(fake);
    await ready();
    await waitFor(() => expect(fake.calls).toContain("GET /api/v1/problems/mine"));
    fireEvent.input(screen.getByLabelText("What happened?"), { target: { value: "Broken" } });
    fireEvent.click(screen.getByRole("button", { name: "Send report" }));
    await waitFor(() =>
      expect(screen.getAllByRole("status")[0]?.textContent).toBe(
        "Thank you. Your report was sent. You can see here when it's done.",
      ),
    );
    await waitFor(() =>
      expect(fake.calls.filter((c) => c === "GET /api/v1/problems/mine").length).toBe(2),
    );
  });
});
