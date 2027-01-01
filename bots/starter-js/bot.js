const fs = require("node:fs");
const readline = require("node:readline");

const CRYSTAL_RANGE = 5;
// Search in Pebble's order so equally short routes break ties the same way.
const steps = [
  ["N", 0, -1],
  ["E", 1, 0],
  ["S", 0, 1],
  ["W", -1, 0],
];

function findTarget(map, owners, unit, reserved) {
  const { rows, width, height, you } = map;
  const [enemyX, enemyY] = map.bases[1 - you];
  const queue = [{ x: unit.x, y: unit.y, distance: 0 }];
  const seen = new Set([unit.y * width + unit.x]);
  let nearest;

  // Breadth-first search finds the closest tile first. Keep it as a fallback
  // while looking for crystals within five steps in the same search.
  for (const { x, y, distance, first } of queue) {
    if (nearest && distance > CRYSTAL_RANGE) break;
    const tile = y * width + x;
    if (distance > 0 && owners[y][x] !== String(you) && !reserved.has(tile)) {
      if (!nearest) nearest = { tile, first };
      if (rows[y][x] === "*") return { tile, first };
    }

    for (const [move, dx, dy] of steps) {
      const nx = x + dx;
      const ny = y + dy;
      if (nx < 0 || nx >= width || ny < 0 || ny >= height) continue;
      if ("#T".includes(rows[ny][nx]) || (nx === enemyX && ny === enemyY)) continue;
      const next = ny * width + nx;
      if (seen.has(next)) continue;
      seen.add(next);
      // The engine only needs the first step, not the entire path.
      queue.push({ x: nx, y: ny, distance: distance + 1, first: first ?? move });
    }
  }
  return nearest;
}

function play(map, state) {
  const units = state.units.filter((unit) => unit.owner === map.you);
  const reserved = new Set();
  const orders = [];
  for (const unit of units) {
    const target = findTarget(map, state.owners, unit, reserved);
    if (!target) continue; // Units without orders stay put.
    reserved.add(target.tile);
    orders.push({ unit: unit.id, move: target.first });
  }

  const spawn = state.energy[map.you] >= map.spawn_cost && units.length < map.max_units;
  return { turn: state.turn, orders, spawn };
}

// Each line is one JSON message. Keep stdout for replies and use console.error for logs.
// Use the file descriptors directly for compatibility with Windows arena pipes.
const stdin = fs.createReadStream(null, { fd: 0 });
const input = readline.createInterface({ input: stdin });
function send(reply) {
  fs.writeSync(1, JSON.stringify(reply) + "\n");
}
let map;
input.on("line", (line) => {
  const message = JSON.parse(line);
  if (message.type === "init") {
    // The map stays fixed for the match. Signal readiness before the first turn.
    map = message;
    send({ type: "ready", name: "pika" });
  } else if (message.type === "turn") {
    // Echo the turn number so the engine can discard late replies.
    send(play(map, message));
  } else if (message.type === "end") {
    stdin.destroy();
  }
});
