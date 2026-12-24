/**
 * The dashboard's first page (/app/). A stranger, with nothing saved here, gets the front
 * page; everyone else gets the draft page exactly as before. Each is fetched only for the
 * visit that needs it, so a stranger never downloads the live-draft code and a person
 * on draft night never downloads the front page.
 */
import { isStranger } from "./front/stranger";

const host = document.getElementById("app");
if (host !== null) {
  if (isStranger(localStorage, location.search)) {
    void import("./front/open").then(({ openFront }) => openFront(host));
  } else {
    void import("./boot-app").then(({ bootApp }) => bootApp(host));
  }
}
