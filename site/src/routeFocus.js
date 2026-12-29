// Capture focus during the layout effect. The reader can tab to a link before
// the next frame, even on a page that loaded straight from the offline file.
export function scheduleRouteFocus({id, top, route, placed}, doc = document) {
  const view = doc.defaultView;
  const before = doc.activeElement;
  const frame = view.requestAnimationFrame(() => {
    const target = doc.getElementById(id);
    if (!target) return;
    const active = doc.activeElement;
    const moved = active !== before || placed.current === route;
    placed.current = route;
    // When a loading message disappears, the body gets focus. Preserve any
    // control the reader chose, including its scroll position.
    if (moved && active !== doc.body && active !== target) return;
    target.focus({preventScroll: true});
    if (top) view.scrollTo(0, 0);
    else target.scrollIntoView({block: "start"});
  });
  return () => view.cancelAnimationFrame(frame);
}
