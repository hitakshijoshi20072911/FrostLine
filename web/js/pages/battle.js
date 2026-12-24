// Battle page: pick two bots, their avatars and a map, run the match, watch the replay.
// Routes: #/battle, #/battle/<bot-name> (preselects Amber), #/watch/<match-id>.

import { api } from "../api.js";
import { TEAMS, avatarUrl, h, mount, sprite } from "../dom.js";
import { Narrator, Player, SPEEDS } from "../player.js";
import { Renderer, drawMapThumb } from "../renderer.js";
import { Replay } from "../replay.js";

const DEFAULT_PICKS = ["pebble", "magpie"];
const DEFAULT_MAP = "first-snow";
const PLAYBACK_SPEED_KEY = "frostline-playback-speed";

function getSavedPlaybackSpeed() {
  try {
    const speed = Number(localStorage.getItem(PLAYBACK_SPEED_KEY));
    return SPEEDS.includes(speed) ? speed : 10;
  } catch {
    return 10;
  }
}

export async function renderBattle(view, route, arg) {
  // The catalog is optional: when there is no server (static hosting) the page
  // still renders so a dropped replay can be watched.
  let bots = [];
  let maps = [];
  let avatars = [];
  let serverAvailable = false;
  try {
    [bots, maps, avatars] = await Promise.all([api.bots(), api.maps(), api.avatars()]);
    serverAvailable = true;
  } catch {
    serverAvailable = false;
  }

  const byName = new Map(bots.map((b) => [b.name, b]));
  const playable = bots.filter((b) => b.available);
  const pickDefault = (i) => {
    if (byName.get(DEFAULT_PICKS[i])?.available) return DEFAULT_PICKS[i];
    return playable[i]?.name ?? null;
  };

  const state = {
    picks: [0, 1].map((i) => {
      const name = pickDefault(i);
      return name ? { bot: name, avatar: byName.get(name).avatar } : { bot: null, avatar: null };
    }),
    map: maps.some((m) => m.slug === DEFAULT_MAP) ? DEFAULT_MAP : (maps[0]?.slug ?? null),
    seed: "",
    rated: false,
    replay: null,
    matchId: null,
    busy: false,
    serverAvailable,
  };
  const initialPlaybackSpeed = getSavedPlaybackSpeed();
  if (route === "battle" && byName.get(arg)?.available) {
    state.picks[0] = { bot: arg, avatar: byName.get(arg).avatar };
  }

  // ---- layout -----------------------------------------------------------------
  const canvas = h("canvas", { class: "field__canvas", role: "img", "aria-label": "Battlefield" });
  const text = h("p", { class: "textbox__text" });
  const live = h("p", { class: "visually-hidden", "aria-live": "polite" });
  const narrator = new Narrator(text, live);
  const cards = [0, 1].map((p) => trainerCard(p));
  const controls = playbackControls();
  const log = h("ol", { class: "log__list" });

  const startButton = h("button", { class: "btn btn--primary", type: "button", onclick: startBattle }, "Start battle");
  if (!serverAvailable || playable.length < 2) startButton.disabled = true;

  const setup = h(
    "section",
    { class: "panel setup", "aria-labelledby": "setup-title" },
    h("h2", { id: "setup-title", class: "panel__title" }, "Choose the battlefield"),
    h("div", { class: "map-picker", role: "radiogroup", "aria-label": "Map" }, maps.map(mapOption)),
    h(
      "div",
      { class: "setup__row" },
      h(
        "label",
        { class: "field-label" },
        "Seed",
        h("input", {
          type: "number",
          min: 0,
          max: 2147483647,
          placeholder: "random",
          class: "input",
          disabled: !serverAvailable,
          oninput: (e) => (state.seed = e.target.value),
        }),
      ),
      h(
        "label",
        { class: "check" },
        h("input", { type: "checkbox", disabled: !serverAvailable, onchange: (e) => (state.rated = e.target.checked) }),
        "Count it on the leaderboard",
      ),
      startButton,
    ),
  );

  mount(
    view,
    h(
      "section",
      { class: "battle" },
      h(
        "div",
        { class: "stage" },
        cards[0].el,
        h(
          "div",
          { class: "field" },
          h("div", { class: "field__frame" }, canvas),
          h("div", { class: "textbox" }, text, h("span", { class: "textbox__caret", "aria-hidden": "true" }), live),
          controls.el,
        ),
        cards[1].el,
      ),
      setup,
      h("details", { class: "panel log" }, h("summary", { class: "panel__title" }, "Play-by-play"), log),
    ),
  );

  // ---- rendering ----------------------------------------------------------------
  const renderer = new Renderer(canvas);
  await renderer.init();
  const player = new Player(renderer, onFrame);

  player.speed = initialPlaybackSpeed;

  const frame = canvas.parentElement;
  const resize = () => {
    const map = state.replay ? state.replay.map : state.map ? maps.find((m) => m.slug === state.map) : null;
    if (!map) return;
    renderer.setMap(map, frame.clientWidth);
    if (state.replay && player.replay === state.replay) player.draw();
    else if (serverAvailable) renderer.drawPreview();
  };
  const observer = new ResizeObserver(() => resize());
  observer.observe(frame);

  async function showPreview() {
    if (!serverAvailable || playable.length < 2 || !state.map) {
      state.replay = null;
      state.matchId = null;
      controls.setEnabled(false);
      narrator.say(
        serverAvailable
          ? "Not enough bots to start a battle yet."
          : "No server connection. Drop a replay.json onto the battlefield to watch it.",
        { instant: true },
      );
      return;
    }
    state.replay = null;
    state.matchId = null;
    controls.setEnabled(false);
    await renderer.setAvatars(state.picks.map((p) => p.avatar));
    resize();
    cards.forEach((card) => card.setStats(null));
    const names = state.picks.map((p) => byName.get(p.bot).display_name);
    const mapName = maps.find((m) => m.slug === state.map).name;
    narrator.say(`${names[0]} faces ${names[1]} on ${mapName}. Press Start battle when you're ready.`);
  }

  async function showReplay(replayData, match = null) {
    const names = match
      ? [match.bot_a, match.bot_b].map((n) => byName.get(n)?.display_name ?? n)
      : (replayData.players || []).map((p) => byName.get(p.name)?.display_name ?? p.name);
    const replay = new Replay(replayData, names);
    state.replay = replay;
    state.matchId = match?.id ?? null;
    state.passable = replay.map.rows.join("").replace(/[#T]/g, "").length;
    await renderer.setAvatars([0, 1].map((p) => replay.avatar(p)));
    resize();
    log.replaceChildren();
    controls.setEnabled(true, replay.lastFrame, state.matchId);
    player.load(replay);
    player.play();
  }

  function onFrame(index, playing) {
    const { replay } = state;
    const current = replay.frames[index];
    cards.forEach((card, p) =>
      card.setStats({
        tiles: current.scores[p],
        share: current.scores[p] / state.passable,
        units: current.units.filter((u) => u[1] === p).length,
        energy: current.energy[p],
      }),
    );
    controls.update(index, replay.lastFrame, playing);

    // The last line of a turn is its most important one (verdicts and lead changes come last).
    const lines = replay.messages[index];
    const atEnd = index === replay.lastFrame;
    if (lines.length) narrator.say(lines[lines.length - 1], { instant: !playing && !atEnd, force: atEnd });
    if (playing || atEnd) {
      for (const line of lines) log.append(h("li", {}, h("span", { class: "log__turn" }, `Turn ${index}`), line));
    }
  }

  async function startBattle() {
    if (state.busy || !serverAvailable) return;
    state.busy = true;
    startButton.disabled = true;
    startButton.textContent = "Battling…";
    narrator.say("The engine is playing every turn. This takes a few seconds…");
    try {
      const match = await api.createMatch({
        bot_a: state.picks[0].bot,
        bot_b: state.picks[1].bot,
        map: state.map,
        seed: state.seed === "" ? null : Number(state.seed),
        avatar_a: state.picks[0].avatar,
        avatar_b: state.picks[1].avatar,
        rated: state.rated,
      });
      history.replaceState(null, "", `#/watch/${match.id}`);
      await showReplay(await api.replay(match.id), match);
    } catch (error) {
      narrator.say(`The battle couldn't start: ${error.message}`, { instant: true });
    } finally {
      state.busy = false;
      startButton.disabled = false;
      startButton.textContent = "Start battle";
    }
  }

  async function openReplayFile(file) {
    if (!file) return;
    let data;
    try {
      data = await api.readReplay(file);
    } catch {
      narrator.say("That file isn't valid JSON. Drop a replay.json file.", { instant: true });
      return;
    }
    try {
      await showReplay(data, null);
    } catch (error) {
      state.replay = null;
      state.matchId = null;
      controls.setEnabled(false);
      narrator.say(`That isn't a valid replay: ${error.message}`, { instant: true });
    }
  }

  // ---- pieces -------------------------------------------------------------------
  function trainerCard(p) {
    const team = TEAMS[p];
    const portrait = sprite(avatarUrl(state.picks[p].avatar ?? "builtin/penguin"), 96, "");
    const description = h("p", { class: "trainer__desc" });
    const select = h(
      "select",
      {
        class: "input",
        "aria-label": `${team.name} bot`,
        disabled: playable.length === 0,
        onchange: (e) => {
          const bot = byName.get(e.target.value);
          if (!bot) return;
          state.picks[p] = { bot: bot.name, avatar: bot.avatar };
          refresh();
          showPreview();
        },
      },
      playable.map((b) =>
        h(
          "option",
          { value: b.name, selected: b.name === state.picks[p].bot },
          `${b.display_name} (${Math.round(b.rating)})`,
        ),
      ),
    );
    const avatarRow = h("div", { class: "avatar-row", role: "radiogroup", "aria-label": `${team.name} avatar` });
    const stats = h("dl", { class: "stats" });
    const bar = h("div", { class: "hp" }, h("div", { class: "hp__fill" }));

    function refresh() {
      const bot = state.picks[p].bot ? byName.get(state.picks[p].bot) : null;
      if (bot) {
        portrait.src = avatarUrl(state.picks[p].avatar);
        portrait.alt = `${bot.display_name} as ${state.picks[p].avatar.split("/")[1].replace(/-/g, " ")}`;
        description.textContent = bot.description;
        select.value = bot.name;
      } else {
        portrait.alt = "";
        description.textContent = serverAvailable ? "No bot selected." : "No server connection.";
      }
      avatarRow.replaceChildren(
        ...avatars.map((a) => {
          const chosen = a.id === state.picks[p].avatar;
          return h(
            "button",
            {
              type: "button",
              class: "avatar-choice",
              role: "radio",
              "aria-checked": String(chosen),
              title: a.name,
              "aria-label": a.name,
              disabled: !serverAvailable,
              onclick: () => {
                state.picks[p].avatar = a.id;
                refresh();
                showPreview();
              },
            },
            sprite(a.url, 32, ""),
          );
        }),
      );
    }
    refresh();

    const el = h(
      "aside",
      { class: `panel trainer trainer--${team.key}`, "aria-label": `${team.name} side` },
      h("h2", { class: "trainer__team" }, h("span", { class: "swatch", "aria-hidden": "true" }), `${team.name} side`),
      h("div", { class: "trainer__portrait" }, portrait),
      select,
      description,
      bar,
      stats,
      h("details", { class: "trainer__avatars" }, h("summary", {}, "Change avatar"), avatarRow),
    );

    return {
      el,
      refresh,
      setStats(values) {
        bar.firstChild.style.width = values ? `${Math.max(2, values.share * 100)}%` : "0%";
        stats.hidden = !values;
        if (!values) return;
        stats.replaceChildren(
          ...[
            ["Tiles", values.tiles],
            ["Units", values.units],
            ["Energy", values.energy],
          ].flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]),
        );
      },
    };
  }

  function mapOption(map) {
    const thumb = h("canvas", { class: "map-option__thumb", "aria-hidden": "true" });
    drawMapThumb(thumb, map, 3);
    const option = h(
      "button",
      {
        type: "button",
        class: "map-option",
        role: "radio",
        "data-slug": map.slug,
        "aria-checked": String(map.slug === state.map),
        onclick: () => {
          state.map = map.slug;
          syncMapPicker();
          showPreview();
        },
      },
      thumb,
      h("span", { class: "map-option__name" }, map.name),
      h("span", { class: "map-option__meta" }, `${map.width} by ${map.height}`),
    );
    return option;
  }

  function syncMapPicker() {
    setup
      .querySelectorAll(".map-option")
      .forEach((o) => o.setAttribute("aria-checked", String(o.dataset.slug === state.map)));
  }

  function playbackControls() {
    const icon = (path) => h("span", { class: `icon icon--${path}`, "aria-hidden": "true" });
    const button = (label, cls, onclick) =>
      h("button", { type: "button", class: "btn btn--icon", "aria-label": label, title: label, onclick }, icon(cls));
    const playBtn = button("Play", "play", () => player.toggle());
    const slider = h("input", {
      type: "range",
      class: "scrubber",
      min: 0,
      max: 0,
      value: 0,
      "aria-label": "Turn",
      oninput: (e) => {
        player.pause();
        player.seek(Number(e.target.value));
      },
    });
    const turnLabel = h("span", { class: "turn-label" }, "Turn 0");
    const speed = h(
      "select",
      {
        class: "input input--small",
        "aria-label": "Speed",
        onchange: (e) => {
          const selectedSpeed = Number(e.target.value);
          player.speed = selectedSpeed;

          try {
            localStorage.setItem(PLAYBACK_SPEED_KEY, String(selectedSpeed));
          } catch {
            // Storage may be unavailable.
          }
        },
      },
      SPEEDS.map((s) => h("option", { value: s }, `${s} turns/s`)),
    );

    speed.value = String(initialPlaybackSpeed);
    const download = h("a", { class: "link-quiet", download: "replay.json" }, "Download replay");
    const buttons = [
      button("Back to start", "first", () => player.step(-Infinity)),
      button("Previous turn", "prev", () => player.step(-1)),
      playBtn,
      button("Next turn", "next", () => player.step(1)),
      button("Jump to end", "last", () => player.step(Infinity)),
    ];
    const el = h(
      "div",
      { class: "controls" },
      h("div", { class: "controls__buttons" }, buttons),
      slider,
      turnLabel,
      speed,
      download,
    );
    return {
      el,
      setEnabled(enabled, last = 0, matchId = null) {
        [...buttons, slider, speed].forEach((b) => (b.disabled = !enabled));
        slider.max = last;
        download.hidden = !matchId;
        if (matchId) download.href = `/api/matches/${matchId}/replay`;
        turnLabel.textContent = enabled ? `Turn 0 of ${last}` : "Waiting for a battle";
      },
      update(index, last, playing) {
        slider.value = index;
        turnLabel.textContent = `Turn ${index} of ${last}`;
        playBtn.setAttribute("aria-label", playing ? "Pause" : "Play");
        playBtn.title = playing ? "Pause" : "Play";
        playBtn.firstChild.className = `icon icon--${playing ? "pause" : "play"}`;
      },
    };
  }

  // Drag a replay file onto the battlefield to watch it.
  const dragOver = (e) => {
    e.preventDefault();
    canvas.classList.add("dropzone--over");
  };
  const dragLeave = () => canvas.classList.remove("dropzone--over");
  const drop = async (e) => {
    e.preventDefault();
    e.stopPropagation();
    canvas.classList.remove("dropzone--over");
    await openReplayFile(e.dataTransfer?.files?.[0]);
  };
  canvas.addEventListener("dragover", dragOver);
  canvas.addEventListener("dragleave", dragLeave);
  canvas.addEventListener("drop", drop);
  frame.addEventListener("dragover", dragOver);
  frame.addEventListener("dragleave", dragLeave);
  frame.addEventListener("drop", async (e) => {
    e.preventDefault();
    canvas.classList.remove("dropzone--over");
    await openReplayFile(e.dataTransfer?.files?.[0]);
  });

  // Keyboard: space plays or pauses, arrows step, unless you're typing in a form field.
  const onKey = (e) => {
    if (!state.replay || e.target.closest("input, select, textarea, button")) return;
    if (e.key === " ") {
      e.preventDefault();
      player.toggle();
    }
    if (e.key === "ArrowLeft") player.step(-1);
    if (e.key === "ArrowRight") player.step(1);
  };
  document.addEventListener("keydown", onKey);

  // ---- start ----------------------------------------------------------------------
  if (route === "watch" && arg && serverAvailable) {
    try {
      const match = await api.match(arg);
      state.picks = [
        { bot: match.bot_a, avatar: match.avatar_a },
        { bot: match.bot_b, avatar: match.avatar_b },
      ];
      state.map = match.map;
      cards.forEach((card) => card.refresh());
      syncMapPicker();
      await showReplay(await api.replay(arg), match);
    } catch (error) {
      await showPreview();
      narrator.say(`That match couldn't be loaded: ${error.message}`, { instant: true });
    }
  } else if (serverAvailable && playable.length >= 2 && state.map) {
    await showPreview();
  } else {
    controls.setEnabled(false);
    narrator.say(
      serverAvailable
        ? "Not enough bots to start a battle yet."
        : "No server connection. Drop a replay.json onto the battlefield to watch it.",
      { instant: true },
    );
  }

  return () => {
    player.pause();
    observer.disconnect();
    document.removeEventListener("keydown", onKey);
    canvas.removeEventListener("dragover", dragOver);
    canvas.removeEventListener("dragleave", dragLeave);
    canvas.removeEventListener("drop", drop);
  };
}
