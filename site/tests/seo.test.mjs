import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { asset } from "../src/downloads.js";
import {
  firstCase, localCaseRoute, pageHref, pathSection, readPage, site, siteRootPrefix, subpages,
} from "../src/links.js";

test("clean subpath URLs resolve to their section and preserve trailing-slash asset prefixes", () => {
  for (const slug of subpages) {
    for (const url of [site + slug + "/", site + slug + "/index.html", "http://127.0.0.1:4267/" + slug + "/"]) {
      assert.equal(pathSection(url), slug);
      assert.equal(siteRootPrefix(url), "../");
      const route = readPage(url);
      assert.equal(route.section, slug);
      assert.equal(route.id, firstCase);
      if (slug === "release-gate") assert.equal(route.timing, "before");
    }
    assert.equal(pathSection(site + slug), slug);
    assert.equal(siteRootPrefix(site + slug), "./");
  }
  assert.equal(pathSection(site), "");
  assert.equal(siteRootPrefix(site), "./");
  assert.equal(pathSection("file:///demo/challenge/index.html"), "");
  assert.equal(siteRootPrefix("file:///demo/challenge/index.html"), "./");
});

test("pageHref emits crawlable relative paths online and hash fragments in standalone files", () => {
  assert.equal(pageHref("home", site), "./");
  assert.equal(pageHref("challenge", site), "./challenge/");
  assert.equal(pageHref("docs", site), "#docs");

  const sub = site + "challenge/";
  assert.equal(pageHref("home", sub), "../");
  assert.equal(pageHref("results", sub), "../results/");
  assert.equal(pageHref("docs", sub), "../#docs");
  assert.equal(new URL(localCaseRoute(sub, "lost-reply"), sub).href, site + "?case=lost-reply#playground");

  const offline = "file:///demo/ButDidIt.html";
  assert.equal(pageHref("home", offline), "#home");
  assert.equal(pageHref("challenge", offline), "#challenge");
  assert.equal(pageHref("docs", offline), "#docs");
});

test("hosted downloads resolve back to the site root from subpath pages", () => {
  globalThis.window = { location: { href: site + "release-gate/" } };
  try {
    assert.equal(asset("files/butdidit.pyz"), "../files/butdidit.pyz");
    assert.equal(asset("SHA256SUMS.txt"), "../SHA256SUMS.txt");
  } finally {
    delete globalThis.window;
  }
});

test("hash links on a subpath still take priority over the pathname", () => {
  assert.equal(readPage(site + "challenge/#home").section, "home");
  assert.equal(readPage(site + "challenge/#docs").section, "docs");
  assert.deepEqual(readPage(site + "lab/#lab/sqlite-rollback-4"), {
    id: firstCase, section: "lab", task: "sqlite-rollback-4",
  });
  assert.deepEqual(readPage(site + "release-gate/#release-gate/after"), {
    id: firstCase, section: "release-gate", timing: "after",
  });
});

test("indexable build emits pre-rendered pages, JSON-LD, robots.txt, and sitemap.xml when built", () => {
  const indexable = new URL("../dist/indexable/", import.meta.url);
  if (!existsSync(indexable)) return;
  const robots = readFileSync(new URL("robots.txt", indexable), "utf8");
  assert.match(robots, /^User-agent: \*\nAllow: \/\n\nSitemap: https:\/\/hugginsc10\.github\.io\/ButDidIt\/sitemap\.xml\n$/);
  const sitemap = readFileSync(new URL("sitemap.xml", indexable), "utf8");
  assert.equal(readFileSync(new URL("butdidit-sitemap.xml", indexable), "utf8"), sitemap);
  assert.deepEqual([...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map(match => match[1]),
    [site, ...subpages.map(slug => site + slug + "/")]);
  for (const url of [site, ...subpages.map(slug => site + slug + "/")]) {
    assert.ok(sitemap.includes(`<loc>${url}</loc>`), url);
  }
  const verification = readFileSync(new URL("googlefde7bc56420f6be5.html", indexable), "utf8");
  assert.equal(verification, "google-site-verification: googlefde7bc56420f6be5.html");
  const home = readFileSync(new URL("index.html", indexable), "utf8");
  assert.doesNotMatch(home, /noindex/);
  assert.match(home, /<h1[^>]*>Check what/);
  for (const slug of subpages) {
    assert.ok(home.includes(`href="./${slug}/"`), slug);
    const subHtml = readFileSync(new URL(slug + "/index.html", indexable), "utf8");
    assert.doesNotMatch(subHtml, /noindex|\/src\/assets\/|"\.\/assets\//);
    assert.ok(subHtml.includes(`href="${site}${slug}/"`), slug);
    assert.ok(subHtml.includes("<h1"), slug);
    const ld = JSON.parse(subHtml.match(/<script type="application\/ld\+json">(.*?)<\/script>/s)[1]);
    assert.equal(ld["@context"], "https://schema.org");
  }
});
