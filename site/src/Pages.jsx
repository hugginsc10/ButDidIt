import {useEffect, useState} from "react";

// The home page never needs these files, so each one loads when its page opens. A static import of
// a page from the home page would pull it back into the first download. See tests/bundle.test.mjs.
const loaders = {
  scope: () => import("./Scope.jsx").then(file => file.Scope),
  "one-receipt": () => import("./OneReceipt.jsx").then(file => file.OneReceipt),
  "release-gate": () => import("./ReleaseGate.jsx").then(file => file.ReleaseGate),
  conflict: () => import("./Conflict.jsx").then(file => file.Conflict),
  overlap: () => import("./Overlap.jsx").then(file => file.Overlap),
  contention: () => import("./Contention.jsx").then(file => file.Contention),
  lab: () => import("./Lab.jsx").then(file => file.AgentLab),
  results: () => import("./Results.jsx").then(file => file.Results),
  challenge: () => import("./Challenge.jsx").then(file => file.Challenge),
  pipeline: () => import("./Pipeline.jsx").then(file => file.Pipeline),
  "zero-seen": () => import("./ZeroSeen.jsx").then(file => file.ZeroSeen),
  "rc19-results": () => import("./Rc19Results.jsx").then(file => file.Rc19Results),
};
const loaded = {};

// A page that has already loaded renders at once, so Back and forward stay immediate.
export function usePage(page) {
  const [visit, setVisit] = useState({page, failed: false});
  // Each visit is a new try. Resetting while rendering, not in an effect, means an earlier
  // failure is never shown or announced while the new request is pending.
  if (visit.page !== page) setVisit({page, failed: false});
  useEffect(() => {
    if (!page || loaded[page]) return;
    let current = true;
    const settle = failed => {if (current) setVisit({page, failed});};
    loaders[page]().then(view => {
      loaded[page] = view;
      settle(false);
    }, () => settle(true));
    return () => {current = false;};
  }, [page]);
  return {View: page ? loaded[page] : undefined, failed: visit.failed};
}

// This holds the page's ID, so links, focus and the skip link work before the page arrives.
export function PendingPage({page, name, failed}) {
  return <section id={page} className="section results" tabIndex={-1} aria-labelledby="pending-title">
    {failed ? <div role="alert">
      <h1 id="pending-title">The {name} didn’t load.</h1>
      <p className="intro">The connection may have dropped, or the site was updated after you opened it. Reload to try again.</p>
      {/* A new deployment renames the files. Only a fresh index.html knows the new names. */}
      <button type="button" className="primary small" onClick={() => window.location.reload()}>Reload the page</button>
      <p><a className="text-link" href="#home">Back to ButDidIt?</a></p>
    </div> : <p id="pending-title" className="intro" role="status">Loading the {name}…</p>}
  </section>;
}
