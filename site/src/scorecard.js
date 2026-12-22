import mask from "./assets/mark.webp";
import wave from "./assets/waves.webp";

async function picture(src) {
  const img = new Image();
  img.src = src;
  await img.decode();
  return img;
}

// A static link preview and a personal scorecard share the same artwork.
// All drawing happens in the browser using bundled images and typefaces.
export async function drawCard(canvas, score, total) {
  const [mark, waves] = await Promise.all([picture(mask), picture(wave),
    document.fonts.load("820 90px Inter"), document.fonts.load("italic 820 90px Inter"),
    document.fonts.load("550 28px GeistMono")]);
  canvas.width = 1280;
  canvas.height = 640;
  const ctx = canvas.getContext("2d");
  const ink = "#080b0d", white = "#f9fafb", lime = "#c2fd56", purple = "#bc92ff";
  ctx.fillStyle = ink;
  ctx.fillRect(0, 0, 1280, 640);
  ctx.save();
  ctx.globalAlpha = 0.87;
  ctx.globalCompositeOperation = "screen";
  ctx.drawImage(waves, -55, 75, 1390, 430);
  ctx.restore();
  const shade = ctx.createLinearGradient(0, 0, 1280, 0);
  for (const [stop, color] of [[0, ink+"00"], [0.12, ink+"22"], [0.20, ink+"e6"],
    [0.80, ink+"e6"], [0.88, ink+"22"], [1, ink+"00"]]) shade.addColorStop(stop, color);
  ctx.fillStyle = shade;
  ctx.fillRect(0, 0, 1280, 640);
  ctx.textAlign = "center";
  const type = (text, x, y, font, color = white, spacing = 0) => {
    ctx.fillStyle = color;
    ctx.font = font;
    ctx.letterSpacing = spacing + "px";
    ctx.fillText(text, x, y);
  };
  ctx.drawImage(mark, 469, 40, 115, 77);
  type("ButDidIt?", 704, 98, "850 49px Inter", white, -2);
  if (score) {
    type("WOULD YOU APPROVE IT?", 640, 179, "550 28px GeistMono", purple, 3);
    type(score.correct + " / " + total, 640, 345, "850 175px Inter", lime, -8);
    type("correct decisions", 640, 403, "630 38px Inter", white, -1);
  } else {
    type("Are we running on", 640, 231, "830 84px Inter", white, -4);
    type("evidence", 430, 346, "840 95px Inter", lime, -4);
    type("or", 696, 346, "840 90px Inter", white, -4);
    type("vibes?", 903, 346, "italic 840 95px Inter", purple, -4);
    type("Check AI agent claims against your tool receipts.", 640, 416, "560 34px Inter", white, -1);
  }
  ctx.fillStyle = "#37404b";
  ctx.fillRect(75, 464, 1130, 2);
  if (score) {
    const metric = (n, label) => n + " " + label + (n === 1 ? "" : "s");
    type(metric(score.falseApprovals, "false approval"), 342, 531, "550 32px GeistMono");
    type(metric(score.falseRefusals, "false refusal"), 938, 531, "550 32px GeistMono");
  } else {
    type("Would you approve it? Take the challenge.", 640, 531, "750 38px Inter", white, -1);
  }
  if (score) type("A challenge by Chas Huggins", 640, 442, "580 23px Inter", white);
  type("hugginsc10.github.io/ButDidIt/#challenge", 640, 593, "550 26px GeistMono", lime);
}

export async function saveScorecard(score, total) {
  const canvas = document.createElement("canvas");
  await drawCard(canvas, score, total);
  const png = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
  if (!png) throw new Error("Unable to create scorecard");
  const link = document.createElement("a");
  link.download = "ButDidIt-" + score.correct + "-of-" + total + ".png";
  link.href = URL.createObjectURL(png);
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
