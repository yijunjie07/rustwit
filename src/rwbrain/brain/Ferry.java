package rwbrain.brain;

import com.corrodinggames.rts.game.units.ak;
import com.corrodinggames.rts.game.units.y;
import java.util.*;

/** Hovercraft carry builders to resource pools on other islands, then fetch them for the next one. */
final class Ferry {
    static final class Trip {
        long passenger;
        int pool;
        float x, y;
        int since, next;
        boolean loaded;
    }
    private final Brain b;
    final Map<Long, Trip> trips = new LinkedHashMap<Long, Trip>();
    Ferry(Brain b) { this.b = b; }

    boolean booked(y w) {
        for (Trip t : trips.values())
            if (t.passenger == w.eh) return true;
        return false;
    }
    boolean target(int pool) {
        for (Trip t : trips.values())
            if (t.pool == pool) return true;
        return false;
    }
    int aboard() {
        int n = 0;
        for (y f : b.eyes.ferries) n += ((ak) f).bB();
        return n;
    }

    void step(int tick) {
        Set<Long> alive = new HashSet<Long>();
        for (y f : b.eyes.ferries) alive.add(f.eh);
        for (Iterator<Map.Entry<Long, Trip>> it = trips.entrySet().iterator(); it.hasNext();) {
            Map.Entry<Long, Trip> t = it.next();
            if (!alive.contains(t.getKey())) {
                b.macro.avoid(t.getValue().pool, tick + 60 * 120);
                it.remove();
            }
        }
        for (y f : b.eyes.ferries) {
            Trip t = trips.get(f.eh);
            int load = ((ak) f).bB();
            if (t == null) {
                if (tick % 60 < 10 || load > 0) plan(f, load, tick);
                continue;
            }
            if (load > 0 && !t.loaded) {
                t.loaded = true;
                t.since = tick;
                t.next = 0;
            }
            if (t.loaded && load == 0) {
                trips.remove(f.eh);
                if (b.g.over > .5f)
                    for (y w : b.eyes.builders)
                        if (w.eh == t.passenger && b.macro.open(t.pool, tick))
                            b.macro.mine(w, Macro.t("extractorT1"), t.pool, tick);
                continue;
            }
            if (tick - t.since > 60 * 90) {
                b.macro.avoid(t.pool, tick + 60 * 120);
                trips.remove(f.eh);
                continue;
            }
            if (tick < t.next) continue;
            t.next = tick + 60;
            if (!t.loaded) {
                y p = null;
                for (y w : b.eyes.builders)
                    if (w.eh == t.passenger) p = w;
                if (p == null) {
                    trips.remove(f.eh);
                    continue;
                }
                if (Game.d2(f.eo, f.ep, p.eo, p.ep) > 100 * 100) Game.move(b.me, Collections.singletonList(f), p.eo, p.ep);
                Game.board(b.me, p, f);
            } else if (Game.d2(f.eo, f.ep, t.x, t.y) < 80 * 80)
                Game.unload(b.me, f);
            else
                Game.move(b.me, Collections.singletonList(f), t.x, t.y);
        }
    }

    private void plan(y f, int load, int tick) {
        Eyes e = b.eyes;
        y home = e.home;
        if (home == null) return;
        y who = null;
        if (load == 0 && (who = passenger(f.eo, f.ep, f, tick)) == null) return;
        Trip best = find(f.eo, f.ep, who == null ? f.eo : who.eo, who == null ? f.ep : who.ep, tick);
        if (best == null) return;
        best.since = tick;
        best.loaded = load > 0;
        best.passenger = who == null ? -1 : who.eh;
        trips.put(f.eh, best);
    }
    /** The closest builder with nothing to do on his island; the last one at home stays. Without a ship f: whoever could go. */
    y passenger(float fx, float fy, y f, int tick) {
        y home = b.eyes.home, who = null;
        float wd = Float.MAX_VALUE;
        int near = 0;
        for (y w : b.eyes.builders)
            if (Game.reach(b.me, home.eo, home.ep, w.eo, w.ep, Game.LAND)) near++;
        for (y w : b.eyes.builders) {
            if (!w.aq() || booked(w) || b.macro.busyWith(w) || b.macro.hasLandPool(w, tick) || f != null && !f.d(w, false))
                continue;
            if (near <= 1 && Game.reach(b.me, home.eo, home.ep, w.eo, w.ep, Game.LAND)) continue;
            float d = Game.d2(w.eo, w.ep, fx, fy);
            if (d < wd) {
                wd = d;
                who = w;
            }
        }
        return who;
    }
    /** The best free pool for a ship at (fx, fy) with the builder waiting at (sx, sy), and where to land. */
    Trip find(float fx, float fy, float sx, float sy, int tick) {
        Eyes e = b.eyes;
        y home = e.home;
        Trip best = null;
        float bs = Float.MAX_VALUE;
        for (int i = 0; i < b.macro.pools.size(); i++) {
            float[] p = b.macro.pools.get(i);
            if (!b.macro.open(i, tick) || target(i) || !Game.reach(b.me, fx, fy, p[0], p[1], Game.HOVER)) continue;
            if (Game.dist(p[0], p[1], b.enemyX, b.enemyY) < 600 || e.danger(p[0], p[1], 380, tick) > 200) continue;
            float s = Game.dist(p[0], p[1], sx, sy) + 0.6f * Game.dist(p[0], p[1], home.eo, home.ep);
            if (s >= bs) continue;
            for (int k = 0; k < 16; k++) {
                float x = p[0] + (float) (Math.random() * 200 - 100), y = p[1] + (float) (Math.random() * 200 - 100);
                if (!b.me.a(x, y, x, y, Game.LAND) || !Game.reach(b.me, x, y, p[0], p[1], Game.LAND)
                        || !b.me.a(fx, fy, x, y, Game.HOVER))
                    continue;
                best = new Trip();
                best.x = x;
                best.y = y;
                best.pool = i;
                bs = s;
                break;
            }
        }
        return best;
    }
}
