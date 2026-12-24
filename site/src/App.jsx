import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { IconBrandGithub, IconCircleCheck, IconMenu, IconPlayerPlay, IconTrophy, IconX } from "@tabler/icons-react";
import mask from "./assets/mark.webp";
import waves from "./assets/waves.webp";
import { CopyDialog, Film, HowItWorks } from "./Controls.jsx";
import { Trace } from "./Trace.jsx";
import { ReleaseGate } from "./ReleaseGate.jsx";
import { RightCount } from "./RightCount.jsx";
import { HiddenBackup } from "./HiddenBackup.jsx";
import { Playground } from "./Playground.jsx";
import { About, Docs } from "./Docs.jsx";
import { library } from "./examples.js";
import { AgentLab } from "./Lab.jsx";
import { Challenge } from "./Challenge.jsx";
import { loadProgress, saveProgress } from "./progress.js";
import { labRoute, localCaseRoute, readPage, repository } from "./links.js";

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
        <a href="#release-gate" aria-current={section === "release-gate" ? "page" : undefined}>Release gate</a>
        <a href="#lab" aria-current={section === "lab" ? "page" : undefined}>Agent lab</a>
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
    <div className="statement"><IconCircleCheck aria-hidden stroke={1.7}/>Your agent says it’s done.</div>
    <h1 id="question">Are we running <br className="phone"/>on <br className="wide"/><strong>evidence</strong> <br className="phone"/>or <em>vibes?</em></h1>
    <p className="subhead"><span className="hero-claims"><q>I found nothing.</q> <q>I wrote it exactly once.</q></span> Check both claims against <br className="phone"/>your tool receipts.</p>
    <div className="actions">
      <button type="button" className="primary" onClick={watch} aria-haspopup="dialog"><IconPlayerPlay aria-hidden stroke={2}/>Watch 30s demo</button>
      <a className="secondary" href="#challenge"><IconTrophy aria-hidden stroke={1.75}/>Take the challenge</a>
    </div>
    <div className="demo-path">
      <a className="count-jump" href="#hidden-backup">Find the backup <span aria-hidden>↘</span></a>
      <a className="count-jump" href="#right-count">Count the reads <span aria-hidden>↘</span></a>
      <a className="gate-jump" href="#release-gate">Try the release gate <span aria-hidden>→</span></a>
    </div>
  </section>;
}

export function App() {
  const [route, setRoute] = useState(() => readPage(window.location.href, history.state?.butDidItCase));
  const [game, setGame] = useState(() => loadProgress());
  const [saved, setSaved] = useState(true);
  useLayoutEffect(() => { setSaved(saveProgress(game)); }, [game]);
  const playing = route.section === "challenge";
  const lab = route.section === "lab";
  const gate = route.section === "release-gate";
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
  const selectTask = task => {
    const url = new URL(labRoute(task), window.location.href);
    if (url.href === window.location.href) return;
    history.pushState(history.state, "", url);
    setRoute(current => ({...current, task, jump: false}));
  };
  const selectTiming = timing => {
    const url = new URL("#release-gate/" + timing, window.location.href);
    if (url.href === window.location.href) return;
    history.pushState(history.state, "", url);
    setRoute(current => ({...current, timing, jump: false}));
  };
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
    document.title = gate ? "Release gate · ButDidIt?" : lab ? "Agent lab · ButDidIt?" : playing ? "Would you approve it? · ButDidIt?" : "ButDidIt? · Evidence or vibes?";
    if (route.jump === false || !route.section) return;
    const frame = requestAnimationFrame(() => {
      const target = document.getElementById(route.section);
      if (!target) return;
      target.focus({preventScroll: true});
      if (playing || lab || gate) window.scrollTo(0, 0);
      else target.scrollIntoView({block: "start"});
    });
    return () => cancelAnimationFrame(frame);
  }, [route, playing, lab, gate]);
  return <div className="shell" id="home" tabIndex={-1}>
    <a className="skip" href={gate ? "#release-gate" : lab ? "#lab" : playing ? "#challenge" : "#playground"}
      onClick={gate || (lab && route.task) ? e => {
        e.preventDefault();
        document.getElementById(gate ? "release-gate" : "lab")?.focus();
      } : undefined}>
      Skip to the {gate ? "release gate" : lab ? "agent lab" : playing ? "challenge" : "playground"}
    </a>
    <Header section={route.section}/>
    <main>
      {gate ? <ReleaseGate manual={manual} timing={route.timing} choose={selectTiming}/> : lab ? <AgentLab manual={manual} task={route.task} choose={selectTask}/> : playing ? <Challenge game={game} setGame={setGame} saved={saved} manual={manual} inspect={inspect}
        entries={entries} setEntries={setEntries}/> : <>
        <Hero watch={open("film")}/>
        <Trace manual={manual} inspect={inspect}/>
        <HiddenBackup manual={manual} watch={open("film")}/>
        <RightCount manual={manual} watch={open("count-film")}/>
        <Playground item={route.id ? library[route.id] : null} pick={pick} manual={manual}
          how={open("how")} resume={game.answers.length > 0}/>
        <Docs manual={manual} watchGit={open("git-film")}/>
      </>}
    </main>
    {!playing && !lab && !gate && <About/>}
    {dialog?.kind === "how" && <HowItWorks close={close} inspect={() => inspect("retry-folder")}/>}
    {dialog?.kind === "count-film" && <Film count close={close} inspect={() => setDialog(null)}/>}
    {dialog?.kind === "film" && <Film close={close} inspect={() => setDialog(null)}/>}
    {dialog?.kind === "git-film" && <Film git close={close} inspect={() => inspect("git-B-retry")}/>}
    {dialog?.kind === "copy" && <CopyDialog dialog={dialog} close={close}/>}
  </div>;
}
