package rwbrain.brain;

import com.corrodinggames.rts.game.units.ao;
import com.corrodinggames.rts.game.units.y;
import java.util.*;

/** Which of the enemies we know about could a kind of unit get at? Facts for the buyer to weigh, not advice. */
final class Match {
    private final Brain b;
    private final Map<Long, Boolean> way = new HashMap<Long, Boolean>();
    private final Map<Info, float[]> now = new HashMap<Info, float[]>();
    private int at = -9999;
    private float[] uncovered = new float[0];
    private final List<Eyes.Seen> foes = new ArrayList<Eyes.Seen>();
    private float[] dock;
    Match(Brain b) { this.b = b; }

    /**
     * {share of the known enemy it can reach and hit, share that nothing we have can deal with but this can, share of their
     * firepower that can hit it}
     */
    float[] of(Info i, int tick) {
        Eyes e = b.eyes;
        if (e.home == null) return new float[3];
        if (tick - at >= 240) {
            at = tick;
            now.clear();
            foes.clear();
            foes.addAll(e.memory.values());
            for (Eyes.Seen s : foes)
                if (s.visible && s.unit.Q()) s.info.under = true;
            uncovered = new float[foes.size()];
            Map<Info, Float> ours = new HashMap<Info, Float>();
            for (List<y> l : Arrays.asList(e.army, e.air, e.ships))
                for (y u : l) {
                    Info x = Info.of(u);
                    Float p = ours.get(x);
                    ours.put(x, (p == null ? 0 : p) + Info.power(u));
                }
            for (int k = 0; k < uncovered.length; k++) {
                float can = 0;
                for (Map.Entry<Info, Float> o : ours.entrySet())
                    if (can < 1500 && gets(o.getKey(), foes.get(k))) can += o.getValue();
                uncovered[k] = 1 - Math.min(1, can / 1500);
            }
        }
        float[] r = now.get(i);
        if (r != null) return r;
        r = new float[3];
        float all = 0, guns = 0;
        for (int k = 0; k < uncovered.length; k++) {
            Info o = foes.get(k).info;
            float w = o.cost;
            all += w;
            if (gets(i, foes.get(k))) {
                r[0] += w;
                r[1] += w * uncovered[k];
            }
            if (o.combat || o.turret) {
                guns += w;
                if (o.hits(i)) r[2] += w;
            }
        }
        if (all > 0) {
            r[0] /= all;
            r[1] /= all;
        }
        if (guns > 0) r[2] /= guns;
        now.put(i, r);
        return r;
    }
    private boolean gets(Info i, Eyes.Seen s) {
        String n = i.name;
        if (n.startsWith("landFactory") || n.startsWith("mechFactory")) return !s.info.under && walk(Game.LAND, 150, s);
        if (n.startsWith("airFactory")) return !s.info.under;
        if (n.startsWith("seaFactory")) return walk(Game.WATER, 200, s); // what it could send out
        if (!i.combat && !i.turret || !i.hits(s.info)) return false;
        return i.flies || i.turret && !s.info.building || !i.turret && walk(i.move, i.range, s);
    }
    /** From home (ships: from our water) to somewhere within range of it. The ground does not change, so every answer is kept. */
    private boolean walk(ao how, float range, Eyes.Seen s) {
        long key = ((long) (s.x / 50) << 40) ^ ((long) (s.y / 50) << 20) ^ ((long) (range / 50) << 8) ^ how.ordinal();
        Boolean k = way.get(key);
        if (k != null) return k;
        y h = b.eyes.home;
        float x = h.eo, y = h.ep;
        if (how == Game.WATER) {
            if (dock == null) dock = shore(x, y);
            if (dock.length == 0) return false;
            x = dock[0];
            y = dock[1];
        }
        boolean ok = b.me.a(x, y, s.x, s.y, how);
        for (int q = 0; q < 16 && !ok; q++) {
            double a = q * Math.PI / 4;
            float d = range * (q < 8 ? .9f : .5f);
            ok = b.me.a(x, y, s.x + (float) Math.cos(a) * d, s.y + (float) Math.sin(a) * d, how);
        }
        way.put(key, ok);
        return ok;
    }
    private float[] shore(float x, float y) {
        for (y u : b.eyes.ships) return new float[] {u.eo, u.ep};
        for (int d = 100; d <= 900; d += 80)
            for (int q = 0; q < 16; q++) {
                float px = x + (float) Math.cos(q * Math.PI / 8) * d, py = y + (float) Math.sin(q * Math.PI / 8) * d;
                if (px > 0 && py > 0 && px < Game.width() && py < Game.height() && b.me.a(px, py, px, py, Game.WATER))
                    return new float[] {px, py};
            }
        return new float[0];
    }
}
