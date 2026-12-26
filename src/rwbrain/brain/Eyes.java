package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.n;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.d.l;
import com.corrodinggames.rts.game.units.y;
import java.util.*;

/** What this team may legally know: its own units, enemies in sight now, and memories of enemies seen before. */
final class Eyes {
    static final class Seen {
        am unit;
        Info info;
        float x, y, power;
        int tick;
        boolean visible;
        private boolean fallen;
        private float[] near, far;
        private boolean looked;
    }
    final a me;
    final List<y> builders = new ArrayList<y>(), factories = new ArrayList<y>(), extractors = new ArrayList<y>(),
                  army = new ArrayList<y>(), scouts = new ArrayList<y>(), air = new ArrayList<y>(), ships = new ArrayList<y>(),
                  ferries = new ArrayList<y>(), buildings = new ArrayList<y>(), turrets = new ArrayList<y>();
    final List<Seen> visible = new ArrayList<Seen>();
    /** Do we care for our allies (Genes.allies)? Then: their fighting units, and everything else of theirs. */
    boolean together, count;
    final List<am> friends = new ArrayList<am>(), friendly = new ArrayList<am>();
    private final Set<n> sides = new LinkedHashSet<n>();
    private void allies(am[] us, int size) {
        friends.clear();
        friendly.clear();
        sides.clear();
        if (!together) return;
        for (int k = 0; k < size; k++) {
            am u = us[k];
            if (!(u instanceof y) || u.bV || u.u() || u.bX == null || u.bX == me || u.bX.k < 0 || me.c(u.bX)) continue;
            sides.add(u.bX);
            Info i = Info.of(u);
            (i.combat && u.bT() ? friends : friendly).add(u);
        }
    }
    /** Allies share what they see, as they do for a human player. */
    private boolean seen(am u) {
        if (all || u.d((n) me)) return true;
        for (n s : sides)
            if (u.d(s)) return true;
        return false;
    }
    final LinkedHashMap<Long, Seen> memory = new LinkedHashMap<Long, Seen>();
    /** For exams only, never in the game: what would it be worth to see everything? -Drwbrain.omni.N=true */
    boolean all;
    int unfinished;
    float armyPower;
    y home;

    Eyes(a me) { this.me = me; }

    void scan(int tick) {
        builders.clear();
        factories.clear();
        extractors.clear();
        army.clear();
        scouts.clear();
        air.clear();
        ships.clear();
        ferries.clear();
        buildings.clear();
        turrets.clear();
        visible.clear();
        unfinished = 0;
        armyPower = 0;
        home = null;
        purse(tick);
        for (Seen s : memory.values()) s.visible = false;
        am[] us = am.bE.a();
        allies(us, am.bE.size());
        for (int k = 0, size = am.bE.size(); k < size; k++) {
            am u = us[k];
            if (!(u instanceof y) || u.bV || u.u() || u.bX == null) continue;
            if (u.bX == me)
                own((y) u);
            else if (me.c(u.bX) && u.cN == null && seen(u))
                enemy(u, tick);
            else if (tick >= peek && me.c(u.bX) && u.cN == null && Info.of(u).building)
                told(u, tick);
        }
        if (home == null && !buildings.isEmpty()) home = buildings.get(0);
        // forget what we can see is no longer there, and mobile units we lost track of long ago
        for (Iterator<Seen> it = memory.values().iterator(); it.hasNext();) {
            Seen s = it.next();
            if (s.visible) continue;
            if (!s.fallen && s.unit != null && s.unit.bV && tick - s.tick <= 60) { // it fell before our eyes
                s.fallen = true;
                fell.add(new float[] {s.x, s.y, s.info.cost, tick, s.info.building ? 1 : 0});
            }
            if (all || Game.visible(me, s.x, s.y) && (s.info.building || tick - s.tick > 120)
                    || !s.info.building && tick - s.tick > 60 * 150)
                it.remove();
        }
        losses(tick);
    }
    /** What of theirs we saw go down in the last minutes: x, y, price, when, whether a building. */
    final List<float[]> fell = new ArrayList<float[]>();
    /** Where buildings of ours stood until not long ago: x, y, price, when they fell. */
    private final Map<Long, float[]> stood = new LinkedHashMap<Long, float[]>();
    private final List<float[]> gone = new ArrayList<float[]>();
    private void losses(int tick) {
        Set<Long> now = new HashSet<Long>();
        for (y u : buildings) {
            now.add(u.eh);
            if (!stood.containsKey(u.eh)) stood.put(u.eh, new float[] {u.eo, u.ep, Info.of(u).cost, 0});
        }
        for (Iterator<Map.Entry<Long, float[]>> i = stood.entrySet().iterator(); i.hasNext();) {
            Map.Entry<Long, float[]> s = i.next();
            if (now.contains(s.getKey())) continue;
            float[] p = s.getValue();
            boolean still = false; // an upgrade may put a new building in the same place
            for (y u : buildings) still |= Game.d2(u.eo, u.ep, p[0], p[1]) < 30 * 30;
            p[3] = tick;
            if (!still) gone.add(p);
            i.remove();
        }
        while (!fell.isEmpty() && tick - fell.get(0)[3] > 7200) fell.remove(0);
        while (!gone.isEmpty() && tick - gone.get(0)[3] > 7200) gone.remove(0);
    }
    float lostNear(float x, float y, float r, int tick) {
        float p = 0;
        for (float[] g : gone)
            if (Game.d2(g[0], g[1], x, y) < r * r) p += g[2] * (1 - (tick - g[3]) / 7200f);
        return p;
    }

    private double had = -1, earned;
    private int since;
    private float rate = 20;
    /** Money per second, simply watched: what came in during the last ten seconds. */
    float income() { return rate; }
    private void purse(int tick) {
        if (had >= 0 && me.o > had) earned += me.o - had;
        had = me.o;
        if (tick - since >= 600) {
            if (since > 0) rate = (float) (earned / ((tick - since) / 60.0));
            earned = 0;
            since = tick;
        }
    }

    private void own(y u) {
        Info i = Info.of(u);
        if (i.building) {
            buildings.add(u);
            if (!u.bT()) {
                unfinished++;
                if (i.extractor) extractors.add(u);
                return;
            }
            if (i.name.equals("commandCenter")) home = u;
            if (i.extractor) extractors.add(u);
            if (i.turret && u != home) turrets.add(u);
            if (i.factory && u instanceof l) factories.add(u);
        } else if (u.bT()) {
            if (i.builder)
                builders.add(u);
            else if (i.scout)
                scouts.add(u);
            else if (i.name.equals("hovercraft"))
                ferries.add(u);
            else if (i.combat && i.flies)
                air.add(u);
            else if (i.combat && i.naval)
                ships.add(u);
            else if (i.combat) {
                army.add(u);
                armyPower += Info.power(u);
            }
        }
    }

    /** For exams only: from this tick on we are told where their buildings stand, though we do not see them. */
    int peek = Integer.MAX_VALUE;
    private void told(am u, int tick) {
        enemy(u, tick);
        visible.remove(visible.size() - 1);
        memory.get(u.eh).visible = false;
    }
    private void enemy(am u, int tick) {
        Info i = Info.of(u);
        Seen s = memory.get(u.eh);
        if (s == null) {
            s = new Seen();
            memory.put(u.eh, s);
        }
        s.unit = u;
        s.info = i;
        s.x = u.eo;
        s.y = u.ep;
        s.power = Info.power(u);
        s.tick = tick;
        s.visible = true;
        visible.add(s);
    }

    /** Where ground units can stand and still hit something they cannot drive to (a hilltop, the far bank); null if nowhere. */
    float[] stand(Seen s, boolean artillery) {
        if (home == null || !s.info.building) return null;
        if (!s.looked) {
            s.looked = true;
            s.near = spot(s, 125);
            s.far = s.near != null ? s.near : spot(s, 235);
        }
        return artillery ? s.far : s.near;
    }
    private float[] spot(Seen s, float r) {
        float[] best = null;
        float bd = Float.MAX_VALUE;
        for (int k = 0; k < 24; k++) {
            float x = s.x + (float) Math.cos(k * Math.PI / 12) * r, y = s.y + (float) Math.sin(k * Math.PI / 12) * r;
            if (x < 20 || y < 20 || x > Game.width() - 20 || y > Game.height() - 20
                    || !Game.reach(me, home.eo, home.ep, x, y, Game.LAND))
                continue;
            float d = Game.d2(x, y, home.eo, home.ep);
            if (d < bd) {
                bd = d;
                best = new float[] {x, y};
            }
        }
        return best;
    }
    boolean artillery() {
        float p = 0;
        for (y u : army)
            if (Info.of(u).range > 250) p += Info.power(u);
        return p > 1500;
    }

    float visiblePower(float x, float y, float r) {
        float p = 0;
        for (Seen s : visible)
            if (Game.d2(s.x, s.y, x, y) < r * r) p += s.power;
        return p;
    }
    /** Remembered danger near a point; old sightings of mobile units count less. */
    float danger(float x, float y, float r, int tick) {
        float p = 0;
        for (Seen s : memory.values())
            if (Game.d2(s.x, s.y, x, y) < r * r)
                p += s.info.building ? s.power : s.power * Math.max(0.1f, 1 - (tick - s.tick) / 5400f);
        return p;
    }
    float turretPower(float x, float y, float r) {
        float p = 0;
        for (Seen s : visible)
            if (s.info.turret && Game.d2(s.x, s.y, x, y) < r * r) p += s.power;
        return p;
    }
    float ownPower(float x, float y, float r) {
        float p = 0;
        for (y u : army)
            if (Game.d2(u.eo, u.ep, x, y) < r * r) p += Info.power(u);
        if (count)
            for (am u : friends)
                if (Game.d2(u.eo, u.ep, x, y) < r * r) p += Info.power(u);
        return p;
    }
    float enemyArmy() {
        float p = 0;
        for (Seen s : memory.values())
            if (s.info.combat) p += s.power;
        return p;
    }
    /** Remembered enemy fire power that can shoot at aircraft near a point. */
    float antiAir(float x, float y, float r) {
        float p = 0;
        for (Seen s : memory.values())
            if (s.info.air && Game.d2(s.x, s.y, x, y) < r * r)
                p += s.info.name.contains("ntiAir") ? s.power * 1.5f : s.power * 0.7f;
        return p;
    }
    /** Enemy fighting power without ships: what our ground army has to beat. */
    float enemyLand() {
        float p = 0;
        for (Seen s : memory.values())
            if (s.info.combat && !s.info.naval) p += s.power;
        return p;
    }
    float enemyAir() {
        float p = 0;
        for (Seen s : memory.values())
            if (s.info.combat && s.info.flies) p += s.power;
        return p;
    }
}
