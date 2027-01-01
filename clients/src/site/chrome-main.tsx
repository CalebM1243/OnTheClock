/** The plain-HTML pages' one script: the header and footer drawn again, with their buttons. */
import { render } from "preact";

import { ChromeFoot, ChromeHead, type ChromeName } from "./chrome";
import { showPresses } from "./touch";

const head = document.getElementById("ot-chrome-head");
const foot = document.getElementById("ot-chrome-foot");
const name = head?.dataset.page as ChromeName | undefined;
if (head !== null && foot !== null && name !== undefined) {
  render(<ChromeHead name={name} />, head);
  render(<ChromeFoot name={name} />, foot);
  showPresses();
}
