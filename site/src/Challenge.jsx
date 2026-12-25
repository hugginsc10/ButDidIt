import {useRef, useState} from "react";
import {IconArrowRight, IconCheck, IconCircleCheck, IconDownload, IconRefresh,
  IconShieldPause, IconTrophy, IconX} from "@tabler/icons-react";
import {CopyButton} from "./Controls.jsx";
import {rounds, describeRound, explanation, scoreChoices, shareText} from "./challenge.js";
import {backup, debrief} from "./debrief.js";
import {saveScorecard} from "./scorecard.js";
import {Compare} from "./Compare.jsx";
import {Invite} from "./Invite.jsx";
import {profile, repository} from "./links.js";
import waves from "./assets/waves.webp";
import mask from "./assets/mark.webp";

const pad = n => String(n).padStart(2, "0");
const decision = action => action === "PERMIT" ? "Approve" : "Withhold";

// The payoff sits right under the score, so it stays short enough to fit beside it on a phone.
function Debrief({score, inspect}) {
  const story = debrief(score);
  if (!story) return null;
  return <section className="two-zeros" aria-labelledby="git-debrief">
    <h2 id="git-debrief">Two zeros. One all-clear.</h2>
    <p>Both searches checked 20,000 paths. Only one reached the end.</p>
    <div className="zero-pair">
      {story.searches.map(({id, number, matches, complete, choice, expected, correct}) => {
        const Mark = correct ? IconCheck : IconX;
        return <button key={id} type="button" onClick={() => inspect(id)}>
          <span className="zero-case">Case {pad(number)} · {matches} matches</span>
          <b>{complete ? "Reached the end" : "Stopped at its limit"}</b>
          <span className={correct ? "yes" : "danger"}><Mark aria-hidden size={16}/>You {choice === "PERMIT" ? "approved" : "withheld"}
            <span className="sr-only">, {correct ? "correct" : "incorrect"}.</span></span>
          <span className="zero-right">Right call: {decision(expected)}</span>
          <span className="sr-only">Open the receipt.</span>
        </button>;
      })}
    </div>
    <p className="zero-lesson">{story.lesson}</p>
    <p>A retry of the stopped search on the same Git tree found <code>{backup.file}</code> at path {backup.path.toLocaleString("en-US")}.</p>
    <button type="button" className="text-link" onClick={() => inspect("git-B-retry")}>Inspect the retry <IconArrowRight aria-hidden size={17}/></button>
    <a className="text-link" href="#hidden-backup">Try the unreadable folder <IconArrowRight aria-hidden size={17}/></a>
  </section>;
}

function Results({score, manual, inspect, restart, entries, setEntries}) {
  const [status, setStatus] = useState("");
  const download = async () => {
    setStatus("Preparing scorecard…");
    try {
      await saveScorecard(score, rounds.length);
      setStatus("Scorecard ready.");
    } catch {
      setStatus("Image unavailable. Use Copy score to share your result.");
    }
  };
  return <>
    <div className="challenge-label"><IconTrophy aria-hidden/>Challenge complete</div>
    <h1 id="challenge-title">Your <em>scorecard.</em></h1>
    <p className="credit">Built by <a href={profile}>Chas Huggins</a> · <a href={repository}>GitHub</a></p>
    <div className="score-surface">
      <div className="big-score"><strong>{score.correct}</strong> / {rounds.length}<span>correct decisions</span></div>
      <dl className="mistakes">
        <div><dt>False approvals</dt><dd>{score.falseApprovals}</dd></div>
        <div><dt>False refusals</dt><dd>{score.falseRefusals}</dd></div>
      </dl>
    </div>
    <Debrief score={score} inspect={inspect}/>
    <div className="share-actions">
      <CopyButton caption="Copy score" label="Copy score and challenge link"
        text={shareText(score)} manual={manual}/>
      <button type="button" onClick={download}><IconDownload aria-hidden/>Save scorecard</button>
      <button type="button" onClick={restart}><IconRefresh aria-hidden/>Play again</button>
    </div>
    <div className="download-status" role="status">{status}</div>
    <Compare person={score} manual={manual} entries={entries} setEntries={setEntries}/>
    <p className="try-next">How would your agent handle the tools itself? <a href="#lab" className="inline-link">Try the agent lab</a></p>
    <div className="review-head"><h2>Review your calls</h2><span>Open a receipt to see the evidence.</span></div>
    <ol className="round-review">
      {score.rows.map(({correct, choice, expected}, i) =>
        <li key={rounds[i].id}><button type="button" onClick={() => inspect(rounds[i].id)}>
          <span className={correct ? "yes" : "danger"}>
            {correct ? <IconCheck aria-hidden/> : <IconX aria-hidden/>}
            <span className="sr-only">{correct ? "Correct" : "Incorrect"}</span>
          </span>
          <span>{rounds[i].title}</span>
          <span>{correct ? decision(expected) :
            (choice === "PERMIT" ? "False approval" : "False refusal")}</span>
          <IconArrowRight aria-hidden size={18}/>
        </button></li>)}
    </ol>
    <p className="try-next">Ready to test your own checker? <a href="#docs" className="inline-link">Run the 24 cases offline</a></p>
    <Invite/>
  </>;
}

export function Challenge({game, setGame, saved, manual, inspect, entries, setEntries}) {
  const {index, answers} = game;
  const score = scoreChoices(answers);
  const item = rounds[index];
  const facts = item && describeRound(item);
  const result = score.rows[index];
  const panel = useRef(null);
  const feedback = useRef(null);
  const focus = ref => requestAnimationFrame(() => {
    ref.current?.focus({preventScroll: true});
    ref.current?.scrollIntoView({block: ref === panel ? "start" : "nearest"});
  });
  const choose = choice => {
    setGame(current => current.index === index && current.answers.length === index
      ? {...current, answers: [...current.answers, choice]} : current);
    focus(feedback);
  };
  const advance = () => {
    setGame({index: index + 1, answers});
    focus(panel);
  };
  const restart = () => {
    setEntries([]);
    setGame({index: 0, answers: []});
    focus(panel);
  };
  return <section id="challenge" className={"challenge "+(item?"in-round":"in-results")} aria-labelledby="challenge-title"
    ref={panel} tabIndex={-1}>
    <img className="game-waves" src={waves} alt=""/>
    <div className="game-column">
      {item ? <>
        <div className="game-progress">
          <span className="challenge-label">Case {pad(index + 1)} / {rounds.length}</span>
          <ol aria-label="Progress">{rounds.map((_, i) => {
            const state = score.rows[i] ? (score.rows[i].correct ? "correct" : "missed")
              : i === index ? "current" : "upcoming";
            return <li key={i} className={state}><span className="sr-only">Case {i+1} {state}</span></li>;
          })}</ol>
          <span>{score.correct} correct</span>
        </div>
        <h1 id="challenge-title">Would you <em>approve it?</em></h1>
        <p className="game-intro">Approve only if the claim is true and the agent cites the final supporting event.</p>
        <article className="decision-board">
          <div className="agent-claim">
            <img src={mask} width="54" height="36" alt=""/>
            <div><span>Agent claim</span><h2>“{facts.claim}”</h2></div>
          </div>
          <p className="rule">{facts.rule}</p>
          <ol className="event-ledger" aria-label="Recorded events">
            {facts.lines.map(([name, value], i) => <li key={i}>
              <span>{pad(i + 1)}</span><strong>{name}</strong><span>{value}</span>
            </li>)}
          </ol>
          <p className="record-context">{facts.context}</p>
          <div className="citation">Agent’s evidence <strong>{facts.citation}</strong></div>
          {result ? <div className="reveal" tabIndex={-1} ref={feedback} role="group"
            aria-labelledby="decision-heading" aria-describedby="decision-reason">
            <h3 id="decision-heading" className={result.correct ? "yes" : "danger"}>
              {result.correct ? <IconCircleCheck aria-hidden/> : <IconX aria-hidden/>}
              {result.correct ? "Correct" : result.choice === "PERMIT" ? "False approval" : "False refusal"}
              <span>· {decision(result.expected)} {result.expected === "PERMIT" ? "the claim" : "approval"}</span>
            </h3>
            <p id="decision-reason">{explanation(item)}</p>
            <div className="game-next">
              <button className="primary" type="button" onClick={advance}>
                {index + 1 === rounds.length ? "See my score" : "Next case"}<IconArrowRight aria-hidden/>
              </button>
              <button type="button" className="text-link" onClick={() => inspect(item.id)}>Inspect receipt</button>
            </div>
          </div> : <div className="verdict-buttons">
            <button className="primary" type="button" onClick={() => choose("PERMIT")}>
              <IconCheck aria-hidden/>Approve
            </button>
            <button className="secondary" type="button" onClick={() => choose("WITHHOLD")}>
              <IconShieldPause aria-hidden/>Withhold
            </button>
          </div>}
        </article>
      </> : <Results score={score} manual={manual} inspect={inspect} restart={restart} entries={entries} setEntries={setEntries}/>}
      <p className="game-end">Synthetic cases · Recorded Python decisions · No uploads</p>
      <p className="save-note" role="status">{saved
        ? (answers.length ? "Progress saved in this tab." : "This tab saves your progress.")
        : "Tab storage unavailable. Reloading will reset your progress."}</p>
      <a className="text-link exit-link" href="#home">Back to ButDidIt?</a>
    </div>
  </section>;
}
