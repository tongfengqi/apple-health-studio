import type { RangeKey } from "../types/health";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `请求失败 (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) msg = data.detail;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  bootstrap: () => request<any>("/api/bootstrap"),
  overview: (range: RangeKey) => request<any>(`/api/overview?range=${range}`),
  body: (range: RangeKey) => request<any>(`/api/body?range=${range}`),
  addManualBody: (payload: { day: string; weight_kg: number; body_fat_pct?: number | null }) =>
    request<any>("/api/body/manual", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  sleep: (range: RangeKey) => request<any>(`/api/sleep?range=${range}`),
  sleepNight: (day: string) => request<any>(`/api/sleep/night/${day}`),
  stress: (range: RangeKey) => request<any>(`/api/stress?range=${range}`),
  stressDay: (day: string) => request<any>(`/api/stress/day/${day}`),
  stressInsights: () => request<any>("/api/stress/insights"),
  saveNote: (
    day: string,
    payload: { subjective_stress?: number | null; mood?: string | null; tags: string[]; note: string }
  ) =>
    request<any>(`/api/notes/${day}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  fitness: (range: RangeKey) => request<any>(`/api/fitness?range=${range}`),
  radar: (range: RangeKey) => request<any>(`/api/radar?range=${range}`),
  routes: () => request<any>("/api/routes"),
  routeDetail: (filename: string) => request<any>(`/api/routes/${encodeURIComponent(filename)}`),
  ecgList: () => request<any>("/api/ecg"),
  ecgDetail: (filename: string) => request<any>(`/api/ecg/${encodeURIComponent(filename)}`),
  datahubSummary: () => request<any>("/api/datahub/summary"),
  importLocalPath: (path: string) =>
    request<any>("/api/import/local-path", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    }),
  importUpload: (file: File) =>
    request<any>("/api/import/upload", {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(file.name) },
      body: file,
    }),
  importStatus: () => request<any>("/api/import/status"),
};

// PySide6 QWebChannel desktop bridge helper
declare global {
  interface Window {
    qt?: { webChannelTransport?: unknown };
    QWebChannel?: new (transport: unknown, cb: (channel: any) => void) => void;
    __vitalisBridge?: {
      selectHealthArchive?: () => Promise<string> | string;
    };
  }
}

export function selectDesktopArchive(): Promise<string | null> {
  const fn = window.__vitalisBridge?.selectHealthArchive as any;
  if (!fn) return Promise.resolve(null);
  return new Promise((resolve) => {
    let settled = false;
    const done = (val: unknown) => {
      if (!settled) {
        settled = true;
        resolve(typeof val === "string" && val.length > 0 ? val : null);
      }
    };
    const maybePromise = fn(done);
    if (maybePromise && typeof maybePromise.then === "function") {
      maybePromise.then(done).catch(() => done(null));
    }
  });
}
