const BASE = import.meta.env?.VITE_API_URL ?? "";
const TOKEN_KEY = "flowpilot.token";

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (t) => sessionStorage.setItem(TOKEN_KEY, t),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(status, code, message) { super(message); this.status = status; this.code = code; }
}

async function parse(res) {
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) {
    const e = body?.error;
    throw new ApiError(res.status, e?.code ?? "http_error", e?.message ?? `Request failed (${res.status}).`);
  }
  return body;
}

export async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  const t = tokenStore.get();
  if (t) headers.Authorization = `Bearer ${t}`;
  if (body) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(BASE + path, { method, headers, body: body ? JSON.stringify(body) : form });
  } catch {
    throw new ApiError(0, "network", "Cannot reach the server. Check that the backend is running.");
  }
  return parse(res);
}

/** Multipart upload with progress (fetch cannot report upload progress). */
export function uploadPreview(file, { docType, mapping, onProgress } = {}) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append("file", file);
    if (docType) fd.append("doc_type", docType);
    if (mapping) fd.append("mapping", JSON.stringify(mapping));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", BASE + "/api/uploads/preview");
    const t = tokenStore.get();
    if (t) xhr.setRequestHeader("Authorization", `Bearer ${t}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(Math.round((100 * e.loaded) / e.total));
    xhr.onerror = () => reject(new ApiError(0, "network", "Cannot reach the server. Check that the backend is running."));
    xhr.onload = () => {
      let body = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body);
      else reject(new ApiError(xhr.status, body?.error?.code ?? "http_error", body?.error?.message ?? `Upload failed (${xhr.status}).`));
    };
    xhr.send(fd);
  });
}

/** Tell every mounted page that stored data changed (import, sample load, wallet action) so they refetch. */
export const notifyDataChanged = () => window.dispatchEvent(new Event("flowpilot:data"));
