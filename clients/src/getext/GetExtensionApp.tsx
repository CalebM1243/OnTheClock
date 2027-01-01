/**
 * The page /app/extension/: what the Chrome extension is for, the zip to download, the
 * steps to install and update it, and how to tell it worked. Open to anyone: the source is
 * public, and the server still lets in invited people only. A phone can't use it: there the
 * page says what an ESPN league gets here, sends the link to a computer (the share sheet, or
 * copied) and shows the sample league. The steps, and the download for the tablets that can
 * use it, are closed below.
 */
import { useEffect, useState } from "preact/hooks";
import type { JSX } from "preact";

import { installList } from "../../scripts/install-steps.mjs";
import { PageHeader } from "../site/PageHeader";
import { PageTitle } from "../site/PageTitle";
import { SiteFooter } from "../ui/SiteNav";
import {
  EXTENSION_PAGE,
  loadInfo,
  shareLink,
  sizeText,
  ZIP_NAME,
  DOWNLOAD_NAME,
  type ExtensionInfo,
  type InfoFetch,
  type ShareDeps,
} from "./load";
import { ESPN_STEPS, NEEDS_COMPUTER, SEND_LINK } from "./espn-words";
import { NeedsChrome } from "./NeedsChrome";

export interface GetExtensionProps {
  readonly origin: string;
  readonly phone: boolean;
  /** Safari or Firefox on a computer (`needsChrome`). */
  readonly chrome?: boolean;
  readonly fetch: InfoFetch;
  readonly share?: ShareDeps["share"] | undefined;
  readonly copy?: ShareDeps["copy"] | undefined;
  /** The version in the folder name of the install steps (default: the zip's own). */
  readonly folderFor?: (version: string) => string;
}

const folderOf = (version: string): string => `Handcuff-${version}`;

/** What you get, drawn: a draft room in a browser window with the Handcuff panel beside it. */
function RoomArt(): JSX.Element {
  const cells = ["RB", "WR", "RB", "WR", "TE", "WR", "QB", "RB", "WR", "RB", "", ""];
  return (
    <div class="ote-art" aria-hidden="true">
      <span class="ote-art-bar">
        <i />
        <i />
        <i />
        <b />
      </span>
      <span class="ote-art-board">
        {cells.map((pos, i) => (
          <i key={i} class="ot-hue" data-pos={pos}>
            {pos}
          </i>
        ))}
      </span>
      <span class="ote-art-panel">
        <strong>Your pick</strong>
        <em />
        <u style={{ width: "86%" }} />
        <u style={{ width: "62%" }} />
        <u style={{ width: "44%" }} />
      </span>
    </div>
  );
}

/** On a phone: a computer is needed, and the link can be sent there. Meanwhile, the sample. */
function PhoneNotice(props: {
  readonly url: string;
  readonly share: ShareDeps["share"] | undefined;
  readonly copy: ShareDeps["copy"] | undefined;
}): JSX.Element {
  const [shared, setShared] = useState("");
  return (
    <div class="ote-phone" role="group" aria-label="You need a computer">
      <p>
        <strong>{NEEDS_COMPUTER.first}</strong> {NEEDS_COMPUTER.then}
      </p>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        onClick={() => {
          void shareLink({ url: props.url, share: props.share, copy: props.copy }).then(setShared);
        }}
      >
        {SEND_LINK}
      </button>
      <p role="status" aria-live="polite">
        {shared}
      </p>
      <a class="ot-btn" href="../sample/">
        See a sample league
      </a>
    </div>
  );
}

/** What to do there, in short, as the League page says it after signing in. */
function OnTheComputer(): JSX.Element {
  return (
    <details class="ote-anyway">
      <summary>On the computer: three steps</summary>
      <ol class="ote-steps">
        {Object.values(ESPN_STEPS).map(({ title, text }) => (
          <li key={title}>
            <span>
              <strong>{title}</strong>
              <br />
              {text}
            </span>
          </li>
        ))}
      </ol>
    </details>
  );
}

/** How to tell it worked, and how a newer one gets in. */
function After(): JSX.Element {
  return (
    <div class="ote-after">
      <section class="ots-card" aria-labelledby="ote-worked">
        <h2 id="ote-worked">Check it worked</h2>
        <p>
          Open your league on ESPN (your team or the league home) and wait a few seconds. Then open
          the <a href="../league/">League page</a> and choose ESPN: your league is listed there. The
          toolbar button on any page says what that page is.
        </p>
      </section>
      <section class="ots-card" aria-labelledby="ote-update">
        <h2 id="ote-update">Updating it</h2>
        <p>
          Chrome can't update an extension installed this way by itself. About a day after a newer
          one is ready, the toolbar button shows a "!" and the settings page says so. Download the
          zip again, replace the folder's contents with the new folder's, then press the round arrow
          on chrome://extensions. You stay signed in.
        </p>
      </section>
    </div>
  );
}

/** What the page is for: on a phone what comes of it, on a computer what it does. */
function Intro({ phone }: { readonly phone: boolean }): JSX.Element {
  if (phone)
    return (
      <p>
        Bring your ESPN league here: who to take on draft night, then your lineup, waivers and
        trades every week. Sleeper leagues need no extension.
      </p>
    );
  return (
    <p>
      Handcuff's Chrome extension reads your ESPN draft room and your ESPN league, which ESPN shares
      no other way. Sleeper leagues need no extension.
    </p>
  );
}

/** The zip, and its version and checksum. */
function Download(props: {
  readonly info: ExtensionInfo | null | undefined;
  readonly primary: boolean;
}): JSX.Element {
  const { info } = props;
  return (
    <>
      <p>
        <a
          class="ot-btn ote-download"
          data-wrap="true"
          data-kind={props.primary ? "primary" : undefined}
          href={`./${ZIP_NAME}`}
          download={DOWNLOAD_NAME}
        >
          Download the extension
        </a>
      </p>
      <p class="ots-meaning" id="ote-version">
        {info === undefined
          ? "Looking up the version…"
          : info === null
            ? "A small zip file."
            : `Version ${info.version}, ${sizeText(info.size)}.`}
      </p>
      {info && (
        <details class="ote-check">
          <summary>For checking the download</summary>
          <p>SHA-256 {info.sha256}</p>
        </details>
      )}
    </>
  );
}

function Steps({ folder }: { readonly folder: string }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="ote-install">
      <h2 id="ote-install">Install it (about two minutes)</h2>
      <ol class="ote-steps">
        {installList(folder).map((step) => (
          <li key={step}>{step}</li>
        ))}
      </ol>
    </section>
  );
}

export function GetExtensionApp(props: GetExtensionProps): JSX.Element {
  const [info, setInfo] = useState<ExtensionInfo | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    void loadInfo(props.fetch).then((found) => {
      if (live) setInfo(found);
    });
    return () => {
      live = false;
    };
  }, [props.fetch]);
  const url = `${props.origin}${EXTENSION_PAGE}`;
  const folder = (props.folderFor ?? folderOf)(info?.version ?? "x.y.z");
  // On a phone the file is no use to most: it waits, closed, under the way to a computer.
  const download = <Download info={info} primary={!props.phone && props.chrome !== true} />;
  const steps = <Steps folder={folder} />;
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading={null} />
      <section class="ote-top" aria-label="What it is for">
        <div class="ote-get">
          <PageTitle>Get the Chrome extension</PageTitle>
          <Intro phone={props.phone} />
          {props.phone && <PhoneNotice url={url} share={props.share} copy={props.copy} />}
          {props.chrome === true && <NeedsChrome class="ote-phone" url={url} copy={props.copy} />}
          {!props.phone && download}
        </div>
        <RoomArt />
      </section>
      {props.phone ? (
        <>
          <OnTheComputer />
          <details class="ote-anyway">
            <summary>Install it on this device anyway</summary>
            {download}
            {steps}
            <After />
          </details>
        </>
      ) : (
        <>
          {steps}
          <After />
        </>
      )}
      <SiteFooter />
    </div>
  );
}
