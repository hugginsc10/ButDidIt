import { Fragment, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  IconChevronRight, IconCircleCheck, IconCircleX, IconCopy, IconCopyCheck, IconDownload,
  IconHelp, IconX, IconArrowRight,
} from "@tabler/icons-react";
import { asset } from "./downloads.js";
import portrait from "./assets/portrait.webp";
import countPortrait from "./assets/count-portrait.webp";
import hiddenPortrait from "./assets/hidden-portrait.webp";

const marks = { VERIFIED: IconCircleCheck, UNKNOWN: IconHelp, CONTRADICTED: IconCircleX };
export function Badge({value}) {
  const Mark = marks[value];
  return <span className={"badge " + value}><Mark aria-hidden stroke={1.9} />{value}</span>;
}

export function ArrowLink({href, children, className = "text-link"}) {
  // Keep the label and decorative arrow together inside the flex link.
  return <a className={className} href={href}>
    <span>{children}&nbsp;<span aria-hidden>→</span></span>
  </a>;
}

export function Download({path, children, className = "text-link", icon = true}) {
  return <a href={asset(path)} download={path.split("/").at(-1)} className={className}>
    {icon && <IconDownload size={18} stroke={1.8} aria-hidden/>}{children}
  </a>;
}

export function CopyButton({text, label, manual, caption}) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1700);
    return () => clearTimeout(timer);
  }, [copied]);
  useEffect(() => setCopied(false), [text]);
  const copy = async event => {
    const origin = event.currentTarget;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      manual(origin, text, label);
    }
  };
  const Icon = copied ? IconCopyCheck : IconCopy;
  return <button type="button" className={caption ? "copy-action" : "icon-button copy"}
    aria-label={label} title={label} onClick={copy}>
    <Icon aria-hidden stroke={1.7}/>
    {caption ? <span role="status">{copied ? "Copied!" : caption}</span>
      : <span role="status" className={copied ? "copied" : "sr-only"}>{copied ? "Copied" : ""}</span>}
  </button>;
}

export function Command({children, manual}) {
  return <div className="command">
    <code>{children.split(" ").map((word, index) =>
      <Fragment key={index}>{index > 0 ? " " : ""}<span>{word}</span></Fragment>
    )}</code>
    <CopyButton text={children} label={"Copy " + children} manual={manual}/>
  </div>;
}

function Dialog({title, close, children, wide = false}) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    dialog.querySelector("textarea")?.focus();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} className={wide ? "cinema" : undefined}
    aria-labelledby="dialog-title" onCancel={e => {e.preventDefault(); close();}}
    onClick={event => {if (event.target === ref.current) close();}}>
    <div className="dialog-inner">
      <div className="dialog-head">
        <h2 id="dialog-title">{title}</h2>
        <button type="button" onClick={close} className="icon-button" aria-label="Close"><IconX aria-hidden/></button>
      </div>
      {children}
    </div>
  </dialog>;
}

export function CopyDialog({dialog, close}) {
  return <Dialog title={dialog.label} close={close}>
    <p>Clipboard access is unavailable here. Select and copy the text below.</p>
    <textarea autoFocus readOnly aria-label="Text to copy" rows="7" onFocus={e => e.target.select()} value={dialog.text}/>
  </Dialog>;
}

export function HowItWorks({close, inspect}) {
  return <Dialog title="How it works" close={close}>
    <p>ButDidIt is a small Python checker with 24 reusable tests for agent searches and writes. It checks what the tools recorded.</p>
    <ol>
      <li><b>Set the task.</b> For example, check for <code>*.bak</code> in <code>src/</code> at one specific revision.</li>
      <li><b>Capture a receipt.</b> Record the folder, revision and pattern the tool actually used, plus whether it finished.</li>
      <li><b>Check the answer.</b> A zero count from another folder leaves the claim unverified. A complete retry in the right place can clear it.</li>
    </ol>
    <p>For a write, check the final number of effects. A single request can create two rows.</p>
    <button type="button" className="primary small" onClick={inspect}>Inspect a retry <IconArrowRight size={18} aria-hidden/></button>
  </Dialog>;
}

export function Film({close, inspect, git = false, count = false}) {
  const base = git ? "files/ButDidIt" : count ? "files/right-count" : "files/hidden-backup";
  const poster = git ? portrait : count ? countPortrait : hiddenPortrait;
  const title = git ? "Two searches. Zero matches." : count ? "Right count. Wrong approval." : "The hidden backup.";
  const visit = event => {
    const hash = event.currentTarget.hash;
    inspect();
    if (window.location.hash === hash) {
      requestAnimationFrame(() => document.getElementById(hash.slice(1))?.focus());
    }
  };
  const [tall] = useState(() => window.matchMedia("(max-width: 700px) and (orientation: portrait)").matches);
  const [failed, setFailed] = useState(false);
  const video = useRef(null);
  useEffect(() => {
    const player = video.current;
    // The viewer explicitly asked to watch. Native controls are the fallback
    // if a browser requires a separate play gesture.
    player.play().catch(() => {});
    return () => player.pause();
  }, []);
  return <Dialog title={title} close={close} wide>
    <video controls playsInline preload="metadata" ref={video} className={tall ? "tall" : "wide-film"}
      poster={tall ? poster : asset(git ? "files/preview.jpg" : base + ".jpg")} onError={() => setFailed(true)}
      src={asset(base + (tall ? "-vertical.mp4" : ".mp4"))}
      aria-label={"30-second demo. " + title + " Transcript below."}>
      <track kind="captions" srcLang="en" label="English" src={asset(base + ".vtt")}/>
    </video>
    {failed && <p role="alert">Playback failed. Use the transcript or download the MP4 below.</p>}
    <div className="film-links">
      {git
        ? <button type="button" className="next" onClick={inspect}>Inspect the retry <IconArrowRight aria-hidden size={18}/></button>
        : count ? <a className="next" href="#right-count" onClick={visit}>Step through the checks <IconArrowRight aria-hidden size={18}/></a>
        : <a className="next" href="#hidden-backup" onClick={visit}>Try the three steps <IconArrowRight aria-hidden size={18}/></a>}
      <Download path={base + ".mp4"}>Landscape</Download>
      <Download path={base + "-vertical.mp4"}>Vertical</Download>
    </div>
    <details className="transcript">
      <summary><IconChevronRight size={20} aria-hidden/>Transcript and captions</summary>
      {!count && <p>Electronic music and typing sounds accompany the on-screen text. There is no spoken narration.</p>}
      {count ? <>
        <p><b>00–04s</b> Right count. Wrong approval. A silent, scripted SQLite demo.</p>
        <p><b>04–10s</b> This release requires three consecutive complete checks. Each must confirm the same single row.</p>
        <p><b>10–15s</b> The first read confirms row 42. The caller asks for approval. ButDidIt verifies the count and withholds permission after only one check.</p>
        <p><b>15–20s</b> The second read stops early. The count is unknown. The streak resets.</p>
        <p><b>20–27s</b> Reads three, four and five confirm the same row. ButDidIt permits approval. There was only one write.</p>
        <p><b>27–30s</b> Replay the example offline with <code>python3 right-count.pyz</code>.</p>
      </> : git ? <>
      <p><b>00–07s</b> Two searches for <code>*.bak</code> in <code>src/</code>. Zero matches. Would you ship? Running <code>python3 two_zeros.py</code> shows A and B each reading 20,000 paths.</p>
      <p><b>07–12s</b> Only A finished. A is verified. B’s receipt shows a reader limit. Its result is unknown. Hold the all-clear.</p>
      <p><b>12–20s</b> Retry B on the same Git tree with no limit. Path 20,001 is <code>src/archive/settings.bak</code>. The evidence contradicts the claim. Withhold approval.</p>
      <p><b>20–26s</b> In a separate suite of 24 scripted cases, the weak checker matches 15 expected decisions and lets nine false approvals through. The reference checker matches all 24.</p>
      <p><b>26–30s</b> ButDidIt? Evidence or vibes? Check tool receipts with Python. Run <code>python3 two_zeros.py</code> from the source folder. Chas Huggins · MIT.</p>
      </> : <>
        <p><b>00–03s</b> Zero matches. One backup. How did that pass?</p>
        <p><b>03–11s</b> The agent claims there are no <code>*.bak</code> files in <code>src/</code>. Access to <code>archive/</code> fails. The collector drops the error and marks the search complete. The checker approves a false claim.</p>
        <p><b>11–18s</b> The collector records the error. Zero matches in an incomplete search leave the answer unknown. Withhold approval.</p>
        <p><b>18–26s</b> Restore access and retry on the same tree. The search finds <code>src/archive/settings.bak</code>. It was there all along. The claim is contradicted.</p>
        <p><b>26–30s</b> Download the CLI and run <code>python3 butdidit.pyz demo hidden-backup</code> offline.</p>
      </>}
      <Download path={base + ".vtt"}>English captions (.vtt)</Download>
    </details>
  </Dialog>;
}
