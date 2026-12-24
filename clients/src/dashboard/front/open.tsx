/** Puts the front page into `host`. A signed-in person, or one who gives a key, goes on to
 * the draft page, and the front page's styles go. */
import { render } from "preact";

import { SITE_CSS } from "../../site/base";
import { loadRemembered, saveRemembered } from "../remembered";
import { Front, FRONT_CSS } from "./FrontPage";
import { noteSignedIn } from "./stranger";

export function openFront(host: HTMLElement): void {
  const style = document.createElement("style");
  style.textContent = SITE_CSS + FRONT_CSS;
  document.head.append(style);
  const toApp = (): void => {
    style.remove();
    void import("../boot-app").then(({ bootApp }) => bootApp(host));
  };
  render(
    <Front
      picture="front-panel.jpg"
      onSignedIn={() => {
        noteSignedIn(localStorage, true);
        toApp();
      }}
      onKey={(token) => {
        saveRemembered(localStorage, { ...loadRemembered(localStorage), token });
        toApp();
      }}
    />,
    host,
  );
}
