package rwbrain.brain;

import com.corrodinggames.rts.game.units.a.s;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.as;
import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/**
 * Decides what the money is spent on. There is no build order and no list of units here: it asks the game what can be bought
 * right now (every unit, building and upgrade, modded ones too), describes the situation and each choice by plain facts, and a
 * small network says how likely a good player would be to take each one now. It then draws from those odds, so equal situations
 * need not end in equal games. Something it cannot pay yet may be drawn too: then it saves up. -Drwbrain.buy.N = "random" or a
 * file of learned weights (bench/school.py).
 */
final class Buyer {
    /** Facts that only a temper may weigh; the net has never seen them: is it to be built behind the enemy? */
    static final int MORE = 3;
    /** Plain facts of a place where a turret or a factory could go. */
    static final int P = 11;
    static final int A = 41, S = Commander.NX + 8 + Guess.K;
    private static final class Option {
        /** For a mine across the water: who makes the ship. */
        y maker;
        String key;
        as type;
        y actor;
        s act;
        boolean place, front, far;
        float spare; // for one more factory: how many of its kind stand idle
        float goes;
        int pool = -1;
        int cost;
        float[] f;
        double p;
    }
    private World world;
    private float[][] field;
    private World.Mind mind;
    private DataOutputStream fields;
    private final Brain b;
    private final List<Commander.Net> nets = new ArrayList<Commander.Net>();
    private final double heat;
    private final Map<String, Integer> ban = new HashMap<String, Integer>();
    private String goal;
    private int goalAt, think, told;
    private DataOutputStream out;
    private Writer done;
    private int rows, goalRow;
    private final Map<String, Integer> bought = new LinkedHashMap<String, Integer>();

    private Buyer(Brain b, String mind) {
        this.b = b;
        heat = Double.parseDouble(System.getProperty("rwbrain.heat." + b.me.k, System.getProperty("rwbrain.heat", "1")));
        mania = System.getProperty("rwbrain.mania." + b.me.k, "");
        String w = System.getProperty("rwbrain.whim." + b.me.k, "");
        int parts = System.getProperty("rwbrain.cuts." + b.me.k, "240,600").split(",").length + 1;
        whim = whim(w, Math.max(A, Math.min(A + MORE, w.split(",").length / parts)));
        cuts = cuts(b.me.k, whim);
        places = whim(System.getProperty("rwbrain.site." + b.me.k, ""), P);
        world = new World(b);
        if (World.Mind.is(mind)) {
            try {
                this.mind = World.Mind.load(new File(mind));
            } catch (IOException x) {
                throw new IllegalStateException("cannot read mind " + mind, x);
            }
        } else if (!mind.equals("random"))
            try {
                BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(mind), "UTF-8"));
                int n = Integer.parseInt(r.readLine().trim());
                for (int k = 0; k < n; k++) nets.add(new Commander.Net(r));
                r.close();
            } catch (IOException x) {
                throw new IllegalStateException("cannot read buyer " + mind, x);
            }
    }
    static Buyer of(Brain b) {
        String m = System.getProperty("rwbrain.buy." + b.me.k, System.getProperty("rwbrain.buy", ""));
        return m.length() == 0 ? null : new Buyer(b, m);
    }

    /** Orders are carried out a moment later: until then the money is as good as spent and the factory as good as busy. */
    private final Map<Long, Integer> ordered = new HashMap<Long, Integer>();
    private final List<Site> sites = new ArrayList<Site>();
    private final List<double[]> pending = new ArrayList<double[]>();
    /** A building is only paid for when the builder gets there and starts: keep that money, and count it as bought only then. */
    private static final class Site {
        long who;
        float x, y;
        int cost, row;
        String key;
    }
    private void sites(int tick) {
        for (Iterator<Site> it = sites.iterator(); it.hasNext();) {
            Site s = it.next();
            boolean up = false;
            for (y u : b.eyes.buildings)
                if (Game.d2(u.eo, u.ep, s.x, s.y) < 30 * 30) {
                    up = true;
                    break;
                }
            float[] j = b.macro.job(s.who);
            if (up) {
                count(s.key);
                done(s.row, s.key, tick);
                it.remove();
            } else if (j == null || j[0] != s.x || j[1] != s.y) {
                for (y w : b.eyes.builders)
                    if (w.eh == s.who && Game.d2(w.eo, w.ep, s.x, s.y) < 60 * 60) broke++;
                it.remove();
            }
        }
    }
    /** Since when the big things she could not pay for have been on her mind. Told only when she really gets one. */
    private final Map<String, Integer> wanted = new HashMap<String, Integer>();
    private void want(Option o, int tick) {
        if (o.cost > cash(tick) + 1500 && !wanted.containsKey(o.key)) wanted.put(o.key, tick);
    }
    private void got(Option o, int tick) {
        Integer t = wanted.remove(o.key);
        if (t != null && tick - t > 60 * 15)
            b.story.tell(tick, "攒了 " + (tick - t) / 60 + " 秒，买下" + o.key + "（" + o.cost + "）");
    }
    private void count(String key) {
        Integer c = bought.get(key);
        bought.put(key, c == null ? 1 : c + 1);
    }
    private double cash(int tick) {
        double c = b.me.o;
        for (Iterator<double[]> it = pending.iterator(); it.hasNext();) {
            double[] p = it.next();
            if (tick >= p[1])
                it.remove();
            else
                c -= p[0];
        }
        if (b.g.keep > .5f)
            c -= owed();
        else
            for (Site s : sites) c -= s.cost;
        return c - fund;
    }
    /** What the mines will have made by the time the worker gets to that pool, if it may set out before the money is there. */
    private double early(Option o) {
        if (b.g.keep < .5f || b.g.ahead < .5f || o.pool < 0) return 0;
        float[] p = b.macro.pools.get(o.pool);
        return Math.max(5, b.eyes.income()) / 60 * Game.dist(o.actor.eo, o.actor.ep, p[0], p[1])
                / Math.max(.1f, Info.of(o.actor).speed);
    }
    /** Buildings begun, and how many failed with the worker already there, most likely for want of money. */
    private int begun, broke;
    String count() { return begun + " sites, " + broke + " given up on arrival"; }
    /**
     * What has to be put aside today so that every worker finds its money when it arrives: they come one after the other, and
     * the mines go on working in the meantime. Straight ahead at full speed: too early rather than too late.
     */
    private double owed() {
        double sum = 0, most = 0, perTick = Math.max(5, b.eyes.income()) / 60;
        List<double[]> due = new ArrayList<double[]>();
        for (Site s : sites) {
            double left = 0;
            for (y w : b.eyes.builders)
                if (w.eh == s.who) left = Game.dist(w.eo, w.ep, s.x, s.y) / Math.max(.1f, Info.of(w).speed);
            due.add(new double[] {left, s.cost});
        }
        Collections.sort(due, new Comparator<double[]>() {
            public int compare(double[] p, double[] q) { return Double.compare(p[0], q[0]); }
        });
        for (double[] d : due) most = Math.max(most, (sum += d[1]) - perTick * d[0]);
        return most;
    }
    // ---------- saving for something big without stopping everything else ----------
    private String big;
    private int bigCost, bigAt, bigSeen, bigRow;
    private double fund;
    /** Too dear for now, and nothing else is being saved for: from now on part of the income goes there. */
    private boolean later(Option o, int tick) {
        if (b.g.fund <= 0 || big != null || o.cost - cash(tick) < Math.max(5, b.eyes.income()) * 8) return false;
        big = o.key;
        bigCost = o.cost;
        bigAt = bigSeen = tick;
        bigRow = goalRow;
        fund = 0;
        b.story.tell(tick, "边打边攒：" + big + "（" + bigCost + "），每秒留出 " + Math.round(100 * b.g.fund) + "% 的收入");
        return true;
    }
    private void save(int tick, List<y> free) {
        if (big == null) return;
        double all = cash(tick) + fund;
        fund = Math.max(0, Math.min(all, Math.min(bigCost, fund + b.g.fund * b.eyes.income() * (tick - bigSeen) / 60)));
        bigSeen = tick;
        if (tick - bigAt > 60 * 300) {
            big = null;
            fund = 0;
            return;
        }
        if (fund < bigCost) return;
        String want = big;
        double had = fund;
        big = null;
        fund = 0;
        for (Option o : options(tick, free))
            if (o.key.equals(want)) {
                if (o.cost > cash(tick) || !buy(o, tick)) break;
                if (o.place && o.maker == null) {
                    float[] j = b.macro.job(o.actor.eh);
                    int row = goalRow;
                    goalRow = bigRow;
                    site(o, j[0], j[1]);
                    goalRow = row;
                    free.remove(o.actor);
                } else {
                    paid(o, tick);
                    count(o.key);
                    done(bigRow, o.key, tick);
                }
                b.story.tell(tick, "攒够了：" + want);
                return;
            }
        big = want; // nobody free to make it yet: keep the money ready
        fund = had;
    }
    private boolean idle(y u, int tick) {
        Integer t = ordered.get(u.eh);
        return (t == null || tick >= t) && idle(u);
    }
    void step(int tick, List<y> free) {
        sites(tick);
        save(tick, free);
        for (int n = 0; n < 5; n++) {
            if (goal == null && tick < think) return;
            List<Option> all = options(tick, free);
            if (all.isEmpty()) {
                goal = null;
                think = tick + 60;
                return;
            }
            Option o = null;
            if (goal != null && tick - goalAt < 60 * b.g.patience)
                for (Option c : all)
                    if (c.key.equals(goal)) o = c; // still saving for the same thing; think again now and then
            if (o == null && mind != null && !SYNC) { // in a real game it thinks beside the game, never in its way; what it wants
                                                      // is looked up again among what can be bought by then
                if (thinking == null) {
                    describe(all, tick);
                    final float[] x = see(tick);
                    final float[][] w = world.look(tick);
                    final List<Option> l = all;
                    final int t = tick;
                    thinking = POOL.submit(new java.util.concurrent.Callable<String>() {
                        public String call() { return choose(x, l, t, w).key; }
                    });
                    return;
                }
                if (!thinking.isDone()) return;
                String key;
                try {
                    key = thinking.get();
                } catch (Exception e) {
                    throw new IllegalStateException(e);
                } finally {
                    thinking = null;
                }
                for (Option c : all)
                    if (c.key.equals(key)) o = c;
                if (o == null) {
                    think = tick + 20;
                    goal = null;
                    return;
                }
                goal = key;
                goalAt = tick;
                want(o, tick);
                b.macro.goal = key;
            }
            if (o == null) {
                describe(all, tick);
                float[] x = see(tick);
                field = mind != null || Boolean.getBoolean("rwbrain.fields") ? world.look(tick) : null;
                o = choose(x, all, tick, field);
                row(tick, x, all, o, o.p);
                goalRow = rows - 1;
                goal = o.key;
                goalAt = tick;
                want(o, tick);
                b.macro.goal = o.key;
            }
            if (o.cost > cash(tick) + early(o)) {
                if (!later(o, tick)) return;
                goal = null;
                think = tick;
                continue;
            }
            boolean done = buy(o, tick),
                    looking = !done && o.type != null && Info.of(o.type).name.startsWith("seaFactory") && b.macro.searching();
            if (looking) return;
            if (done) keep();
            if (done && o.place && o.maker == null) {
                float[] j = b.macro.job(o.actor.eh);
                site(o, j[0], j[1]);
                free.remove(o.actor);
            } else if (done) {
                paid(o, tick);
                count(o.key);
                done(goalRow, o.key, tick);
            } else
                ban.put(o.key, tick + (int) (60 * b.g.ban));
            if (done) got(o, tick);
            goal = null;
            think = tick;
        }
        think = tick + 20;
    }
    void tell(int tick) {
        if (tick < told) return;
        told = tick + 60 * 60;
        if (bought.isEmpty()) return;
        StringBuilder t = new StringBuilder("这一分钟买了：");
        boolean first = true;
        for (Map.Entry<String, Integer> e : bought.entrySet()) {
            t.append(first ? "" : "，").append(e.getKey()).append(e.getValue() > 1 ? "×" + e.getValue() : "");
            first = false;
        }
        b.story.tell(tick, t.toString());
        bought.clear();
    }

    /**
     * Training only: a leaning towards one kind of purchase, "kind" or "kind:from:to" in seconds, several joined by "+". Makes
     * sparring partners with a one-track mind (or that change it halfway), and replays of the same game that differ in one thing
     * from a given moment.
     */
    private final String mania;
    /**
     * A temper for the whole game: how much each plain fact of a choice is liked, for the first 4 minutes, until 10, and after.
     * Random numbers without names or meaning; they make her try one coherent idea per game instead of trembling at every single
     * purchase (bench/whims.py). -Drwbrain.whim.N = 3 x A numbers. With other -Drwbrain.cuts.N (seconds) there can be any number
     * of parts: a change of plan in the middle of a game.
     */
    private final float[][] whim;
    private final int[] cuts;
    static float[][] whim(String s, int n) {
        if (s.isEmpty()) return null;
        String[] v = s.split(",");
        if (v.length % n != 0) throw new IllegalArgumentException("a whim needs parts of " + n + " numbers, not " + v.length);
        float[][] r = new float[v.length / n][n];
        for (int k = 0; k < v.length; k++) r[k / n][k % n] = Float.parseFloat(v[k]);
        return r;
    }
    /** The ticks at which a temper moves on to its next part. */
    static int[] cuts(int team, float[][] whim) {
        String[] p = System.getProperty("rwbrain.cuts." + team, "240,600").split(",");
        if (whim != null && whim.length != p.length + 1)
            throw new IllegalArgumentException(whim.length + " parts of a whim, but " + p.length + " cuts");
        int[] r = new int[p.length];
        for (int k = 0; k < r.length; k++) r[k] = 60 * Integer.parseInt(p[k]);
        return r;
    }
    static float likes(float[][] whim, int[] cuts, float[] f, int tick) {
        int at = 0;
        while (at < cuts.length && tick >= cuts[at]) at++;
        float[] w = whim[at];
        float q = 0;
        for (int k = 0; k < w.length; k++) q += w[k] * f[k];
        return q;
    }
    private String[][] leanings;
    private float loves(Option o, int tick) {
        if (b.coach != null) {
            float w = 0;
            for (String[] l : b.coach.buy)
                if (l[0].startsWith("=") ? Info.of(o.type != null ? o.type : o.actor.r()).name.startsWith(l[0].substring(1))
                                         : loves(o, l[0]))
                    w += Float.parseFloat(l[1]);
            return w;
        }
        if (leanings == null) {
            String[] p = mania.split("\\+");
            leanings = new String[p.length][];
            for (int k = 0; k < p.length; k++) leanings[k] = p[k].split(":");
        }
        for (String[] l : leanings)
            if ((l.length < 3 || tick >= 60 * Integer.parseInt(l[1]) && tick < 60 * Integer.parseInt(l[2])) && loves(o, l[0]))
                return l.length > 3 ? Float.parseFloat(l[3]) : 3;
        return 0;
    }
    private static boolean loves(Option o, String mania) {
        Info i = Info.of(o.type != null ? o.type : o.actor.r());
        if (mania.equals("aa")) return i.air && (i.combat || i.turret);
        if (mania.equals("heavy")) return i.combat && !i.flies && !i.naval && i.cost > 450;
        if (mania.equals("eco")) return i.extractor || i.builder;
        return mania.equals("air")      ? i.flies && i.combat || i.name.startsWith("airFactory")
                : mania.equals("sea")   ? i.naval && i.combat || i.name.startsWith("seaFactory")
                : mania.equals("wall")  ? i.turret
                : mania.equals("hover") ? i.hover && i.combat
                : mania.equals("guns")  ? i.range > 250 && i.combat
                                        : mania.equals("swarm") && i.combat && !i.flies && i.cost <= 450;
    }
    static final boolean SYNC = Boolean.getBoolean("rwbrain.sync") && !Boolean.getBoolean("rwbrain.async");
    static final java.util.concurrent.ExecutorService POOL =
            java.util.concurrent.Executors.newSingleThreadExecutor(new java.util.concurrent.ThreadFactory() {
                public Thread newThread(Runnable r) {
                    Thread t = new Thread(r, "rw-brain thinking");
                    t.setDaemon(true);
                    t.setPriority(Thread.MIN_PRIORITY);
                    return t;
                }
            });
    private java.util.concurrent.Future<String> thinking;
    private Option choose(float[] x, List<Option> all, int tick, float[][] field) {
        double top = -1e9, sum = 0;
        double[] says = null;
        if (mind != null) {
            List<float[]> f = new ArrayList<float[]>();
            for (Option o : all) f.add(o.f);
            long t0 = System.nanoTime();
            says = mind.run(field, x, f);
            spent += System.nanoTime() - t0;
            thoughts++;
        }
        int at = 0;
        for (Option o : all) {
            double q = 0;
            if (says != null)
                q = says[at++];
            else
                for (Commander.Net n : nets) {
                    int s = n.mean.length == 74 ? 36 : S;
                    q += n.run(join(Arrays.copyOf(x, s), Arrays.copyOf(o.f, n.mean.length - s)), NONE) / nets.size();
                }
            o.p = q / (b.g.heat > 0 ? b.g.heat : heat);
            if (mania.length() > 0 || b.coach != null) o.p += loves(o, tick);
            float[][] way = b.plain() ? null : b.plan != null ? b.plan.buy() : whim;
            if (way != null) {
                float[] f = o.f;
                if (way[0].length > A) {
                    f = Arrays.copyOf(f, way[0].length);
                    f[A] = o.far ? 1 : 0;
                    if (f.length > A + 1) f[A + 1] = o.spare;
                    if (f.length > A + 2) f[A + 2] = o.goes;
                }
                o.p += likes(way, b.plan != null ? b.plan.cuts : cuts, f, tick);
            }
            top = Math.max(top, o.p);
        }
        for (Option o : all) sum += o.p = Math.exp(o.p - top);
        double r = Math.random() * sum;
        Option pick = all.get(all.size() - 1);
        for (Option o : all)
            if ((r -= o.p) <= 0) {
                pick = o;
                break;
            }
        pick.p /= sum;
        return pick;
    }
    private long spent;
    private int thoughts;
    String pace() { return thoughts == 0 ? "" : String.format("%.2f ms x %d", spent / 1e6 / thoughts, thoughts); }
    private void site(Option o, float x, float y) {
        Site s = new Site();
        s.who = o.actor.eh;
        s.x = x;
        s.y = y;
        s.cost = o.cost;
        s.key = o.key;
        s.row = goalRow;
        sites.add(s);
        begun++;
    }
    private void paid(Option o, int tick) {
        ordered.put((o.maker != null ? o.maker : o.actor).eh, tick + 60);
        pending.add(new double[] {o.cost, tick + 30});
    }
    /** The situation: what the commander sees, and what matters for the next purchase. */
    private float[] see(int tick) {
        Eyes e = b.eyes;
        float aa = 0, far = 0, efar = 0, eaa = 0, made = 0;
        int idle = 0;
        for (List<y> l : Arrays.asList(e.army, e.ships, e.turrets, e.air))
            for (y u : l) {
                Info i = Info.of(u);
                if (i.air) aa += i.cost;
                if (i.range > 250) far += i.cost;
            }
        for (Eyes.Seen q : e.memory.values()) {
            if (q.info.range > 250) efar += q.power;
            if (q.info.air && (q.info.combat || q.info.turret)) eaa += q.power;
        }
        for (y f : e.factories) {
            if (idle(f, tick)) idle++;
            for (Object j : ((com.corrodinggames.rts.game.units.d.l) f).dx()) {
                as t = ((com.corrodinggames.rts.game.units.d.j) j).g;
                if (t != null) made += t.c();
            }
        }
        return join(join(state(tick),
                            new float[] {e.income() / 100, lg(aa), lg(far), lg(efar), lg(eaa), lg(made), idle, lg(cash(tick))}),
                b.guess.now);
    }
    /**
     * What the commander sees. The free pools across the water are worked out every two seconds, but nobody ever told the buyer.
     */
    private float[] state(int tick) {
        float[] x = b.commander.look(tick);
        if (b.g.seas > .5f) x[OPEN] += b.macro.sea.size();
        return x;
    }
    private static final int OPEN = 24;
    private static final float[] NONE = new float[0];
    private static float[] join(float[] p, float[] q) {
        float[] r = Arrays.copyOf(p, p.length + q.length);
        System.arraycopy(q, 0, r, p.length, q.length);
        return r;
    }

    // ---------- what can be bought ----------
    private List<Option> options(int tick, List<y> free) {
        Map<String, Option> r = new LinkedHashMap<String, Option>();
        Eyes e = b.eyes;
        float income = Math.max(5, e.income());
        int idle = 0;
        for (y f : e.buildings)
            if (f.bT() && idle(f, tick)) idle++;
        List<y> who = new ArrayList<y>(e.buildings);
        if (b.g.forward > .5f)
            Collections.sort(who, new Comparator<y>() {
                public int compare(y p, y q) {
                    return Float.compare(Game.d2(p.eo, p.ep, b.enemyX, b.enemyY), Game.d2(q.eo, q.ep, b.enemyX, b.enemyY));
                }
            });
        who.addAll(free);
        if (b.g.over > .5f) across(r, tick, income);
        for (y u : who) {
            if (!u.bT()) continue;
            boolean worker = !Info.of(u).building;
            List acts = u.N();
            if (acts == null) continue;
            for (Object q : acts) {
                s c = (s) q;
                as t = c.i();
                int cost = c.c();
                if (cost <= 0 || cost > cash(tick) + income * b.g.reach)
                    continue; // what two minutes of income cannot pay is not a choice yet
                boolean place = worker && t != null && t.j();
                if (worker && !place) continue;
                if (!place && !idle(u, tick)) continue;
                String name = t != null ? t.i() : Info.of(u).name + "+";
                if (!place && t != null && t.j()) name = "升" + name;
                if (!place && r.containsKey(name) || !allowed(c, u)) continue;
                if (place && Info.of(t).extractor) {
                    pools(r, u, t, c, cost, tick);
                    continue;
                }
                if (place && r.containsKey(name)) continue;
                add(r, name, t, u, c, cost, place, false, -1, tick);
                if (place && !Info.of(t).name.startsWith("seaFactory") && e.home != null)
                    add(r, name + "·前线", t, u, c, cost, true, true, -1, tick);
                if (place && b.g.hidden > .5f && (Info.of(t).turret || Info.of(t).factory || name.startsWith("mechFactory"))
                        && !name.startsWith("seaFactory") && behind(u, tick) != null) {
                    add(r, name + "·敌后", t, u, c, cost, true, true, -1, tick);
                    if (r.containsKey(name + "·敌后")) r.get(name + "·敌后").far = true;
                }
            }
        }
        List<Option> l = new ArrayList<Option>(r.values());
        lastIncome = income;
        lastIdle = idle;
        lastFree = free.size();
        return l;
    }
    private float[] den;
    private int denAt = -9999;
    /**
     * The resource pool closest to the enemy's base that is not in sight of anything we know of, and that a builder can walk to.
     */
    private float[] behind(y w, int tick) {
        if (tick - denAt < 600) return den;
        denAt = tick;
        den = null;
        y h = b.eyes.home;
        if (h == null) return null;
        float gap = Game.dist(h.eo, h.ep, b.enemyX, b.enemyY), best = Float.MAX_VALUE;
        for (float[] p : b.macro.pools) {
            float d = Game.dist(p[0], p[1], b.enemyX, b.enemyY);
            if (d < 450 || d > gap * .6f || d >= best || b.eyes.danger(p[0], p[1], 450, tick) > 0
                    || !Game.reach(b.me, w.eo, w.ep, p[0], p[1], w.h()))
                continue;
            boolean seen = false;
            for (Eyes.Seen s : b.eyes.memory.values())
                if (s.info.building && Game.d2(s.x, s.y, p[0], p[1]) < 380 * 380) {
                    seen = true;
                    break;
                }
            if (seen) continue;
            best = d;
            den = p;
        }
        return den;
    }
    /** Only needed when a choice is really made, not while saving for one. */
    private float lastIncome;
    private int lastIdle, lastFree;
    private void describe(List<Option> l, int tick) {
        for (Option o : l) facts(o, tick, lastIncome, lastIdle, lastFree);
    }
    private static boolean idle(y u) {
        return !(u instanceof com.corrodinggames.rts.game.units.d.l) || ((com.corrodinggames.rts.game.units.d.l) u).dy();
    }
    private static boolean allowed(s c, y u) { return !c.m(u) && c.b(u); }
    private void add(
            Map<String, Option> r, String key, as t, y u, s c, int cost, boolean place, boolean front, int pool, int tick) {
        Integer w = ban.get(key);
        if (w != null && tick < w || key.equals(big)) return;
        Option o = new Option();
        o.key = key;
        o.type = t;
        o.actor = u;
        o.act = c;
        o.cost = cost;
        o.place = place;
        o.front = front;
        o.pool = pool;
        r.put(key, o);
    }
    /** Two mines to pick from: the closest one, and the one furthest towards the enemy. */
    private void pools(Map<String, Option> r, y w, as t, s c, int cost, int tick) {
        int near = -1, far = -1;
        float nd = Float.MAX_VALUE, fd = Float.MAX_VALUE;
        for (int i = 0; i < b.macro.pools.size(); i++) {
            float[] p = b.macro.pools.get(i);
            if (!b.macro.open(i, tick) || b.ferry.target(i) || !Game.reach(b.me, w.eo, w.ep, p[0], p[1], w.h())) continue;
            float d = Game.dist(p[0], p[1], w.eo, w.ep), g = Game.dist(p[0], p[1], b.enemyX, b.enemyY);
            if (d < nd) {
                nd = d;
                near = i;
            }
            if (g < fd) {
                fd = g;
                far = i;
            }
        }
        Option had = r.get(t.i());
        if (near >= 0
                && (had == null
                        || had.pool >= 0
                                && nd < Game.dist(b.macro.pools.get(had.pool)[0], b.macro.pools.get(had.pool)[1], had.actor.eo,
                                           had.actor.ep)))
            add(r, t.i(), t, w, c, cost, true, false, near, tick);
        if (far >= 0 && far != near && !r.containsKey(t.i() + "·前线"))
            add(r, t.i() + "·前线", t, w, c, cost, true, true, far, tick);
    }

    // ---------- learning by watching (training only) ----------
    /**
     * Follows the hand-written rules at work: before each order, what else could have been bought? Every such moment becomes one
     * example "in this situation, out of these, a good player went for that".
     */
    static Buyer watcher(Brain b) {
        if (!Boolean.getBoolean("rwbrain.rows") || System.getProperty("rwbrain.log") == null) return null;
        return Game.tap[b.me.k] = new Buyer(b, "random");
    }
    private static final class Moment {
        int tick;
        float[] x;
        List<Option> all;
    }
    private final List<Moment> moments = new ArrayList<Moment>();
    private int missed, taken;
    private Moment moment(int tick) {
        Moment m = new Moment();
        m.tick = tick;
        m.x = see(tick);
        m.all = options(tick, b.macro.unemployed());
        describe(m.all, tick);
        return m;
    }
    /** Same rhythm as our own thinking: right after a purchase, and again every 12 seconds while saving. */
    void before(int tick) {
        if (moments.isEmpty()) moments.add(moment(tick));
    }
    void watch(int tick) {
        sites(tick);
        if (moments.isEmpty() || tick - moments.get(moments.size() - 1).tick >= 60 * 12) moments.add(moment(tick));
        if (moments.size() > 10) moments.remove(0);
    }
    void saw(y u, as t, boolean place, float x, float y, int tick) {
        String key = t != null ? t.i() : Info.of(u).name + "+";
        if (!place && t != null && t.j()) key = "升" + key;
        boolean any = false;
        Option got = null;
        for (int n = 0; n < 2 && !any; n++) {
            if (n == 1) {
                moments.clear();
                moments.add(moment(tick));
            } // it only became possible just now
            for (Moment m : moments) {
                Option o = find(m.all, key, place, x, y);
                if (o != null) {
                    row(m.tick, m.x, m.all, o, -1);
                    got = o;
                    any = true;
                }
            }
        }
        moments.clear();
        taken++;
        if (got == null) {
            missed++;
            System.out.println("WATCH missed " + key + " " + missed + "/" + taken);
            return;
        }
        Option o = new Option();
        o.key = got.key;
        o.actor = u;
        o.cost = got.cost;
        if (place)
            site(o, x, y);
        else
            paid(o, tick);
    }
    private Option find(List<Option> all, String key, boolean place, float x, float y) {
        Option near = null, far = null;
        for (Option o : all)
            if (o.key.equals(key))
                near = o;
            else if (o.key.equals(key + "·前线"))
                far = o;
        if (!place || far == null || near == null) return near != null ? near : place ? far : null;
        if (near.pool >= 0) {
            float[] p = b.macro.pools.get(near.pool), q = b.macro.pools.get(far.pool);
            return Game.d2(p[0], p[1], x, y) <= Game.d2(q[0], q[1], x, y) ? near : far;
        }
        float[] f = front();
        y h = b.eyes.home;
        return f != null && h != null && Game.dist(f[0], f[1], x, y) < 300 && Game.dist(h.eo, h.ep, x, y) > 450 ? far : near;
    }

    /** Can this kind of unit get to the enemy's home at all? 1 yes, -1 no, 0 for what is not meant to go there. */
    private float goes(Info i, int tick) {
        if (i.building || !i.combat || !i.ground) return 0; // fighters are for the sky at home
        if (i.flies) return 1;
        if (tick >= lookedAt + 600) {
            lookedAt = tick;
            arrives.clear();
        }
        Boolean r = arrives.get(i.move);
        if (r == null) arrives.put(i.move, r = i.naval ? sails(i.move) : arrives(i.move));
        return r ? 1 : -1;
    }
    private final Map<com.corrodinggames.rts.game.units.ao, Boolean> arrives =
            new HashMap<com.corrodinggames.rts.game.units.ao, Boolean>();
    private int lookedAt = -9999;
    private boolean arrives(com.corrodinggames.rts.game.units.ao how) {
        y h = b.eyes.home;
        return h != null && b.enemyKnown && Game.reach(b.me, h.eo, h.ep, b.enemyX, b.enemyY, how);
    }
    /** Ships: is there water close to the enemy's home that can be reached from water close to ours? */
    private boolean sails(com.corrodinggames.rts.game.units.ao how) {
        y h = b.eyes.home;
        if (h == null || !b.enemyKnown) return false;
        for (int r = 150; r <= 750; r += 200)
            for (int k = 0; k < 12; k++) {
                float x = h.eo + (float) Math.cos(k * Math.PI / 6) * r, y = h.ep + (float) Math.sin(k * Math.PI / 6) * r;
                if (!b.me.a(x, y, x, y, how)) continue;
                for (int q = 100; q <= 400; q += 100)
                    for (int j = 0; j < 12; j++)
                        if (b.me.a(x, y, b.enemyX + (float) Math.cos(j * Math.PI / 6) * q,
                                    b.enemyY + (float) Math.sin(j * Math.PI / 6) * q, how))
                            return true;
            }
        return false;
    }

    // ---------- the plain facts about a choice ----------
    private static float lg(double v) { return (float) (Math.log(1 + Math.max(0, v) / 500)); }
    private void facts(Option o, int tick, float income, int idle, int workers) {
        Eyes e = b.eyes;
        float[] f = new float[A];
        Info i = Info.of(o.type != null ? o.type : o.actor.r());
        String n = i.name;
        boolean up = !o.place && (o.type == null || i.building);
        if (b.plan != null || whim != null && whim[0].length > A + 2) o.goes = goes(i, tick);
        if (o.place && n.contains("Factory") && (b.plan != null || whim != null && whim[0].length > A + 1)) {
            int kin = 0;
            for (y u : e.buildings)
                if (Info.of(u).name.startsWith(n)) {
                    kin++;
                    if (idle(u, tick)) o.spare++;
                }
            o.spare /= Math.max(1, kin);
        }
        int k = 0;
        f[k++] = !up && !o.place ? 1 : 0;
        f[k++] = o.place && !o.front ? 1 : 0;
        f[k++] = o.place && o.front ? 1 : 0;
        f[k++] = up ? 1 : 0;
        f[k++] = lg(o.cost);
        f[k++] = Math.min(3, o.cost / (float) (Math.max(0, cash(tick)) + 1));
        f[k++] = Math.min(2, (float) Math.max(0, o.cost - cash(tick)) / income / 60);
        f[k++] = i.extractor ? 1 : 0;
        f[k++] = n.startsWith("fabricator") ? 1 : 0;
        f[k++] = n.startsWith("landFactory") ? 1 : 0;
        f[k++] = n.startsWith("airFactory") ? 1 : 0;
        f[k++] = n.startsWith("seaFactory") ? 1 : 0;
        f[k++] = n.startsWith("mechFactory") ? 1 : 0;
        f[k++] = n.startsWith("experimental") && i.building ? 1 : 0;
        f[k++] = i.turret && i.ground ? 1 : 0;
        f[k++] = i.turret && i.air ? 1 : 0;
        f[k++] = i.building && !i.extractor && !i.turret && !n.contains("Factory") && !n.startsWith("fabricator") ? 1 : 0;
        f[k++] = i.builder ? 1 : 0;
        f[k++] = i.scout ? 1 : 0;
        f[k++] = !i.building && !i.attacks && !i.builder && !i.scout ? 1 : 0;
        f[k++] = i.flies ? 1 : 0;
        f[k++] = i.naval ? 1 : 0;
        f[k++] = i.hover ? 1 : 0;
        f[k++] = i.combat && i.ground ? 1 : 0;
        f[k++] = i.combat && i.air ? 1 : 0;
        f[k++] = i.range / 200;
        f[k++] = i.speed;
        f[k++] = i.hp / Math.max(100, i.cost);
        f[k++] = n.contains("T3") ? 1 : n.contains("T2") ? 0.5f : 0;
        int same = 0;
        float kind = 0, all = 1;
        for (List<y> l : Arrays.asList(e.army, e.air, e.ships, e.buildings, e.builders, e.scouts, e.ferries))
            for (y u : l) {
                Info x = Info.of(u);
                if (x.name.equals(n)) same++;
                if (x.combat) {
                    all += x.cost;
                    if (i.combat && x.flies == i.flies && x.naval == i.naval && x.air == i.air
                            && (x.range > 250) == (i.range > 250))
                        kind += x.cost;
                }
            }
        if (o.type != null)
            for (y u : e.factories) same += ((com.corrodinggames.rts.game.units.d.l) u).h(o.type); // already on order
        f[k++] = (float) Math.log(1 + same);
        f[k++] = kind / all;
        float[] p = o.pool >= 0 ? b.macro.pools.get(o.pool) : null;
        f[k++] = p == null ? 0 : Game.dist(p[0], p[1], o.actor.eo, o.actor.ep) / 1000;
        f[k++] = p == null ? 0 : lg(e.danger(p[0], p[1], 400, tick));
        f[k++] = p == null || e.home == null
                ? 0
                : Game.dist(p[0], p[1], b.enemyX, b.enemyY) / Math.max(300, Game.dist(e.home.eo, e.home.ep, b.enemyX, b.enemyY));
        f[k++] = idle;
        f[k++] = workers;
        f[k++] = income / 100;
        f[k++] = e.unfinished;
        for (float v : b.match.of(i, tick)) f[k++] = v;
        o.f = f;
    }

    // ---------- hands ----------
    private boolean buy(Option o, int tick) {
        if (o.maker != null) return Game.run(b.me, o.maker, o.act);
        if (!o.place) return Game.run(b.me, o.actor, o.act);
        if (o.pool >= 0) {
            Game.early = o.cost > cash(tick) && early(o) > 0;
            boolean done = b.macro.mine(o.actor, o.type, o.pool, tick);
            Game.early = false;
            return done;
        }
        float[] near = b.g.hire > .5f && !o.far ? hire(o) : null;
        if (Info.of(o.type).name.startsWith("seaFactory")) return b.macro.placeSea(o.actor, tick);
        if (near != null) return b.macro.placeNear(o.actor, o.type, tick, near[0], near[1], 50, b.g.frontFar);
        if (o.far) return den != null && b.macro.placeNear(o.actor, o.type, tick, den[0], den[1], 60, 260);
        float[] c = o.front ? place(o.actor, front(), tick) : null;
        y h = b.eyes.home;
        if (c == null) c = h == null ? new float[] {o.actor.eo, o.actor.ep} : new float[] {h.eo, h.ep};
        return b.macro.placeNear(o.actor, o.type, tick, c[0], c[1], o.front ? 50 : 100, o.front ? b.g.frontFar : b.g.homeFar);
    }
    /** Hands the work to the closest idle worker who can walk there. Nobody can? Then it goes up where this one stands. */
    private float[] hire(Option o) {
        y h = b.eyes.home, best = null;
        float[] c = o.front ? front() : null;
        if (c == null) {
            if (h == null) return null;
            c = new float[] {h.eo, h.ep};
        }
        if (Game.reach(b.me, c[0], c[1], o.actor.eo, o.actor.ep, o.actor.h())) return null;
        float d = Float.MAX_VALUE;
        for (y w : b.macro.unemployed()) {
            float q = Game.d2(w.eo, w.ep, c[0], c[1]);
            if (q >= d || !w.bT() || !Game.reach(b.me, c[0], c[1], w.eo, w.ep, w.h()) || offer(w, o.type) == null) continue;
            d = q;
            best = w;
        }
        if (best != null) {
            o.actor = best;
            return null;
        }
        for (y x : b.eyes.buildings) {
            float q = Game.d2(x.eo, x.ep, o.actor.eo, o.actor.ep);
            if (q >= d || !Game.reach(b.me, x.eo, x.ep, o.actor.eo, o.actor.ep, o.actor.h())) continue;
            d = q;
            best = x;
        }
        return best == null ? null : new float[] {best.eo, best.ep};
    }
    private static s offer(y u, as t) {
        if (u.N() != null)
            for (Object q : u.N())
                if (((s) q).i() == t && allowed((s) q, u)) return (s) q;
        return null;
    }
    /**
     * A mine on another island. Whoever wants it needs a ship first, so both are one decision with one price; Ferry does the
     * rest. Not on offer while a ship is waiting or on order: that one goes by itself.
     */
    private void across(Map<String, Option> r, int tick, float income) {
        if (b.macro.sea.isEmpty() || b.eyes.home == null) return;
        for (y f : b.eyes.ferries)
            if (!b.ferry.trips.containsKey(f.eh)) return;
        as ship = Macro.t("hovercraft"), mine = null;
        y maker = null;
        s make = null;
        for (y f : b.eyes.factories) {
            if (((com.corrodinggames.rts.game.units.d.l) f).h(ship) > 0) return;
            if (maker != null || !f.bT() || !idle(f, tick) || (make = offer(f, ship)) == null) continue;
            maker = f;
        }
        if (maker == null) return;
        make = offer(maker, ship);
        y who = b.ferry.passenger(maker.eo, maker.ep, null, tick);
        if (who == null || who.N() == null) return;
        int cost = 0;
        for (Object q : who.N()) {
            as t = ((s) q).i();
            if (t == null || !Info.of(t).extractor || !allowed((s) q, who)) continue;
            mine = t;
            cost = ((s) q).c();
        }
        if (mine == null || cost + make.c() > cash(tick) + income * b.g.reach) return;
        Ferry.Trip t = b.ferry.find(maker.eo, maker.ep, who.eo, who.ep, tick);
        String key = mine.i() + "·过海";
        if (t == null) return;
        add(r, key, mine, who, make, cost + make.c(), true, false, t.pool, tick);
        if (r.containsKey(key)) r.get(key).maker = maker;
    }
    /**
     * Where to put what is meant for the front: next to our building closest to the enemy, or, with -Drwbrain.site.N = P or 3 x P
     * numbers, next to any mine of ours or wherever a squad is going. How much each plain fact of the place counts is learned.
     */
    private final float[][] places;
    private static final int[] NEVER = {};
    private float[] place(y w, float[] old, int tick) {
        float[][] way = b.plan != null ? b.plan.site() : places;
        Eyes e = b.eyes;
        y h = e.home;
        if (way == null || h == null) return old;
        List<float[]> at = new ArrayList<float[]>(), ok = new ArrayList<float[]>();
        if (old != null) at.add(new float[] {old[0], old[1], 0});
        for (y m : e.extractors) at.add(new float[] {m.eo, m.ep, 0});
        if (b.general != null) b.general.spots(at);
        float span = Math.max(300, Game.dist(h.eo, h.ep, b.enemyX, b.enemyY)), dx = (b.enemyX - h.eo) / span,
              dy = (b.enemyY - h.ep) / span, top = -1e9f;
        List<Float> q = new ArrayList<Float>();
        for (float[] p : at) {
            if (!Game.reach(b.me, w.eo, w.ep, p[0], p[1], w.h())) continue;
            float px = p[0] - h.eo, py = p[1] - h.ep, guns = 0, rich = 0, theirs = 0;
            for (y t : e.turrets)
                if (Game.d2(t.eo, t.ep, p[0], p[1]) < 300 * 300) guns += Info.power(t);
            for (y t : e.buildings)
                if (Game.d2(t.eo, t.ep, p[0], p[1]) < 300 * 300) rich += Info.of(t).cost;
            for (Eyes.Seen s : e.memory.values())
                if (s.info.extractor && Game.d2(s.x, s.y, p[0], p[1]) < 400 * 400) theirs++;
            float[] f = {(px * dx + py * dy) / span, (py * dx - px * dy) / span, Game.dist(w.eo, w.ep, p[0], p[1]) / 1000,
                    lg(e.danger(p[0], p[1], 420, tick)), lg(e.ownPower(p[0], p[1], 420)), lg(guns), lg(rich), p[2], theirs,
                    lg(e.lostNear(p[0], p[1], 400, tick)), p == at.get(0) && old != null ? 1 : 0};
            float v = likes(way, way.length == 1 ? NEVER : b.plan != null ? b.plan.cuts : cuts, f, tick);
            ok.add(p);
            q.add(v);
            top = Math.max(top, v);
        }
        if (ok.isEmpty()) return old;
        double sum = 0;
        for (float v : q) sum += Math.exp(v - top);
        double r = Math.random() * sum;
        for (int k = 0; k < ok.size(); k++)
            if ((r -= Math.exp(q.get(k) - top)) <= 0) return ok.get(k);
        return ok.get(ok.size() - 1);
    }
    /** Our building closest to the enemy. */
    private float[] front() {
        y r = null;
        float d = Float.MAX_VALUE;
        for (y x : b.eyes.buildings) {
            float q = Game.d2(x.eo, x.ep, b.enemyX, b.enemyY);
            if (q < d) {
                d = q;
                r = x;
            }
        }
        return r == null ? null : new float[] {r.eo, r.ep};
    }

    /**
     * One decision: second, number of choices, the one taken, its odds; then the situation and every choice, all in hundredths.
     */
    private void row(int tick, float[] x, List<Option> all, Option took, double p) {
        if (BOUGHT && p >= 0)
            held = new Held(tick, x, all, took, p, field);
        else
            write(tick, x, all, took, p, field);
    }
    /**
     * -Drwbrain.bought=true: only decisions that became a purchase are written down. While saving up she may change her mind five
     * times a second, thousands of times a game; those thoughts did nothing, and there is nothing to learn from them.
     */
    private static final boolean BOUGHT = Boolean.getBoolean("rwbrain.bought");
    private Held held;
    private static final class Held {
        final int tick;
        final float[] x;
        final List<Option> all;
        final Option took;
        final double p;
        final float[][] field;
        Held(int tick, float[] x, List<Option> all, Option took, double p, float[][] field) {
            this.tick = tick;
            this.x = x;
            this.all = all;
            this.took = took;
            this.p = p;
            this.field = field;
        }
    }
    private void keep() {
        if (held != null) write(held.tick, held.x, held.all, held.took, held.p, held.field);
        held = null;
    }
    private void write(int tick, float[] x, List<Option> all, Option took, double p, float[][] field) {
        String dir = System.getProperty("rwbrain.log");
        if (dir == null || !Boolean.getBoolean("rwbrain.rows")) return;
        try {
            if (out == null) {
                new File(dir).mkdirs();
                out = new DataOutputStream(
                        new BufferedOutputStream(new FileOutputStream(new File(dir, "team" + b.me.k + ".buys"))));
            }
            out.writeShort(tick / 60);
            out.writeShort(all.size());
            out.writeShort(all.indexOf(took));
            out.writeShort((int) Math.round(p * 30000));
            for (float v : x) hundredth(v);
            for (Option o : all)
                for (float v : o.f) hundredth(v);
            out.flush();
            rows++;
            if (field != null && p >= 0) {
                if (fields == null) {
                    fields = new DataOutputStream(new java.util.zip.DeflaterOutputStream(
                            new FileOutputStream(new File(dir, "team" + b.me.k + ".fields")), new java.util.zip.Deflater(4),
                            1 << 15));
                    final DataOutputStream q = fields;
                    Runtime.getRuntime().addShutdownHook(new Thread() {
                        public void run() {
                            try {
                                q.close();
                            } catch (IOException e) {}
                            if (mind != null) System.out.println("MIND " + Buyer.this.b.me.k + " " + pace() + ", " + count());
                        }
                    });
                }
                World.write(fields, field);
            }
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }
    /** Which of those decisions really became a purchase. */
    private void done(int row, String key, int tick) {
        if (out == null || moments.size() > 0) return;
        try {
            if (done == null)
                done = new OutputStreamWriter(
                        new FileOutputStream(new File(System.getProperty("rwbrain.log"), "team" + b.me.k + ".done.csv")),
                        "UTF-8");
            done.write(row + "," + key + "," + tick / 60 + "\n");
            done.flush();
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
    }
    private void hundredth(float v) throws IOException { out.writeShort(Math.max(-32000, Math.min(32000, Math.round(v * 100)))); }
}
