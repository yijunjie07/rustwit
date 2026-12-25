package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.units.*;
import java.util.*;

/**
 * The hands of the economy: who builds what where, which mines are free, where a building fits. What to buy is decided
 * elsewhere: by the learned Buyer, or by the hand-written Rules when no brain is loaded.
 */
final class Macro {
    private final Brain b;
    private final a me;
    final List<float[]> pools;
    /** builder id -> {x, y, tick ordered} of the job it is walking to */
    final Map<Long, float[]> jobs = new LinkedHashMap<Long, float[]>();
    private final Map<Integer, Integer> avoid = new LinkedHashMap<Integer, Integer>();
    String goal = "";
    boolean byLand;
    int open;
    int idleFactorySamples, factorySamples;

    /** Null: the hand-written rules decide. */
    private final Buyer buyer, watcher;
    final Rules rules;
    void watch(int tick) {
        if (watcher != null) watcher.watch(tick);
    }
    boolean learned() { return buyer != null; }
    Macro(Brain b) {
        this.b = b;
        me = b.me;
        pools = Game.pools();
        rules = new Rules(b, this);
        buyer = Buyer.of(b);
        watcher = buyer == null ? Buyer.watcher(b) : null;
    }

    private static as type(String n) {
        for (Object o : ar.ae)
            if (((as) o).i().equals(n)) return (as) o;
        return null;
    }
    private static final Map<String, as> TYPES = new HashMap<String, as>();
    static as t(String n) {
        as r = TYPES.get(n);
        if (r == null) TYPES.put(n, r = type(n));
        return r;
    }

    void step(int tick) {
        Eyes e = b.eyes;
        for (Iterator<Map.Entry<Long, float[]>> it = jobs.entrySet().iterator(); it.hasNext();) {
            Map.Entry<Long, float[]> j = it.next();
            y w = null;
            for (y u : e.builders)
                if (u.eh == j.getKey()) w = u;
            if (w == null || tick - j.getValue()[2] > 90 && w.aq()) it.remove();
        }
        goal = "army";
        if (tick % 300 < 10 || tick < 20)
            byLand = e.home == null || !b.enemyKnown || Game.reach(me, e.home.eo, e.home.ep, b.enemyX, b.enemyY, Game.LAND);
        open = openPools(tick);
        if (tick % 120 < 10 || tick < 20) sea = overseas(tick);

        if (buyer == null) {
            rules.step(tick);
            return;
        }
        List<y> hands = idleBuilders(tick);
        for (Iterator<y> it = hands.iterator(); it.hasNext();) {
            y w = it.next();
            if (b.ferry.booked(w) || help(w, tick)) it.remove();
        }
        buyer.step(tick, hands);
        buyer.tell(tick);
        for (y f : e.factories)
            if (f != e.home) {
                factorySamples++;
                if (((com.corrodinggames.rts.game.units.d.l) f).dy()) idleFactorySamples++;
            }
    }

    int openCount() { return open; }
    int count(String prefix) {
        int c = 0;
        for (y u : b.eyes.buildings)
            if (Info.of(u).name.startsWith(prefix)) c++;
        return c;
    }

    private int openPools(int tick) {
        int c = 0;
        for (int i = 0; i < pools.size(); i++)
            if (free(i, tick)) c++;
        return c;
    }
    private boolean free(int i, int tick) {
        float[] p = pools.get(i);
        y h = b.eyes.home;
        return open(i, tick) && (h == null || Game.reach(me, h.eo, h.ep, p[0], p[1], Game.LAND));
    }
    void avoid(int pool, int until) { avoid.put(pool, until); }
    /** Builders that could be given something to do right now. */
    List<y> unemployed() {
        List<y> r = new ArrayList<y>();
        for (y w : b.eyes.builders)
            if (!jobs.containsKey(w.eh) && w.aq() && !b.ferry.booked(w)) r.add(w);
        return r;
    }
    float[] job(long id) { return jobs.get(id); }
    boolean busyWith(y w) { return jobs.containsKey(w.eh); }
    boolean hasLandPool(y w, int tick) {
        for (int i = 0; i < pools.size(); i++)
            if (open(i, tick) && Game.reach(me, w.eo, w.ep, pools.get(i)[0], pools.get(i)[1], Game.LAND)) return true;
        return false;
    }
    boolean open(int i, int tick) {
        float[] p = pools.get(i);
        for (y x : b.eyes.extractors)
            if (Game.d2(x.eo, x.ep, p[0], p[1]) < 900) return false;
        for (float[] j : jobs.values())
            if (Game.d2(j[0], j[1], p[0], p[1]) < 900) return false;
        for (Eyes.Seen s : b.eyes.memory.values())
            if (s.info.building && Game.d2(s.x, s.y, p[0], p[1]) < 900) return false;
        for (com.corrodinggames.rts.game.units.am u : b.eyes.friendly)
            if (Info.of(u).building && Game.d2(u.eo, u.ep, p[0], p[1]) < 900) return false;
        Integer a = avoid.get(i);
        return a == null || tick >= a;
    }
    /** Free pools that only a ship can get to. */
    private List<float[]> overseas(int tick) {
        List<float[]> r = new ArrayList<float[]>();
        y h = b.eyes.home;
        if (h != null)
            for (int i = 0; i < pools.size(); i++) {
                float[] p = pools.get(i);
                if (!Game.reach(me, h.eo, h.ep, p[0], p[1], Game.LAND) && open(i, tick)) r.add(p);
            }
        return r;
    }
    List<float[]> sea = new ArrayList<float[]>();

    boolean mine(y w, as ty, int pool, int tick) {
        float[] p = pools.get(pool);
        if (Game.build(me, w, ty, p[0], p[1])) {
            jobs.put(w.eh, new float[] {p[0], p[1], tick});
            return true;
        }
        avoid.put(pool, tick + 600);
        return false;
    }
    /** Finish what is started nearby. */
    boolean help(y w, int tick) {
        for (y c : b.eyes.buildings)
            if (!c.bT() && c.cN == null && Game.d2(c.eo, c.ep, w.eo, w.ep) < b.g.helpFar * b.g.helpFar && helpers(c) < b.g.help) {
                Game.repair(me, w, c);
                jobs.put(w.eh, new float[] {c.eo, c.ep, tick});
                return true;
            }
        return false;
    }
    /** Builders without a job; those in danger run home. */
    List<y> idleBuilders(int tick) {
        Eyes e = b.eyes;
        List<y> free = new ArrayList<y>();
        for (y w : e.builders) {
            float d = e.visiblePower(w.eo, w.ep, 260);
            if (d > 0 && d > b.g.flee * e.ownPower(w.eo, w.ep, 300) && e.home != null
                    && Game.d2(w.eo, w.ep, e.home.eo, e.home.ep) > 250 * 250) {
                float[] j = jobs.remove(w.eh);
                if (j != null)
                    for (int i = 0; i < pools.size(); i++)
                        if (Game.d2(pools.get(i)[0], pools.get(i)[1], j[0], j[1]) < 900) avoid.put(i, tick + 60 * 60);
                Game.move(me, Collections.singletonList(w), e.home.eo, e.home.ep + 90);
            } else if (!jobs.containsKey(w.eh) && w.aq())
                free.add(w);
        }
        return free;
    }
    private int helpers(y c) {
        int n = 0;
        for (float[] j : jobs.values())
            if (Game.d2(j[0], j[1], c.eo, c.ep) < 400) n++;
        return n;
    }

    int noSea;
    private int spotAt;
    private final List<float[]> spots = new ArrayList<float[]>();
    /** Shipyard: search the whole coast, nearest to home first, on water that leads to where we need ships. */
    boolean searching() { return spotAt > 0; }
    boolean placeSea(y w, int tick) {
        y h = b.eyes.home;
        as ty = t("seaFactory");
        List<float[]> want = new ArrayList<float[]>();
        for (Eyes.Seen s : b.eyes.memory.values())
            if (s.info.naval) want.add(new float[] {s.x, s.y});
        float bx = 0, by = 0, bs = Float.MAX_VALUE;
        // nearest first, a few hundred spots a turn: checking a whole big map at once froze the game for half a second
        if (h != null && spots.isEmpty())
            for (float x = 50; x < Game.width(); x += 40)
                for (float y0 = 50; y0 < Game.height(); y0 += 40)
                    spots.add(new float[] {
                            x, y0, Game.dist(x, y0, h.eo, h.ep) + (Game.dist(x, y0, b.enemyX, b.enemyY) < 700 ? 3000 : 0)});
        if (spotAt == 0)
            Collections.sort(spots, new Comparator<float[]>() {
                public int compare(float[] p, float[] q) { return Float.compare(p[2], q[2]); }
            });
        for (int n = 0; spotAt < spots.size(); n++) {
            if (n >= 300) return false;
            float[] c = spots.get(spotAt++);
            float x = c[0], y0 = c[1];
            if (!Game.canPlace(me, ty, x, y0) || !Game.reach(me, w.eo, w.ep, x, y0, Game.LAND)) continue;
            boolean ok = want.isEmpty();
            for (float[] p : want)
                if (!ok) ok = Game.reach(me, x, y0, p[0], p[1], Game.WATER);
            if (!ok || b.eyes.danger(x, y0, 400, tick) > 600) continue;
            boolean crowded = false;
            for (y o : b.eyes.buildings)
                if (Game.d2(o.eo, o.ep, x, y0) < 85 * 85) {
                    crowded = true;
                    break;
                }
            if (!crowded) {
                bs = c[2];
                bx = x;
                by = y0;
                break;
            }
        }
        spots.clear();
        spotAt = 0;
        if (bs < Float.MAX_VALUE && Game.build(me, w, ty, bx, by)) {
            jobs.put(w.eh, new float[] {bx, by, tick, 1});
            return true;
        }
        noSea = tick + 60 * 120;
        return false;
    }

    boolean placeNear(y w, as ty, int tick, float cx, float cy, float r0, float r1) {
        for (int k = 0; k < 24; k++) {
            double ang = Math.random() * Math.PI * 2, r = r0 + Math.random() * (r1 - r0);
            float x = cx + (float) (Math.cos(ang) * r), y0 = cy + (float) (Math.sin(ang) * r);
            boolean crowded = false;
            for (y o : b.eyes.buildings)
                if (Game.d2(o.eo, o.ep, x, y0) < 85 * 85) {
                    crowded = true;
                    break;
                }
            for (float[] p : pools)
                if (Game.d2(p[0], p[1], x, y0) < 60 * 60) crowded = true;
            if (crowded || !Game.canPlace(me, ty, x, y0) || !Game.reach(me, w.eo, w.ep, x, y0, w.h())) continue;
            if (Game.build(me, w, ty, x, y0)) {
                jobs.put(w.eh, new float[] {x, y0, tick, 1});
                return true;
            }
        }
        return false;
    }
}
