#!/usr/bin/env node
// Pre-renders the public indexable build (dist/indexable/) with static HTML,
// clean subpath pages, JSON-LD structured data, sitemap.xml, and robots.txt.
// Keeps dist/client/ and the standalone offline ButDidIt.html untouched.
import { execFileSync } from "node:child_process";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const siteDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outDir = path.join(siteDir, "dist", "indexable");
const siteUrl = "https://hugginsc10.github.io/ButDidIt/";
const repoUrl = "https://github.com/hugginsc10/ButDidIt";
const authorUrl = "https://www.chashuggins.io/";
const socialImage = siteUrl + "social.png?v=rc19";
const personId = authorUrl + "#person";
const websiteId = siteUrl + "#website";
const softwareId = siteUrl + "#software";

const toolkit = JSON.parse(readFileSync(path.join(siteDir, ".generated", "toolkit.json"), "utf8"));

const person = {
  "@type": "Person",
  "@id": personId,
  name: "Chas Huggins",
  url: authorUrl,
  jobTitle: "Backend and Platform Technical Lead",
  sameAs: [
    authorUrl,
    "https://github.com/hugginsc10",
    "https://www.linkedin.com/in/chas-huggins/",
  ],
};

const pages = [
  {
    slug: "",
    name: "ButDidIt",
    title: "ButDidIt? · Check what your AI agent actually did",
    ogTitle: "Zero seen. One was there. Check what your AI agent actually did · ButDidIt",
    description:
      "Check what your AI agent actually did. ButDidIt is a free, open-source Python CLI and library. It compares an agent’s claim with records of its tool calls.",
    ogDescription:
      "ButDidIt is a free, open-source Python CLI and library. It compares an AI agent’s claim with records of its tool calls. Try the demo and see 24 saved live sessions from 4 coding agents on 6 tasks.",
  },
  {
    slug: "zero-seen",
    component: ["ZeroSeen.jsx", "ZeroSeen"],
    chunkPrefix: "ZeroSeen-",
    name: "Zero seen demo",
    title: "Zero seen. One was there. · ButDidIt?",
    description:
      "Interactive walkthrough of an incomplete AI agent search that stopped after 2,048 of 2,113 entries and missed a backup file, based on saved live coding agent sessions.",
  },
  {
    slug: "rc19-results",
    component: ["Rc19Results.jsx", "Rc19Results"],
    chunkPrefix: "Rc19Results-",
    name: "RC19 live coding agent results",
    title: "24 live coding agent sessions · ButDidIt?",
    description:
      "24 saved live sessions across 4 coding agents (Antigravity, Claude Code, Codex, Olympus) on 6 Git search tasks, checked against tool receipts by ButDidIt.",
    dataset: {
      name: "ButDidIt 0.1.0rc19 Live Coding Agent Search Sessions",
      description:
        "24 saved live sessions across 4 coding agents and 6 committed Git search tasks on December 25, 2026, checked against recorded tool receipts.",
      datePublished: "2026-12-25",
      version: "0.1.0rc19",
    },
  },
  {
    slug: "challenge",
    component: ["Challenge.jsx", "Challenge"],
    chunkPrefix: "Challenge-",
    name: "10-case challenge",
    title: "Would you approve it? 10-case AI agent challenge · ButDidIt?",
    description:
      "Decide whether to approve or withhold 10 scripted AI agent claims from tool receipts, then compare your calls against ButDidIt’s Python checker and other agents.",
  },
  {
    slug: "pipeline",
    component: ["Pipeline.jsx", "Pipeline"],
    chunkPrefix: "Pipeline-",
    name: "CI gate",
    title: "Would you let this agent deploy? GitHub Actions CI gate · ButDidIt?",
    description:
      "Interactive GitHub Actions CI gate replay showing how ButDidIt checks an AI agent’s zero-match claim against committed Git search receipts before a deploy step runs.",
  },
  {
    slug: "release-gate",
    component: ["ReleaseGate.jsx", "ReleaseGate"],
    chunkPrefix: "ReleaseGate-",
    name: "Release gate",
    title: "SQLite release gate and delayed retry demo · ButDidIt?",
    description:
      "Move a delayed retry across a SQLite release gate and compare legacy versus unique business-key destinations, with downloadable paired Python regression tests.",
  },
  {
    slug: "contention",
    component: ["Contention.jsx", "Contention"],
    chunkPrefix: "Contention-",
    name: "SQLite reader-lock demo",
    title: "No rows changed. Why the lock error? · ButDidIt?",
    description:
      "Compare three SQLite writers with and without a reader. See how a commit can fail on unchanged data and try the same check on your Python writer.",
  },
  {
    slug: "overlap",
    component: ["Overlap.jsx", "Overlap"],
    chunkPrefix: "Overlap-",
    name: "Two SQLite writers",
    title: "Two callers. One delivery. Two rows? · ButDidIt?",
    description:
      "Step through two SQLite writers racing on the same key. Compare the replies and saved rows, then test your own Python writer with ButDidIt.",
  },
  {
    slug: "conflict",
    component: ["Conflict.jsx", "Conflict"],
    chunkPrefix: "Conflict-",
    name: "CONFLICT vs BUSY",
    title: "CONFLICT vs BUSY in SQLite · ButDidIt?",
    description:
      "Why can a Python function reach return and still raise a SQLite lock error? Change the lock, compare nine calls and test your own writer with ButDidIt.",
  },
  {
    slug: "lab",
    component: ["Lab.jsx", "AgentLab"],
    chunkPrefix: "Lab-",
    name: "Agent lab",
    title: "Agent lab: Git search and SQLite write tasks · ButDidIt?",
    description:
      "Step through 10 disposable Git search and SQLite write tasks in ButDidIt’s offline agent lab, including 3-vs-4 read procedures and bring-your-own-agent commands.",
  },
  {
    slug: "results",
    component: ["Results.jsx", "Results"],
    chunkPrefix: "Results-",
    name: "Real agent results (40-session pilot)",
    title: "Real agent results · ButDidIt?",
    description:
      "Inspect 40 saved live agent sessions from an earlier pilot across 10 Git and SQLite tasks, including recorded tool call traces, separate checks, and CSV export.",
    dataset: {
      name: "ButDidIt Earlier Pilot Live Agent Sessions",
      description:
        "40 saved live sessions across 4 coding agents and 10 Git and SQLite lab tasks on December 24, 2026, checked against recorded tool receipts.",
      datePublished: "2026-12-24",
      version: "0.1.0rc14",
    },
  },
  {
    slug: "one-receipt",
    component: ["OneReceipt.jsx", "OneReceipt"],
    chunkPrefix: "OneReceipt-",
    name: "Compare chat replies to one search receipt",
    title: "One search. Two replies. · ButDidIt?",
    description:
      "Would your AI chat approve an incomplete search? Compare up to four replies against the same scripted tool record in this browser and download six Python tests.",
  },
  {
    slug: "scope",
    component: ["Scope.jsx", "Scope"],
    chunkPrefix: "Scope-",
    name: "Check the scope of AI agent edits",
    title: "Did your AI agent stay in scope? · ButDidIt?",
    description:
      "Stop a forbidden file edit in a Python tool. See whether four AI agents tried again after a refusal in 192 live sessions on a synthetic project.",
  },
];

const subpageSlugs = pages.filter(p => p.slug).map(p => p.slug);
const homeAnchors = ["playground", "docs", "about", "hidden-backup", "right-count", "your-input", "your-agent", "your-chat"];

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

function escapeJsonLd(data) {
  return JSON.stringify(data).replaceAll("<", "\\u003c");
}

function stripTags(html) {
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/\s+/g, " ")
    .trim();
}

function extractFaqs(markup) {
  const entries = [];
  for (const match of markup.matchAll(/<details class="more"><summary>(.*?)<\/summary><div>(.*?)<\/div><\/details>/gs)) {
    const question = stripTags(match[1]);
    const answer = stripTags(match[2]);
    if (question && answer) {
      entries.push({
        "@type": "Question",
        name: question,
        acceptedAnswer: { "@type": "Answer", text: answer },
      });
    }
  }
  return entries;
}

function buildAssetMap() {
  const assetFiles = readdirSync(path.join(outDir, "assets"));
  const map = new Map();
  for (const file of assetFiles) {
    const match = file.match(/^(.+?)-[A-Za-z0-9_-]{6,}(\.[a-z0-9]+)$/);
    if (match) {
      map.set(match[1] + match[2], "assets/" + file);
    }
  }
  return { assetFiles, map };
}

function rewriteMarkup(markup, slug, assetMap) {
  const prefix = slug ? "../" : "./";
  let out = markup;
  // Rewrite Vite dev-mode /src/assets/<file> paths emitted by ssrLoadModule to built hashed assets.
  out = out.replace(/(["'])\/?src\/assets\/([^"']+)\1/g, (full, quote, name) => {
    const built = assetMap.get(name);
    if (!built) throw new Error(`Missing built asset for src/assets/${name}`);
    return quote + prefix + built + quote;
  });
  // Ensure crawler-visible links in pre-rendered HTML point to real subpath URLs.
  out = out.replace(/href="#([^"]+)"/g, (full, target) => {
    if (target === "home") return `href="${prefix}"`;
    if (subpageSlugs.includes(target)) {
      return target === slug ? full : `href="${prefix}${target}/"`;
    }
    const deep = subpageSlugs.find(name => target.startsWith(name + "/"));
    if (deep) {
      return deep === slug ? full : `href="${prefix}${deep}/#${target}"`;
    }
    if (slug && homeAnchors.includes(target)) {
      return `href="../#${target}"`;
    }
    return full;
  });
  return out;
}

function buildStructuredData(page, homeMarkup) {
  const canonical = page.slug ? siteUrl + page.slug + "/" : siteUrl;
  if (!page.slug) {
    const faqs = extractFaqs(homeMarkup);
    const graph = [
      person,
      {
        "@type": "WebSite",
        "@id": websiteId,
        name: "ButDidIt",
        alternateName: ["ButDidIt?", "butdidit"],
        url: siteUrl,
        description: page.description,
        inLanguage: "en",
        publisher: { "@id": personId },
      },
      {
        "@type": ["SoftwareApplication", "SoftwareSourceCode"],
        "@id": softwareId,
        name: "ButDidIt",
        alternateName: ["ButDidIt?", "butdidit"],
        description: page.description,
        url: siteUrl,
        codeRepository: repoUrl,
        programmingLanguage: "Python",
        runtimePlatform: "Python 3.10+",
        operatingSystem: "Linux, macOS, Windows",
        applicationCategory: "DeveloperApplication",
        softwareVersion: toolkit.version,
        license: "https://opensource.org/license/mit",
        isAccessibleForFree: true,
        offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
        image: socialImage,
        author: { "@id": personId },
        keywords:
          "AI agent verification, tool call receipts, Python CLI, agent evaluation, idempotency, regression testing, GitHub Actions CI gate",
      },
    ];
    if (faqs.length > 0) {
      graph.push({
        "@type": "FAQPage",
        "@id": siteUrl + "#faq",
        mainEntity: faqs,
      });
    }
    return { "@context": "https://schema.org", "@graph": graph };
  }

  const graph = [
    person,
    {
      "@type": "WebPage",
      "@id": canonical + "#webpage",
      url: canonical,
      name: page.title,
      description: page.description,
      inLanguage: "en",
      isPartOf: { "@id": websiteId },
      about: { "@id": softwareId },
      author: { "@id": personId },
    },
    {
      "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: "ButDidIt", item: siteUrl },
        { "@type": "ListItem", position: 2, name: page.name, item: canonical },
      ],
    },
  ];
  if (page.dataset) {
    graph.push({
      "@type": "Dataset",
      name: page.dataset.name,
      description: page.dataset.description,
      url: canonical,
      version: page.dataset.version,
      datePublished: page.dataset.datePublished,
      license: "https://opensource.org/license/mit",
      creator: { "@id": personId },
      isAccessibleForFree: true,
    });
  }
  return { "@context": "https://schema.org", "@graph": graph };
}

function replaceMeta(html, attr, key, value) {
  const escaped = escapeHtml(value);
  const pattern = new RegExp(`(<meta ${attr}="${key}" content=")[^"]*(")`);
  if (!pattern.test(html)) throw new Error(`Missing meta ${attr}="${key}"`);
  return html.replace(pattern, () => `<meta ${attr}="${key}" content="${escaped}"`);
}

function buildHtml(template, page, renderedMarkup, chunkFile) {
  const canonical = page.slug ? siteUrl + page.slug + "/" : siteUrl;
  const ogTitle = page.ogTitle ?? page.title;
  const ogDescription = page.ogDescription ?? page.description;
  let html = template;

  if (page.slug) {
    html = html
      .replaceAll('href="./assets/', 'href="../assets/')
      .replaceAll('src="./assets/', 'src="../assets/');
  }

  html = html.replace(/<title>[^<]*<\/title>/, () => `<title>${escapeHtml(page.title)}</title>`);
  html = html.replace(
    /<link rel="canonical" href="[^"]*" \/>/,
    () => `<link rel="canonical" href="${canonical}" />`,
  );
  html = replaceMeta(html, "name", "description", page.description);
  html = replaceMeta(html, "property", "og:url", canonical);
  html = replaceMeta(html, "property", "og:title", ogTitle);
  html = replaceMeta(html, "name", "twitter:title", ogTitle);
  html = replaceMeta(html, "property", "og:description", ogDescription);
  html = replaceMeta(html, "name", "twitter:description", ogDescription);

  const preload = chunkFile
    ? `    <link rel="modulepreload" crossorigin href="../assets/${chunkFile}" />\n`
    : "";
  const jsonLd = `    <script type="application/ld+json">${escapeJsonLd(
    buildStructuredData(page, renderedMarkup),
  )}</script>\n`;
  html = html.replace("</head>", () => preload + jsonLd + "  </head>");

  if (!html.includes('<div id="root"></div>')) {
    throw new Error("Missing empty #root mount node in built index.html");
  }
  html = html.replace('<div id="root"></div>', () => `<div id="root">${renderedMarkup}</div>`);

  if (html.includes("/src/assets/")) {
    throw new Error(`Unresolved /src/assets/ path in ${page.slug || "index"}.html`);
  }
  return html;
}

function lastModDate() {
  try {
    const out = execFileSync("git", ["log", "-1", "--format=%cs"], {
      cwd: path.dirname(siteDir),
      encoding: "utf8",
    }).trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(out)) return out;
  } catch {
    // Fall back when built from an archive outside Git.
  }
  return "2026-12-26";
}

function writeRobotsAndSitemap() {
  const robots = [
    "User-agent: *",
    "Allow: /",
    "",
    `Sitemap: ${siteUrl}sitemap.xml`,
    "",
  ].join("\n");
  writeFileSync(path.join(outDir, "robots.txt"), robots, "utf8");

  const lastmod = lastModDate();
  const entries = pages.map(page => {
    const loc = page.slug ? siteUrl + page.slug + "/" : siteUrl;
    return [
      "  <url>",
      `    <loc>${loc}</loc>`,
      `    <lastmod>${lastmod}</lastmod>`,
      "  </url>",
    ].join("\n");
  });
  const sitemap = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...entries,
    "</urlset>",
    "",
  ].join("\n");
  writeFileSync(path.join(outDir, "sitemap.xml"), sitemap, "utf8");
  writeFileSync(path.join(outDir, "butdidit-sitemap.xml"), sitemap, "utf8");
  writeFileSync(
    path.join(outDir, "googlefde7bc56420f6be5.html"),
    "google-site-verification: googlefde7bc56420f6be5.html",
    "utf8",
  );
}

async function main() {
  const template = readFileSync(path.join(outDir, "index.html"), "utf8");
  if (template.includes("noindex")) {
    throw new Error("dist/indexable/index.html still contains a noindex directive");
  }
  const { assetFiles, map: assetMap } = buildAssetMap();
  const server = await createServer({
    configFile: false,
    root: siteDir,
    appType: "custom",
    logLevel: "error",
    esbuild: { jsx: "automatic" },
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false, ws: false, watch: null },
  });

  try {
    const { App } = await server.ssrLoadModule("/src/App.jsx");
    for (const page of pages) {
      const canonical = page.slug ? siteUrl + page.slug + "/" : siteUrl;
      let initialView;
      if (page.component) {
        const [file, exportName] = page.component;
        const mod = await server.ssrLoadModule("/src/" + file);
        initialView = mod[exportName];
        if (!initialView) throw new Error(`Missing export ${exportName} in ${file}`);
      }
      globalThis.window = { location: { href: canonical } };
      let markup;
      try {
        markup = renderToStaticMarkup(createElement(App, { initialHref: canonical, initialView }));
      } finally {
        delete globalThis.window;
      }
      const rewritten = rewriteMarkup(markup, page.slug, assetMap);
      const chunkFile = page.chunkPrefix
        ? assetFiles.find(file => file.startsWith(page.chunkPrefix) && file.endsWith(".js"))
        : undefined;
      const html = buildHtml(template, page, rewritten, chunkFile);
      const dest = page.slug
        ? path.join(outDir, page.slug, "index.html")
        : path.join(outDir, "index.html");
      mkdirSync(path.dirname(dest), { recursive: true });
      writeFileSync(dest, html, "utf8");
    }
  } finally {
    await server.close();
  }

  writeRobotsAndSitemap();
  console.log(`Pre-rendered ${pages.length} pages, robots.txt, and sitemap.xml in dist/indexable/`);
}

await main();
