import { useEffect, useRef, useState } from "react";
import { IconBook, IconCircleCheck, IconMenu, IconPlayerPlay, IconX } from "@tabler/icons-react";
import mask from "./assets/mark.webp";
import waves from "./assets/waves.webp";
import { CopyDialog, Film, HowItWorks } from "./Controls.jsx";
import { Trace } from "./Trace.jsx";
import { Playground } from "./Playground.jsx";
import { About, Docs } from "./Docs.jsx";
import { library } from "./examples.js";

function Header() {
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
        <a href="#playground">Playground</a>
        <a href="#docs">Docs</a>
        <a href="#about">About</a>
      </nav>
    </div>
  </header>;
}

function Hero({watch, how}) {
  return <section className="hero" aria-labelledby="question">
    <img className="waves" src={waves} alt="" width="2156" height="729" fetchPriority="high"/>
    <div className="statement"><IconCircleCheck aria-hidden stroke={1.7}/>Your agent says it’s done. Your CI is green.</div>
    <h1 id="question">Are we running <br className="phone"/>on <br className="wide"/><strong>evidence</strong> <br className="phone"/>or <em>vibes?</em></h1>
    <p className="subhead">Verify AI agent claims against <br className="phone"/>what actually ran.</p>
    <div className="actions">
      <button type="button" className="primary" onClick={watch} aria-haspopup="dialog"><IconPlayerPlay aria-hidden stroke={2}/>Watch 30s demo</button>
      <button type="button" className="secondary" onClick={how} aria-haspopup="dialog"><IconBook aria-hidden stroke={1.75}/>How it works</button>
    </div>
  </section>;
}

export function App() {
  const [current, setCurrent] = useState("retry-folder");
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
  const inspect = id => {
    setDialog(null);
    setCurrent(id);
    requestAnimationFrame(() => {
      const section = document.getElementById("playground");
      section.focus({preventScroll: true});
      section.scrollIntoView({block: "start"});
    });
  };
  useEffect(() => {
    const target = document.getElementById(window.location.hash.slice(1));
    if (target) requestAnimationFrame(() => target.scrollIntoView());
  }, []);
  return <div className="shell" id="home">
    <a className="skip" href="#playground">Skip to the playground</a>
    <Header/>
    <main>
      <Hero watch={open("film")} how={open("how")}/>
      <Trace manual={manual} inspect={inspect}/>
      <Playground item={library[current]} pick={setCurrent} manual={manual}/>
      <Docs manual={manual}/>
    </main>
    <About/>
    {dialog?.kind === "how" && <HowItWorks close={close} inspect={() => inspect("retry-folder")}/>}
    {dialog?.kind === "film" && <Film close={close} inspect={() => inspect("git-B-retry")}/>}
    {dialog?.kind === "copy" && <CopyDialog dialog={dialog} close={close}/>}
  </div>;
}
