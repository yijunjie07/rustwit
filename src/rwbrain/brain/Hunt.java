package rwbrain.brain;

import com.corrodinggames.rts.game.units.ao;
import com.corrodinggames.rts.game.units.y;
import java.util.*;

/** Aircraft, ships and the final clean-up: reach what tanks cannot, and find the last hidden enemies. */
final class Hunt {
    private final Brain b;
    private int next;
    private final Map<Long, float[]> goals = new LinkedHashMap<Long, float[]>();
    Hunt(Brain b) { this.b = b; }

    void step(int tick) {
        if (tick < next) return;
        next = tick + 45;
        Eyes e = b.eyes;
        List<y> wing = new ArrayList<y>(), fighters = new ArrayList<y>(), ships = new ArrayList<y>();
        for (y u : e.air)
            if (Info.of(u).ground)
                wing.add(u);
            else
                fighters.add(u);
        for (y u : e.ships) ships.add(u);
        fly(wing, true, tick);
        fly(fighters, false, tick);
        sail(ships, tick);
    }

    private final Set<Long> flying = new LinkedHashSet<Long>(), fleet = new LinkedHashSet<Long>();
    /** Leave together, never one by one: units wait until the waiting group is strong enough, and a beaten group comes home. */
    private List<y> group(List<y> all, Set<Long> out, float enough) {
        float wait = 0, away = 0;
        List<y> r = new ArrayList<y>();
        Set<Long> alive = new HashSet<Long>();
        for (y u : all) {
            alive.add(u.eh);
            if (out.contains(u.eh))
                away += Info.power(u);
            else
                wait += Info.power(u);
        }
        if (wait >= enough || away >= enough && wait >= enough * 0.5f)
            for (y u : all) out.add(u.eh);
        else if (away > 0 && away < enough * 0.35f)
            for (y u : all) out.remove(u.eh);
        for (y u : all)
            if (out.contains(u.eh)) r.add(u);
        return r;
    }

    private void fly(List<y> us, boolean ground, int tick) {
        if (us.isEmpty()) return;
        Eyes e = b.eyes;
        y home = e.home;
        if (home == null) return;
        if (ground && !lastOnes()) {
            Set<Long> live = new HashSet<Long>();
            for (y u : us) live.add(u.eh);
            flying.retainAll(live);
            boolean raided = false;
            for (Eyes.Seen s : e.visible)
                if (!s.info.flies && s.info.attacks && Game.d2(s.x, s.y, home.eo, home.ep) < 600 * 600) raided = true;
            if (!raided) {
                List<y> out = group(us, flying, b.g.wing), stay = new ArrayList<y>();
                for (y u : us)
                    if (!flying.contains(u.eh) && Game.d2(u.eo, u.ep, home.eo, home.ep) > 260 * 260) stay.add(u);
                Game.move(b.me, stay, home.eo + 60, home.ep + 60);
                if (out.isEmpty()) return;
                us = out;
            }
        }
        float x = 0, y = 0, power = 0;
        for (y u : us) {
            x += u.eo;
            y += u.ep;
            power += Info.power(u);
        }
        x /= us.size();
        y /= us.size();
        Eyes.Seen best = null;
        float bs = 0;
        for (Eyes.Seen s : e.memory.values()) {
            if (ground ? s.info.flies : !s.info.flies) continue;
            if (b.g.able > .5f && !able(us, s.info)) continue;
            boolean near = Game.d2(s.x, s.y, home.eo, home.ep) < 600 * 600;
            float aa = e.antiAir(s.x, s.y, 260);
            if (!near && (power < b.g.wing && !lastOnes() || aa > power * b.g.wingRisk)) continue;
            if (!s.visible && !s.info.building) continue;
            float v = (near ? 4 : 1)
                    * (s.info.extractor              ? 3
                                    : s.info.builder ? 3
                                    : s.info.factory ? 2
                                    : s.info.turret  ? 0.7f
                                                     : 1.5f)
                    * (Game.reach(b.me, home.eo, home.ep, s.x, s.y, Game.LAND) ? 1 : 2) / (1 + Game.dist(s.x, s.y, x, y) / 1200)
                    / (1 + 2 * aa / power);
            if (v > bs) {
                bs = v;
                best = s;
            }
        }
        if (best != null) {
            if (best.visible)
                Game.attack(b.me, us, best.unit);
            else
                Game.attackMove(b.me, us, best.x, best.y);
            return;
        }
        if (b.g.seek > .5f && ground && b.enemyKnown && !Game.visible(b.me, b.enemyX, b.enemyY)) {
            Game.attackMove(b.me, us, b.enemyX, b.enemyY);
            return;
        }
        if (lastOnes()) {
            spreadOut(us, Game.AIR, tick);
            return;
        }
        List<y> far = new ArrayList<y>();
        for (y u : us)
            if (Game.d2(u.eo, u.ep, home.eo, home.ep) > 260 * 260) far.add(u);
        Game.move(b.me, far, home.eo + 60, home.ep + 60);
    }

    private void sail(List<y> us, int tick) {
        if (us.isEmpty()) return;
        Eyes e = b.eyes;
        y dock = null;
        for (y f : e.buildings)
            if (Info.of(f).name.startsWith("seaFactory")) dock = f;
        if (!lastOnes() && dock != null) {
            Set<Long> live = new HashSet<Long>();
            for (y u : us) live.add(u.eh);
            fleet.retainAll(live);
            float near = 0;
            for (Eyes.Seen s : e.visible)
                if (s.info.naval && Game.d2(s.x, s.y, dock.eo, dock.ep) < 600 * 600) near += s.power;
            if (near == 0) {
                List<y> out = group(us, fleet, b.g.fleet), stay = new ArrayList<y>();
                for (y u : us)
                    if (!fleet.contains(u.eh) && Game.d2(u.eo, u.ep, dock.eo, dock.ep) > 300 * 300) stay.add(u);
                if (!out.isEmpty()) { // outgunned on the spot: back to the dock
                    float mine = 0, theirs = e.visiblePower(out.get(0).eo, out.get(0).ep, 420);
                    for (y u : out)
                        if (Game.d2(u.eo, u.ep, out.get(0).eo, out.get(0).ep) < 420 * 420) mine += Info.power(u);
                    if (theirs > mine * 1.3f) {
                        fleet.clear();
                        stay.addAll(out);
                        out.clear();
                    }
                }
                Game.move(b.me, stay, dock.eo, dock.ep + 60);
                if (out.isEmpty()) return;
                us = out;
            }
        }
        Eyes.Seen best = null;
        float bd = Float.MAX_VALUE;
        for (Eyes.Seen s : e.memory.values()) {
            if (b.g.able > .5f && !able(us, s.info)) continue;
            float d = Game.d2(s.x, s.y, us.get(0).eo, us.get(0).ep) * (s.info.naval ? 0.3f : 1);
            if (d < bd && Game.reach(b.me, us.get(0).eo, us.get(0).ep, s.x, s.y, Game.WATER)) {
                bd = d;
                best = s;
            }
        }
        if (best != null)
            Game.attackMove(b.me, us, best.x, best.y);
        else
            spreadOut(us, Game.WATER, tick);
    }

    /** Can any of them hit it at all? */
    static boolean able(List<y> us, Info what) {
        for (y u : us)
            if (Info.of(u).hits(what)) return true;
        return false;
    }
    /** We clearly rule the map: whatever is left is hiding. */
    boolean lastOnes() {
        Eyes e = b.eyes;
        return Game.tick() > 60 * 300 && e.armyPower > 9000 && e.enemyLand() < e.armyPower * 0.15f;
    }

    /** Small groups walk to different places we cannot see right now. */
    void spreadOut(List<y> us, ao how, int tick) {
        List<float[]> pools = Game.pools();
        List<y> group = new ArrayList<y>();
        int size = how == Game.LAND ? 5 : 2;
        for (int k = 0; k < us.size(); k++) {
            group.add(us.get(k));
            if (group.size() < size && k < us.size() - 1) continue;
            y lead = group.get(0);
            float[] g = goals.get(lead.eh);
            if (g == null || tick > g[2] || Game.d2(lead.eo, lead.ep, g[0], g[1]) < 150 * 150) {
                g = null;
                for (int i = 0; i < 12 && g == null; i++) {
                    float[] p = Math.random() < 0.4
                            ? pools.get((int) (Math.random() * pools.size()))
                            : new float[] {(float) Math.random() * Game.width(), (float) Math.random() * Game.height()};
                    if (!Game.visible(b.me, p[0], p[1])
                            && (how == Game.AIR || Game.reach(b.me, lead.eo, lead.ep, p[0], p[1], how)))
                        g = new float[] {p[0], p[1], tick + 60 * 45};
                }
                if (g != null) {
                    goals.put(lead.eh, g);
                    Game.attackMove(b.me, group, g[0], g[1]);
                }
            }
            group = new ArrayList<y>();
        }
    }
}
