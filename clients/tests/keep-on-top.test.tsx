import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { onPanelMoved, onSightChange, panelInSight, panelWindow } from "../src/core/panel-window";
import { useOnTop } from "../src/dashboard/KeepOnTop";
import { loadSize, SIZE_KEY } from "../src/dashboard/on-top";
import { useRails } from "../src/ui/Rails";

/** The browser's small window: a document of its own, 380 px wide. */
class SmallWindow extends EventTarget {
  readonly document = document.implementation.createHTMLDocument();
  innerWidth = 380;
  innerHeight = 584;
  closed = false;
  visible = true;

  constructor() {
    super();
    Object.defineProperty(this.document, "visibilityState", {
      get: () => (this.visible ? "visible" : "hidden"),
    });
  }

  matchMedia = () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });

  /** As the browser does it: the page hears `pagehide`, then the window is gone. */
  close(): void {
    if (this.closed) return;
    this.closed = true;
    this.dispatchEvent(new Event("pagehide"));
  }

  resize(width: number, height: number): void {
    Object.assign(this, { innerWidth: width, innerHeight: height });
    this.dispatchEvent(new Event("resize"));
  }
}

const memory = new Map<string, string>();
const store = {
  getItem: (key: string) => memory.get(key) ?? null,
  setItem: (key: string, value: string) => void memory.set(key, value),
  removeItem: (key: string) => void memory.delete(key),
};
vi.mock("../src/site/browser-store", () => ({ browserStore: () => store }));

let opened: SmallWindow[];
let sizes: unknown[];
let app: HTMLElement;

/** A browser that has such windows; `refuse` makes it say no. */
function able(refuse = false): void {
  vi.stubGlobal("documentPictureInPicture", {
    requestWindow: (size: unknown) => {
      sizes.push(size);
      if (refuse) return Promise.reject(new Error("NotAllowedError"));
      opened.push(new SmallWindow());
      return Promise.resolve(opened.at(-1));
    },
  });
}

/** Stands in for the panel: a box that is typed in, the columns there is room for. */
function Draft({ espn = false }: { readonly espn?: boolean }) {
  const onTop = useOnTop(espn);
  const rails = useRails(true);
  return (
    <section data-testid="panel" data-rails={rails}>
      {onTop.problem}
      {onTop.button}
      <input aria-label="Find" />
    </section>
  );
}

const show = (espn = false) => render(<Draft espn={espn} />, { container: app });
const small = (): SmallWindow => opened.at(-1)!;
const inSmall = (what: string) => small().document.querySelector<HTMLElement>(what);

async function moveOut(): Promise<void> {
  fireEvent.click(await screen.findByRole("button", { name: "Keep on top" }));
  await screen.findByRole("heading", { name: "Your draft is in the small window" });
  await waitFor(() =>
    expect(small().document.querySelector("button")?.textContent).toBe("Bring it back"),
  );
}

beforeEach(() => {
  opened = [];
  sizes = [];
  memory.clear();
  app = document.createElement("main");
  app.id = "app";
  document.body.append(app);
  // A computer's window, short of the big monitor's (1680 px) where the board stands beside.
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: !query.includes("1680px"),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  vi.spyOn(window, "focus").mockImplementation(() => undefined);
});

afterEach(() => {
  cleanup();
  for (const one of opened) one.close();
  document.body.replaceChildren();
  document.documentElement.removeAttribute("data-theme");
  for (const style of document.head.querySelectorAll("style")) style.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("Keep on top", () => {
  it("isn't offered where the browser has no such window", () => {
    show();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("moves the draft as it stands, and brings it back", async () => {
    able();
    show();
    const box = screen.getByRole<HTMLInputElement>("textbox");
    box.value = "Hall";
    expect(screen.getByTestId("panel").dataset.rails).toBe("both");
    await moveOut();
    expect(sizes).toEqual([{ width: 380, height: 640 }]);
    expect(inSmall("#app input")).toBe(box);
    expect(document.getElementById("app")).toBeNull();
    // The columns are the small window's: none.
    await waitFor(() => expect(inSmall("section")?.dataset.rails).toBe("none"));
    expect(panelWindow()).toBe(small());

    fireEvent.click(screen.getByRole("button", { name: "Bring it back" }));
    expect(screen.getByRole<HTMLInputElement>("textbox")).toBe(box);
    expect(box.value).toBe("Hall");
    expect(screen.queryByRole("heading")).toBeNull();
    expect(small().closed).toBe(true);
    expect(await screen.findByRole("button", { name: "Keep on top" })).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId("panel").dataset.rails).toBe("both"));
  });

  it("comes back when the window is closed, and from the panel's own button", async () => {
    able();
    show();
    await moveOut();
    small().close();
    await moveOut();
    expect(opened).toHaveLength(2);
    await waitFor(() => expect(inSmall("button")?.textContent).toBe("Bring it back"));
    inSmall("button")!.dispatchEvent(new Event("click"));
    expect(small().closed).toBe(true);
    expect(await screen.findByRole("button", { name: "Keep on top" })).toBe(document.activeElement);
  });

  it("closes the window when the draft is left", async () => {
    able();
    const { unmount } = show();
    await moveOut();
    unmount();
    expect(small().closed).toBe(true);
    expect(document.getElementById("app")).toBe(app);
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("opens one window for two quick presses", async () => {
    able();
    show();
    const button = screen.getByRole("button", { name: "Keep on top" });
    fireEvent.click(button);
    fireEvent.click(button);
    await screen.findByRole("heading");
    expect(opened).toHaveLength(1);
  });

  it("says so when the window didn't open, and the draft stays", async () => {
    able(true);
    show();
    fireEvent.click(screen.getByRole("button", { name: "Keep on top" }));
    expect(await screen.findByText(/didn't open/)).toBeTruthy();
    expect(document.getElementById("app")).toBe(app);
  });

  it("says that an ESPN draft needs its draft room", () => {
    able();
    show(true);
    const help = screen.getByRole("button").getAttribute("aria-description");
    expect(help).toContain("Keep ESPN's draft room open");
  });
});

describe("the small window's look", () => {
  it("follows the page's styles and colors", async () => {
    able();
    document.documentElement.dataset.theme = "light";
    const style = document.createElement("style");
    style.textContent = ".a { color: red; }";
    document.head.append(style);
    show();
    await moveOut();
    const { document: doc } = small();
    expect(doc.documentElement.dataset.theme).toBe("light");
    expect(doc.head.textContent).toContain("color: red");
    // Links leave for a tab of their own.
    expect(doc.querySelector("base")?.target).toBe("_blank");

    // The Board tab's part arrives later, with styles of its own.
    style.append(".b { color: blue; }");
    delete document.documentElement.dataset.theme;
    await waitFor(() => expect(doc.head.textContent).toContain("color: blue"));
    expect(doc.head.querySelectorAll("style")).toHaveLength(1);
    expect(doc.documentElement.dataset.theme).toBeUndefined();
  });
});

describe("the window's size", () => {
  it("is the one the person gave it, not what the browser took off as it opened", async () => {
    able();
    show();
    await moveOut();
    vi.spyOn(Date, "now").mockReturnValue(Date.now() + 5_000);
    small().resize(480, 684);
    expect(loadSize(store)).toEqual({ width: 480, height: 740 });
    // The way out: 0 by 0.
    small().resize(0, 0);
    small().close();
    await moveOut();
    expect(sizes.at(-1)).toEqual({ width: 480, height: 740 });
  });

  it("doesn't take the browser's own change for the person's", async () => {
    able();
    show();
    await moveOut();
    small().resize(380, 528);
    expect(loadSize(store)).toEqual({ width: 380, height: 640 });
  });

  it.each(["", "null", "{}", '{"width":10,"height":640}', '{"width":"a","height":1}', "[", "9e9"])(
    "is the first one for a kept %j",
    (kept) => {
      memory.set(SIZE_KEY, kept);
      expect(loadSize(store)).toEqual({ width: 380, height: 640 });
    },
  );
});

describe("whether the panel is in sight", () => {
  it("counts the small window while the page is behind", async () => {
    able();
    show();
    const heard = vi.fn();
    const moved = vi.fn();
    const forget = [onSightChange(heard), onPanelMoved(moved)];
    await moveOut();
    const page = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    expect(panelInSight()).toBe(true);
    heard.mockClear();
    small().visible = false;
    small().document.dispatchEvent(new Event("visibilitychange"));
    expect(heard).toHaveBeenCalledTimes(1);
    expect(panelInSight()).toBe(false);
    small().visible = true;
    small().close();
    // Closed with the page still behind: out of sight, and told.
    expect(heard).toHaveBeenCalledTimes(2);
    expect(panelInSight()).toBe(false);
    page.mockReturnValue("visible");
    expect(panelInSight()).toBe(true);
    for (const stop of forget) stop();
    document.dispatchEvent(new Event("visibilitychange"));
    expect(heard).toHaveBeenCalledTimes(2);
    expect(moved).toHaveBeenCalledTimes(2);
  });
});
