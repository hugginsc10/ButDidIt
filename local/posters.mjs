// Extract the same title frame used by the README and mobile preview.
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import sharp from "sharp";

process.chdir(fileURLToPath(new URL("../",import.meta.url)));
for (const [source, target, width, tall] of [
  ["toolkit/demo/ButDidIt.mp4", "toolkit/demo/preview.jpg", 1200, false],
  ["downloads/ButDidIt-vertical.mp4", "site/src/assets/portrait.webp", 648, true],
]) {
  const frame = execFileSync("ffmpeg", ["-v","error","-i",source,"-vf","select=eq(n\\,78)",
    "-frames:v","1","-q:v","2","-vcodec","mjpeg","-f","image2pipe","pipe:1"], {maxBuffer:4*1024*1024});
  const image = sharp(frame).resize(width, tall ? 1152 : undefined);
  const encoded = tall ? image.webp({quality:92}) : image.jpeg({quality:93,chromaSubsampling:"4:4:4"});
  await encoded.toFile(target);
}
