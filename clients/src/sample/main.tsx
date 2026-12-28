/** The sample league's page: glue between the browser and `SampleApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { AROUND_CSS } from "../league/AroundLeague";
import { pageLinks } from "../league/deep-link";
import { GAME_CSS } from "../league/GameRows";
import { loadTabs } from "../league/later-tabs";
import { START_CSS } from "../league/start.styles";
import { LEAGUE_CSS } from "../league/styles";
import { browserTabHistory } from "../league/tab-history";
import { tabsCss } from "../league/tabs";
import { mountPage } from "../site/Guard";
import { STATS_CSS } from "../stats/styles";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { sampleFetch } from "./answers";
import { SampleApp } from "./SampleApp";
import { SAMPLE_CSS } from "./styles";

// Whatever on the page asks the server without being handed the stand-in gets it too.
const network = window.fetch.bind(window);
window.fetch = (input, init) => {
  const address = input instanceof Request ? input.url : String(input);
  return address.includes("/api/v1/") ? sampleFetch(address, init) : network(input, init);
};

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent =
    DASHBOARD_CSS +
    STATS_CSS +
    LEAGUE_CSS +
    START_CSS +
    GAME_CSS +
    AROUND_CSS +
    tabsCss() +
    SAMPLE_CSS;
  const morePages = document.createElement("style");
  morePages.dataset.later = "more";
  const nav = document.createElement("style");
  nav.textContent = SITE_NAV_CSS;
  document.head.append(style, morePages, nav);
  void loadTabs().then(() =>
    mountPage(
      <SampleApp
        serverUrl={location.origin}
        startHash={location.hash}
        tabHistory={browserTabHistory(window)}
        links={pageLinks(window, undefined)}
      />,
      host,
    ),
  );
}
