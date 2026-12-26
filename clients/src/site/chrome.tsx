/**
 * The header and footer of the plain-HTML pages (guide, privacy, terms): the app's own
 * components (#1591). The build draws them into the HTML (scripts/site-chrome-plugin.mjs), so
 * the pages read and link without script, and site/chrome-main.tsx draws them again for what
 * needs one: the light and dark switch, the Account dot and the folding foot.
 */
import type { JSX } from "preact";

import { SiteFooter } from "../ui/SiteNav";
import { PageHeader } from "./PageHeader";

export type ChromeName = "guide" | "privacy" | "terms";

export function ChromeHead(props: { readonly name: ChromeName }): JSX.Element {
  return <PageHeader page={props.name === "guide" ? "guide" : null} heading={null} />;
}

export function ChromeFoot(props: { readonly name: ChromeName }): JSX.Element {
  return <SiteFooter current={`/app/${props.name}/`} from={props.name} />;
}
