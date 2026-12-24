// Bot roster: who is in the arena, who wrote them and how to challenge them.

import { api } from "../api.js";
import { h, mount, sprite } from "../dom.js";

const GROUPS = [
  ["starter", "Starter bots", "Copy one of these to begin. `arena new-bot my-bot` does it for you."],
  ["reference", "Reference bots", "Opponents with one clear strategy each. Every new bot is tested against them."],
  ["community", "Community bots", "Written by contributors. Yours goes here when your pull request is merged."],
];

export async function renderBots(view) {
  const bots = await api.bots();
  mount(
    view,
    h(
      "section",
      { class: "panel page" },
      h("h1", { class: "page__title" }, "Bots"),
      h(
        "p",
        { class: "page__lead" },
        "A bot is any program that reads the game state as JSON and answers with orders. Python, C++ or anything else.",
      ),
      GROUPS.map(([key, title, blurb]) => {
        const members = bots.filter((b) => b.category === key);
        return h(
          "section",
          { class: "roster" },
          h("h2", { class: "roster__title" }, title),
          h("p", { class: "roster__blurb" }, blurb),
          members.length
            ? h("ul", { class: "roster__list" }, members.map(botRow))
            : h("p", { class: "notice" }, "No bots here yet. Be the first: see docs/WRITING_A_BOT.md."),
        );
      }),
    ),
  );
  return null;
}

function botRow(bot) {
  return h(
    "li",
    { class: "roster__item" },
    sprite(bot.avatar_url, 48, ""),
    h(
      "div",
      { class: "roster__body" },
      h(
        "p",
        { class: "roster__name" },
        bot.display_name,
        h("span", { class: "tag" }, bot.language),
        bot.available ? null : h("span", { class: "tag tag--warn" }, "not built"),
      ),
      h("p", { class: "roster__desc" }, bot.description),
      h(
        "p",
        { class: "roster__meta" },
        `by ${bot.author}, rated ${bot.rating.toFixed(0)} after ${bot.games} ${bot.games === 1 ? "game" : "games"}`,
      ),
    ),
    bot.available ? h("a", { class: "btn", href: `#/battle/${bot.name}` }, "Challenge") : null,
  );
}
