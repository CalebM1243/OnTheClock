/**
 * The front page's picture of the panel, which becomes a short silent clip once the page is
 * done. The still is drawn first and stays; the clip's first frame is the same picture, so
 * nothing moves or flashes when it starts. The clip is asked for only after the page has
 * loaded, while the picture is on screen, and never for someone who asked for less motion
 * or less data, or is on a slow connection: they keep the still.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

interface Connection {
  readonly saveData?: boolean;
  readonly effectiveType?: string;
}

/** Whether this visit may play the clip at all. */
export function mayPlay(): boolean {
  if (typeof matchMedia !== "function" || typeof IntersectionObserver !== "function") return false;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  const line = (navigator as { readonly connection?: Connection }).connection;
  return line?.saveData !== true && !/2g|3g/.test(line?.effectiveType ?? "");
}

export function Clip(props: {
  readonly still: string;
  readonly clip: string;
  readonly alt: string;
}): JSX.Element {
  const box = useRef<HTMLDivElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [wanted, setWanted] = useState(false);
  const [onScreen, setOnScreen] = useState(false);
  const [started, setStarted] = useState(false);
  const [stopped, setStopped] = useState(false);

  useEffect(() => {
    const element = box.current;
    if (element === null || !mayPlay()) return;
    const watch = new IntersectionObserver(
      ([entry]) => {
        const seen = entry?.isIntersecting === true;
        setOnScreen(seen);
        if (seen) setWanted(true);
      },
      { threshold: 0.4 },
    );
    const begin = (): void => watch.observe(element);
    if (document.readyState === "complete") begin();
    else window.addEventListener("load", begin, { once: true });
    return () => {
      window.removeEventListener("load", begin);
      watch.disconnect();
    };
  }, []);

  useEffect(() => {
    const element = video.current;
    if (element === null) return;
    element.muted = true; // a phone starts only a silent clip by itself
    if (onScreen && !stopped) void element.play().catch(() => undefined);
    else element.pause();
  }, [wanted, onScreen, stopped]);

  return (
    <div class="otf-shot" ref={box}>
      <img class="otf-picture" src={props.still} width={390} height={664} alt={props.alt} />
      {wanted ? (
        <video
          ref={video}
          class="otf-clip"
          src={props.clip}
          data-started={started}
          width={390}
          height={664}
          muted
          loop
          playsInline
          disablePictureInPicture
          aria-hidden="true"
          tabIndex={-1}
          onPlaying={() => setStarted(true)}
        />
      ) : null}
      {started ? (
        <button
          type="button"
          class="otf-clip-stop"
          aria-label={stopped ? "Play the clip" : "Pause the clip"}
          onClick={() => setStopped(!stopped)}
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true">
            <path d={stopped ? "M8 5v14l11-7z" : "M7 5h4v14H7zM13 5h4v14h-4z"} />
          </svg>
        </button>
      ) : null}
    </div>
  );
}
