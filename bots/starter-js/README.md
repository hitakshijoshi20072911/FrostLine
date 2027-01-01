# Pika · JavaScript starter

Install Node.js 18 or newer and follow the [arena setup](../../README.md).
No npm packages are needed. From the repository root, run:

```sh
node --version
arena check pika
arena play pika drifter
```

The arena starts `node bot.js` in this folder. Running it directly waits for
[JSON messages](../../docs/PROTOCOL.md) on stdin. Use `console.error` for debugging
so the engine sees only replies on stdout.

Pika follows Pebble's strategy. Each unit prefers a crystal within five safe
steps, then falls back to the nearest tile it doesn't own. Units reserve their
destinations for the turn. Pika spawns whenever energy and the unit cap allow.

To experiment, change `CRYSTAL_RANGE` in `bot.js` to zero and play against
Pebble with `arena play pika pebble`. Pika will take the closest available
tile without making a detour for crystals.
