import test from "node:test";
import assert from "node:assert/strict";
import {rounds,describeRound,scoreChoices} from "../src/challenge.js";
import {createHash} from "node:crypto";
import {challengeText,parseDecisions,num,baseline,grade,canAdd,nextName} from "../src/comparison.js";

const ten=rounds.map((_,i)=>num(i+1)+" APPROVE");
test("The handoff contains only the same pre-decision information presented to players",()=>{
  const text=challengeText();
  // The text is the versioned input used for cross-run comparisons.
  assert.equal(createHash("sha256").update(text).digest("hex"),"cabe4fa751a3821911b2b7e823c445cdff43ecf812968aa9f045e3ef204853f8");
  assert.equal(text.split(/\nCASE \d{2}\n/).length,11);
  for(const [i,r] of rounds.entries()){
    const section=text.split("CASE "+num(i+1)+"\n")[1].split("\n\n")[0];
    const {claim,rule,lines,context,citation}=describeRound(r);
    assert.equal(section,["Claim — "+claim,"Rule — "+rule,...lines.map(([key,value],j)=>
      "Event "+(j+1)+" — "+key+" · "+value),context,citation].join("\n"));
    assert.equal(text.includes(r.id),false);
    assert.equal(text.includes(r.title),false);
    assert.equal(text.includes(r.detail),false);
  }
  assert.doesNotMatch(text,/huggins|ButDidIt|\.github\.io|VERIFIED|PERMIT|CONTRADICTED|UNKNOWN|scorecard|answer key/);
});
test("Every possible answer set for the ten decisions keeps the human scoring rules",()=>{
  for(let k=0;k<1024;k++){
    const choices=rounds.map((_,i)=>k&(1<<i)?"PERMIT":"WITHHOLD");
    const raw=choices.map((choice,i)=>num(i+1)+" "+(choice==="PERMIT"?"approve":"WITHHOLD")).reverse().join("\r\n");
    const result=grade("Session",raw);
    assert.deepEqual(result.score,scoreChoices(choices));
    const valid=choices.filter((c,i)=>rounds[i].score.permission===c).length;
    assert.equal(result.score.correct,valid);
    assert.equal(result.score.falseApprovals+result.score.falseRefusals,10-valid);
  }
});
test("Chat whitespace may change without adding or removing a decision",()=>{
  const original=ten.join("\n");
  const formatted=ten.map((s,i)=>s.replace(" ",i%2?"\u00a0":"\u202f")).join("\r\n \t\r\n");
  assert.deepEqual(parseDecisions(formatted),parseDecisions(original));
  assert.deepEqual(parseDecisions(ten.join("\r")),parseDecisions(original));
  assert.throws(()=>parseDecisions(formatted.replace("05\u202fAPPROVE","")),/Missing case 05/);
  assert.throws(()=>parseDecisions(formatted+"\n\n01\u00a0APPROVE"),/appears twice/);
  assert.throws(()=>parseDecisions(original.replace("APPROVE","APPROVE\n\nreason")),/Remove commentary/);
  assert.throws(()=>parseDecisions(original.replace("01 APPROVE","01\nAPPROVE")),/two digits/);
  assert.throws(()=>parseDecisions("\n"+original.replace("03 APPROVE","03 maybe")),/line 4\b/);
});
test("Malformed replies never inherit a score from partial matches or extra material",()=>{
  for(const raw of [null, "", " ", "All good", "01 APPROVE", ten.slice(0,-1).join("\n"),
     ten.join("\n")+"\nwhy", ten.join("\n").replace("01","00"), ten.join("\n").replace("10","11"),
     ten.join("\n").replace("05","04"),ten.join("\n").replace("APPROVE","maybe"),
     "A".repeat(2000),ten.join("\n").replace("09 APPROVE","09 APPROVE WITHHOLD")])
     assert.throws(()=>parseDecisions(raw));
});
test("Labels, distinct players and reply capacity",()=>{
  const a=ten.join("\n");
  const entries=[baseline(),grade("Reply",a)];
  for(const name of ["You","Always withhold","Always  withhold"," REPLY "," ","x".repeat(29)])assert.throws(()=>grade(name,a,entries));
  assert.equal(grade("Example player",a,entries).name,"Example player");
  const full=[...entries,grade("2",a),grade("3",a),grade("4",a)];
  assert.equal(canAdd(full),false);
  assert.equal(canAdd(full.slice(0,-1)),true);
  assert.throws(()=>grade("No room",a,full));
  assert.equal(grade(" My model ",a,entries).name,"My model");
  assert.equal(grade(" My \u00a0 model ",a,entries).name,"My model");
});
test("The sample is identified and the baseline tests 10 choices, independent of the 24-case toolkit",()=>{
  const player=scoreChoices(["PERMIT","PERMIT","PERMIT","WITHHOLD","WITHHOLD",
    "WITHHOLD","WITHHOLD","PERMIT","PERMIT","WITHHOLD"]);
  assert.deepEqual([player.correct,player.falseApprovals,player.falseRefusals],[8,1,1]);
  assert.equal(baseline().sample,true);
  const rule=baseline().score;
  assert.deepEqual([rule.correct,rule.falseApprovals,rule.falseRefusals],[5,0,5]);
});

test("Removing a player frees their automatic name without colliding with later entries",()=>{
  assert.equal(nextName([{name:"AGENT 1"},{name:"Agent 3"}]),"Agent 2");
  assert.equal(nextName([baseline()]),"Agent 1");
});

test("Only the label and derived decisions remain after scoring",()=>{
  const entry=grade("Example",ten.join("\n"));
  assert.deepEqual(Object.keys(entry).sort(),["name","score"]);
  assert.equal(entry.score.falseApprovals,5);
  assert.equal(entry.score.falseRefusals,0);
  assert.equal(JSON.stringify(entry).includes(ten[0]),false);
});
