import {build} from "vite";
import react from "@vitejs/plugin-react";
import {createHash} from "node:crypto";
import {readFile,writeFile} from "node:fs/promises";
import {fileURLToPath} from "node:url";
import {resolve,extname} from "node:path";

const root = fileURLToPath(new URL("../",import.meta.url));
const read = path => readFile(resolve(root,path),"utf8");
const mime = {
  ".mp4":"video/mp4", ".jpg":"image/jpeg", ".vtt":"text/vtt",
  ".pyz":"application/octet-stream", ".zip":"application/zip",
  ".txt":"text/plain;charset=utf-8", ".md":"text/markdown;charset=utf-8",
};
const files = {};
const sums = await read("public/SHA256SUMS.txt");
files["SHA256SUMS.txt"] = [mime[".txt"], Buffer.from(sums).toString("base64")];
for (const line of sums.trimEnd().split("\n")) {
  const [hash,path] = line.split("  ");
  if (!/^(files|packets)\/[A-Za-z0-9_-]+\.[A-Za-z0-9]+$/.test(path) || !mime[extname(path)]) {
    throw new Error("Unexpected asset name " + path);
  }
  const bytes = await readFile(resolve(root,"public",path));
  if (createHash("sha256").update(bytes).digest("hex") !== hash) throw new Error("File changed " + path);
  files[path] = [mime[extname(path)],bytes.toString("base64")];
}
const built = await build({
  configFile:false, root, plugins:[react()],
  define:{"process.env.NODE_ENV":JSON.stringify("production")},
  build:{
    write:false,
    lib:{entry:resolve(root,"src/main.jsx"),formats:["iife"],name:"ButDidIt"},
    minify:"esbuild",
    target:"es2022", cssCodeSplit:false,
  }
});
const outputs = (Array.isArray(built)?built:[built]).flatMap(r=>r.output);
// Pages that load on demand online must all be inside the one script here.
const scripts = outputs.filter(x=>x.type==="chunk");
const script = scripts[0].code;
if (scripts.length !== 1 || /\bimport\(/.test(script)) throw Error("The offline build must be a single script");
const style = outputs.find(x=>x.fileName.endsWith(".css")).source;
const icon = (await readFile(resolve(root,"src/assets/mark.webp"))).toString("base64");
const shell = (await read("index.html"))
  .replace(/<link rel="icon"[^>]*>/,()=>'<link rel="icon" href="data:image/webp;base64,'+icon+'" />')
  // A local copy has no public address, and its links must not point off the page.
  .replace(/\s*<link rel="canonical"[^>]*>/,"")
  .replace("</head>",()=>"<style>"+style+"</style>\n  </head>")
  .replace(/<script type="module" src="\/src\/main.jsx"><\/script>/,()=>
    "<script>window.__BDI_FILES__="+JSON.stringify(files)+";</script>\n<script>"+
    script.replace(/<\/script/gi,"<\\/script")+"\n</script>");
if (/(?:src|href)=["']\/|url\(["']?(?:[./]|https?:)/.test(shell) ||
    !style.includes("data:font/") || !script.includes("data:image/webp") ||
    !shell.includes("window.__BDI_FILES__=")) throw Error("Missing or external resource in the offline build");
await writeFile(resolve(root,"ButDidIt.html"),shell);
console.log("Standalone HTML contains the site, embedded fonts, all demo recordings and all",Object.keys(files).length,"files.");
