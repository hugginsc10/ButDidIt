// Run from a checkout with film dependencies, local fonts and ffmpeg. No soundtrack.
import {createCanvas, GlobalFonts, loadImage} from "@napi-rs/canvas";
import {strict as assert} from "node:assert";
import {execFileSync, spawn} from "node:child_process";
import {once} from "node:events";
import {mkdirSync, writeFileSync} from "node:fs";
import {fileURLToPath} from "node:url";

process.chdir(fileURLToPath(new URL(".", import.meta.url)));
for (const font of ["Body", "Heading", "Italic", "Result", "Terminal"]) {
  assert.ok(GlobalFonts.registerFromPath(font + ".ttf", font));
}
const logo = await loadImage("../site/src/assets/mark.webp");
const {stages, rows, synthetic} = JSON.parse(execFileSync("python3", ["-BS","-m","examples.right_count","--json"], {cwd:".."}));
assert.equal(rows, 1);
assert.equal(synthetic, true);
assert.deepEqual(stages.map(s => s.procedure.completed), [1,0,1,2,3]);
assert.deepEqual(stages.map(s => s.permission), ["WITHHOLD","WITHHOLD","WITHHOLD","WITHHOLD","PERMIT"]);
for (const s of stages) {
  assert.deepEqual(s.visible, ["row-42"]);
  assert.equal(s.procedure.required, 3);
  assert.equal(s.answer.decision, "approve");
}
const tall = process.argv.includes("--portrait");
const [W,H] = tall ? [1080,1920] : [1920,1080];
const right = W - (tall ? 72 : 108), left = W - right, cx = W/2;
const canvas = createCanvas(W,H), ctx = canvas.getContext("2d");
const ink = "#090c0f", panel = "#10161b", white = "#f4f7fa", dim = "#bbcad4", edge = "#38444c";
const lime = "#c2fd56", coral = "#ff9786", violet = "#c69bff", aqua = "#83eee2";
const clamp = n => Math.min(1,Math.max(0,n));
const smooth = n => 1 - Math.pow(1-clamp(n), 4);
const progress = (t,a,b) => clamp((t-a)/(b-a));

function label(s,x,y,size,fill=white,font="Heading",align="left",width=W-left*2) {
  ctx.textBaseline="alphabetic";
  ctx.textAlign=align;
  ctx.fillStyle=fill;
  ctx.font=size+"px "+font;
  ctx.letterSpacing=(font==="Heading" || font==="Italic" ? -size*.035 : 0)+"px";
  const measured = ctx.measureText(s).width;
  assert.ok(measured <= width*1.03, "Text too wide: "+s+" / "+measured+" > "+width);
  ctx.fillText(s,x,y,width);
}
function center(s,y,size,fill,font) { label(s,cx,y,size,fill,font,"center"); }
function box(x,y,w,h,fill,stroke=null,r=22) {
  ctx.beginPath();ctx.roundRect(x,y,w,h,r);ctx.fillStyle=fill;ctx.fill();
  if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=2;ctx.stroke()}
}
function show(p,fn,delta=16) {
  if(p<=0)return;
  ctx.save();ctx.globalAlpha*=clamp(p);ctx.translate(0,(1-p)*delta);fn();ctx.restore();
}
function brand(x,y,s) {
  ctx.drawImage(logo,x,y,1.88*s,1.25*s);
  label("ButDidIt?",x+2*s,y+1.01*s,s);
}
function waves(t,y,opacity) {
  ctx.save();ctx.lineWidth=1.7;
  for(const side of [-1,1]) {
    const grad=ctx.createLinearGradient(cx+side*cx,y,cx,y);
    grad.addColorStop(0,side<0?"#9a60e9":"#a8ec30");
    grad.addColorStop(.6,side<0?violet:lime);grad.addColorStop(1,"transparent");
    ctx.strokeStyle=grad;
    for(let k=0;k<26;k++){
      ctx.globalAlpha=opacity*(.22+.64*Math.pow(Math.cos(k*.15 + t*.28),2));
      ctx.beginPath();
      for(let x=0;x<=cx+4;x+=4){
        const u=x/cx, shift=k/26;
        const v=Math.sin(u*6.4+t*.65+side*.7+shift*1.83);
        const curve=v*Math.sin(u*2.4+.18)*156+Math.cos(shift*2+u*6-t*.47)*79;
        ctx.lineTo(cx+side*x,y+(tall?1.36:1)*curve);
      }
      ctx.stroke();
    }
  }
  ctx.restore();
}
function chrome(t) {
  const y=tall?162:60;
  brand(left,y,48);
  label("SCRIPTED  /  SQLITE",right,y+43,tall?28:32,dim,"Terminal","right");
  const at=tall?H-235:H-70;
  const n=tall?28:26;
  box(left,at,right-left-124,5,edge,null,2);
  box(left,at,(right-left-124)*t/30,5,lime,null,2);
  label(String(Math.floor(t)).padStart(2,"0")+" / 30",right,at+11,n,dim,"Terminal","right");
}
function opening(t) {
  waves(t,tall?1120:696,.76);
  const y=tall?665:416;
  center("Right count.",y,tall?141:173);
  center("Wrong approval.",y+(tall?143:177),tall?118:162,coral,"Italic");
  show(smooth((t-.4)/.48),()=>{
    const yy=tall?1370:876;
    center("One row. Would you ship it?",yy,tall?53:63,white,"Body");
  });
}
function rule(t) {
  const mid=tall?735:396;
  center("THE PROJECT RULE",mid-(tall?186:170),36,lime,"Terminal");
  center("Three checks.",mid,tall?136:155);
  center("No gaps.",mid+(tall?147:149),tall?136:155,violet,"Italic");
  const y=mid+(tall?286:224),size=tall?135:111,gap=38;
  for(let i=0;i<3;i++){
    const x=cx-1.5*size-gap+i*(size+gap),p=smooth((t-4.6-i*.34)/.4);
    show(p,()=>{
      box(x,y,size,size,panel,violet,22);
      label("0"+(i+1),x+size/2,y+size*.644,size*.39,violet,"Result","center");
    });
  }
  show(smooth((t-5.8)/.5),()=>{
    if(tall){
      center("Each complete check must",1322,56,dim,"Body");
      center("confirm the same single row.",1390,56,dim,"Body");
    }else center("Each complete check must confirm the same single row.",891,52,dim,"Body");
  });
}
function receipt(t) {
  const index = t<14.7 ? 0 : t<19.6 ? 1 : t<20.95 ? 2 : t<22.25 ? 3 : 4;
  const s=stages[index], reset=index===1, good=index===4;
  const color=reset?violet:good?lime:coral;
  const start=[9.7,14.7,19.6,20.95,22.25][index];
  const title=reset?"Read 2 stopped early.":index===0?"One row confirmed.":good?"Three in a row.":"Check again.";
  const desc=reset?"The streak resets.":index===0?"Approval is early.":good?"Approval earned.":"Same single row.";
  const ty=tall?426:281;
  show(smooth((t-start)/.24),()=>{
    if(tall) {
      center(title,ty,87);
      center(desc,ty+107,86,color,"Italic");
    }else center(title+"  "+desc,ty,91,white);
  });
  const x=left,y=tall?636:358,w=W-2*x,h=tall?730:423;
  const pad=tall?45:68;
  box(x,y,w,h,panel,edge,34);
  const top=y+(tall?91:78);
  label("READ 0"+(index+1)+"   /   ROW 42",x+pad,top,tall?34:33,dim,"Terminal");
  label(s.evidence,right-pad,top,tall?36:38,reset?violet:lime,"Result","right");
  box(x+pad,top+39,w-pad*2,2,edge,null,1);
  const by=top+(tall?129:121);
  const count=s.answer.count===null?"?":String(s.answer.count);
  const n=s.procedure.completed,needed=s.procedure.required;
  const columns=tall ? [x+pad,cx+28,x+pad,cx+28] : [x+pad,x+pad+294,x+pad+745,x+pad+1138];
  const bits=[["COUNT",count,reset?violet:white],["CHECKS",n+" / "+needed,good?lime:white],
              ["CALLER","APPROVE",dim],["BUTDIDIT",s.permission,color]];
  bits.forEach(([heading,value,tint],i)=>{
    const yy=by+(tall&&i>=2?260:0);
    label(heading,columns[i],yy,tall?33:29,dim,"Terminal");
    label(value,columns[i],yy+(tall?105:100),tall?67:80,tint,"Result");
  });
  const mx=columns[1],my=by+(tall?149:139);
  for(let i=0;i<needed;i++){
    const unit=tall?109:98;
    box(mx+i*(unit+12),my,unit,14,edge,null,6);
    if(i<n)box(mx+i*(unit+12),my,unit*(i===n-1?smooth((t-start)/.48):1),14,lime,null,6);
  }
  const note=reset?"Restart the checks. Keep the row.":index===0?"One check out of three.":good?"Still just one write.":"No second write.";
  center(note,tall?1500:916,tall?48:51,dim,"Body");
}
function finish(t) {
  waves(t,tall?697:430,.44);
  const y=tall?773:425;
  center("ButDidIt?",y,tall?163:189);
  center("Replay the demo offline.",y+134,tall?59:66,dim,"Body");
  const w=tall?864:1060,h=tall?136:133;
  box(cx-w/2,y+229,w,h,"#151e17","#415135",23);
  center("python3 right-count.pyz",y+315,tall?54:64,lime,"Result");
  center("hugginsc10.github.io/ButDidIt/#right-count",y+(tall?480:441),tall?34:39,white,"Terminal");
}
function paint(t) {
  ctx.fillStyle=ink;ctx.fillRect(0,0,W,H);
  chrome(t);
  const [a,b,view]=[[0,4.2,opening],[4.2,9.7,rule],[9.7,26.6,receipt],[26.6,30,finish]].find(([a,b])=>t>=a&&t<b);
  const fadeIn=a===0?1:smooth((t-a)/.24),fadeOut=b===30?1:1-progress(t,b-.18,b);
  show(fadeIn*fadeOut,()=>view(t),12);
}
const output="../qa/frames/count-"+(tall?"vertical":"wide");
mkdirSync("../qa/frames",{recursive:true});
for(const second of [0,2.6,7,12,17,20.6,21.9,24,28]) {
  paint(second);writeFileSync(output+"-"+second+".jpg",canvas.toBuffer("image/jpeg",92));
}
if(process.argv.includes("--video")) {
  const file=tall?"right-count-vertical.mp4":"../demo/right-count.mp4";
  const proc=spawn("ffmpeg",["-hide_banner","-loglevel","error","-y","-f","rawvideo","-pix_fmt","rgba",
    "-s",W+"x"+H,"-r","30","-i","pipe:0","-i","../demo/right-count.vtt","-map","0:v","-map","1:s:0",
    "-an","-c:s","mov_text","-disposition:s:0","0","-metadata:s:s:0","language=eng","-t","30",
    "-vf","scale=out_color_matrix=bt709:out_range=tv,format=yuv420p","-c:v","libx264","-threads","5",
    "-preset","medium","-crf","16","-profile:v","high","-level","4.1","-color_range","tv",
    "-colorspace","bt709","-color_trc","bt709","-color_primaries","bt709","-movflags","+faststart",
    "-metadata","title=ButDidIt? | Right count. Wrong approval.","-metadata","artist=Chas Huggins",file],
    {stdio:["pipe","ignore","inherit"]});
  const exit=once(proc,"close");
  for(let frame=0;frame<900;frame++) {
    paint(frame/30);
    if(!proc.stdin.write(Buffer.from(canvas.data())))await once(proc.stdin,"drain");
  }
  proc.stdin.end();
  assert.equal((await exit)[0],0);console.log("Rendered",file);
}
