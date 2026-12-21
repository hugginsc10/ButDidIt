// Local visual QA. Pair at identical dimensions so spacing and type can be judged.
import sharp from "sharp";
import {fileURLToPath} from "node:url";
import {mkdir} from "node:fs/promises";
const base = fileURLToPath(new URL("../", import.meta.url));
const before = base+"../ButDidIt-Hybrid/";
const pass=process.argv[2]||"revised";
const dest=base+"qa/compare";
await mkdir(dest,{recursive:true});
async function pair(name,a,b,w,h,clip,target){
  const items=[];
  const left=clip?.left||0,top=clip?.top||0, width=clip?.width||w,height=clip?.height||h;
  const size=target||width, high=Math.round(size*height/width);
  for (const [i,path] of [a,b].entries()){
    const buffer = await sharp(path).resize(w,h,{fit:"fill"}).png().toBuffer();
    const input=await sharp(buffer).extract({left,top,width,height}).resize(size,high).png().toBuffer();
    items.push({input,left:i*(size+5),top:0});
  }
  await sharp({create:{width:size*2+5,height:high,channels:3,background:"#394550"}})
   .composite(items).jpeg({quality:94,chromaSubsampling:"4:4:4"}).toFile(dest+"/"+pass+"-"+name+".jpg");
}
for(const [device,w,h,wide] of [["desktop",1487,1058,735],["mobile",390,867,390]]){
 const chosen=before+"qa/"+device+"-final.jpg", original=before+"reference/"+device+".png", now=base+"qa/"+device+"-"+pass+".jpg";
 const dims=await sharp(now).metadata();
 if(dims.width!==w||dims.height!==h)throw Error("Reshoot "+now);
 await pair(device,chosen,now,w,h,null,wide);
 await pair(device+"-art",original,now,w,h,null,wide);
 if(device==="desktop"){
   await pair("type",chosen,now,w,h,{left:248,top:131,width:990,height:373},690);
   await pair("trace",chosen,now,w,h,{left:93,top:627,width:1302,height:414},715);
   await pair("brand",chosen,now,w,h,{left:21,top:3,width:366,height:98});
 }else{
   await pair("phone-actions",chosen,now,w,h,{left:0,top:305,width:390,height:470});
 }
}
