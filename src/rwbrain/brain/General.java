package rwbrain.brain;

import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/**
 * Leads the land army as several squads. Every second one squad is asked: where to now, and fighting on the way or not? The
 * places are everything this team knows about; which one is worth going to is up to the network. A squad is only a handful of
 * neighbours that move alike, so the army can be in many places at once. -Drwbrain.general.N = "watch" (the hand-written army
 * stays in charge, we only write down what it wants) or a file of learned weights; -Drwbrain.teach = write down what the
 * hand-written army would have wanted instead of what was chosen (bench/general.py).
 */
final class General {
    static final General[] OF = new General[128];
    static final int G = 26, C = 38, S = Commander.NX + G, MOST = 90;
    /** Facts that only a temper may weigh; the net has never seen them. */
    static final int MORE = 15;
    private static final int HOME = 0, MINE = 1, POOL = 2, THEIR_MINE = 3, BASE = 4, BUILDING = 5, FACTORY = 6, BUILDER = 7,
                             TROOPS = 8, SQUAD = 9, STAY = 10, TYPES = 11;
    private static final class Squad {
        final List<y> us = new ArrayList<y>();
        int kind, role, asked = -9999, since;
        float x, y, power, spread, foes, strength; // foes, strength: when it was last asked
        boolean there, ally;
        y lead;
        Option goal;
    }
    private static final class Option {
        int type, age, side; // side: around the left (-1), the right (1), straight (0)
        boolean fight, seen, round; // round: the way point is behind us
        float x, y, worth, vx, vy, guard;
        Squad squad;
        float[] f, more;
        double p;
        String why = "";
        boolean same(Option o) {
            return o != null && o.fight == fight && o.type == type && o.squad == squad && o.side == side
                    && (squad != null || Game.d2(x, y, o.x, o.y) < 100 * 100);
        }
    }
    private static final class Wish {
        float x, y;
        boolean fight;
    }
    private final Brain b;
    private final World world;
    private World.Mind mind;
    private final double heat;
    final boolean leads;
    private final boolean teach = Boolean.getBoolean("rwbrain.teach");
    private boolean speaking;
    /** Seconds a squad keeps to its order before it is asked again; sooner when something happens to it. */
    private final int hold = 60 * Integer.getInteger("rwbrain.hold", 3);
    private final List<Squad> squads = new ArrayList<Squad>();
    private final Map<Long, Squad> where = new HashMap<Long, Squad>();
    private final Map<Long, Wish> wishes = new HashMap<Long, Wish>();
    private int think, tell, asked, lost;
    private long spent;

    private General(Brain b, String f) {
        this.b = b;
        world = new World(b);
        leads = !f.equals("watch");
        urge = temper("rwbrain.urge.");
        other = temper("rwbrain.urge2.");
        cuts = Buyer.cuts(b.me.k, urge);
        heat = Double.parseDouble(System.getProperty("rwbrain.calm." + b.me.k, System.getProperty("rwbrain.calm", "1")));
        if (leads && !f.equals("random")) try {
                mind = World.Mind.load(new File(f));
            } catch (IOException x) {
                throw new IllegalStateException("cannot read general " + f, x);
            }
        if (Boolean.getBoolean("rwbrain.sync"))
            Runtime.getRuntime().addShutdownHook(new Thread() {
                public void run() {
                    close();
                    System.out.println(String.format(Locale.ROOT, "GENERAL %d asked %d unclear %d, %.2f ms", General.this.b.me.k,
                            asked, lost, spent / 1e6 / Math.max(1, asked)));
                }
            });
    }
    static General of(Brain b) {
        String f = System.getProperty("rwbrain.general." + b.me.k, System.getProperty("rwbrain.general", ""));
        return OF[b.me.k] = f.isEmpty() ? null : new General(b, f);
    }

    // ---------- between the hand-written army and the game ----------
    /** Every order to the troops passes here. Returns those that may still get it. */
    List<y> hear(List<y> us, float x, float y, boolean fight) {
        if (speaking) return us;
        if (Handling.OF[b.me.k] != null && Handling.OF[b.me.k].speaking) {
            for (y u : us) given.remove(u.eh);
            return us;
        }
        List<y> r = new ArrayList<y>();
        for (y u : us)
            if (where.containsKey(u.eh)) {
                wish(u, x, y, fight);
                if (!leads) r.add(u);
            } else
                r.add(u);
        return r;
    }
    /** What each unit was last told: x, y, whether to fight, when. */
    private final Map<Long, float[]> given = new HashMap<Long, float[]>();
    /** Those of them to whom this order is news, or who have nothing to do, or who heard it long ago. */
    private List<y> deaf(List<y> us, float x, float y, boolean fight) {
        if (b.g.nag <= 40) return us;
        List<y> r = new ArrayList<y>();
        int tick = Game.tick();
        Handling h = Handling.OF[b.me.k];
        for (y u : us) {
            if (fight && h != null && h.holds(u)) continue; // it is fighting already
            float[] g = given.get(u.eh);
            if (g != null && g[2] > 0 == fight && Game.d2(g[0], g[1], x, y) < 80 * 80 && tick - g[3] < b.g.nag && !u.aq())
                continue;
            given.put(u.eh, new float[] {x, y, fight ? 1 : 0, tick});
            r.add(u);
        }
        return r;
    }
    void wish(y u, float x, float y, boolean fight) {
        Wish w = wishes.get(u.eh);
        if (w == null) wishes.put(u.eh, w = new Wish());
        w.x = x;
        w.y = y;
        w.fight = fight;
    }

    // ---------- squads ----------
    /** Slow, fast, hover; and if she leads everything: aircraft that hit the ground, ships, fighters. */
    private static int kind(Info i) { return i.flies ? i.ground ? 3 : 5 : i.naval ? 4 : i.hover ? 2 : i.speed >= .95f ? 1 : 0; }
    private List<y> troops() {
        if (b.g.one < .5f) return b.eyes.army;
        List<y> r = new ArrayList<y>(b.eyes.army);
        r.addAll(b.eyes.air);
        r.addAll(b.eyes.ships);
        return r;
    }
    /** How dangerous a place is for this squad: for aircraft and ships only what can shoot at them counts. */
    private float harm(Squad s, float x, float y, float r, int tick) {
        if (s.kind < 3) return b.eyes.danger(x, y, r, tick);
        float p = 0;
        for (Eyes.Seen q : b.eyes.memory.values())
            if (Game.d2(q.x, q.y, x, y) < r * r && (s.kind == 4 ? q.info.ground || q.info.deep : q.info.air))
                p += q.info.building ? q.power : q.power * Math.max(.1f, 1 - (tick - q.tick) / 5400f);
        return p;
    }
    private void gather() {
        Eyes e = b.eyes;
        Set<Long> live = new HashSet<Long>();
        List<y> troops = troops();
        for (y u : troops) live.add(u.eh);
        wishes.keySet().retainAll(live);
        given.keySet().retainAll(live);
        where.keySet().retainAll(live);
        for (Iterator<Squad> it = squads.iterator(); it.hasNext();) {
            Squad s = it.next();
            for (Iterator<y> i = s.us.iterator(); i.hasNext();)
                if (!live.contains(i.next().eh)) i.remove();
            if (s.us.isEmpty()) {
                it.remove();
                continue;
            }
            middle(s);
            for (Iterator<y> i = s.us.iterator(); i.hasNext();) {
                y u = i.next();
                if (Game.d2(u.eo, u.ep, s.x, s.y) > b.g.leash * b.g.leash) {
                    where.remove(u.eh);
                    i.remove();
                }
            }
        }
        foe = foe();
        float cap = b.g.enough > 0 ? Math.max(7500 / b.g.squads, b.g.enough * foe) : Math.max(7500, e.armyPower) / b.g.squads;
        for (y u : troops) {
            if (where.containsKey(u.eh)) continue;
            Squad best = null;
            float bd = b.g.joinFar * b.g.joinFar;
            for (Squad s : squads) {
                float d = Game.d2(u.eo, u.ep, s.x, s.y);
                if (d < bd && s.kind == kind(Info.of(u)) && s.power + Info.power(u) <= cap) {
                    bd = d;
                    best = s;
                }
            }
            if (best == null) {
                Squad s = new Squad();
                s.kind = kind(Info.of(u));
                s.role = role(s.kind, Info.power(u));
                squads.add(best = s);
            }
            best.us.add(u);
            where.put(u.eh, best);
            middle(best);
        }
        for (int i = 0; i < squads.size(); i++)
            for (int k = squads.size() - 1; k > i; k--) {
                Squad p = squads.get(i), q = squads.get(k);
                if (p.kind != q.kind || p.role != q.role || p.power + q.power > cap || Game.d2(p.x, p.y, q.x, q.y) > 300 * 300)
                    continue;
                if (q.power > p.power) {
                    p.goal = q.goal;
                    p.since = q.since;
                    p.asked = q.asked;
                }
                for (y u : q.us) where.put(u.eh, p);
                p.us.addAll(q.us);
                squads.remove(k);
                middle(p);
            }
        if (b.g.enough > 0) halve(cap);
        for (Squad s : squads)
            if (s.goal != null && s.goal.squad != null
                    && (s.goal.squad == s || !squads.contains(s.goal.squad) && !pals.containsValue(s.goal.squad)))
                s.goal = null;
    }
    private float foe;
    /** Everything the enemy has on land, as far as it is remembered, or guessed from what was seen. */
    private float foe() {
        float g = 0;
        for (int k = 0; k < 4; k++) g += 500 * ((float) Math.exp(b.guess.now[k]) - 1);
        return Math.max(b.eyes.enemyLand(), .85f * g);
    }
    /** A squad worth far more than it has to be becomes two, a left and a right one; the new one gets a goal of its own. */
    private void halve(float cap) {
        for (int i = squads.size() - 1; i >= 0; i--) {
            final Squad s = squads.get(i);
            if (s.power < cap * 1.5f || s.us.size() < 6) continue;
            final float ax = (s.goal == null ? b.enemyX : s.goal.x) - s.x, ay = (s.goal == null ? b.enemyY : s.goal.y) - s.y;
            List<y> l = new ArrayList<y>(s.us);
            Collections.sort(l, new Comparator<y>() {
                public int compare(y p, y q) {
                    int c = Float.compare((p.ep - s.y) * ax - (p.eo - s.x) * ay, (q.ep - s.y) * ax - (q.eo - s.x) * ay);
                    return c != 0 ? c : Long.compare(p.eh, q.eh);
                }
            });
            Squad q = new Squad();
            q.kind = s.kind;
            q.role = s.role;
            float half = 0, all = s.power;
            for (y u : l) {
                if (half >= all / 2) break;
                half += Info.power(u);
                s.us.remove(u);
                q.us.add(u);
                where.put(u.eh, q);
            }
            squads.add(q);
            middle(s);
            middle(q);
        }
    }
    /** The main body of each ally's army, as one more squad that could be joined. */
    private final Map<Integer, Squad> pals = new LinkedHashMap<Integer, Squad>();
    private int met = -9999;
    private void meet(int tick) {
        if (b.g.allies < 2.5f || tick - met < 60) return;
        met = tick;
        Map<Integer, List<am>> by = new LinkedHashMap<Integer, List<am>>();
        for (am u : b.eyes.friends) {
            if (Info.of(u).flies || Info.of(u).naval) continue;
            List<am> l = by.get(u.bX.k);
            if (l == null) by.put(u.bX.k, l = new ArrayList<am>());
            l.add(u);
        }
        pals.keySet().retainAll(by.keySet());
        for (Map.Entry<Integer, List<am>> e : by.entrySet()) {
            List<am> l = e.getValue();
            float best = -1;
            am mid = null;
            for (int i = 0; i < l.size(); i += Math.max(1, l.size() / 24)) {
                float p = 0;
                for (am o : l)
                    if (Game.d2(o.eo, o.ep, l.get(i).eo, l.get(i).ep) < 350 * 350) p += Info.power(o);
                if (p > best) {
                    best = p;
                    mid = l.get(i);
                }
            }
            if (best < 700) {
                pals.remove(e.getKey());
                continue;
            }
            Squad s = pals.get(e.getKey());
            if (s == null) pals.put(e.getKey(), s = new Squad());
            s.ally = true;
            s.x = mid.eo;
            s.y = mid.ep;
            s.power = best;
        }
    }
    /** Where our stronger squads are busy or going: x, y, 1. */
    void spots(List<float[]> r) {
        for (Squad s : squads) {
            if (s.power < 800 || s.kind > 2) continue;
            boolean go = s.goal != null && s.goal.type != STAY;
            r.add(new float[] {go ? s.goal.x : s.x, go ? s.goal.y : s.y, 1});
        }
    }
    /** A new squad takes up the second temper as long as too little of its kind does. */
    private int role(int kind, float power) {
        float share = kind == 2 ? b.g.splitHover : kind == 1 ? b.g.splitFast : b.g.splitSlow, all = power, second = power / 2;
        if (share <= 0 || other == null && b.plan == null) return 0;
        for (Squad s : squads)
            if (s.kind == kind) {
                all += s.power;
                if (s.role == 1) second += s.power;
            }
        return second < share * all ? 1 : 0;
    }
    /** The member with the most friends around it. */
    private void middle(Squad s) {
        float best = -1;
        s.power = 0;
        for (y u : s.us) {
            float p = 0;
            for (y o : s.us)
                if (Game.d2(o.eo, o.ep, u.eo, u.ep) < 250 * 250) p += Info.power(o);
            if (u == s.lead) p *= 1.2f;
            if (p > best) {
                best = p;
                s.lead = u;
            }
        }
        s.x = s.lead.eo;
        s.y = s.lead.ep;
        s.spread = 0;
        for (y u : s.us) {
            s.power += Info.power(u);
            s.spread += Game.dist(u.eo, u.ep, s.x, s.y) / s.us.size();
        }
    }

    // ---------- where could it go ----------
    private void add(
            List<Option> r, Squad s, int type, float x, float y, float worth, int age, boolean seen, Squad other, boolean both) {
        if (type != STAY && !Game.reach(b.me, s.x, s.y, x, y, s.lead.h())) return;
        for (int k = both ? 0 : 1; k < 2; k++) {
            Option o = new Option();
            o.type = type;
            o.x = x;
            o.y = y;
            o.worth = worth;
            o.age = age;
            o.seen = seen;
            o.squad = other;
            o.fight = k == 1;
            r.add(o);
        }
    }
    /** The same place again, but around the left or the right. */
    private void around(List<Option> r, Squad s, int type, float x, float y, float worth, int age, boolean seen) {
        float ax = x - s.x, ay = y - s.y, d = (float) Math.sqrt(ax * ax + ay * ay);
        if (b.g.flank <= .5f || d < 500 || r.size() > MOST - 4 || !Game.reach(b.me, s.x, s.y, x, y, s.lead.h())) return;
        for (int side = -1; side < 2; side += 2) {
            // left and right as seen on the way from our base to theirs
            float turn = side * .4f * (ax * dx + ay * dy >= 0 ? 1 : -1), vx = s.x + ax / 2 - ay * turn,
                  vy = s.y + ay / 2 + ax * turn;
            if (vx < 60 || vy < 60 || vx > Game.width() - 60 || vy > Game.height() - 60
                    || !Game.reach(b.me, s.x, s.y, vx, vy, s.lead.h()))
                continue;
            Option o = new Option();
            o.type = type;
            o.x = x;
            o.y = y;
            o.vx = vx;
            o.vy = vy;
            o.side = side;
            o.worth = worth;
            o.age = age;
            o.seen = seen;
            o.fight = true;
            r.add(o);
        }
    }
    private List<Option> options(Squad s, int tick) {
        Eyes e = b.eyes;
        List<Option> r = new ArrayList<Option>();
        add(r, s, STAY, s.x, s.y, 0, 0, true, null, false);
        float hx = e.home.eo, hy = e.home.ep, d = Math.max(1, Game.dist(hx, hy, b.enemyX, b.enemyY)),
              rx = hx + (b.enemyX - hx) / d * 200, ry = hy + (b.enemyY - hy) / d * 200;
        if (!Game.reach(b.me, hx, hy, rx, ry, Game.LAND)) {
            rx = hx;
            ry = hy + 120;
        }
        add(r, s, HOME, rx, ry, 0, 0, true, null, true);
        for (Squad o : squads)
            if (o != s) add(r, s, SQUAD, o.x, o.y, 0, 0, true, o, true);
        for (Squad o : pals.values()) add(r, s, SQUAD, o.x, o.y, 0, 0, true, o, true);
        if (b.g.able < .5f || !deserted())
            add(r, s, BASE, b.enemyX, b.enemyY, 0, 0, Game.visible(b.me, b.enemyX, b.enemyY), null, true);
        around(r, s, BASE, b.enemyX, b.enemyY, 0, 0, Game.visible(b.me, b.enemyX, b.enemyY));
        boolean aid = b.g.aid > .5f && e.together;
        if (aid) {
            for (float[] p : b.bases)
                if (p[0] != b.enemyX || p[1] != b.enemyY)
                    add(r, s, BASE, p[0], p[1], 0, 0, Game.visible(b.me, p[0], p[1]), null, true);
            for (am u : e.friendly) {
                if (!Info.of(u).name.equals("commandCenter")) continue;
                float far = Math.max(1, Game.dist(u.eo, u.ep, b.enemyX, b.enemyY)), px = u.eo + (b.enemyX - u.eo) / far * 200,
                      py = u.ep + (b.enemyY - u.ep) / far * 200;
                if (!Game.reach(b.me, s.x, s.y, px, py, s.lead.h())) {
                    px = u.eo;
                    py = u.ep + 120;
                }
                add(r, s, HOME, px, py, 0, 0, true, null, true);
            }
        }
        // what we remember of theirs, one place for things standing together
        Map<String, List<Eyes.Seen>> near = new LinkedHashMap<String, List<Eyes.Seen>>();
        for (Eyes.Seen q : e.memory.values()) {
            int t = q.info.extractor                            ? THEIR_MINE
                    : q.info.name.contains("Factory")           ? FACTORY
                    : q.info.building                           ? BUILDING
                    : q.info.builder                            ? BUILDER
                    : q.info.attacks && tick - q.tick < 60 * 20 ? TROOPS
                                                                : -1;
            if (t < 0 || s.kind == 5 && !q.info.flies) continue;
            if (b.g.able > .5f && t == TROOPS && !Hunt.able(s.us, q.info)) continue;
            int cell = t == THEIR_MINE ? 60 : 320;
            String key = t + ":" + (int) (q.x / cell) + ":" + (int) (q.y / cell);
            List<Eyes.Seen> l = near.get(key);
            if (l == null) near.put(key, l = new ArrayList<Eyes.Seen>());
            l.add(q);
        }
        List<float[]> theirs = new ArrayList<float[]>();
        for (Map.Entry<String, List<Eyes.Seen>> g : near.entrySet()) {
            if (r.size() > MOST - 30) break;
            int t = Integer.parseInt(g.getKey().substring(0, g.getKey().indexOf(':')));
            Eyes.Seen at = null;
            float worth = 0, bd = Float.MAX_VALUE;
            for (Eyes.Seen q : g.getValue()) {
                worth += q.info.cost;
                float q2 = Game.d2(q.x, q.y, s.x, s.y);
                if (q2 < bd) {
                    bd = q2;
                    at = q;
                }
            }
            if (t == THEIR_MINE) theirs.add(new float[] {at.x, at.y});
            float x = at.x, y = at.y;
            if (at.info.building && !Game.reach(b.me, s.x, s.y, x, y, s.lead.h())) {
                float[] p = s.kind == 2 ? null : e.stand(at, e.artillery());
                if (p == null) continue;
                x = p[0];
                y = p[1];
            }
            add(r, s, t, x, y, worth, tick - at.tick, at.visible, null, t != TROOPS);
            if (t != TROOPS && t != BUILDER) around(r, s, t, x, y, worth, tick - at.tick, at.visible);
        }
        for (float[] p : b.macro.pools) {
            if (r.size() > MOST - 2) break;
            boolean taken = false, ours = false;
            for (float[] q : theirs) taken |= Game.d2(p[0], p[1], q[0], q[1]) < 60 * 60;
            for (y m : e.extractors) ours |= Game.d2(p[0], p[1], m.eo, m.ep) < 60 * 60;
            if (aid)
                for (am m : e.friendly) ours |= Info.of(m).extractor && Game.d2(p[0], p[1], m.eo, m.ep) < 60 * 60;
            if (!taken) add(r, s, ours ? MINE : POOL, p[0], p[1], 0, 0, Game.visible(b.me, p[0], p[1]), null, true);
        }
        return r;
    }

    // ---------- plain facts ----------
    private static float lg(double v) { return (float) Math.log(1 + Math.max(0, v) / 500); }
    private float seen(float x, float y, float r, boolean turrets) {
        float p = 0;
        for (Eyes.Seen q : b.eyes.visible)
            if ((!turrets || q.info.turret) && Game.d2(q.x, q.y, x, y) < r * r) p += q.power;
        return p;
    }
    private float span, dx, dy;
    private void frame() {
        y h = b.eyes.home;
        span = Math.max(300, Game.dist(h.eo, h.ep, b.enemyX, b.enemyY));
        dx = (b.enemyX - h.eo) / span;
        dy = (b.enemyY - h.ep) / span;
    }
    private int spot(float[] f, int k, float x, float y) {
        float px = x - b.eyes.home.eo, py = y - b.eyes.home.ep;
        f[k++] = (px * dx + py * dy) / span;
        f[k++] = Math.abs(py * dx - px * dy) / span;
        f[k++] = (float) Math.sqrt(px * px + py * py) / 1500;
        f[k++] = Game.dist(x, y, b.enemyX, b.enemyY) / 1500;
        return k;
    }
    private float[] see(Squad s, int tick) {
        Eyes e = b.eyes;
        float[] v = b.commander.look(tick), f = Arrays.copyOf(v, S);
        int k = spot(f, Commander.NX, s.x, s.y);
        float hp = 0, far = 0, slow = 9, out = 0, wait = 0;
        for (y u : s.us) {
            Info i = Info.of(u);
            hp += u.cu / u.cv / s.us.size();
            if (i.range > 250) far += Info.power(u);
            slow = Math.min(slow, i.speed);
        }
        for (Squad o : squads)
            if (Game.dist(o.x, o.y, e.home.eo, e.home.ep) > span * .5f)
                out += o.power;
            else
                wait += o.power;
        float mine = s.kind < 3 ? e.ownPower(s.x, s.y, 420) : s.power,
              them = s.kind < 3 ? seen(s.x, s.y, 480, false) : harm(s, s.x, s.y, 480, tick);
        f[k++] = lg(s.power);
        f[k++] = (float) Math.log(1 + s.us.size()) / 2;
        f[k++] = hp;
        f[k++] = s.power / Math.max(1, e.armyPower);
        f[k++] = s.kind == 1 || s.kind == 3 || s.kind == 5 ? 1 : 0;
        f[k++] = s.kind == 2 ? 1 : 0;
        f[k++] = far / Math.max(1, s.power);
        f[k++] = slow;
        f[k++] = s.spread / 300;
        f[k++] = lg(mine);
        f[k++] = lg(them);
        f[k++] = Math.min(4, them / Math.max(1, mine));
        f[k++] = lg(seen(s.x, s.y, 480, true));
        f[k++] = lg(e.danger(s.x, s.y, 480, tick));
        f[k++] = squads.size() / 5f;
        f[k++] = lg(out);
        f[k++] = lg(wait);
        f[k++] = Math.min(4, wait / Math.max(1, e.enemyLand()));
        f[k++] = s.goal == null ? 1 : 0;
        f[k++] = s.goal != null && s.goal.fight ? 1 : 0;
        f[k++] = s.goal == null ? 0 : Math.min(4, (tick - s.since) / 3600f);
        f[k++] = s.goal == null ? 0 : Game.dist(s.x, s.y, s.goal.x, s.goal.y) / 1000;
        return f;
    }
    private void facts(Squad s, List<Option> all, int tick) {
        Eyes e = b.eyes;
        for (Option o : all) {
            float[] f = o.f = new float[C];
            f[o.type] = 1;
            int k = TYPES;
            f[k++] = o.fight ? 1 : 0;
            k = spot(f, k, o.x, o.y);
            float d = o.side == 0 ? Game.dist(o.x, o.y, s.x, s.y)
                                  : Game.dist(o.vx, o.vy, s.x, s.y) + Game.dist(o.x, o.y, o.vx, o.vy),
                  guard = harm(s, o.x, o.y, 420, tick), friends = 0, coming = 0, way = 0;
            for (Squad q : squads) {
                if (q == s) continue;
                if (Game.d2(q.x, q.y, o.x, o.y) < 420 * 420)
                    friends += q.power;
                else if (q.goal != null && Game.d2(q.goal.x, q.goal.y, o.x, o.y) < 300 * 300)
                    coming += q.power;
            }
            for (Squad q : pals.values())
                if (Game.d2(q.x, q.y, o.x, o.y) < 420 * 420) friends += q.power;
            if (o.side == 0)
                for (int i = 1; i < 4; i++)
                    way = Math.max(way, harm(s, s.x + (o.x - s.x) * i / 4, s.y + (o.y - s.y) * i / 4, 350, tick));
            else
                for (int i = 1; i < 4; i++)
                    way = Math.max(way,
                            i < 3 ? e.danger(s.x + (o.vx - s.x) * i / 2, s.y + (o.vy - s.y) * i / 2, 350, tick)
                                  : e.danger((o.x + o.vx) / 2, (o.y + o.vy) / 2, 350, tick));
            o.guard = guard;
            f[k++] = d / 1000;
            f[k++] = lg(guard);
            f[k++] = Math.min(4, guard / Math.max(1, s.power));
            f[k++] = Math.min(4, guard / Math.max(1, s.power + friends + coming));
            f[k++] = lg(seen(o.x, o.y, 420, false));
            f[k++] = lg(e.turretPower(o.x, o.y, 480));
            f[k++] = lg(friends);
            f[k++] = lg(coming);
            f[k++] = lg(way);
            f[k++] = Math.min(4, way / Math.max(1, s.power));
            f[k++] = lg(o.worth);
            f[k++] = Math.min(4, o.age / 3600f);
            f[k++] = o.seen ? 1 : 0;
            f[k++] = o.same(s.goal) ? 1 : 0;
            f[k++] = o.same(s.goal) ? Math.min(4, (tick - s.since) / 3600f) : 0;
            f[k++] = o.squad == null ? 0 : lg(o.squad.power);
            f[k++] = o.squad == null || o.squad.goal == null ? 0 : o.squad.goal.fight ? 1 : -1;
            f[k++] = e.home == null ? 0 : lg(b.army.threat) * (o.type == TROOPS ? 1 : 0);
            f[k++] = o.type == TROOPS ? Math.min(4, Game.dist(o.x, o.y, e.home.eo, e.home.ep) / 500) : 0;
            f[k++] = d < 200 ? 1 : 0;
            f[k++] = d > 1 ? ((o.x - s.x) * (b.enemyX - s.x) + (o.y - s.y) * (b.enemyY - s.y)) / d
                            / Math.max(1, Game.dist(s.x, s.y, b.enemyX, b.enemyY))
                           : 0;
            f[k++] = o.squad != null && o.squad.kind == s.kind ? 1 : 0;
        }
    }

    /**
     * Left or right of the straight way to the enemy; the same, seen from this squad's own side; how far their known mobile force
     * is from there, on average; how much of it is busy with our other squads; that, times how far away from there; around which
     * side it goes, and whether it goes around at all; how many more of ours are there or on the way than the guards call for;
     * how far it is from where our other squads are busy; both again, times how far ahead we are; and that, for an attack;
     * an attack by a slow, by a fast, by a hover squad.
     */
    private void more(Squad s, List<Option> all, int tick) {
        Eyes e = b.eyes;
        float hx = e.home.eo, hy = e.home.ep, own = (s.y - hy) * dx - (s.x - hx) * dy, force = 0, busy = 0, bx = 0, by = 0;
        List<float[]> foes = new ArrayList<float[]>();
        for (Eyes.Seen q : e.memory.values()) {
            if (!q.info.combat || q.info.flies || q.info.naval) continue;
            float w = q.power * Math.max(.1f, 1 - (tick - q.tick) / 5400f);
            foes.add(new float[] {q.x, q.y, w});
            force += w;
            for (Squad o : squads)
                if (o != s && Game.d2(o.x, o.y, q.x, q.y) < 480 * 480) {
                    busy += w;
                    bx += w * q.x;
                    by += w * q.y;
                    break;
                }
        }
        float sup = (float) Math.log((e.armyPower + 500) / (foe + 500)), rest = 0;
        sup = Math.max(-1.5f, Math.min(1.5f, sup));
        for (Squad q : squads) rest += q == s ? 0 : q.power;
        for (Option o : all) {
            float crowd = 0, apart = 0;
            for (Squad q : squads) {
                if (q == s) continue;
                boolean going = q.goal != null && q.goal.type != STAY;
                float qx = going ? q.goal.x : q.x, qy = going ? q.goal.y : q.y;
                if (Game.d2(q.x, q.y, o.x, o.y) < 420 * 420 || Game.d2(qx, qy, o.x, o.y) < 300 * 300) crowd += q.power;
                apart += q.power * Math.min(2, Game.dist(qx, qy, o.x, o.y) / span);
            }
            float over = Math.max(0, Math.min(4, (float) Math.log((crowd + 500) / (o.guard + 500)))) / 2,
                  hit = o.type >= THEIR_MINE && o.type <= TROOPS ? 1 : 0;
            apart = rest > 0 ? apart / rest : 0;
            float side = (o.y - hy) * dx - (o.x - hx) * dy, far = 0;
            for (float[] q : foes) far += q[2] * Math.min(2, Game.dist(q[0], q[1], o.x, o.y) / span);
            float tied = force > 0 ? busy / force : 0;
            o.more = new float[] {side / span, side * Math.signum(own) / span, force > 0 ? far / force : 1, tied,
                    busy > 0 ? tied * Math.min(2, Game.dist(bx / busy, by / busy, o.x, o.y) / span) : 0, o.side, Math.abs(o.side),
                    over, over * sup, apart, apart * sup, hit * sup, s.kind == 0 ? hit : 0, s.kind == 1 ? hit : 0,
                    s.kind == 2 ? hit : 0};
        }
    }

    // ---------- one question a second ----------
    void step(int tick) {
        if (b.eyes.home == null) return;
        meet(tick);
        settle(tick);
        gather();
        if (leads && tick >= tell && mop(tick)) {
            tell = tick + 40;
            return;
        }
        if (answered(tick) && tick >= think && !squads.isEmpty()) {
            think = tick + (int) b.g.ask;
            Squad s = null;
            for (Squad q : squads)
                if (tick - q.asked >= 180 && (s == null || q.asked < s.asked)
                        && (tick - q.asked >= (b.g.hold > 0 ? 60 * b.g.hold : hold) && !turning(q, tick) || news(q)))
                    s = q;
            if (s != null) ask(s, tick);
        }
        if (!leads || tick < tell) return;
        tell = tick + 40;
        speaking = true;
        for (Squad s : squads) carry(s);
        speaking = false;
    }
    /** On its way around a flank: half a turn is worth nothing, so it only thinks again when something happens. */
    private boolean turning(Squad s, int tick) {
        return s.goal != null && s.goal.side != 0 && !s.goal.round && tick - s.since < 60 * 40;
    }
    private boolean bare;
    /** We have seen with our own eyes that nothing stands in their home any more, and have not seen anything there since. */
    private boolean deserted() {
        boolean left = false;
        for (Eyes.Seen q : b.eyes.memory.values()) left |= q.info.building && Game.d2(q.x, q.y, b.enemyX, b.enemyY) < 450 * 450;
        if (left)
            bare = false;
        else if (Game.visible(b.me, b.enemyX, b.enemyY))
            bare = true;
        return bare;
    }
    private boolean mopping;
    /** What is left of them is hiding: everybody goes looking, instead of visiting their empty home again and again. */
    private boolean mop(int tick) {
        Eyes e = b.eyes;
        if (b.g.mop < .5f || !b.hunt.lastOnes() || !Game.visible(b.me, b.enemyX, b.enemyY) && !mopping) return false;
        for (Eyes.Seen s : e.memory.values())
            if ((s.info.building || s.info.builder || s.info.combat && !s.info.flies && !s.info.naval && s.visible)
                    && Game.reach(b.me, e.home.eo, e.home.ep, s.x, s.y, Game.LAND))
                return false;
        if (!mopping) b.story.tell(tick, "对方的老家已经空了，分头去找躲起来的残余");
        mopping = true;
        speaking = true;
        b.hunt.spreadOut(e.army, Game.LAND, tick);
        speaking = false;
        for (Squad s : squads) s.goal = null;
        return true;
    }
    private boolean arrived(Squad s) { return s.goal != null && Game.d2(s.x, s.y, s.goal.x, s.goal.y) < 200 * 200; }
    /** No order, just arrived, more enemies around than when it was asked, or a third of it lost. */
    private boolean news(Squad s) {
        return s.goal == null || !s.there && arrived(s) || s.power < s.strength * .67f
                || seen(s.x, s.y, 480, false) > s.foes * 1.5f + 500;
    }
    private void ask(Squad s, int tick) {
        long t0 = System.nanoTime();
        s.asked = tick;
        s.foes = seen(s.x, s.y, 480, false);
        s.strength = s.power;
        frame();
        List<Option> all = options(s, tick);
        float[] x = see(s, tick);
        facts(s, all, tick);
        if (b.plan != null || urge != null && urge[0].length > C || other != null && other[0].length > C) more(s, all, tick);
        float[][] field = mind != null || Boolean.getBoolean("rwbrain.rows") ? world.look(tick) : null;
        if (leads && !teach && mind != null && !Buyer.SYNC) { // in a real game it thinks beside the game, never in its way
            asked++;
            final Squad who = s;
            final List<Option> l = all;
            final float[] x1 = x;
            final float[][] w = field;
            final int t = tick;
            asking = who;
            final boolean tellWhy = loud(s, tick);
            thinking = Buyer.POOL.submit(new java.util.concurrent.Callable<Option>() {
                public Option call() { return choose(x1, l, w, t, who.role, tellWhy); }
            });
            return;
        }
        Option told = teach || !leads ? wanted(s, all) : null,
               own = leads ? choose(x, all, field, tick, s.role, loud(s, tick)) : told;
        spent += System.nanoTime() - t0;
        asked++;
        if (teach || !leads) {
            if (told == null)
                lost++;
            else
                row(s, tick, x, all, told, -1, field);
        } else
            row(s, tick, x, all, own, own.p, field);
        if (own != null) follow(s, own, tick);
        s.there = arrived(s);
    }
    private java.util.concurrent.Future<Option> thinking;
    private Squad asking;
    /** The answer to a question asked a moment ago. False while it is still being thought about. */
    private boolean answered(int tick) {
        if (thinking == null) return true;
        if (!thinking.isDone()) return false;
        try {
            Option o = thinking.get();
            if (squads.contains(asking) && (o.squad == null || squads.contains(o.squad) || pals.containsValue(o.squad))) {
                follow(asking, o, tick);
                asking.there = arrived(asking);
            }
        } catch (Exception e) {
            throw new IllegalStateException(e);
        } finally {
            thinking = null;
            asking = null;
        }
        return true;
    }
    private void follow(Squad s, Option own, int tick) {
        if (!own.same(s.goal)) {
            s.since = tick;
            if (leads) say(s, own, tick);
        }
        s.goal = own;
    }
    private int spoke = -9999;
    private String told = "";
    private int toldAt = -9999;
    /** What the squads are up to, for the review: only plain facts about the order, and only the ones that matter. */
    private void say(Squad s, Option o, int tick) {
        if (tick - spoke < 60 * 10 || s.power < Math.max(1000, b.eyes.armyPower * .15f) || !o.fight) return;
        if (o.squad != null && o.squad.ally && !"队友".equals(told)) {
            told = "队友";
            spoke = toldAt = tick;
            b.story.tell(tick,
                    "派 " + s.us.size() + " 个兵（约 " + (int) s.power + "）去和队友的部队会合（队友约 " + (int) o.squad.power
                            + "）");
            return;
        }
        String to = o.type == THEIR_MINE ? "对方的矿"
                : o.type == BASE         ? "对方老家"
                : o.type == FACTORY      ? "对方的工厂"
                : o.type == BUILDER      ? "对方的工程兵"
                : o.type == BUILDING     ? "对方的建筑"
                                         : "";
        if (to.isEmpty() || (to + o.side).equals(told) && tick - toldAt < 60 * 45) return;
        told = to + o.side;
        spoke = toldAt = tick;
        int fronts = 1;
        for (Squad q : squads)
            if (q != s && q.goal != null && q.goal.fight && q.goal.type >= THEIR_MINE && q.goal.type <= TROOPS
                    && Game.d2(q.goal.x, q.goal.y, o.x, o.y) > 600 * 600)
                fronts++;
        StringBuilder t = new StringBuilder("派 " + s.us.size() + " 个兵（约 " + (int) s.power + "）");
        t.append(o.side < 0 ? "从左翼绕过去" : o.side > 0 ? "从右翼绕过去" : "去").append("打").append(to);
        if (fronts > 1) t.append("（同时有 " + fronts + " 路）");
        b.story.tell(tick, t.append(o.why).toString());
        if (sent == null) {
            sent = new ArrayList<y>(s.us);
            sentX = o.x;
            sentY = o.y;
            sentAt = tick;
        }
    }
    /**
     * A temper for the whole game, as in Buyer. -Drwbrain.urge.N = 3 x C numbers, or 3 x (C + MORE). -Drwbrain.urge2.N: another
     * one for the squads with the second role (Genes.split...).
     */
    private final float[][] urge, other;
    private final int[] cuts;
    private float[][] temper(String key) {
        String s = System.getProperty(key + b.me.k, "");
        int parts = System.getProperty("rwbrain.cuts." + b.me.k, "240,600").split(",").length + 1;
        return Buyer.whim(s, Math.max(C, Math.min(C + MORE, s.split(",").length / parts)));
    }
    /** What the net and the temper think of each choice, given its plain facts and those only a temper sees. */
    private double[] rate(float[] x, List<float[]> facts, List<float[]> more, float[][] field, int tick, int role) {
        float[][] now = b.plain() ? null : b.plan != null ? b.plan.go(role) : role == 1 ? other : urge;
        double[] q = mind == null ? new double[facts.size()] : mind.run(field, x, facts);
        for (int k = 0; k < q.length; k++) {
            q[k] /= b.g.calm > 0 ? b.g.calm : heat;
            if (now != null) {
                float[] f1 = facts.get(k);
                if (now[0].length > C) {
                    f1 = Arrays.copyOf(f1, now[0].length);
                    System.arraycopy(more.get(k), 0, f1, C, now[0].length - C);
                }
                q[k] += Buyer.likes(now, b.plan != null ? b.plan.cuts : cuts, f1, tick);
            }
        }
        return q;
    }
    private Option choose(float[] x, List<Option> all, float[][] field, int tick, int role, boolean tellWhy) {
        List<float[]> f = new ArrayList<float[]>(), m = new ArrayList<float[]>();
        for (Option o : all) {
            f.add(o.f);
            m.add(o.more);
        }
        double[] q = rate(x, f, m, field, tick, role);
        double top = -1e9, sum = 0;
        for (double v : q) top = Math.max(top, v);
        for (int k = 0; k < q.length; k++) sum += all.get(k).p = Math.exp(q[k] - top);
        double r = Math.random() * sum;
        Option pick = all.get(all.size() - 1);
        for (Option o : all)
            if ((r -= o.p) <= 0) {
                pick = o;
                break;
            }
        pick.p /= sum;
        if (tellWhy) pick.why = reason(x, all, field, tick, role, q, pick);
        return pick;
    }
    /** Is this squad worth a word in the review, and is it time for one? */
    private boolean loud(Squad s, int tick) {
        return tick - spoke >= 60 * 10 && s.power >= Math.max(1000, b.eyes.armyPower * .15f);
    }
    private static final int[][] KINDS = {
            {17, 18, 19, 20, 21}, {26}, {16, 35}, {22, 23}, {24, 25}, {C + 7, C + 8}, {C + 9, C + 10}};
    /**
     * The true reason for the review: which kind of facts, had they been as they are at her second choice, would have sent the
     * squad there instead? Nothing when there is no such thing, or when it was only a whim.
     */
    private String reason(float[] x, List<Option> all, float[][] field, int tick, int role, double[] q, Option pick) {
        int a = all.indexOf(pick), c = -1;
        for (int k = 0; k < q.length; k++) {
            Option o = all.get(k);
            if (o.type == pick.type && o.squad == pick.squad && Game.d2(o.x, o.y, pick.x, pick.y) < 250 * 250) continue;
            if (c < 0 || q[k] > q[c]) c = k;
        }
        if (c < 0 || q[a] <= q[c]) return "";
        Option alt = all.get(c);
        List<float[]> f = new ArrayList<float[]>(), m = new ArrayList<float[]>();
        for (int[] kind : KINDS) {
            float[] f1 = pick.f.clone(), m1 = pick.more == null ? null : pick.more.clone();
            for (int k : kind)
                if (k < C)
                    f1[k] = alt.f[k];
                else if (m1 != null)
                    m1[k - C] = alt.more[k - C];
            f.add(f1);
            m.add(m1);
        }
        double[] r = rate(x, f, m, field, tick, role);
        int best = -1;
        for (int k = 0; k < r.length; k++)
            if (r[k] < q[c] && (best < 0 || r[k] < r[best])) best = k;
        if (best < 0) return "";
        boolean less = alt.guard > pick.guard;
        String t = best == 0 ? less ? pick.guard < 200 ? "那里没什么人守" : "那里只有约 " + (int) pick.guard + " 的守军"
                                    : "那里有约 " + (int) pick.guard + " 的敌人要解决"
                : best == 1  ? pick.worth > alt.worth ? "那里的东西更值钱（约 " + (int) pick.worth + "）" : ""
                : best == 2  ? pick.f[16] < alt.f[16] ? "离得近" : ""
                : best == 3  ? pick.f[22] + pick.f[23] > alt.f[22] + alt.f[23] ? "自己人也在那边" : "那边还没有自己人去"
                : best == 4  ? pick.f[24] < alt.f[24] ? "路上更安全" : ""
                : best == 5  ? pick.more[7] < alt.more[7] ? "别的小队顾不到那里" : "可以和别的小队一起打"
                : pick.more[9] > alt.more[9] ? "离别的小队远，能让对方两头顾"
                                             : "离别的小队近，好照应";
        return t.isEmpty() ? "" : "，因为" + t + "；不然就" + where(alt);
    }
    private static String where(Option o) {
        return o.type == THEIR_MINE  ? "去打对方的矿"
                : o.type == BASE     ? "去打对方老家"
                : o.type == FACTORY  ? "去打对方的工厂"
                : o.type == BUILDER  ? "去打对方的工程兵"
                : o.type == BUILDING ? "去打对方的建筑"
                : o.type == TROOPS   ? "去打对方的部队"
                : o.type == SQUAD    ? "先和别的小队会合"
                : o.type == HOME     ? "回家"
                : o.type == MINE     ? "去守自己的矿"
                : o.type == POOL     ? "去占空矿"
                                     : "原地不动";
    }
    /** What became of the order she last talked about. */
    private List<y> sent;
    private float sentX, sentY;
    private int sentAt;
    private void settle(int tick) {
        if (sent == null || tick - sentAt < 60 * 60) return;
        float took = 0, lost = 0, x = 0, y = 0;
        int blocks = 0, foes = 0, ours = 0, left = 0;
        for (y u : sent)
            if (u.bV) {
                ours++;
                lost += Info.of(u).cost;
            } else {
                left++;
                x += u.eo;
                y += u.ep;
            }
        for (float[] g : b.eyes.fell)
            if (g[3] >= sentAt
                    && (Game.d2(g[0], g[1], sentX, sentY) < 450 * 450
                            || left > 0 && Game.d2(g[0], g[1], x / left, y / left) < 450 * 450)) {
                took += g[2];
                if (g[4] > 0)
                    blocks++;
                else
                    foes++;
            }
        sent = null;
        if (took + lost < 1) return;
        b.story.tell(tick,
                "一分钟后：" + (blocks > 0 ? "拆了 " + blocks + " 座建筑" + (foes > 0 ? "、" : "") : "")
                        + (foes > 0 ? "打掉 " + foes + " 个兵" : "") + (took > 0 ? "（约 " + (int) took + "）" : "没打掉什么")
                        + (ours > 0 ? "，自己丢了 " + ours + " 个兵（约 " + (int) lost + "）" : "，自己没有损失"));
    }
    /** What the hand-written army wants most of this squad to do, as one of our options; null when it fits none. */
    private Option wanted(Squad s, List<Option> all) {
        Wish best = null;
        float bp = 0;
        for (y u : s.us) {
            Wish w = wishes.get(u.eh);
            if (w == null) continue;
            float p = 0;
            for (y o : s.us) {
                Wish q = wishes.get(o.eh);
                if (q != null && q.fight == w.fight && Game.d2(q.x, q.y, w.x, w.y) < 120 * 120) p += Info.power(o);
            }
            if (p > bp) {
                bp = p;
                best = w;
            }
        }
        if (best == null || bp < s.power * .5f) return null;
        Option pick = null;
        float bd = 330 * 330;
        for (Option o : all) {
            if (o.fight != best.fight && o.type != STAY) continue;
            float d = Game.d2(o.x, o.y, best.x, best.y);
            // between two names for nearly the same place: keep to the goal it already had, and "stay" only when nothing else
            // fits
            d = (float) Math.pow(Math.sqrt(d)
                            + (o.type == STAY                ? 120
                                            : o.same(s.goal) ? -40
                                                             : 0)
                            + (o.type == SQUAD ? 30 : 0),
                    2);
            if (d < bd) {
                bd = d;
                pick = o;
            }
        }
        return pick;
    }
    private void carry(Squad s) {
        Option g = s.goal;
        if (g == null || g.type == STAY) return;
        if (g.squad != null) {
            g.x = g.squad.x;
            g.y = g.squad.y;
        }
        boolean ours = g.type == HOME || g.type == MINE || g.type == POOL || g.type == SQUAD;
        List<y> main = new ArrayList<y>(), rest = new ArrayList<y>();
        for (y u : s.us) {
            if ((ours || !g.fight) && Game.d2(u.eo, u.ep, g.x, g.y) < 150 * 150) continue;
            if (Game.d2(u.eo, u.ep, s.x, s.y) < 400 * 400)
                main.add(u);
            else
                rest.add(u);
        }
        if (g.side != 0 && !g.round) {
            if (Game.d2(s.x, s.y, g.vx, g.vy) < 220 * 220) g.round = true;
            Game.move(b.me, deaf(main, g.vx, g.vy, false), g.vx, g.vy);
            Game.attackMove(b.me, deaf(rest, s.x, s.y, true), s.x, s.y);
        } else if (g.fight) {
            Game.attackMove(b.me, deaf(main, g.x, g.y, true), g.x, g.y);
            Game.attackMove(b.me, deaf(rest, s.x, s.y, true), s.x, s.y);
        } else {
            main.addAll(rest);
            Game.move(b.me, deaf(main, g.x, g.y, false), g.x, g.y);
        }
    }

    // ---------- records for training ----------
    private DataOutputStream out, fields;
    /** One line per recorded order: when, where the squad was, where it was sent, who was in it. */
    private Writer squadsOut;
    /** Same layout as the purchases: second, choices, the one taken, its odds; the situation and every choice in hundredths. */
    private void row(Squad s, int tick, float[] x, List<Option> all, Option took, double p, float[][] field) {
        String dir = System.getProperty("rwbrain.log");
        if (dir == null || !Boolean.getBoolean("rwbrain.rows")) return;
        try {
            if (out == null) {
                new File(dir).mkdirs();
                out = file(dir, ".orders");
                fields = file(dir, ".grounds");
            }
            out.writeShort(tick / 60);
            out.writeShort(all.size());
            out.writeShort(all.indexOf(took));
            out.writeShort((int) Math.round(p * 30000));
            for (float v : x) hundredth(v);
            for (Option o : all)
                for (float v : o.f) hundredth(v);
            World.write(fields, field);
            if (Boolean.getBoolean("rwbrain.fates")) {
                if (squadsOut == null)
                    squadsOut =
                            new OutputStreamWriter(new FileOutputStream(new File(dir, "team" + b.me.k + ".squads.csv")), "UTF-8");
                squadsOut.write(tick / 60 + "," + Math.round(s.x) + "," + Math.round(s.y) + "," + Math.round(took.x) + ","
                        + Math.round(took.y) + ",");
                for (y u : s.us) squadsOut.write(u.eh + " ");
                squadsOut.write("\n");
            }
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }
    private DataOutputStream file(String dir, String end) throws IOException {
        return new DataOutputStream(new java.util.zip.DeflaterOutputStream(
                new FileOutputStream(new File(dir, "team" + b.me.k + end)), new java.util.zip.Deflater(4), 1 << 15));
    }
    private void close() {
        try {
            if (out != null) out.close();
            if (fields != null) fields.close();
            if (squadsOut != null) squadsOut.close();
        } catch (IOException e) {}
    }
    private void hundredth(float v) throws IOException { out.writeShort(Math.max(-32000, Math.min(32000, Math.round(v * 100)))); }
}
