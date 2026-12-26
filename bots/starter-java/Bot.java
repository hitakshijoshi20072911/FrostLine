/*
 * FrostLine bot communication protocol:
 *
 * The engine sends newline-delimited JSON messages through standard input.
 *
 * 1. Init message:
 *    - Sent once when the bot starts.
 *    - type: "init"
 *    - Important fields used by this bot:
 *      you, width, height, spawn_cost, max_units, rows, and bases.
 *    - The bot initializes its player, map, and enemy base information.
 *    - It replies with {"type":"ready","name":"java-starter"}.
 *
 * 2. Turn message:
 *    - Sent for each game turn.
 *    - type: "turn"
 *    - Important fields used by this bot:
 *      turn, energy, owners, and units.
 *    - Each unit contains id, owner, x, and y.
 *    - The bot replies with a JSON object containing:
 *      turn: the current turn number,
 *      orders: unit movement orders (unit ID and direction),
 *      spawn: whether to spawn a new unit.
 *
 * 3. End message:
 *    - type: "end"
 *    - Signals that the game is over.
 *    - The bot exits its input loop without sending a response.
 *
 * Each response is written as one JSON line to standard output.
 */

import java.io.*;
import java.util.*;

public class Bot {
    static final int CRYSTAL_DETOUR = 5;
    static final String[] DIRS = {"N", "E", "S", "W"};
    static final int[] DX = {0, 1, 0, -1};
    static final int[] DY = {-1, 0, 1, 0};

    static int me, enemy, width, height, spawnCost, maxUnits;
    static int turn;
    static List<String> rows;
    static List<String> owners;
    static int energy;
    static List<Unit> units = new ArrayList<>();
    static int enemyBaseX, enemyBaseY;

    static class Unit {
        int id, owner, x, y;
        Unit(int id, int owner, int x, int y) {
            this.id = id;
            this.owner = owner;
            this.x = x;
            this.y = y;
        }
    }

    static class Node {
        int x, y, first, distance;
        Node(int x, int y, int first, int distance) {
            this.x = x;
            this.y = y;
            this.first = first;
            this.distance = distance;
        }
    }

    static int key(int x, int y) {
        return y * width + x;
    }

    static boolean safe(int x, int y) {
        if (x < 0 || x >= width || y < 0 || y >= height)
            return false;
        char tile = rows.get(y).charAt(x);
        return tile != '#' && tile != 'T'
            && !(x == enemyBaseX && y == enemyBaseY);
    }

    static int ownerAt(int x, int y) {
        char c = owners.get(y).charAt(x);
        return c == '.' ? -1 : c - '0';
    }

    static boolean goal(int x, int y, Set<Integer> reserved,
                        boolean crystalOnly) {
        if (reserved.contains(key(x, y)) || ownerAt(x, y) == me)
            return false;
        return !crystalOnly || rows.get(y).charAt(x) == '*';
    }

    static Node pathTo(Unit unit, Set<Integer> reserved,
                       boolean crystalOnly, int maxDistance) {
        boolean[] seen = new boolean[width * height];
        Queue<Node> queue = new ArrayDeque<>();

        seen[key(unit.x, unit.y)] = true;
        queue.add(new Node(unit.x, unit.y, -1, 0));

        while (!queue.isEmpty()) {
            Node current = queue.remove();

            if (current.distance > 0 &&
                goal(current.x, current.y, reserved, crystalOnly)) {
                return current;
            }

            if (maxDistance >= 0 &&
                current.distance >= maxDistance) {
                continue;
            }

            for (int d = 0; d < 4; d++) {
                int nx = current.x + DX[d];
                int ny = current.y + DY[d];

                if (!safe(nx, ny)) continue;

                int k = key(nx, ny);
                if (seen[k]) continue;

                seen[k] = true;
                int first = current.distance == 0 ? d : current.first;

                queue.add(new Node(nx, ny, first,
                                   current.distance + 1));
            }
        }
        return null;
    }

    // Reads the initial game state and stores player and map information.
    static void initialize(Map<String, Object> init) {
        me = number(init.get("you"));
        enemy = 1 - me;
        width = number(init.get("width"));
        height = number(init.get("height"));
        spawnCost = number(init.get("spawn_cost"));
        maxUnits = number(init.get("max_units"));
        rows = strings(init.get("rows"));

        List<Object> bases = list(init.get("bases"));
        List<Object> enemyBase = list(bases.get(enemy));
        enemyBaseX = number(enemyBase.get(0));
        enemyBaseY = number(enemyBase.get(1));
    }

    // Processes the current turn, assigns unit movements, and decides whether to spawn.
    static void processTurn(Map<String, Object> msg) {
        turn = number(msg.get("turn"));

        List<Object> energyList = list(msg.get("energy"));
        energy = number(energyList.get(me));

        owners = strings(msg.get("owners"));
        units.clear();

        for (Object item : list(msg.get("units"))) {
            Map<String, Object> u = object(item);
            units.add(new Unit(
                number(u.get("id")),
                number(u.get("owner")),
                number(u.get("x")),
                number(u.get("y"))
            ));
        }

        List<Unit> mine = new ArrayList<>();
        for (Unit u : units) {
            if (u.owner == me) mine.add(u);
        }

        Set<Integer> reserved = new HashSet<>();
        StringBuilder orders = new StringBuilder();
        boolean firstOrder = true;

        for (Unit u : mine) {
            Node route = pathTo(u, reserved, true, CRYSTAL_DETOUR);

            if (route == null) {
                route = pathTo(u, reserved, false, -1);
            }

            if (route == null) continue;

            reserved.add(key(route.x, route.y));

            if (!firstOrder) orders.append(",");
            firstOrder = false;

            orders.append("{\"unit\":").append(u.id)
                  .append(",\"move\":\"").append(DIRS[route.first])
                  .append("\"}");
        }

        boolean spawn = energy >= spawnCost && mine.size() < maxUnits;

        System.out.println(
            "{\"turn\":" + turn +
            ",\"orders\":[" + orders + "]" +
            ",\"spawn\":" + spawn + "}"
        );
        System.out.flush();
    }

    static int number(Object value) {
        return ((Number)value).intValue();
    }

    @SuppressWarnings("unchecked")
    static Map<String, Object> object(Object value) {
        return (Map<String, Object>)value;
    }

    @SuppressWarnings("unchecked")
    static List<Object> list(Object value) {
        return (List<Object>)value;
    }

    static List<String> strings(Object value) {
        List<String> result = new ArrayList<>();
        for (Object item : list(value)) result.add((String)item);
        return result;
    }

    // Small JSON parser: no external libraries required.
    static class Json {
        String s;
        int p;

        Json(String s) {
            this.s = s;
        }

        void ws() {
            while (p < s.length() && Character.isWhitespace(s.charAt(p))) p++;
        }

        Object parse() {
            ws();
            char c = s.charAt(p);

            if (c == '{') return parseObject();
            if (c == '[') return parseArray();
            if (c == '"') return parseString();
            if (c == 't') { p += 4; return true; }
            if (c == 'f') { p += 5; return false; }
            if (c == 'n') { p += 4; return null; }

            int start = p;
            if (c == '-') p++;
            while (p < s.length() &&
                   (Character.isDigit(s.charAt(p)) ||
                    s.charAt(p) == '.' ||
                    s.charAt(p) == 'e' ||
                    s.charAt(p) == 'E' ||
                    s.charAt(p) == '+' ||
                    s.charAt(p) == '-')) p++;

            String num = s.substring(start, p);
            return num.contains(".") || num.contains("e") || num.contains("E")
                ? Double.valueOf(num) : Long.valueOf(num);
        }

        Map<String, Object> parseObject() {
            Map<String, Object> result = new LinkedHashMap<>();
            p++;
            ws();

            if (s.charAt(p) == '}') { p++; return result; }

            while (true) {
                ws();
                String key = parseString();
                ws();
                p++;
                result.put(key, parse());
                ws();

                if (s.charAt(p) == '}') { p++; break; }
                p++;
            }
            return result;
        }

        List<Object> parseArray() {
            List<Object> result = new ArrayList<>();
            p++;
            ws();

            if (s.charAt(p) == ']') { p++; return result; }

            while (true) {
                result.add(parse());
                ws();

                if (s.charAt(p) == ']') { p++; break; }
                p++;
            }
            return result;
        }

        String parseString() {
            StringBuilder result = new StringBuilder();
            p++;

            while (p < s.length()) {
                char c = s.charAt(p++);
                if (c == '"') break;

                if (c == '\\') {
                    char e = s.charAt(p++);
                    switch (e) {
                        case '"': result.append('"'); break;
                        case '\\': result.append('\\'); break;
                        case '/': result.append('/'); break;
                        case 'b': result.append('\b'); break;
                        case 'f': result.append('\f'); break;
                        case 'n': result.append('\n'); break;
                        case 'r': result.append('\r'); break;
                        case 't': result.append('\t'); break;
                        case 'u':
                            result.append((char)Integer.parseInt(
                                s.substring(p, p + 4), 16));
                            p += 4;
                            break;
                        default: throw new IllegalArgumentException("Bad escape");
                    }
                } else {
                    result.append(c);
                }
            }
            return result.toString();
        }
    }

    // Reads JSON messages and responds to initialization, turn, and end events.
    public static void main(String[] args) throws Exception {
        BufferedReader input = new BufferedReader(
            new InputStreamReader(System.in));

        String line;
        boolean initialized = false;

        while ((line = input.readLine()) != null) {
            try {
                Map<String, Object> msg = object(new Json(line).parse());
                String type = (String)msg.get("type");

                if ("init".equals(type)) {
                    initialize(msg);
                    initialized = true;
                    System.out.println(
                        "{\"type\":\"ready\",\"name\":\"java-starter\"}");
                    System.out.flush();
                } else if ("turn".equals(type) && initialized) {
                    processTurn(msg);
                } else if ("end".equals(type)) {
                    break;
                }
            } catch (Exception e) {
                System.err.println("Java starter error: " + e.getMessage());
                System.err.flush();
            }
        }
    }
}
