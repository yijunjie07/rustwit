package rwbrain.arena;

import android.content.ServerContext;
import android.graphics.Point;
import com.corrodinggames.rts.game.n;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.gameFramework.l;
import com.corrodinggames.rts.gameFramework.s;
import java.lang.reflect.Field;
import java.util.Random;

/** Headless 1v1 between two vanilla AIs. Args: map seed difficulty0 difficulty1 maxMinutes */
public final class Arena {
    /** Starts the game without a window, with two AI teams on the map. */
    public static l open(String map, long seed, int d0, int d1) throws Exception { return open(map, seed, d0, d1, null, 0); }
    private static l open(String map, long seed, int d0, int d1, String play, int maxTicks) throws Exception {
        l.aU = true;
        l.aB = true;
        l.aI = false;
        l.aq();
        final java.util.concurrent.Semaphore ready = new java.util.concurrent.Semaphore(0);
        Thread looper = new Thread(new Runnable() {
            public void run() {
                l.aq();
                try {
                    Class<?> c = Class.forName("android.os.Looper");
                    c.getMethod("a").invoke(null);
                    ready.release();
                    c.getMethod("c").invoke(null);
                } catch (Throwable t) {
                    ready.release();
                }
            }
        });
        looper.setDaemon(true);
        looper.start();
        ready.acquire();
        Class.forName("com.corrodinggames.rts.gameFramework.a.e")
                .getField("c")
                .set(null, Class.forName("com.corrodinggames.rts.gameFramework.a.f").getDeclaredConstructor().newInstance());
        com.corrodinggames.rts.gameFramework.am.a = new com.corrodinggames.rts.gameFramework.av();
        l.ck = new Point(800, 600);
        l engine = l.a(new ServerContext(), null);
        engine.bQ.aiDifficulty = d1;
        engine.dl = map;
        if (seed >= 0) seedAll(seed);
        engine.a(true, s.valueOf("normal"));

        if (play != null) {
            replay(engine, play, maxTicks);
            return engine;
        }

        n old = n.k(0);
        com.corrodinggames.rts.game.a.a t0 = new com.corrodinggames.rts.game.a.a(0, true);
        t0.z = Integer.valueOf(d0);
        t0.r = 0;
        t0.o = old != null ? old.o : 4000.0d;
        n t1 = n.k(1);
        String spots = System.getProperty("rwbrain.spots", "");
        if (spots.isEmpty()) {
            am[] us = am.bE.a();
            for (int i = 0; i < am.bE.size(); i++)
                if (us[i] != null && (us[i].bX == old || (us[i].bX != null && us[i].bX.k == 0))) us[i].bX = t0;
        } else
            settle(spots.split(","), t0, t1);
        if (t1 instanceof com.corrodinggames.rts.game.a.a) {
            ((com.corrodinggames.rts.game.a.a) t1).z = Integer.valueOf(d1);
            t1.r = 1;
        }
        engine.bs = t0;
        if (!Boolean.getBoolean("rwbrain.nofog")) { // same as the "dynamic fog" room setting
            engine.bL.E = true;
            engine.bL.F = true;
            for (n t : new n[] {t0, t1}) {
                t.N = new byte[engine.bL.C][engine.bL.D];
                for (byte[] r : t.N) java.util.Arrays.fill(r, (byte) 10);
            }
        }
        if (seed >= 0) seedAll(seed);
        return engine;
    }

    /** -Drwbrain.spots=i,j: any two start positions of any map; whoever else would have played there is gone. */
    private static void settle(String[] spots, n t0, n t1) {
        int p = Integer.parseInt(spots[0]), q = Integer.parseInt(spots[1]);
        java.util.List<am> all = new java.util.ArrayList<am>();
        for (int i = 0; i < am.bE.size(); i++)
            if (am.bE.a()[i] != null) all.add(am.bE.a()[i]);
        for (am u : all) {
            if (u.bX == null || u.bX.k < 0) continue;
            int k = u.bX.k;
            if (k == p)
                u.b(t0);
            else if (k == q)
                u.b(t1);
            else {
                u.ci();
                u.bV = true;
                u.cu = 0;
            }
        }
    }
    public static void main(String[] args) throws Exception {
        long seed = Long.parseLong(args[1]);
        int maxTicks = Integer.parseInt(args[4]) * 3600;
        l engine = open(args[0], seed, Integer.parseInt(args[2]), Integer.parseInt(args[3]), System.getProperty("rwbrain.play"),
                maxTicks);
        n t0 = n.k(0), t1 = n.k(1);
        if (Boolean.getBoolean("rwbrain.dump")) {
            Dump.print(engine, t0, t1);
            System.exit(0);
        }
        String rec = System.getProperty("rwbrain.record");
        if (rec != null) engine.cb.d(rec);
        com.corrodinggames.rts.game.i game = (com.corrodinggames.rts.game.i) engine;
        StringBuilder trace = new StringBuilder(), counts = new StringBuilder();
        int winner = -1, tick = 1;
        long wall = System.nanoTime();
        for (; tick <= maxTicks; tick++) {
            if (tick == RESEED_AT) seedAll(Long.parseLong(RESEED[1]));
            game.a(1.0f);
            if (tick % 15 == 0) {
                track(t0, t1, tick);
                Deeds.watch(tick);
            }
            if (WATCH > 0 && tick % (60 * WATCH) == 0) watch(tick);
            if (tick <= TRACE)
                System.out.println("T " + tick + " " + Long.toHexString(hash(t0, t1)) + " " + t0.o + " " + t1.o
                        + " n=" + am.bE.size() + " " + Thread.activeCount());
            if (tick == TRACE) dump();
            if (tick % 1800 == 0) {
                trace.append(' ').append(Long.toHexString(hash(t0, t1) & 0xffffffL));
                counts.append(' ').append(alive(t0)).append('/').append(alive(t1));
            }
            if (tick % 600 == 0) {
                int a = WIPE ? alive(t0) : standing(t0), b = WIPE ? alive(t1) : standing(t1);
                if (a == 0 || b == 0) {
                    winner = a == 0 ? 1 : 0;
                    break;
                }
                // training only: a side worth a quarter of the other for a whole minute has lost, no need to watch the end
                if (EARLY > 0 && tick > 18000) {
                    double p = worth(t0), q = worth(t1);
                    lead = p > q * EARLY ? Math.max(1, lead + 1) : q > p * EARLY ? Math.min(-1, lead - 1) : 0;
                    if (Math.abs(lead) >= 7) {
                        winner = lead > 0 ? 0 : 1;
                        break;
                    }
                }
            }
        }
        if (rec != null) engine.cb.e();
        report();
        System.out.println("RICH " + (int) worth(t0) + " " + (int) worth(t1));
        Deeds.write();
        System.out.println("ARENA winner=" + winner + " tick=" + tick + " ms=" + (System.nanoTime() - wall) / 1000000
                + " hook=" + System.getProperty("rwbrain.ticks", "none") + " units=" + alive(t0) + "/" + alive(t1)
                + " counts=" + counts + " trace=" + trace);
        System.exit(0);
    }

    /** "tick:seed": from here on the same game goes on with other luck (bench/orders.py). */
    private static final String[] RESEED = System.getProperty("rwbrain.reseed", "-1:0").split(":");
    private static final int RESEED_AT = Integer.parseInt(RESEED[0]);
    private static final double EARLY = Double.parseDouble(System.getProperty("rwbrain.early", "0"));
    private static int lead;
    /** What a side has that is worth something in a war: buildings, what can shoot, a few workers. No empty transports. */
    static double worth(n t) {
        double w = 1000;
        int workers = 0;
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u == null || u.bX != t || u.bV || u.u()) continue;
            boolean shoots = u instanceof com.corrodinggames.rts.game.units.y && ((com.corrodinggames.rts.game.units.y) u).l();
            if (u.r().j() || shoots && !u.r().m() || u.r().m() && workers++ < 6) w += u.r().c();
        }
        return w;
    }
    static final java.util.LinkedHashMap<am, String> BORN = new java.util.LinkedHashMap<am, String>();
    static void track(n a, n b, int tick) {
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u == null || u.bV || u.u() || BORN.containsKey(u)) continue;
            if (u.bX == a || u.bX == b) Deeds.born(u, u.bX == a ? 0 : 1, tick);
            if (u.bX == a || u.bX == b)
                BORN.put(u, (u.bX == a ? "0 " : "1 ") + u.r().i() + " " + u.r().c() + " " + (u.r().j() ? "b" : "u"));
        }
    }
    static void report() {
        java.util.TreeMap<String, int[]> m = new java.util.TreeMap<String, int[]>();
        for (java.util.Map.Entry<am, String> e : BORN.entrySet()) {
            int[] c = m.get(e.getValue());
            if (c == null) m.put(e.getValue(), c = new int[2]);
            c[0]++;
            if (e.getKey().bV) c[1]++;
        }
        for (java.util.Map.Entry<String, int[]> e : m.entrySet())
            System.out.println("STAT " + e.getKey() + " " + e.getValue()[0] + " " + e.getValue()[1]);
    }

    /** -Drwbrain.watch=5: every 5 seconds, where everything stands (to look into one game, bench/where.py). */
    private static final int WATCH = Integer.getInteger("rwbrain.watch", 0);
    private static void watch(int tick) {
        if (tick == 60 * WATCH) ground();
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u != null && u.bX != null && u.bX.k >= 0 && !u.bV && !u.u())
                System.out.println("WATCH " + tick / 60 + " " + u.bX.k + " " + u.eh + " " + u.r().i() + " " + u.r().c() + " "
                        + (u.r().j() ? "b" : "u") + " " + (int) u.eo + " " + (int) u.ep + " " + (int) (100 * u.cu / u.cv));
        }
    }

    /** The map itself, one letter for 40 x 40: land, water, or neither. */
    static void ground() {
        com.corrodinggames.rts.game.b.b m = l.B().bL;
        com.corrodinggames.rts.game.units.ao land = com.corrodinggames.rts.game.units.ao.valueOf("LAND"),
                                             water = com.corrodinggames.rts.game.units.ao.valueOf("WATER");
        com.corrodinggames.rts.game.a.a t = (com.corrodinggames.rts.game.a.a) n.k(1);
        for (int y = 20; y < m.D * m.o; y += 40) {
            StringBuilder s = new StringBuilder("GROUND ");
            for (int x = 20; x < m.C * m.n; x += 40) s.append(t.a(x, y, x, y, land) ? '.' : t.a(x, y, x, y, water) ? '~' : '#');
            System.out.println(s);
        }
    }

    static final int TRACE = Integer.getInteger("rwbrain.trace", 0);
    static void dump() {
        for (Thread t : Thread.getAllStackTraces().keySet())
            System.out.println("THREAD " + t.getName() + " " + t.getClass().getName() + " " + t.getState());
    }

    /** Plays a recorded game and prints the same trace, so it can be compared with the original. */
    static void replay(l engine, String file, int maxTicks) {
        System.out.println("PLAY started=" + engine.cb.c(file) + " frame=" + engine.bx);
        com.corrodinggames.rts.game.i game = (com.corrodinggames.rts.game.i) engine;
        StringBuilder t = new StringBuilder();
        for (int tick = 1; tick <= maxTicks; tick++) {
            game.a(1.0f);
            if (tick % 1800 == 0) t.append(' ').append(alive(n.k(0))).append('/').append(alive(n.k(1)));
        }
        System.out.println("PLAYED frame=" + engine.bx + " units=" + t);
        System.exit(0);
    }

    static void seedAll(long seed) throws Exception {
        Math.random();
        Field h = Class.forName("java.lang.Math$RandomNumberGeneratorHolder").getDeclaredField("randomNumberGenerator");
        h.setAccessible(true);
        ((Random) h.get(null)).setSeed(seed);
        for (Field f : com.corrodinggames.rts.gameFramework.f.class.getDeclaredFields())
            if (f.getType() == Random.class) {
                f.setAccessible(true);
                ((Random) f.get(null)).setSeed(seed);
            }
    }
    /** The old rule of this arena: the war is only over when not a single unit is left. Only to compare with old results. */
    private static final boolean WIPE = Boolean.getBoolean("rwbrain.wipe");
    /**
     * Who is still in the war? The game's own rule for a skirmish ("noConstructionOrTech", gameFramework.n.f): somebody with a
     * factory, a command center or a builder. Mines, turrets, submarines and planes do not count.
     */
    static int standing(n t) {
        int c = 0;
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u != null && !u.bV && u.bX == t && !u.cT() && (u.bJ() || u.ak())) c++;
        }
        return c;
    }
    static int alive(n t) {
        int c = 0;
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++)
            if (us[i] != null && !us[i].bV && !us[i].u() && us[i].bX == t) c++;
        return c;
    }
    static long hash(n a, n b) {
        long h = Double.doubleToLongBits(a.o) * 31 + Double.doubleToLongBits(b.o);
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++)
            if (us[i] != null) h = h * 1000003 + Float.floatToIntBits(us[i].eo) * 31L + Float.floatToIntBits(us[i].ep);
        return h ^ (h >>> 24) ^ (h >>> 48);
    }
}
