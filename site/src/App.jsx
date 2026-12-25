import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { IconBrandGithub, IconMenu, IconPlayerPlay, IconX } from "@tabler/icons-react";
import mask from "./assets/mark.webp";
import waves from "./assets/waves.webp";
import { CopyDialog, Film, HowItWorks } from "./Controls.jsx";
import { Trace } from "./Trace.jsx";
import { RightCount } from "./RightCount.jsx";
import { HiddenBackup } from "./HiddenBackup.jsx";
import { PipelineEntry, ZeroSeenEntry } from "./Entries.jsx";
import { Playground } from "./Playground.jsx";
import { About, Docs } from "./Docs.jsx";
import { library } from "./examples.js";
import { PendingPage, usePage } from "./Pages.jsx";
import { loadProgress, saveProgress } from "./progress.js";
import { labRoute, localCaseRoute, readPage, repository, resultRoute } from "./links.js";

// These sections replace the home page and load on demand from Pages.jsx.
// Each has a title and a skip link name.
const pages = {
  "release-gate": ["Release gate · ButDidIt?", "release gate"],
  lab: ["Agent lab · ButDidIt?", "agent lab"],
  results: ["Real agent results · ButDidIt?", "results"],
  challenge: ["Would you approve it? · ButDidIt?", "challenge"],
  pipeline: ["Would you let this agent deploy? · ButDidIt?", "CI gate"],
  "zero-seen": ["Zero seen. One was there. · ButDidIt?", "scan demo"],
  "rc19-results": ["RC19 agent results · ButDidIt?", "RC19 results"],
};

function Header({section}) {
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
    <a className="brand" href="#home" aria-label="ButDidIt? home">
      <img src={mask} alt="" width="90" height="60"/>ButDidIt?
    </a>
    <div ref={navRef} className="nav-wrap">
      <button type="button" className="icon-button menu-toggle" ref={trigger} aria-expanded={menu}
        aria-controls="page-nav" aria-label={menu ? "Close menu" : "Open menu"} onClick={() => setMenu(!menu)}>
        {menu ? <IconX aria-hidden/> : <IconMenu aria-hidden/>}
      </button>
      <nav id="page-nav" aria-label="Main navigation" className={menu ? "open" : ""} onClick={() => setMenu(false)}>
        <a href="#challenge" className="challenge-nav" aria-current={section === "challenge" ? "page" : undefined}>Challenge</a>
        <a href="#pipeline" className="pipeline-nav" aria-current={section === "pipeline" ? "page" : undefined}>CI gate</a>
        <a href="#release-gate" aria-current={section === "release-gate" ? "page" : undefined}>Release gate</a>
        <a href="#lab" aria-current={section === "lab" ? "page" : undefined}>Agent lab</a>
        <a href="#results" aria-current={section === "results" ? "page" : undefined}>Results</a>
        <a href="#playground">Playground</a>
        <a href="#docs">Docs</a>
        <a href="#about">About</a>
        <a className="source-link" href={repository} aria-label="View on GitHub"><IconBrandGithub size={21} aria-hidden/>GitHub</a>
      </nav>
    </div>
  </header>;
}

function Hero({watch}) {
  return <section className="hero" aria-labelledby="question">
    <img className="waves" src={waves} alt="" width="2156" height="729" fetchPriority="high"/>
    <h1 id="question">Check what <br className="phone"/>your AI agent <br/><strong>actually did.</strong></h1>
    <p className="subhead">ButDidIt is a free, open-source Python CLI and library. It compares an agent’s claim with records of its tool calls.</p>
    <dl className="hero-example" aria-label="Example">
      <div><dt>Example claim</dt><dd>“No backups found.”</dd></div>
      <div><dt>Tool record</dt><dd>Search stopped after 3 of 4 folders</dd></div>
      <div><dt>ButDidIt</dt><dd className="hold">Unknown. Zero isn’t proven.</dd></div>
    </dl>
    <div className="actions">
      <button type="button" className="primary" onClick={watch} aria-haspopup="dialog"><IconPlayerPlay aria-hidden stroke={2}/>Watch 30s demo</button>
      <a className="secondary" href="#results">See real agent results</a>
    </div>
    <p className="hero-scope">It checks whether a search really found nothing or a write happened exactly once. Your tools record the calls, and ButDidIt reads those records afterward. It does not monitor agents or block their actions.</p>
    <p className="hero-vibes">Are we running on <strong>evidence</strong> or <em>vibes?</em></p>
  </section>;
}

function MoreDemos() {
  return <div className="demo-path">
    <a className="count-jump" href="#hidden-backup">Find the backup <span aria-hidden>↘</span></a>
    <a className="count-jump" href="#right-count">Count the reads <span aria-hidden>↘</span></a>
    <a className="gate-jump" href="#challenge">Take the challenge <span aria-hidden>→</span></a>
    <a className="gate-jump" href="#release-gate">Try the release gate <span aria-hidden>→</span></a>
  </div>;
}

export function App() {
  const [route, setRoute] = useState(() => readPage(window.location.href, history.state?.butDidItCase));
  const [game, setGame] = useState(() => loadProgress());
  const [saved, setSaved] = useState(true);
  useLayoutEffect(() => { setSaved(saveProgress(game)); }, [game]);
  const page = Object.hasOwn(pages, route.section) ? route.section : null;
  const [title, skip] = page ? pages[page] : ["ButDidIt? · Check what your AI agent actually did", "playground"];
  const {View, failed} = usePage(page);
  // The route that last took focus. A page that finishes loading late must not take it again.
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
      setRoute(current => readPage(href, saved === undefined ? current.id : saved));
    };
    window.addEventListener("popstate", restore);
    window.addEventListener("hashchange", restore);
    return () => {
      window.removeEventListener("popstate", restore);
      window.removeEventListener("hashchange", restore);
    };
  }, []);
  useEffect(() => {
    document.title = title;
    if (route.jump === false || !route.section) return;
    // A link to one result opens its calls instead of the page introduction.
    const run = View && page === "results" && route.task;
    const frame = requestAnimationFrame(() => {
      const target = document.getElementById(run ? "result-run" : route.section);
      if (!target) return;
      // The loading message held focus until the page replaced it. If the reader has
      // moved to another control since then, leave them there.
      if (placed.current === route && document.activeElement !== document.body) return;
      placed.current = route;
      target.focus({preventScroll: true});
      if (page && !run) window.scrollTo(0, 0);
      else target.scrollIntoView({block: "start"});
    });
    return () => cancelAnimationFrame(frame);
  }, [route, page, title, View]);
  const props = {
    "release-gate": {manual, timing: route.timing, choose: selectTiming},
    pipeline: {manual},
    lab: {manual, task: route.task, choose: selectTask},
    results: {task: route.task, choose: selectResult},
    challenge: {game, setGame, saved, manual, inspect, entries, setEntries},
  }[page];
  return <div className="shell" id="home" tabIndex={-1}>
    <a className="skip" href={"#" + (page ?? "playground")} onClick={page ? e => {
      e.preventDefault();
      document.getElementById(page)?.focus();
    } : undefined}>Skip to the {skip}</a>
    <Header section={route.section}/>
    <main>
      {page && (View ? <View {...props}/> : <PendingPage key={page} page={page} name={skip} failed={failed}/>)}
      {!page && <>
        <Hero watch={open("film")}/>
        <ZeroSeenEntry/>
        <PipelineEntry/>
        <Trace manual={manual} inspect={inspect}/>
        <MoreDemos/>
        <HiddenBackup manual={manual} watch={open("film")}/>
        <RightCount manual={manual} watch={open("count-film")}/>
        <Playground item={route.id ? library[route.id] : null} pick={pick} manual={manual}
          how={open("how")} resume={game.answers.length > 0}/>
        <Docs manual={manual} watchGit={open("git-film")}/>
      </>}
    </main>
    {!page && <About/>}
    {dialog?.kind === "how" && <HowItWorks close={close} inspect={() => inspect("retry-folder")}/>}
    {dialog?.kind === "count-film" && <Film count close={close} inspect={() => setDialog(null)}/>}
    {dialog?.kind === "film" && <Film close={close} inspect={() => setDialog(null)}/>}
    {dialog?.kind === "git-film" && <Film git close={close} inspect={() => inspect("git-B-retry")}/>}
    {dialog?.kind === "copy" && <CopyDialog dialog={dialog} close={close}/>}
  </div>;
}
