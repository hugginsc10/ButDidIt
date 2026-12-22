import {useState} from "react";
import {IconCheck, IconFile, IconFolder, IconLock, IconPlayerPlay} from "@tabler/icons-react";
import stages from "../.generated/hidden-backup.json" with {type: "json"};
import {Command, Download} from "./Controls.jsx";

const copy = {
  silent: {
    label: "Ignore the error", title: "False approval",
    detail: "Python’s os.walk skipped an unreadable folder. The collector reported a complete search anyway. The checker could only see that misleading receipt.",
  },
  reported: {
    label: "Record the error", title: "Zero so far",
    detail: "The collector used onerror to record the access failure. With part of the tree unread, zero matches leave the claim unproven.",
  },
  retry: {
    label: "Restore access", title: "There it is.",
    detail: "The retry searched the same tree to the end. It found the backup that had been there through both earlier searches.",
  },
};

export function HiddenBackup({manual, watch}) {
  const [index, setIndex] = useState(0);
  const row = stages[index];
  const {title, detail} = copy[row.id];
  const found = row.matches > 0;
  return <section id="hidden-backup" tabIndex={-1} className="section backup" aria-labelledby="backup-head">
    <div className="eyebrow">Collector demo</div>
    <h2 id="backup-head">The <em>hidden backup.</em></h2>
    <p className="intro">An agent reports no <code>*.bak</code> files in <code>src/</code>. We hid one in an unreadable folder.
      Try each step to see how the search record changes the verdict.</p>
    <div className="backup-layout">
      <div>
        <div className="backup-steps" role="group" aria-label="Replay a collector step">
          {stages.map((stage, i) => <button key={stage.id} type="button" aria-pressed={index === i}
            onClick={() => setIndex(i)}>
            <span>0{i+1}</span>{copy[stage.id].label}
            {index === i && <IconCheck aria-hidden size={20}/>}
          </button>)}
        </div>
        <button type="button" className="text-link" onClick={watch} aria-haspopup="dialog">
          <IconPlayerPlay size={18} aria-hidden/>Watch the hidden backup
        </button>
      </div>
      <div className="backup-panel" aria-live="polite" aria-atomic="true">
        <div className="backup-tree">
          <IconFolder aria-hidden size={21}/>src/archive/
          {found ? <><IconFile aria-hidden size={17}/>settings.bak</>
            : <span><IconLock aria-hidden size={16}/>Access denied</span>}
        </div>
        <dl>{["matches","complete","error"].map(field =>
          <div key={field}><dt>{field}</dt><dd>{String(row[field])}</dd></div>)}</dl>
        <div className={"backup-decision " + row.id}>{row.evidence} · {row.permission}</div>
        <h3>{title}</h3>
        <p>{detail}</p>
      </div>
    </div>
    <div className="backup-run">
      <div><h3>Try the same three searches</h3>
        <p>This page replays recorded output. The offline CLI creates a temporary tree and labels any simulated denial.</p></div>
      <div><Command manual={manual}>python3 butdidit.pyz demo hidden-backup</Command>
        <Download path="files/butdidit.pyz">Get butdidit.pyz</Download></div>
    </div>
  </section>;
}
