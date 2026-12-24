// Thin wrapper around the HTTP API (see /docs for the full schema).

async function request(path, options = {}) {
  const response = await fetch(`/api${path}`, options);
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      // body was not JSON; keep the status text
    }
    throw new Error(detail);
  }
  const type = response.headers.get("content-type") || "";
  return type.includes("application/json") ? response.json() : response.blob();
}

const postJson = (path, body) =>
  request(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => request("/health"),
  bots: () => request("/bots"),
  maps: () => request("/maps"),
  avatars: () => request("/avatars"),
  leaderboard: () => request("/leaderboard"),
  matches: (limit = 30) => request(`/matches?limit=${limit}`),
  match: (id) => request(`/matches/${encodeURIComponent(id)}`),
  replay: (id) => request(`/matches/${encodeURIComponent(id)}/replay`),
  createMatch: (body) => postJson("/matches", body),
  previewAvatar: (form) => request("/avatars/preview", { method: "POST", body: form }),
  uploadAvatar: (form) => request("/avatars", { method: "POST", body: form }),
  // Reads a replay file dropped onto the battlefield, so a match can be watched
  // without a running server.
  readReplay: async (file) => {
    const text = await file.text();
    try {
      return JSON.parse(text);
    } catch {
      throw new Error("not valid JSON");
    }
  },
};
