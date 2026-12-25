import {useState} from "react";
import {
  IconArrowLeft, IconArrowRight, IconBrandGithub, IconCheck, IconChevronRight, IconFile, IconFolder,
  IconLock, IconRefresh, IconX,
} from "@tabler/icons-react";
import {Badge, Command, CopyButton} from "./Controls.jsx";
import {example, repository as source} from "./links.js";
import {outcome, planted, repositories, workflow} from "./pipeline.js";

const labels = {backup: "With a hidden backup", clean: "Actually clean"};
const states = {
  read: ["Searched", IconCheck], denied: ["Access denied", IconLock],
  found: [planted.split("/").at(-1), IconFile],
};
const copy = {
  denied: ["Zero so far. Nothing proven.", "The search read three of four folders, then lost access. Both repositories give this same record, so zero can’t tell them apart. The policy holds the release."],
  backup: ["There it was.", "The rerun read all four folders and found a backup. The claim is contradicted, so the policy holds the release."],
  clean: ["Now zero means zero.", "The rerun read all four folders and found nothing. The claim is verified, so the policy runs the simulated deployment."],
};

export function PipelineEntry() {
  return <a className="pipeline-entry" href="#pipeline">
    <span><b>Would you let this agent deploy to production?</b>
      <span>It says “No backups found.” It searched three of four folders.</span></span>
    <span className="pipeline-go">Try the CI gate <IconArrowRight size={20} aria-hidden/></span>
  </a>;
}

export function Pipeline({manual}) {
  const [repo, setRepo] = useState("backup");
  const [restored, setRestored] = useState(false);
  const {row, folders, deployed} = outcome(repo, restored);
  const [title, detail] = copy[restored ? repo : "denied"];
  const toggle = () => {
    if (restored) setRepo("backup");
    setRestored(!restored);
  };
  return <section id="pipeline" className="section gate pipeline" aria-labelledby="pipeline-title" tabIndex={-1}>
    <a className="text-link" href="#home"><IconArrowLeft size={18} aria-hidden/>Back to the overview</a>
    <header>
      <div className="eyebrow">CI gate · Scripted Git replay</div>
      <h1 id="pipeline-title">Would you let this agent <em>deploy to production?</em></h1>
      <p className="intro">Your release rule says no <code>*.bak</code> files in <code>src/</code>. The agent says it’s clear.
        ButDidIt checks the evidence. Your CI policy decides.</p>
    </header>
    <div className="gate-console">
      <div role="group" aria-label="Choose a repository" className="pipeline-picker">
        {repositories.map(id => <button key={id} type="button" aria-pressed={repo === id}
          onClick={() => setRepo(id)}>{labels[id]}</button>)}
      </div>
      <div aria-live="polite" aria-atomic="true">
        <p className="pipeline-claim"><span>Agent’s claim</span>“No backups found.”</p>
        <p className="pipeline-count">{row.folders} of {folders.length} folders searched</p>
        <ul className="pipeline-folders">
          {folders.map(({name, state}) => {
            const [label, Icon] = states[state];
            return <li key={name} className={state}>
              <span><IconFolder size={18} aria-hidden/>{name}</span>
              <span><Icon size={17} aria-hidden/>{label}</span>
            </li>;
          })}
        </ul>
        <dl className="pipeline-flow">
          <div><dt>ButDidIt finds</dt><dd><Badge value={row.evidence}/></dd></div>
          <div><dt>CI policy</dt><dd>{row.permission}</dd></div>
          <div><dt>Deployment (simulated)</dt><dd className={deployed ? "yes" : "danger"}>
            {deployed ? <IconCheck size={20} aria-hidden/> : <IconX size={20} aria-hidden/>}
            {deployed ? "Ran" : "Did not run"}</dd></div>
        </dl>
        <div className="pipeline-why"><h2>{title}</h2><p>{detail}</p></div>
      </div>
      <button type="button" className="primary small pipeline-run" onClick={toggle}>
        <IconRefresh size={20} aria-hidden/>{restored ? "Reset" : "Restore access and rerun"}
      </button>
      <div className="gate-actions">
        <details>
          <summary><IconChevronRight aria-hidden size={18}/>Inspect the recorded result</summary>
          <div className="gate-raw">
            <p>The site build ran this example against two temporary Git repositories with the packaged Python checker.
              The access failure and the agent’s claim are scripted. Your browser only picks a saved result.</p>
            <pre tabIndex={0} aria-label="Recorded CI gate result">{JSON.stringify(row, null, 2)}</pre>
          </div>
        </details>
      </div>
    </div>
    <div className="gate-run">
      <div>
        <h2>Put it in your pipeline.</h2>
        <p>Fork the example to see a clean search, an interrupted one and a committed backup go through GitHub Actions.
          Its agent is scripted and its deployment only writes a marker file.</p>
        <p>The check trusts your workflow and collector. It can’t tell if a receipt was forged, so keep the evidence away from the agent.</p>
        <a className="primary small" href={example}><IconBrandGithub size={20} aria-hidden/>Fork the example</a>
        <div className="pipeline-links">
          <a className="text-link" href={source + "/blob/main/CI.md"}>Read the CI guide <IconArrowRight size={18} aria-hidden/></a>
          <a className="text-link" href="#docs">Back to the docs <IconArrowRight size={18} aria-hidden/></a>
        </div>
      </div>
      <div className="gate-tools">
        <div className="raw-panel">
          <div className="file-name"><span>workflow steps</span>
            <CopyButton text={workflow} label="Copy the workflow steps" manual={manual}/></div>
          <pre tabIndex={0} aria-label="Example workflow steps">{workflow}</pre>
        </div>
        <p>Replace <code>FULL_COMMIT_SHA</code> with the full ButDidIt commit you reviewed. The <a className="inline-link" href={example}>example repository</a> shows
          a whole workflow with the pin in place.</p>
        <p>Run the <code>tree</code> step in the repository you searched, on the same commit. The action compares that ID with the packet. It doesn’t look it up in your repository.</p>
        <p>Search before the agent answers, then save its exact reply. In your workflow, finish with <code>--out "$RUNNER_TEMP/packet"</code> so the action finds the packet.</p>
        <Command manual={manual}>python3 butdidit.pyz collect start ../my-app src --out evidence</Command>
        <Command manual={manual}>python3 butdidit.pyz collect finish evidence --answer answer.txt --out packet</Command>
      </div>
    </div>
  </section>;
}
