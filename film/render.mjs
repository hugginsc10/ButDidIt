// npm ci, generate local fonts, then node render.mjs [--portrait] [--video].
import { createCanvas, GlobalFonts, loadImage } from '@napi-rs/canvas';
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { strict as assert } from 'node:assert';
process.chdir(fileURLToPath(new URL('.',import.meta.url)));
for (const family of ['Heading','Body','Italic','Terminal','Result']) GlobalFonts.registerFromPath(family+'.ttf',family);
const mask=await loadImage('../site/src/assets/raccoon.png');
const waves=await loadImage('../site/src/assets/waves.png');
const packets=JSON.parse(readFileSync('../site/src/replays.json','utf8'));
const {A,B,'B-retry':R}=packets.git;
const facts=packets.terminal.split('\n').slice(2,5).map(x=>x.split(/\s+/));
const names=facts.map(x=>x[0]);
const paths=facts.map(x=>x[1]);
const planted=packets.terminal.split('\n')[5].split(' ').at(-1);
const weak=packets.weak.split(' ')[0],strong=packets.reference.split(' ')[0];
const mistakes=Object.values(packets.cases).filter(x=>x.naive==='PERMIT' && x.score.permission==='WITHHOLD').length;
assert.deepEqual(paths,['20,000','20,000','20,001']);
assert.deepEqual([A,B,R].map(x=>x.score.evidence),['VERIFIED','UNKNOWN','CONTRADICTED']);
assert.deepEqual([weak,strong,mistakes],['15/24','24/24',9]);
assert.equal(planted,'src/archive/settings.bak');
const tall=process.argv.includes('--portrait');
const hidden=process.argv.includes('--hidden-backup');
const fmt=(hidden?'hidden-':'')+(tall?'portrait':'landscape');
const [W,H]=tall?[1080,1920]:[1920,1080],cx=W/2;
const screen=createCanvas(W,H),g=screen.getContext('2d');
const ink='#080b0d', light='#f8fafb', gray='#c8ced8', dim='#c0c9d5', lime='#c2fd56', violet='#bc92ff', coral='#ff9988', rule='#35404b';
const clamp=(n,a=0,b=1)=>Math.max(a,Math.min(n,b));
const ease=n=>1-(1-clamp(n))**4;
const pct=(v,a,b)=>clamp((v-a)/(b-a));
const place=(x,y,w,h,fill,r=0,stroke='')=>{
  g.beginPath();g.roundRect(x,y,w,h,r);g.fillStyle=fill;g.fill();
  if(stroke){g.strokeStyle=stroke;g.lineWidth=2;g.stroke()}
};
const shape=(family,size,space=0)=>{
  g.font=size+'px '+family;g.letterSpacing=space+'px';g.textBaseline='alphabetic';
};
function text(value,x,y,size,color=light,family='Body',align='left',space=0,max=W-88){
  shape(family,size,space);
  const width=g.measureText(value).width;
  if(width>max){const ratio=max/width;size*=ratio;space*=ratio;shape(family,size,space)}
  g.textAlign=align;g.fillStyle=color;g.fillText(value,x,y);
}
function center(s,y,size,color=light,family='Heading',max=W-90){
  text(s,cx,y,size,color,family,'center',family==='Heading'||family==='Italic'?-size*.026:0,max);
}
function fade(alpha,cb,dy=0){
  if(alpha<=0)return;
  g.save();g.globalAlpha*=clamp(alpha);g.translate(0,dy);cb();g.restore()
}
function show(time,at,cb,shift=18,span=.34) {
  const p=ease((time-at)/span);fade(p,cb,shift*(1-p));
}
function wave(at,y,opacity,portion=1){
  g.save();g.globalCompositeOperation='screen';g.globalAlpha*=opacity;
  const scale=portion*(1+.018*Math.sin(at*1.65));
  const w=W*scale,h=tall?680*scale:W*scale*waves.height/waves.width;
  g.drawImage(waves,(W-w)/2,y-h/2,w,h);
  g.restore()
}
function logo(x,top,s){
  const w=s*1.97;
  g.drawImage(mask,x,top,w,w/1.5);
  text('ButDidIt?',x+w+.16*s,top+s*1.045,s,light,'Heading','left',-s*.025);
}
function chrome(t){
  const left=tall?66:91,y=tall?124:55;
  logo(left,y,tall?56:51);
  text('SCRIPTED DEMO',W-left,y+(tall?53:47),tall?30:27,dim,'Terminal','right',1.6);
  const b=tall?H-164:H-58;
  place(left,b,W-left*2,3,rule);
  place(left,b,(W-left*2)*(t/30),3,t<13?violet:lime);
}
function frame(y,h,title){
  const x=tall?54:180,w=W-x*2;
  place(x,y,w,h,'#0c1014',26,'#586371');
  const bh=tall?100:90,centerY=y+bh/2;
  place(x+1,y+bh,w-2,2,rule);
  for(let i=0;i<3;i++){g.fillStyle='#75808e';g.beginPath();g.arc(x+40+i*27,centerY,8,0,Math.PI*2);g.fill()}
  center(title,centerY+11,tall?31:30,gray,'Terminal',w-320);
}
function command(t,at,s,x,y,size,span=.93){
  if(t<at)return;
  const q=pct(t,at,at+span),v=s.slice(0,Math.ceil(q*s.length));
  text('$',x,y,size,lime,'Result');
  text(v,x+size*1.18,y,size,light,'Terminal');
  const e=x+size*1.18+g.measureText(v).width;
  if(q<1||t<at+span+.2)place(e+8,y-size*.82,4,size*.97,lime)
}
function words(a,b,y,size){
  const spacing=-size*.025;
  shape('Heading',size,spacing);const w=g.measureText(a).width;
  shape('Italic',size,spacing);const j=g.measureText(b).width;
  const x=(W-w-j)/2;
  text(a,x,y,size,light,'Heading','left',spacing);text(b,x+w,y,size,violet,'Italic','left',spacing)
}
function opener(t){
  wave(t,tall?923:505,.99,tall?1.22:1.015);
  const offset=(1-ease(t/.64))*20;
  center('Two searches.',(tall?705:444)+offset,tall?113:167,light,'Heading',tall?794:1220);
  center('Zero matches.',(tall?856:607)+offset,tall?113:167,lime,'Heading',tall?790:1230);
  show(t,.64,()=>center('Would you ship?',tall?1045:745,tall?76:85,violet,'Italic',tall?726:900),28,.58);
  show(t,1.08,()=>center('*.bak in src/',tall?1255:883,tall?39:34,gray,'Terminal'),9,.38);
}
function compare(t){
  const stage=pct(t,7.05,7.32);
  const top=tall?535:330,bottom=tall?1306:804,dx=tall?102:252;
  if(tall) {
    fade(1-stage*2,()=>{center('Check for backups.',389,85);center('*.bak in src/',471,43,gray,'Terminal')});
    fade(stage*2-1,()=>{center('Only A finished.',390,94);center('B’s receipt shows a reader limit.',472,43,gray,'Body')});
  }else{
    fade(1-stage*2,()=>center('Check for backups.',255,102));
    fade(stage*2-1,()=>center('Only A finished.',255,102));
  }
  frame(top,bottom-top,stage > .5 ? 'tool receipts' : 'two_zeros.py');
  command(t,3.55,'python3 two_zeros.py',dx,top+(tall?193:173),tall?46:44,.95);
  const info=top+(tall?265:244);
  show(t,4.62,()=>text('Claim   No backup files.',dx,info,tall?39:38,gray,'Terminal'),12);
  [A,B].forEach((item,i)=>{
    const y=top+(tall?390:343)+i*(tall?196:84);
    const color=i?violet:lime;
    show(t,5.05+i*.59,()=>{
      text(names[i],dx,y,48,light,'Result');
      text(paths[i]+' paths',dx+(tall?98:145),y,tall?46:46,light,'Terminal');
      text(facts[i][3]+' found',dx+(tall?560:651),y,tall?44:46,light,'Terminal');
      if(tall)place(dx,y+123,W-dx*2,2,i===0?rule:'#0c1014');
    });
    show(t,7.45+i*1.07,()=>{
      const y2=tall?y+78:y;
      if(tall)text(i?'Limit hit':'Complete',dx+98,y2,39,gray,'Body');
      text(item.score.evidence,tall?W-dx:W-dx-5,y2,tall?42:48,color,'Result','right');
    },10,.39);
  });
  const y=tall?1490:919;
  show(t,9.32,()=>{
    if(tall){center('A can pass.',y-30,65,lime);center('Hold B for a retry.',y+55,65,violet)}
    else center('B’s receipt shows a reader limit. Hold the all-clear.',y,51,violet,'Heading')
  },18,.4);
}
function retry(t){
  const first=tall?547:327,end=tall?1316:840;
  const p=tall?105:250;
  const revealing=pct(t,15.9,16.25);
  fade(1-revealing*2,()=>{
    if(tall){center('Retry B.',365,100);center('Same Git tree. No limit.',463,45,gray,'Body')}
    else center('Retry B on the same tree.',252,96)
  });
  fade(revealing*2-1,()=>{
    if(tall){center('The last file',366,88);center('is a backup.',464,90,coral)}
    else center('The last file is a backup.',252,98)
  });
  frame(first,end-first,'*.bak in src/');
  let top=first+(tall?211:163);
  const step=tall?94:76;
  const rows=[['19,998','src/19997.txt'],['19,999','src/19998.txt'],['20,000','src/19999.txt']];
  rows.forEach(([n,file],i)=>{
    const y=top+i*step;
    show(t,12.72+i*.24,()=>{text(n,p,y,tall?42:42,dim,'Terminal');text(file,p+(tall?224:316),y,tall?42:42,gray,'Terminal')},18,.34);
  });
  const lineY=top+step*2+(tall?58:44);
  show(t,13.6,()=>{
    place(p,lineY,W-2*p,2,'#70599b');
    const label='old limit',sp=tall?239:248;
    place(W-p-sp,lineY-26,sp,52,'#0c1014');
    text(label,W-p,lineY+10,tall?35:34,'#d2b5ff','Terminal','right')
  });
  const h=tall?lineY+113:lineY+85;
  show(t,14.65,()=>{
    if(tall){
      text(paths[2],p,h,46,coral,'Result');text(planted,p,h+80,47,light,'Result','left',0,W-2*p);
    }else{
      text(paths[2],p,h,46,coral,'Result');text(planted,p+316,h,49,light,'Result');
    }
  },29,.46);
  show(t,16.23,()=>{
    if(tall)center(R.score.evidence,tall?1464:922,78,coral,'Result');
    else center(R.score.evidence+'   /   '+R.score.permission,942,62,coral,'Result');
  },18,.4);
  if(tall)show(t,16.68,()=>center('All-clear withheld.',1557,50,gray,'Body'));
}
function suite(t){
  const top=tall?541:327,end=tall?1320:799, dx=tall?103:245;
  if(tall){center('Try the',359,80);center('24 test cases.',453,85,lime)}
  else center('Try the 24 test cases.',252,100);
  frame(top,end-top,'scripted cases');
  const rows=[
    [19.94,'python3 -m butdidit suite --naive','Weak checker',weak,violet],
    [22.08,'python3 -m butdidit suite','Reference checker',strong,lime]
  ];
  rows.forEach(([at,cmd,who,n,color],i)=>{
    const y=top+(tall?223:180)+i*(tall?295:176);
    command(t,at,cmd,dx,y,tall?38:41,.88);
    show(t,at+1.02,()=>{
      text(who,dx,y+(tall?115:80),tall?49:45,gray,'Body');
      text(n,W-dx,y+(tall?115:80),tall?66:58,color,'Result','right');
    });
  });
  place(dx,top+(tall?424:302),W-2*dx,2,rule);
  show(t,23.48,()=>{
    if(tall){center(mistakes+' false approvals',1478,69,violet);center('from the weak checker.',1561,48,gray,'Body')}
    else center('The weak checker let '+mistakes+' false approvals through.',925,53,violet);
  })
}
function outro(t){
  wave(t,tall?866:484,.97,tall?1.14:1.07);
  const my=tall?474:212;
  g.drawImage(mask,cx-133,my-70,266,177.333);
  center('ButDidIt?',tall?753:476,tall?165:166,light,'Heading',tall?819:1160);
  if(tall){center('Evidence',944,123,lime);words('or ','vibes?',1073,121)}
  else{
    shape('Heading',111,-2.8);
    const lw=g.measureText('Evidence').width, mw=g.measureText(' or ').width;
    shape('Italic',111,-2.8);const rw=g.measureText('vibes?').width;
    const x=(W-lw-mw-rw)/2;
    text('Evidence',x,610,111,lime,'Heading','left',-2.8);
    text(' or ',x+lw,610,111,light,'Heading','left',-2.8);
    text('vibes?',x+lw+mw,610,111,violet,'Italic','left',-2.8);
  }
  show(t,26.28,()=>center(hidden?'Download the CLI. Run it offline.':'Check tool receipts with Python.',tall?1223:726,tall?44:44,gray,'Body'));
  show(t,26.43,()=>center(hidden?'python3 butdidit.pyz demo hidden-backup':'python3 two_zeros.py',tall?1338:816,tall?49:51,light,'Terminal',W-(tall?132:246)));
  show(t,26.68,()=>center(hidden?'hugginsc10.github.io/ButDidIt/':'Chas Huggins    /    MIT',tall?1472:909,tall?41:37,gray,'Body'));
}

// Render the decisions from a fresh Python run. IDs stay out of the film.
const capture=hidden && JSON.parse(execFileSync('python3',
  ['-BS','-m','butdidit','demo','hidden-backup','--json'],{cwd:'..',encoding:'utf8'}));
if(hidden){
  assert.deepEqual(capture.stages.map(row=>[row.matches,row.complete,row.result.permission]),
    [[0,true,'PERMIT'],[0,false,'WITHHOLD'],[1,true,'WITHHOLD']]);
  assert.equal(capture.planted,'src/archive/settings.bak');
}
function hiddenOpener(t){
  wave(t,tall?925:490,1,tall?1.25:1.045);
  const offset=(1-ease(t/.55))*21;
  center('Zero matches.',(tall?687:414)+offset,tall?114:150,light,'Heading',tall?874:1210);
  center('One backup.',(tall?843:578)+offset,tall?121:158,lime,'Heading',tall?858:1200);
  show(t,.58,()=>center('How did that pass?',tall?1032:719,tall?79:83,violet,'Italic',tall?803:955),24,.52);
  show(t,1.08,()=>center(capture.planted,tall?1190:855,tall?43:40,gray,'Terminal'),12);
}
function folderIcon(x,y,size,color){
  g.save();g.translate(x,y);g.scale(size/50,size/50);
  g.strokeStyle=color;g.lineWidth=3.1;g.lineJoin='round';
  g.beginPath();g.moveTo(3,37);g.lineTo(3,4);g.lineTo(18,4);
  g.lineTo(24,11);g.lineTo(47,11);g.lineTo(47,37);g.closePath();g.stroke();
  g.restore();
}
function hiddenStep(t,i,at){
  const observation=capture.stages[i], decision=observation.result;
  const stage=[coral,violet,lime][i];
  const verdict=decision.evidence==='CONTRADICTED'?coral:stage;
  const action=['Ignore the error.','Record the error.','Restore access.'][i];
  const note=['False approval. The scan skipped a folder.','Zero so far. The search is incomplete.','The backup was there all along.'][i];
  const top=tall?531:306, bottom=tall?1360:818, x=tall?108:248;
  const width=W-2*x, y=top+(tall?194:162);
  center(action,tall?350:226,tall?96:97,light,'Heading',tall?930:1430);
  center('Claim   “No *.bak files in src/.”',tall?447:278,tall?43:36,gray,'Terminal',W-144);
  frame(top,bottom-top,'0'+(i+1)+' / 03     '+['silent skip','honest receipt','same-tree retry'][i]);
  show(t,at+.18,()=>{
    folderIcon(x,y-37,50,gray);
    text('src/',x+76,y,43,light,'Result');
    if(!tall)text('collector',W-x,y,33,dim,'Terminal','right');
  },9);
  const branch=y+(tall?103:76);
  show(t,at+.52,()=>{
    place(x+21,y+21,3,branch-y-31,'#586371');
    place(x+21,branch-12,48,3,'#586371');
    folderIcon(x+88,branch-35,46,stage);
    text('archive/',x+153,branch,tall?44:42,light,'Terminal');
    text(i===2?'readable':'access denied',W-x,branch,tall?39:40,stage,'Result','right');
  },8);
  const observed=branch+(tall?103:78);
  show(t,at+1.23,()=>{
    if(i===2){
      place(x+107,branch+18,3,observed-branch-30,'#586371');
      place(x+107,observed-15,48,3,'#586371');
      text(capture.planted.split('/').at(-1),x+182,observed,tall?48:45,lime,'Result');
    }else{
      text(i===0?'error dropped':'error = access_denied',x+90,observed,tall?42:38,stage,'Terminal');
    }
  });
  const line=observed+(tall?57:39);
  place(x,line,width,2,rule);
  show(t,at+1.92,()=>{
    const yy=line+(tall?99:56);
    text(observation.matches+' found',x,yy,tall?52:44,light,'Result');
    text('complete = '+observation.complete,W-x,yy,tall?46:43,stage,'Terminal','right');
  });
  show(t,at+2.7,()=>{
    const yy=tall?bottom-156:bottom-34;
    if(tall){
      center(decision.evidence,yy,67,verdict,'Result');
      center(decision.permission,yy+96,62,light,'Result');
    }else{
      text(decision.evidence,x,yy,51,verdict,'Result');
      text(decision.permission,W-x,yy,51,light,'Result','right');
    }
  },13);
  show(t,at+3.38,()=>{
    if(!tall)center(note,934,56,stage,'Heading',W-260);
    else{
      center(['False approval.','Zero so far.','The backup was'][i],1496,70,stage);
      center(['A folder was skipped.','The search is incomplete.','there all along.'][i],1586,60,light,'Heading',W-145);
    }
  },21);
}
const segments=hidden
  ? [[0,3.41,hiddenOpener],[3.41,10.87,t=>hiddenStep(t,0,3.41)],
    [10.87,18.37,t=>hiddenStep(t,1,10.87)],[18.37,26.04,t=>hiddenStep(t,2,18.37)],[26.04,30,outro]]
  : [[0,3.41,opener],[3.41,12.35,compare],[12.35,19.68,retry],[19.68,26.04,suite],[26.04,30,outro]];
function paint(t){
  g.fillStyle=ink;g.fillRect(0,0,W,H);
  const [start,end,scene]=segments.find(([a,b])=>a<=t&&t<b);
  if(scene!==outro)fade(1-pct(t,25.72,26.04),()=>chrome(t));
  const a=start===0?1:ease((t-start)/.25), b=end===30?1:1-pct(t,end-.18,end);
  fade(a*b,()=>scene(t),(1-a)*17-(1-b)*8);
}
const qa=hidden?[0,2.6,5.4,8.25,14.9,17,20.4,23.5,25.3,28.94]:[0,2.6,6.84,8.25,11.25,14.45,15.74,18.4,21.81,24.64,28.94];
for(const sec of qa){
  paint(sec);
  writeFileSync('../qa/frames/'+fmt+'-'+String(Math.round(sec*100)).padStart(4,'0')+'.jpg',screen.toBuffer('image/jpeg',94));
}
paint(2.6);
writeFileSync('../qa/frames/'+fmt+'-poster.png',screen.toBuffer('image/png'));
if(process.argv.includes('--video')){
  const target=hidden?(tall?'hidden-backup-vertical.mp4':'../demo/hidden-backup.mp4'):(tall?'ButDidIt-vertical.mp4':'../demo/ButDidIt.mp4');
  const ff=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgba','-s',W+'x'+H,'-r','30','-i','pipe:0','-i','score.wav','-i',hidden?'../demo/hidden-backup.vtt':'../demo/ButDidIt.vtt',
    '-map','0:v','-map','1:a','-map','2:s:0','-c:s','mov_text','-disposition:s:0','0','-metadata:s:s:0','language=eng','-t','30','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p','-c:v','libx264','-threads','5','-preset','medium','-crf','15','-profile:v','high','-level','4.1','-color_range','tv','-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-movflags','+faststart','-c:a','aac','-b:a','160k','-ar','48000','-metadata',hidden?'title=ButDidIt? | The hidden backup':'title=ButDidIt? | Two searches, zero matches','-metadata','artist=Chas Huggins',target],
    {stdio:['pipe','ignore','inherit']});
  const close=once(ff,'close');
  for(let i=0;i<900;i++){
    paint(i/30);
    if(!ff.stdin.write(Buffer.from(screen.data())))await once(ff.stdin,'drain');
    if(i%180===0)console.log(fmt,i/30,'s');
  }
  ff.stdin.end();assert.equal((await close)[0],0);console.log('Rendered',target);
}
