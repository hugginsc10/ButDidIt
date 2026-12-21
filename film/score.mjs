// An original restrained 96 BPM synth cue with keystrokes timed to the terminal.
import {writeFileSync} from 'node:fs'
const hz=48000, frames=hz*30, out=new Float64Array(2*frames), pi=2*Math.PI;
let seed=652;
function rand(){seed=(1664525*seed+1013904223)>>>0;return seed/4294967296}
function sound(at,duration,pan,fn){
 const start=Math.round(hz*at), len=Math.floor(hz*duration);
 const l=Math.sqrt(.5-pan*.5),r=Math.sqrt(.5+pan*.5);
 for(let s=0;s<len&&s+start<frames;s++){
    const x=fn(s/hz,s/len);const i=2*(start+s);
    out[i]+=x*l;out[i+1]+=x*r;
 }
}
function note(at,n,level=0.08,d=1.2,pan=0){
 const f=pi*440*2**((n-69)/12);
 sound(at,d,pan,(t,p)=>level*(1-Math.exp(-250*t))*Math.exp(-5.9*p)*(Math.sin(t*f)+.21*Math.sin(t*f*2.007)+.085*Math.sin(t*f*3)*Math.exp(-21*t)));
}
function bed(at,n,d,vol,pan){
 const f=pi*440*2**((n-69)/12);
 sound(at,d,pan,(t,p)=>vol*(Math.sin(f*t)+.34*Math.sin(1.004*f*t)+.12*Math.sin(2*f*t))*Math.sin(p*Math.PI)**.96);
}
const bars=[[38,57,61,64,66],[35,54,57,61,62],[31,54,57,59,62],[33,52,57,59,61],[38,57,61,64,66],[35,54,57,61,62],[31,54,57,59,62],[33,52,56,59,61],[31,50,54,57,59],[33,52,57,59,61],[38,54,57,61,64],[38,54,57,62,66]];
for(let [i,[bass,...triad]]of bars.entries()){
 const s=i*2.5;
 bed(s,bass,2.68,.122,0);
 triad.forEach((k,j)=>bed(s+.06*j,k,2.72,.024,(j-1.5)*.4));
 if(i===5)continue;
 for(let j of (i===11?[0,1]:[0,2,3,6])){
  const at=s+j*.3125;
  if(at>13.3&&at<16.05)continue;
  note(at,triad[[0,1,3,2,1,2,1,0][j]]+(j===3?12:0),j===0?.088:.044,1.34,j%3===0?.38:-.38);
 }
 if(i!==11)for(let j of [0,2])sound(s+j*.625,.23,0,t=>.13*Math.exp(-20*t)*Math.sin(pi*(57*t+3.5*(1-Math.exp(-32*t)))));
}
function key(at){
 const f=640+rand()*450;
 let prev=0;
 sound(at,.046,rand()*.43-.215,(t,p)=>{
   prev=.55*prev+.45*(rand()*2-1);
   return .15*Math.exp(-p*7)*(.43*Math.sin(pi*f*t)+prev);
 });
}
for(let [at,count] of [[3.55,14],[19.94,17],[22.08,14]])for(let n=0;n<count;n++)key(at+n*.86/count+.013*rand());
for(const s of [4.62,5.05,5.64,12.72,12.96,13.2,13.6,21,23.1])key(s);
for(const [at,m]of [[.1,66],[.64,73],[7.45,74],[7.59,78],[8.52,71],[8.68,66],[14.65,47],[14.72,59],[16.23,62],[16.4,57],[23.1,69],[23.27,74],[26.1,62],[26.25,69],[26.38,76],[26.52,78],[28.78,74]])note(at,m,.137,at===14.65?2.7:1.37);
const data=Buffer.alloc(44+frames*4);
data.write('RIFF');data.writeUInt32LE(data.length-8,4);data.write('WAVEfmt ',8);data.writeUInt32LE(16,16);data.writeUInt16LE(1,20);data.writeUInt16LE(2,22);data.writeUInt32LE(hz,24);data.writeUInt32LE(hz*4,28);data.writeUInt16LE(4,32);data.writeUInt16LE(16,34);data.write('data',36);data.writeUInt32LE(frames*4,40);
for(let i=0;i<out.length;i++)data.writeInt16LE(Math.round(Math.tanh(1.83*out[i])*30000*Math.min(1,i/4200,(out.length-i)/68000)),44+i*2);
writeFileSync(new URL('score.wav',import.meta.url),data);
