// Hosted downloads use relative, same-origin URLs. The standalone build
// embeds the identical bytes and only decodes files as they are requested.
import { siteRootPrefix } from "./links.js";

const cache = new Map();
export function asset(path) {
  const win = typeof window !== "undefined" ? window : undefined;
  if (!win?.__BDI_FILES__) return siteRootPrefix(win?.location?.href) + path;
  if (!cache.has(path)) {
    const [type, data] = win.__BDI_FILES__[path];
    const raw = atob(data);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < bytes.length; i++) bytes[i] = raw.charCodeAt(i);
    cache.set(path, URL.createObjectURL(new Blob([bytes], {type})));
  }
  return cache.get(path);
}
