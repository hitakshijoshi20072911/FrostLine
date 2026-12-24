// Recent matches, newest first, each with a link to its replay.

import { api } from "../api.js";
import { avatarUrl, h, mount, sprite } from "../dom.js";

const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export async function renderMatches(view) {
  const [matches, bots] = await Promise.all([api.matches(50), api.bots()]);
  const names = new Map(bots.map((b) => [b.name, b.display_name]));
  const displayName = (slug) => names.get(slug) ?? slug;
  mount(
    view,
    h(
      "section",
      { class: "panel page" },
      h("h1", { class: "page__title" }, "Matches"),
      matches.length === 0
        ? h(
            "p",
            { class: "notice" },
            "No matches yet. Start one on the Battle page, or run `arena play pebble drifter`.",
          )
        : h(
            "ul",
            { class: "match-list" },
            matches.map((m) => matchRow(m, displayName)),
          ),
    ),
  );
  return null;
}

function matchRow(m, displayName) {
  const side = (name, avatar, won) =>
    h("span", { class: `match__side ${won ? "match__side--won" : ""}` }, sprite(avatarUrl(avatar), 32, ""), name);
  const outcome = m.winner === null ? "Draw" : `${displayName(m.winner === 0 ? m.bot_a : m.bot_b)} won by ${m.reason}`;
  return h(
    "li",
    { class: "match" },
    side(displayName(m.bot_a), m.avatar_a, m.winner === 0),
    h("span", { class: "match__score" }, `${m.scores[0]} – ${m.scores[1]}`),
    side(displayName(m.bot_b), m.avatar_b, m.winner === 1),
    h("span", { class: "match__meta" }, `${outcome}, on ${m.map}. ${when.format(new Date(m.created_at))}`),
    h("a", { class: "btn", href: `#/watch/${m.id}` }, "Watch"),
  );
}
