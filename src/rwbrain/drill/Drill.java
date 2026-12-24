package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.ar;
import com.corrodinggames.rts.game.units.as;
import com.corrodinggames.rts.game.units.y;
import com.corrodinggames.rts.gameFramework.l;
import java.util.*;

/**
 * Training only: short fights between two squads of the same worth, no bases, many in a row. Args: map seed fights policyA
 * policyB
 */
public final class Drill {
    static l engine;
    static com.corrodinggames.rts.game.i game;
    static a[] team = new a[2];
    static Random dice;

    static void clear() {
        for (Object o : new ArrayList<Object>(Arrays.asList(am.bE.toArray()))) {
            am u = (am) o;
            if (u != null && (u.bX == team[0] || u.bX == team[1])) {
                u.ci();
                u.bV = true;
                u.cu = 0;
            }
        } // the game's own way out: a unit only taken off the list stays in the "who is near" index and gets shot at in the next
          // fight
        for (Object o : new ArrayList<Object>(Arrays.asList(com.corrodinggames.rts.game.f.a.toArray())))
            if (o != null) ((com.corrodinggames.rts.game.f) o).a();
    }
    static y put(as t, a who, float x, float y) {
        am u = t.a();
        u.b(who);
        u.eo = x;
        u.ep = y;
        u.cg = dice.nextInt(360);
        com.corrodinggames.rts.game.n.c(u);
        return (y) u;
    }
    static boolean free(float x, float y) {
        return x > 60 && y > 60 && x < Game.width() - 60 && y < Game.height() - 60
                && Game.reach(team[0], x, y, x + 1, y + 1, HOW);
    }

    /** One squad and what moves it: a yardstick or a net. */
    static final class Side {
        final List<y> us = new ArrayList<y>();
        final Map<am, Micro.Mind> minds = new IdentityHashMap<am, Micro.Mind>();
        Probe probe;
        Micro.Net net;
        boolean learn, dice;
        double w0;
        final Map<am, Tape> tapes = new IdentityHashMap<am, Tape>();
        void step(a me, Side foe, int t) {
            if (net == null) {
                List<y> f = new ArrayList<y>();
                for (y e : foe.us) f.add(e);
                probe.step(me, movers(us), f, t);
                return;
            }
            Micro.Orders all = new Micro.Orders();
            for (y u : us) {
                Info i = Info.of(u);
                if (i.building) continue;
                Micro.Mind m = minds.get(u);
                if (m == null) minds.put(u, m = new Micro.Mind());
                Micro.View v = Micro.see(me, u, m, us, foe.us, minds);
                if (v == null) continue;
                float[] l = net.run(v);
                int k = Micro.best(l);
                double lp = 0;
                if (dice) {
                    double top = l[k], sum = 0;
                    for (int q = 0; q < Micro.ACTS; q++)
                        if (l[q] > -1e8) sum += Math.exp(l[q] - top);
                    double z = Drill.dice.nextDouble() * sum;
                    int c = k;
                    for (int q = 0; q < Micro.ACTS; q++)
                        if (l[q] > -1e8) {
                            z -= Math.exp(l[q] - top);
                            c = q;
                            if (z <= 0) break;
                        }
                    k = c;
                    lp = l[k] - top - Math.log(sum);
                }
                if (learn) {
                    Tape p = tapes.get(u);
                    if (p == null) tapes.put(u, p = new Tape());
                    p.add(v, k, (float) lp);
                }
                all.add(me, u, m, v, k, t);
            }
            all.send(me, t);
        }
    }
    static List<y> movers(List<y> us) {
        List<y> r = new ArrayList<y>();
        for (y u : us)
            if (!Info.of(u).building) r.add(u);
        return r;
    }
    /** All that one unit saw and did in one fight, and what it brought. */
    static final class Tape {
        final List<short[]> x = new ArrayList<short[]>();
        final List<int[]> a = new ArrayList<int[]>();
        final List<Float> p = new ArrayList<Float>(), r = new ArrayList<Float>();
        boolean died;
        void add(Micro.View v, int act, float lp) {
            short[] q = new short[Micro.SEEN];
            for (int k = 0; k < q.length; k++) q[k] = (short) Math.round(v.x[k] * 4096);
            int can = 0;
            for (int k = 0; k < Micro.ACTS; k++)
                if (v.can[k]) can |= 1 << k;
            x.add(q);
            a.add(new int[] {act, can, v.friends, v.enemies});
            p.add(lp);
            r.add(0f);
        }
    }

    static final Map<am, Double> WAS = new IdentityHashMap<am, Double>();
    static double value(am u) { return u.bV || u.cu <= 0 ? 0 : u.r().c() * (.3 + .7 * u.cu / u.cv); }
    /** What was shot away since the last look is a gain for one side and a loss for the other; those close by count more. */
    private static final float WAIT = Float.parseFloat(System.getProperty("rwbrain.wait", "0"));
    private static final float TEAM =
            Float.parseFloat(System.getProperty("rwbrain.team", ".3")); // how much of what friends do counts as my own
    static void pay(Side[] s, double scale) {
        List<Object[]> hits = new ArrayList<Object[]>();
        for (int k = 0; k < 2; k++)
            for (y u : s[k].us) {
                Double w = WAS.get(u);
                double n = value(u);
                if (w != null && w != n) hits.add(new Object[] {u, k, (float) ((w - n) / scale)});
                WAS.put(u, n);
            }
        for (Side q : s)
            for (Tape t : q.tapes.values())
                if (!t.died)
                    t.r.set(t.r.size() - 1,
                            t.r.get(t.r.size() - 1)
                                    - WAIT); // time is not free: staring at each other must not be the safest thing to do
        if (hits.isEmpty()) return;
        Map<am, Double> own = rwbrain.arena.Deeds.credit;
        rwbrain.arena.Deeds.credit = new IdentityHashMap<am, Double>();
        for (int k = 0; k < 2; k++)
            for (Map.Entry<am, Tape> e : s[k].tapes.entrySet()) {
                Tape t = e.getValue();
                if (t.died) continue;
                am u = e.getKey();
                float r = 0;
                for (Object[] h : hits) {
                    int side = (Integer) h[1];
                    am v = (am) h[0];
                    float w = (Float) h[2];
                    boolean near = Game.d2(v.eo, v.ep, u.eo, u.ep) < 260 * 260;
                    r += (side == k ? -1 : 1) * w * (v == u ? 1 : near ? TEAM : TEAM * .3f);
                }
                Double d = own == null ? null : own.get(u);
                if (d != null) r += (1 - TEAM) * d / scale;
                t.r.set(t.r.size() - 1, t.r.get(t.r.size() - 1) + r);
                if (u.bV || u.cu <= 0) t.died = true;
            }
    }

    static final String[] GROUND =
                                  ("tank,tank,heavyTank,heavyTank,hoverTank,artillery,mechGun,mechMissile,tankDestroyer,"
                                   + "laserTank,heavyHoverTank,heavyArtillery,mammothTank,megaTank,bugMelee,bugRanged,plasmaTank")
                                          .split(","),
                          AIR = "c_helicopter,gunShip,lightGunship,airShip".split(","),
                          SEA = "gunBoat,missileShip,battleShip,attackSubmarine,lightSub,hoverTank".split(","),
                          HOME = "turret,turret,antiAirTurret,extractor,landFactory".split(",");
    /** A random fight: where, and who against whom. fair = the same list for both. */
    static final class Fight {
        float cx, cy, dx, dy;
        final List<List<as>> list = new ArrayList<List<as>>();
        com.corrodinggames.rts.game.units.ao how;
    }
    static List<as> army(List<as> kinds, int money) {
        List<as> some = new ArrayList<as>(kinds), r = new ArrayList<as>();
        Collections.shuffle(some, dice);
        some = some.subList(0, 1 + dice.nextInt(Math.min(3, some.size())));
        while (money > 0 && r.size() < 26) {
            as t = some.get(dice.nextInt(some.size()));
            if (t.c() > money * 1.6 + 300 && !r.isEmpty()) break;
            r.add(t);
            money -= t.c();
        }
        return r;
    }
    static List<as> types(String[] names) {
        List<as> r = new ArrayList<as>();
        for (String n : names) {
            as t = ar.a(n);
            if (t != null) r.add(t);
        }
        return r;
    }
    static Fight fight(boolean fair) {
        Fight f = new Fight();
        String only = System.getProperty("rwbrain.kinds");
        int tries;
        do {
            f.how = only == null && dice.nextInt(6) == 0 ? Game.WATER : Game.LAND;
            tries = 0;
            HOW = f.how;
            do {
                f.cx = dice.nextFloat() * Game.width();
                f.cy = dice.nextFloat() * Game.height();
                double w = dice.nextDouble() * 6.283;
                float d = 160 + dice.nextInt(150);
                f.dx = (float) Math.cos(w) * d;
                f.dy = (float) Math.sin(w) * d;
            } while (tries++ < 1500
                    && !(free(f.cx, f.cy) && free(f.cx - f.dx, f.cy - f.dy) && free(f.cx + f.dx, f.cy + f.dy)
                            && Game.reach(team[0], f.cx - f.dx, f.cy - f.dy, f.cx + f.dx, f.cy + f.dy, f.how)
                            && (tries > 900
                                    || open(f.cx - f.dx, f.cy - f.dy) && open(f.cx + f.dx, f.cy + f.dy)
                                            && (dice.nextInt(4) == 0 || open(f.cx, f.cy)))));
        } while (tries >= 1500);
        List<as> kinds = only != null ? types(only.split(",")) : types(f.how == Game.WATER ? SEA : GROUND);
        if (only == null && dice.nextInt(3) == 0) kinds.addAll(types(AIR));
        int money = 1200 + (int) (Math.pow(dice.nextDouble(), 1.5) * 11000);
        f.list.add(army(kinds, money));
        if (fair)
            f.list.add(f.list.get(0));
        else {
            f.list.add(dice.nextInt(3) == 0 ? f.list.get(0) : army(kinds, (int) (money * (.6 + dice.nextDouble() * .9))));
            if (f.how == Game.LAND && only == null && dice.nextInt(4) == 0) {
                List<as> home = types(HOME), l = new ArrayList<as>(f.list.get(1));
                for (int k = 1 + dice.nextInt(4); k > 0; k--) l.add(home.get(dice.nextInt(home.size())));
                f.list.set(1, l);
            }
        }
        return f;
    }
    static com.corrodinggames.rts.game.units.ao HOW = Game.LAND;
    static int ticks, FLIP, FIRST;
    static long acts;
    /**
     * Plays it out. swap: the second list and the second side start on the first spot. Returns the share the first side kept
     * minus the share the second side kept.
     */
    static double run(Fight f, Side[] s, boolean swap) {
        clear();
        WAS.clear();
        ticks = 0;
        HOW = f.how;
        team[0].G = team[1].G = false; // a squad wiped out in the last fight counts as a beaten team, which fights worse
        // whatever the game remembers from the last fight must not stick to one side: draw the team anew, and let them step on
        // the field in turns
        FLIP = dice.nextInt(2);
        int first = FIRST = dice.nextInt(2);
        a[] team = {Drill.team[FLIP], Drill.team[1 - FLIP]};
        for (int n = 0; n < Math.max(f.list.get(0).size(), f.list.get(1).size()); n++)
            for (int z = 0; z < 2; z++) {
                int k = first ^ z ^ (n & 1);
                if (n >= f.list.get(k).size()) continue;
                boolean left = (k == 0) != swap;
                float bx = f.cx + (left ? -f.dx : f.dx), by = f.cy + (left ? -f.dy : f.dy), x, y,
                      wide = 130 + 8 * f.list.get(k).size();
                int c = 0;
                do {
                    x = bx + (dice.nextFloat() - .5f) * wide;
                    y = by + (dice.nextFloat() - .5f) * wide;
                } while (c++ < 60 && !free(x, y));
                s[k].us.add(put(f.list.get(k).get(n), team[k], x, y));
            }
        for (Side q : s) q.w0 = worth(q.us);
        double scale = (s[0].w0 + s[1].w0) / 2 / 10;
        pay(s, scale);
        int limit = 60 * 50;
        for (; ticks < limit; ticks++) {
            if (ticks % Micro.EVERY == 0) {
                if (ticks > 0) pay(s, scale);
                alive(s[0].us);
                alive(s[1].us);
                if (movers(s[0].us).isEmpty() && movers(s[1].us).isEmpty() || s[0].us.isEmpty() || s[1].us.isEmpty()) break;
                for (int k = 0; k < 2; k++) s[k ^ first].step(team[k ^ first], s[1 - (k ^ first)], ticks);
                acts += s[0].us.size() + s[1].us.size();
            }
            game.a(1f);
            team[0].G = team[1].G = false;
        }
        pay(s, scale);
        return worth(s[0].us) / s[0].w0 - worth(s[1].us) / s[1].w0;
    }
    static Side side(String who) throws Exception {
        Side s = new Side();
        if (who.endsWith(".net"))
            s.net = net(who);
        else
            s.probe = new Probe(who);
        return s;
    }
    private static final Map<String, Micro.Net> NETS = new HashMap<String, Micro.Net>();
    static Micro.Net net(String f) throws Exception {
        Micro.Net n = NETS.get(f);
        if (n == null) {
            if (NETS.size() > 40) NETS.clear();
            NETS.put(f, n = Micro.Net.load(new java.io.File(f)));
        }
        return n;
    }

    public static void main(String[] v) {
        try {
            go(v);
        } catch (Throwable t) {
            t.printStackTrace();
            System.out.println("DRILL ERROR " + t);
            System.exit(1);
        }
    } // caught here, or the game would try to mail a crash report
    private static void go(String[] v) throws Exception {
        engine = rwbrain.arena.Arena.open(v[0], Long.parseLong(v[1]), 0, 0);
        game = (com.corrodinggames.rts.game.i) engine;
        dice = new Random(Long.parseLong(v[1]));
        team[0] = (a) com.corrodinggames.rts.game.n.k(0);
        team[1] = (a) com.corrodinggames.rts.game.n.k(1);
        for (int i = 0; i < 5; i++) game.a(1f);
        if (v[2].equals("school")) {
            school(new java.io.File(v[3]), v[4]);
            return;
        }
        int n = Integer.parseInt(v[2]), win = 0, loss = 0, draw = 0;
        long t0 = System.nanoTime(), all = 0;
        double sum = 0;
        for (int k = 0; k < n; k++) {
            Fight f = fight(true);
            for (int w = 0; w < Integer.getInteger("rwbrain.again", 2); w++) {
                double q = run(f, new Side[] {side(v[3]), side(v[4])}, w % 2 == 1);
                sum += q;
                all += ticks;
                if (Boolean.getBoolean("rwbrain.each")) {
                    StringBuilder b = new StringBuilder();
                    for (as t : f.list.get(0)) b.append(t.i()).append(',');
                    System.out.println("LOOK " + f.how + " first=" + FIRST + " frame=" + engine.bx % 1000 + " team=" + FLIP
                            + " swap=" + w + " " + String.format("%.2f", q) + " at " + (int) f.cx + "," + (int) f.cy + " "
                            + ticks / 60 + "s " + b);
                }
                if (q > .05)
                    win++;
                else if (q < -.05)
                    loss++;
                else
                    draw++;
            }
        }
        double s = (System.nanoTime() - t0) / 1e9;
        System.out.println(String.format(
                "DRILL %s vs %s win=%d loss=%d draw=%d margin=%.3f fights/s=%.1f ticks/s=%.0f decisions/s=%.0f sec=%.1f",
                new java.io.File(v[3]).getName(), new java.io.File(v[4]).getName(), win, loss, draw, sum / (2 * n), 2 * n / s,
                all / s, acts / s, all / 60.0 / (2 * n)));
        if (Boolean.getBoolean("rwbrain.each")) diff();
        System.exit(0);
    }
    /** Where do the two teams differ? They should not. */
    static void diff() throws Exception {
        for (Class<?> c = team[0].getClass(); c != Object.class; c = c.getSuperclass())
            for (java.lang.reflect.Field q : c.getDeclaredFields()) {
                if (java.lang.reflect.Modifier.isStatic(q.getModifiers())) continue;
                q.setAccessible(true);
                String x = "" + q.get(team[0]), y = "" + q.get(team[1]);
                if (!x.equals(y) && !x.contains("@") && x.length() < 80)
                    System.out.println("LOOK diff " + c.getSimpleName() + "." + q.getName() + " " + x + " / " + y);
            }
        System.out.println("LOOK fog " + engine.bL.E + " " + engine.bL.F + " N " + (team[0].N != null) + " " + (team[1].N != null)
                + " bs=" + (engine.bs == team[0]));
    }

    /** Stays open: waits for each new lesson (a net and who to fight), plays for a while, writes down everything. */
    static void school(java.io.File dir, String id) throws Exception {
        for (int round = Integer.getInteger("rwbrain.round", 1);; round++) {
            java.io.File order = new java.io.File(dir, "round-" + round + ".txt");
            long idle = System.currentTimeMillis();
            while (!order.exists()) {
                if (new java.io.File(dir, "stop").exists() || System.currentTimeMillis() - idle > 600000) System.exit(0);
                Thread.sleep(30);
            }
            Scanner in = new Scanner(order, "UTF-8");
            String mine = in.next();
            int want = in.nextInt();
            List<String> foes = new ArrayList<String>();
            while (in.hasNext()) foes.add(in.next());
            in.close();
            java.io.File tmp = new java.io.File(dir, "tape-" + round + "-" + id + ".tmp");
            java.io.DataOutputStream o =
                    new java.io.DataOutputStream(new java.io.BufferedOutputStream(new java.io.FileOutputStream(tmp), 1 << 20));
            int got = 0;
            StringBuilder score = new StringBuilder();
            java.nio.ByteBuffer b = java.nio.ByteBuffer.allocate(Micro.SEEN * 2);
            while (got < want) {
                String foe = foes.get(dice.nextInt(foes.size()));
                boolean self = foe.equals("self");
                Fight f = fight(dice.nextInt(4) == 0);
                boolean turn = dice.nextBoolean();
                if (turn) Collections.reverse(f.list);
                Side a = side(mine), c = self ? side(mine) : side(foe);
                a.learn = a.dice = true;
                c.dice = c.net != null;
                c.learn = self;
                double q = run(f, new Side[] {a, c}, dice.nextBoolean());
                score.append(foe).append(' ').append(f.list.get(0) == f.list.get(1) ? 1 : 0).append(' ').append(q).append('\n');
                for (Side s : new Side[] {a, c})
                    for (Tape t : s.tapes.values()) {
                        int n = t.x.size();
                        if (n == 0) continue;
                        o.writeInt(n);
                        o.writeInt(t.died ? 1 : 0);
                        for (int k = 0; k < n; k++) {
                            int[] w = t.a.get(k);
                            o.writeInt(w[0]);
                            o.writeInt(w[1]);
                            o.writeInt(w[2]);
                            o.writeInt(w[3]);
                            o.writeFloat(t.p.get(k));
                            o.writeFloat(t.r.get(k));
                            b.clear();
                            for (short z : t.x.get(k)) b.putShort(z);
                            o.write(b.array());
                            got++;
                        }
                    }
            }
            o.close();
            java.io.PrintWriter w = new java.io.PrintWriter(new java.io.File(dir, "score-" + round + "-" + id + ".txt"), "UTF-8");
            w.print(score);
            w.close();
            tmp.renameTo(new java.io.File(dir, "tape-" + round + "-" + id + ".bin"));
            order = null;
        }
    }
    static boolean open(float x, float y) {
        for (int k = 0; k < 8; k++)
            if (!free(x + (float) Math.cos(k * .785) * 110, y + (float) Math.sin(k * .785) * 110)) return false;
        return true;
    }
    static void alive(List<y> us) {
        for (Iterator<y> i = us.iterator(); i.hasNext();) {
            y u = i.next();
            if (u.bV || u.cu <= 0) i.remove();
        }
    }
    static double worth(List<y> us) {
        double w = 0;
        for (y u : us)
            if (!u.bV && u.cu > 0) w += u.r().c() * (.3 + .7 * u.cu / u.cv);
        return w;
    }
}

/** Yardsticks only, to find out how much handling single units is worth in this game. Never part of the brain. */
final class Probe {
    final String how;
    Probe(String h) { how = h; }
    static float gun(y u) { return u.cL == null || u.cL.length == 0 ? 0 : u.cL[0].e; }
    void step(a me, List<y> us, List<y> foe, int t) {
        if (us.isEmpty()) return;
        float ex = 0, ey = 0;
        for (y e : foe) {
            ex += e.eo;
            ey += e.ep;
        }
        ex /= foe.size();
        ey /= foe.size();
        if (how.equals("crowd")) {
            if (t % 120 == 0) Game.attackMove(me, us, ex, ey);
            return;
        } // what we do today
        for (y u : us) {
            Info i = Info.of(u);
            y near = null, weak = null;
            float nd = 1e9f, wh = 1e9f;
            for (y e : foe) {
                float d = Game.dist(u.eo, u.ep, e.eo, e.ep);
                if (d < nd) {
                    nd = d;
                    near = e;
                }
                if (d < i.range + 10 && e.cu < wh) {
                    wh = e.cu;
                    weak = e;
                }
            }
            float ux = (u.eo - near.eo) / Math.max(1, nd), uy = (u.ep - near.ep) / Math.max(1, nd);
            Info n = Info.of(near);
            boolean back = how.contains("save") && u.cu < u.cv * .35f && nd < n.range + 60
                    || how.contains("kite") && (n.range < i.range - 5 ? nd < i.range - 12 : false)
                    || how.contains("dance") && gun(u) > 12 && nd < n.range + 25;
            if (back)
                Game.move(me, Collections.singletonList(u), u.eo + ux * 90, u.ep + uy * 90);
            else if (how.contains("focus") && weak != null) {
                if (u.R != weak || t % 60 == 0) Game.attack(me, Collections.singletonList(u), weak);
            } else if (t % 60 == 0 || how.contains("kite") || how.contains("dance") || how.contains("save"))
                Game.attackMove(me, Collections.singletonList(u), near.eo, near.ep);
        }
    }
}
