// Hosted downloads use relative, same-origin URLs. The standalone build
// embeds the identical bytes and only decodes files as they are requested.
const cache = new Map();
export function asset(path) {
  if (!window.__BDI_FILES__) return "./" + path;
  if (!cache.has(path)) {
    const [type, data] = window.__BDI_FILES__[path];
    const raw = atob(data);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < bytes.length; i++) bytes[i] = raw.charCodeAt(i);
    cache.set(path, URL.createObjectURL(new Blob([bytes], {type})));
  }
  return cache.get(path);
}
