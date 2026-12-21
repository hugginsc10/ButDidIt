import { useRef, useState } from "react";
import { IconArrowDown, IconArrowRight, IconCircleFilled, IconX } from "@tabler/icons-react";
import { Badge, CopyButton, Download } from "./Controls.jsx";
import { retries, sampleText, searchRows } from "./examples.js";

function Explanation({row, mode, setMode, go, close, inspect}) {
  const {item, observed} = row;
  const isRetry = row.id === "C2";
  const first = row.id === "C1";
  const facts = [
    ["Query", observed.query], ["Folder", observed.scope + "/"],
    ["Revision", observed.revision.slice(0, 9)], ["Permission", item.score.permission],
  ];
  const next = {
    A1: ["Compare Search B", "B1"], B1: ["Inspect Retry C", "C2"],
    C1: ["Inspect the retry", "C2"],
  }[row.id];
  return <div className="explanation" id={"explain-" + row.id}>
    <p className="claim">“There are no backup files in src/.”</p>
    {isRetry && <div className="testing">
      <p>Change the retry. Would you still accept zero?</p>
      <div role="group" aria-label="Retry conditions" className="conditions">
        {retries.map(([key, label]) => <button type="button" key={key}
          aria-pressed={mode === key} onClick={() => setMode(key)}>{label}</button>)}
      </div>
    </div>}
    <div aria-live="polite" aria-atomic="true">
      <p className="why"><span className="sr-only">{row.verdict}. </span>{item.detail}</p>
      <dl>{facts.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
    </div>
    <div className="detail-links">
      {next && <button type="button" className="next" onClick={() => go(next[1])}>{next[0]} <IconArrowRight aria-hidden size={18}/></button>}
      {first ? <Download path={"packets/" + item.id + ".zip"}>First attempt (.zip)</Download>
        : <button type="button" className="next" onClick={() => inspect(item.id)}>Inspect receipt <IconArrowDown aria-hidden size={18}/></button>}
      {isRetry && <button type="button" className="next" onClick={() => inspect("one-call-two-effects")}>Check a write <IconArrowRight aria-hidden size={18}/></button>}
      <button type="button" className="back" onClick={close}><IconX aria-hidden size={16}/>Close details</button>
    </div>
  </div>;
}

export function Trace({inspect, manual}) {
  const [selected, select] = useState("");
  const [mode, setMode] = useState("recovered-scan");
  const tray = useRef(null);
  const rows = searchRows(mode);
  const button = id => tray.current?.querySelector('[data-run="' + id + '"]');
  const go = id => {
    select(id);
    requestAnimationFrame(() => {
      const b = button(id);
      b?.focus({preventScroll: true});
      const box = tray.current?.getBoundingClientRect();
      const target = box && box.height + 28 <= window.innerHeight ? tray.current : b;
      target?.scrollIntoView({block: target === b ? "start" : "nearest"});
    });
  };
  const close = () => {
    const id = selected;
    select("");
    requestAnimationFrame(() => button(id)?.focus());
  };
  return <>
    <section className="trace" ref={tray} id="trace" aria-label="Interactive file search examples"
      onKeyDown={e => {if (selected && e.key === "Escape") close();}}>
      <div className="bar">
        <div className="dots" aria-hidden="true">{[1,2,3].map(n => <IconCircleFilled key={n}/>)}</div>
        <h2>Sample trace</h2>
        <CopyButton text={sampleText(rows)} label="Copy sample trace summary" manual={manual}/>
      </div>
      <div className="records">
        {rows.map((row, i) => {
          const active = selected === row.id;
          return <div key={row.id} className={"record" + (i === 2 ? " group" : "") + (active ? " active" : "")}>
            <button type="button" className="summary" data-run={row.id} aria-expanded={active}
              aria-controls={active ? "explain-" + row.id : undefined}
              onClick={() => active ? close() : go(row.id)}>
              <span className="run-label">{row.label}</span>
              <span className="result">{row.summary}</span>
              <Badge value={row.verdict}/>
            </button>
            {active && <Explanation row={row} mode={mode} setMode={setMode}
              go={go} close={close} inspect={inspect}/>}
          </div>;
        })}
      </div>
    </section>
    <div className="trace-caption">
      <span>File examples separate from the film. Open any row.</span>
      <button type="button" className="next" onClick={() => go("C2")}>Change the retry <IconArrowRight size={18} aria-hidden/></button>
    </div>
  </>;
}
