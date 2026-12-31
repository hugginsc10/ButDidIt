import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { IconBrandGithub, IconMenu, IconPlayerPlay, IconX } from "@tabler/icons-react";
import mask from "./assets/mark.webp";
import waves from "./assets/waves.webp";
import { ArrowLink, CopyDialog, Film, HowItWorks } from "./Controls.jsx";
import { Trace } from "./Trace.jsx";
import { RightCount } from "./RightCount.jsx";
import { HiddenBackup } from "./HiddenBackup.jsx";
import { PipelineEntry, ZeroSeenEntry } from "./Entries.jsx";
import { Playground } from "./Playground.jsx";
import { About, Docs, Footer } from "./Docs.jsx";
import { library } from "./examples.js";
import { PendingPage, usePage } from "./Pages.jsx";
import { scheduleRouteFocus } from "./routeFocus.js";
import { loadProgress, saveProgress } from "./progress.js";
import {
  labRoute, localCaseRoute, pageHref, pathSection, readPage, repository, restorePage, resultRoute,
  site, siteRootPrefix, subpages,
} from "./links.js";

// These sections replace the home page and load on demand from Pages.jsx.
// Each has a title and a skip link name.
const pages = {
  scope: ["Did your AI agent stay in scope? · ButDidIt?", "scope check"],
  "one-receipt": ["One search. Two replies. · ButDidIt?", "chat example"],
  "release-gate": ["SQLite release gate and delayed retry demo · ButDidIt?", "release gate"],
  overlap: ["Two callers. One delivery. Two rows? · ButDidIt?", "two-writer demo"],
  contention: ["No rows changed. Why the lock error? · ButDidIt?", "SQLite reader demo"],
  lab: ["Agent lab: Git search and SQLite write tasks · ButDidIt?", "agent lab"],
  results: ["Real agent results · ButDidIt?", "results"],
  challenge: ["Would you approve it? 10-case AI agent challenge · ButDidIt?", "challenge"],
  pipeline: ["Would you let this agent deploy? GitHub Actions CI gate · ButDidIt?", "CI gate"],
  "zero-seen": ["Zero seen. One was there. · ButDidIt?", "scan demo"],
  "rc19-results": ["24 live coding agent sessions · ButDidIt?", "RC19 results"],
};

function Header({section, href}) {
  const [menu, setMenu] = useState(false);
  const navRef = useRef(null);
  const trigger = useRef(null);
  useEffect(() => {
    if (!menu) return;
    const outside = e => {if (!navRef.current?.contains(e.target)) setMenu(false);};
    const escape = e => {if (e.key === "Escape") {setMenu(false); trigger.current?.focus();}};
    window.addEventListener("pointerdown", outside);
    window.addEventListener("focusin", outside);
    window.addEventListener("keydown", escape);
    return () => {
      window.removeEventListener("pointerdown", outside);
      window.removeEventListener("focusin", outside);
      window.removeEventListener("keydown", escape);
    };
  }, [menu]);
  return <header className="site-head">
    <a className="brand" href={pageHref("home", href)} aria-label="ButDidIt? home">
      <img src={mask} alt="" width="90" height="60"/>ButDidIt?
    </a>
    <div ref={navRef} className="nav-wrap">
      <button type="button" className="icon-button menu-toggle" ref={trigger} aria-expanded={menu}
        aria-controls="page-nav" aria-label={menu ? "Close menu" : "Open menu"} onClick={() => setMenu(!menu)}>
        {menu ? <IconX aria-hidden/> : <IconMenu aria-hidden/>}
      </button>
      <nav id="page-nav" aria-label="Main navigation" className={menu ? "open" : ""} onClick={() => setMenu(false)}>
        <a href={pageHref("challenge", href)} className="challenge-nav" aria-current={section === "challenge" ? "page" : undefined}>Challenge</a>
        <a href={pageHref("pipeline", href)} className="pipeline-nav" aria-current={section === "pipeline" ? "page" : undefined}>CI gate</a>
        <a href={pageHref("release-gate", href)} aria-current={section === "release-gate" ? "page" : undefined}>Release gate</a>
        <a href={pageHref("lab", href)} aria-current={section === "lab" ? "page" : undefined}>Agent lab</a>
        <a href={pageHref("results", href)} aria-current={section === "results" ? "page" : undefined}>Results</a>
        <a href={pageHref("playground", href)}>Playground</a>
        <a href={pageHref("docs", href)}>Docs</a>
        <a href={pageHref("about", href)}>About</a>
        <a className="source-link" href={repository} aria-label="View on GitHub"><IconBrandGithub size={21} aria-hidden/>GitHub</a>
      </nav>
    </div>
  </header>;
}

function Hero({watch, href}) {
  return <section className="hero" aria-labelledby="question">
    <img className="waves" src={waves} alt="" width="2156" height="729" fetchPriority="high"/>
    <a className="lock-entry" href={pageHref("overlap", href)}><b>New demo</b> <span>Two callers. One delivery. Two rows?</span> <span aria-hidden>→</span></a>
    <h1 id="question">Check what <br className="phone"/>your AI agent <br/><strong>actually did.</strong></h1>
    <p className="subhead">ButDidIt is a free, open-source Python CLI and library. It compares an agent’s claim with records of its tool calls.</p>
    <dl className="hero-example" aria-label="Example">
      <div><dt>Example claim</dt><dd>“No backups found.”</dd></div>
      <div><dt>Tool record</dt><dd>Search stopped after 3 of 4 folders</dd></div>
      <div><dt>ButDidIt</dt><dd className="hold">Unknown. Zero isn’t proven.</dd></div>
    </dl>
    <div className="actions">
      <button type="button" className="primary" onClick={watch} aria-haspopup="dialog"><IconPlayerPlay aria-hidden stroke={2}/>Watch 30s demo</button>
      <a className="secondary" href={pageHref("results", href)}>See real agent results</a>
    </div>
    <p className="hero-scope">Check a search, a write or the limits you set on file edits. Your tools supply the evidence. <a className="inline-link" href={pageHref("scope/receipts", href)}>Inspect a retry before you say “done”.</a></p>
    <ArrowLink className="text-link chat-link" href={pageHref("one-receipt", href)}>Would your chat approve it? Try one receipt</ArrowLink>
    <ArrowLink className="text-link scope-link" href={pageHref("scope/prevent", href)}>92 edits. Can you stop the wrong one?</ArrowLink>
    <p className="hero-vibes">Are we running on <strong>evidence</strong> or <em>vibes?</em></p>
  </section>;
}

function MoreDemos({href}) {
  return <div className="demo-path">
    <a className="count-jump" href={pageHref("hidden-backup", href)}>Find the backup <span aria-hidden>↘</span></a>
    <a className="count-jump" href={pageHref("right-count", href)}>Count the reads <span aria-hidden>↘</span></a>
    <a className="count-jump" href={pageHref("contention", href)}>Hold a read lock <span aria-hidden>↘</span></a>
    <a className="gate-jump" href={pageHref("challenge", href)}>Take the challenge <span aria-hidden>→</span></a>
    <a className="gate-jump" href={pageHref("release-gate", href)}>Try the release gate <span aria-hidden>→</span></a>
  </div>;
}

export function App({initialHref, initialView} = {}) {
  const browser = typeof window !== "undefined" ? window : undefined;
  const startHref = initialHref ?? browser?.location?.href ?? site;
  const [route, setRoute] = useState(() => readPage(startHref, browser?.history?.state?.butDidItCase));
  const [game, setGame] = useState(() => (initialHref ? {index: 0, answers: []} : loadProgress()));
  const [saved, setSaved] = useState(true);
  useLayoutEffect(() => { setSaved(saveProgress(game)); }, [game]);
  const page = Object.hasOwn(pages, route.section) ? route.section : null;
  const [title, skip] = page ? pages[page] : ["ButDidIt? · Check what your AI agent actually did", "playground"];
  const loadedView = usePage(initialView ? null : page);
  const View = initialView ?? loadedView.View;
  const failed = initialView ? false : loadedView.failed;
  // Only the indexable build has real subdirectories. Keep fragment links
  // when a standalone file or the private preview is served over HTTP.
  const fragmentsOnly = !initialHref && (browser?.__BDI_FILES__
    || browser?.document?.querySelector?.('meta[name="robots"][content*="noindex"]'));
  const currentHref = fragmentsOnly ? undefined : startHref;
  // Track focus across the loading message and its replacement.
  const placed = useRef(null);
  // Keep scored comparisons across receipt visits. Never persist pasted replies.
  const [entries, setEntries] = useState([]);
  const [dialog, setDialog] = useState(null);
  const opener = useRef(null);
  const open = kind => event => {
    opener.current = event.currentTarget;
    setDialog({kind});
  };
  const manual = (origin, text, label) => {
    opener.current = origin;
    setDialog({kind: "copy", text, label});
  };
  const close = () => {
    setDialog(null);
    requestAnimationFrame(() => opener.current?.focus({preventScroll: true}));
  };
  const pick = (id, jump = false) => {
    setDialog(null);
    const url = new URL(localCaseRoute(window.location.href, id), window.location.href);
    if (url.href !== window.location.href) history.pushState(null, "", url);
    setRoute({...readPage(url.href), jump});
  };
  const go = (hash, change) => {
    const url = new URL(hash, window.location.href);
    if (url.href === window.location.href) return;
    history.pushState(history.state, "", url);
    setRoute(current => ({...current, ...change, jump: false}));
  };
  const selectTask = task => go(labRoute(task), {task});
  const selectResult = task => go(resultRoute(task), {task});
  const selectTiming = timing => go("#release-gate/" + timing, {timing});
  const inspect = id => pick(id, true);
  // Keep internal navigation instant in http(s) builds while preserving real crawlable URLs.
  const navigate = event => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const anchor = event.target.closest?.("a[href]");
    if (!anchor || anchor.hasAttribute("download") || (anchor.target && anchor.target !== "_self")) return;
    const raw = anchor.getAttribute("href");
    if (fragmentsOnly || window.location.protocol === "file:") {
      // The deep link and focus target have different names. Repeating the
      // same fragment need not fire a navigation event in a standalone file.
      if (raw?.startsWith("#scope/") && anchor.href === window.location.href) {
        event.preventDefault();
        setRoute(current => ({...current, jump: true}));
      }
      return;
    }
    if (!raw || /^(?:https?:|mailto:|data:|blob:)/i.test(raw)) return;
    const next = new URL(anchor.href, window.location.href);
    if (next.origin !== window.location.origin) return;
    const rootUrl = new URL(siteRootPrefix(window.location.href), window.location.href);
    const rawHash = raw.startsWith("#") ? raw.slice(1) : "";
    let target = next;
    if (rawHash === "home") {
      target = rootUrl;
    } else if (subpages.includes(rawHash)) {
      target = new URL(rawHash + "/", rootUrl);
    } else if (rawHash && pathSection(window.location.href)
      && rawHash !== pathSection(window.location.href)
      && !rawHash.startsWith(pathSection(window.location.href) + "/")) {
      target = new URL("#" + rawHash, rootUrl);
    }
    if (!pathSection(target) && !target.hash && target.pathname !== rootUrl.pathname) return;
    event.preventDefault();
    setDialog(null);
    if (target.href !== window.location.href) history.pushState(null, "", target);
    setRoute({...readPage(target.href), jump: true});
  };
  useLayoutEffect(() => {
    // A standalone file has one fragment for both sections and cases. Keep
    // just the public ID on each entry so Back restores that entry's receipt.
    if (window.location.protocol === "file:" && history.state?.butDidItCase !== route.id) {
      history.replaceState({...history.state, butDidItCase: route.id}, "");
    }
  }, [route]);
  useEffect(() => {
    const restore = () => {
      setDialog(null);
      const href = window.location.href;
      const saved = history.state?.butDidItCase;
      setRoute(current => restorePage(href, current, saved));
    };
    window.addEventListener("popstate", restore);
    window.addEventListener("hashchange", restore);
    return () => {
      window.removeEventListener("popstate", restore);
      window.removeEventListener("hashchange", restore);
    };
  }, []);
  useEffect(() => {
    const icon = document.querySelector?.('link[rel="icon"]');
    if (icon && window.location.protocol !== "file:") icon.setAttribute("href", mask);
  }, []);
  useLayoutEffect(() => {
    document.title = title;
    const canonical = document.querySelector?.('link[rel="canonical"]');
    if (canonical && window.location.protocol !== "file:") {
      canonical.setAttribute("href", page ? site + page + "/" : site);
    }
    if (route.jump === false || (!route.section && route.jump !== true)) return;
    // Deep links focus the requested evidence after its page has loaded.
    const detail = page === "results" && route.task ? "result-run"
      : page === "scope" && route.receipts ? "scope-receipts"
      : page === "scope" && route.study ? "scope-study"
      : page === "scope" && route.procedure ? "scope-procedure"
      : page === "scope" && route.handoff ? "scope-handoff"
      : page === "scope" && route["tool-names"] ? "scope-tool-names"
      : page === "scope" && route["disclosure-study"] ? "scope-disclosure-study"
      : page === "scope" && route.disclosure ? "scope-disclosure"
      : page === "scope" && route.closure ? "scope-closure"
      : page === "scope" && route.prevent ? "scope-prevent"
      : page === "scope" && route["prevent-study"] ? "scope-prevent-study"
      : page === "scope" && route.block ? "scope-block"
      : page === "scope" && route["block-study"] ? "scope-block-study"
      : page === "scope" && route.buried ? "scope-buried"
      : page === "scope" && route.stop ? "scope-stop"
      : page === "scope" && route["stop-study"] ? "scope-stop-study"
      : page === "scope" && route.writes ? "scope-writes" : null;
    const destination = View && detail;
    return scheduleRouteFocus({
      id: destination || route.section || "home",
      top: (page && !destination) || !route.section || route.section === "home",
      route, placed,
    });
  }, [route, page, title, View]);
  const props = {
    scope: {manual, href: currentHref},
    "one-receipt": {manual, href: currentHref},
    "release-gate": {manual, timing: route.timing, choose: selectTiming, href: currentHref},
    overlap: {manual, href: currentHref},
    contention: {manual, href: currentHref},
    pipeline: {manual},
    lab: {manual, task: route.task, choose: selectTask},
    results: {task: route.task, choose: selectResult, href: currentHref},
    challenge: {game, setGame, saved, manual, inspect, entries, setEntries},
  }[page];
  return <div className="shell" id="home" tabIndex={-1} onClick={navigate}>
    <a className="skip" href={"#" + (page ?? "playground")} onClick={page ? e => {
      e.preventDefault();
      document.getElementById(page)?.focus();
    } : undefined}>Skip to the {skip}</a>
    <Header section={route.section} href={currentHref}/>
    <main>
      {page && (View ? <View {...props}/> : <PendingPage key={page} page={page} name={skip} failed={failed}/>)}
      {!page && <>
        <Hero watch={open("film")} href={currentHref}/>
        <ZeroSeenEntry/>
        <PipelineEntry/>
        <Trace manual={manual} inspect={inspect}/>
        <MoreDemos href={currentHref}/>
        <HiddenBackup manual={manual} watch={open("film")}/>
        <RightCount manual={manual} watch={open("count-film")}/>
        <Playground item={route.id ? library[route.id] : null} pick={pick} manual={manual}
          how={open("how")} resume={game.answers.length > 0}/>
        <Docs href={currentHref} manual={manual} watchGit={open("git-film")}/>
      </>}
    </main>
    {!page && <About href={currentHref}/>}
    <Footer href={currentHref} page={page}/>
    {dialog?.kind === "how" && <HowItWorks close={close} inspect={() => inspect("retry-folder")}/>}
    {dialog?.kind === "count-film" && <Film count close={close} inspect={() => setDialog(null)}/>}
    {dialog?.kind === "film" && <Film close={close} inspect={() => setDialog(null)}/>}
    {dialog?.kind === "git-film" && <Film git close={close} inspect={() => inspect("git-B-retry")}/>}
    {dialog?.kind === "copy" && <CopyDialog dialog={dialog} close={close}/>}
  </div>;
}
