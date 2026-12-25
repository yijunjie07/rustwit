package rwbrain.brain;

import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.lang.reflect.Field;
import java.util.*;

/**
 * Turns the knobs of Genes while the game runs. Nothing here says which setting is good when: that is learned from self-play
 * (bench/learn.py). -Drwbrain.mind.N = "random", "fixed" (never changes, only keeps records) or a file of learned weights;
 * without it the fixed plan is played.
 */
final class Commander {
    /** Every knob it may turn, with its range. */
    private static final String[] KNOB = ("workersEarly 2 4,workersMax 3 8,expandFirst 0 600,factoryAt 1 4,factory2At 3 "
            + "8,factoryMoney 1200 3500,factoryMax 3 9,airEvery 1 4,"
            + "upgradeAt 2 9,mineUpgrade 2 9,factoryUpgrade 3 10,t3Power 2500 12000,t3Ratio 0.8 1.8,saveShare 0.1 1,saveArmy 500 "
            + "3000,heavy 4 12,light 2 11,hover 2 10,artillery 2 9,artilleryShare 0.1 0.6,artilleryAt 1000 5000,"
            + "firstWave 800 8000,waveStep 100 1500,waveRatio 0.8 1.8,retreat 1 1.9,guard 0.5 1.2,join 800 3000,wing 1200 "
            + "4800,wingRisk 0.25 0.8,raid 0 0.4,raidSize 2 7,feint 0 1,proxy 0 4,swap 0 1.5,bait 0 1")
                                                 .split(",");
    private static final int K = KNOB.length;
    private static final Field[] F = new Field[K];
    private static final float[] LO = new float[K], HI = new float[K];
    static {
        try {
            for (int i = 0; i < K; i++) {
                String[] p = KNOB[i].split(" ");
                F[i] = Genes.class.getDeclaredField(p[0]);
                LO[i] = Float.parseFloat(p[1]);
                HI[i] = Float.parseFloat(p[2]);
            }
        } catch (NoSuchFieldException x) {
            throw new IllegalStateException(x);
        }
    }
    /** A few human ideas to start the search from; it is free to leave them. */
    private static final String[] IDEAS = {"workersEarly=4,workersMax=8,expandFirst=600,upgradeAt=8,firstWave=5000",
            "upgradeAt=2,mineUpgrade=9,t3Power=2500,t3Ratio=0.8,saveShare=1",
            "upgradeAt=9,saveShare=0.1,factoryMax=9,factoryMoney=1200,factory2At=3",
            "airEvery=1,wing=1800,wingRisk=0.6,factoryMax=8,factoryMoney=1500",
            "firstWave=800,waveStep=100,waveRatio=0.9,guard=1.1,retreat=1.8", "firstWave=8000,waveRatio=1.8,retreat=1",
            "raid=0.3,raidSize=4,light=8", "proxy=0.2", "swap=0.8", "bait=0.3",
            "factoryAt=1,factory2At=3,firstWave=1200,waveStep=500,light=9,factoryUpgrade=4"};
    private final Brain b;
    private final String mind;
    private final List<Net> nets = new ArrayList<Net>();
    private final float[] base;
    private float[] now;
    private final double explore = Double.parseDouble(System.getProperty("rwbrain.explore", "0"));
    private int next, nextRow, minesBefore, minesLost;
    private boolean fresh;
    private Writer out;

    Commander(Brain b) {
        this.b = b;
        base = read(Genes.of(b.me.k));
        now = base;
        mind = System.getProperty("rwbrain.mind." + b.me.k, System.getProperty("rwbrain.mind", ""));
        if (mind.length() > 0 && !mind.equals("random") && !mind.equals("fixed")) try {
                BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(mind), "UTF-8"));
                int n = Integer.parseInt(r.readLine().trim());
                for (int k = 0; k < n; k++) nets.add(new Net(r));
                r.close();
            } catch (IOException x) {
                throw new IllegalStateException("cannot read mind " + mind, x);
            }
    }
    /** Knob settings scaled to 0..1. */
    private static float[] read(Genes g) {
        float[] u = new float[K];
        try {
            for (int i = 0; i < K; i++) u[i] = Math.max(0, Math.min(1, (F[i].getFloat(g) - LO[i]) / (HI[i] - LO[i])));
        } catch (IllegalAccessException x) {
            throw new IllegalStateException(x);
        }
        return u;
    }
    private static void turn(Genes g, float[] u) {
        try {
            for (int i = 0; i < K; i++) F[i].setFloat(g, LO[i] + u[i] * (HI[i] - LO[i]));
        } catch (IllegalAccessException x) {
            throw new IllegalStateException(x);
        }
    }
    private float[] idea() {
        Genes g = new Genes();
        for (int k = Math.random() < 0.5 ? 1 : 2; k > 0; k--) g.set(IDEAS[(int) (Math.random() * IDEAS.length)]);
        return read(g);
    }
    private float[] change(float[] u, double share) {
        float[] v = u.clone();
        for (int i = 0; i < K; i++)
            if (Math.random() < share) v[i] = Math.random() < 0.3 ? base[i] : (float) Math.random();
        return v;
    }
    private float[] mix(float[] p, float[] q) {
        float[] v = p.clone();
        for (int i = 0; i < K; i++)
            if (Math.random() < 0.5) v[i] = q[i];
        return v;
    }
    private float[] anything() {
        double r = Math.random();
        return r < 0.08    ? base
                : r < 0.3  ? idea()
                : r < 0.5  ? mix(idea(), now)
                : r < 0.75 ? change(now, 0.15)
                           : change(base, 0.35);
    }

    /** Mines lost lately; half forgotten after a minute. The nets were trained while this was always 0, so only Plan is told. */
    float lost;
    private int had;
    void step(int tick) {
        int have = b.eyes.extractors.size();
        lost = lost * .998f + Math.max(0, had - have);
        had = have;
        if (mind.length() == 0) return;
        if (mind.equals("fixed")) {
            if (tick >= nextRow) {
                fresh = tick >= next;
                if (fresh) next = tick + 60 * 119;
                row(tick);
            }
            return;
        } // its steady play is training data too
        int mines = b.eyes.extractors.size();
        if (mines < minesBefore) minesLost += minesBefore - mines;
        minesBefore = mines;
        if (tick >= next) {
            float[] x = look(tick), pick = now;
            double est = 0, old = 0;
            if (nets.isEmpty() || Math.random() < explore)
                pick = anything();
            else {
                old = value(x, now);
                double best = old + 0.08;
                est = old;
                List<float[]> all = new ArrayList<float[]>();
                all.add(base);
                for (int k = 0; k < 160; k++) all.add(anything());
                for (float[] c : all) {
                    double v = value(x, c);
                    if (v > best) {
                        best = v;
                        est = v;
                        pick = c;
                    }
                }
                for (int k = 0; k < 80; k++) {
                    float[] c = change(pick, 0.08);
                    double v = value(x, c);
                    if (v > best) {
                        best = v;
                        est = v;
                        pick = c;
                    }
                } // polish the winner
            }
            next = tick + 60 * (explore > 0 || nets.isEmpty() ? 120 : 45);
            if (pick != now || tick < 100) {
                String s = "战略：" + describe(pick);
                if (est != 0) s += "（估计胜率 " + pct(est) + (tick < 100 ? "" : "，不换的话 " + pct(old)) + "）";
                b.story.tell(tick, s);
            }
            now = pick;
            turn(b.g, now);
            fresh = true;
            minesLost = 0;
        }
        if (fresh || tick >= nextRow) row(tick);
    }
    private static String describe(float[] u) {
        Genes g = new Genes();
        turn(g, u);
        StringBuilder s = new StringBuilder();
        Object[] t = {g.workersMax > 6.5f || g.expandFirst > 300, "抢矿", g.upgradeAt < 3 && g.t3Power < 5000, "攀科技",
                g.saveShare < 0.2f, "爆兵", g.airEvery < 1.6f, "空军", g.artilleryShare > 0.42f && g.artillery > 5, "重炮",
                g.light > g.heavy, "轻快部队", g.hover > g.heavy * 0.8f, "悬浮坦克", g.firstWave < 1500, "早压",
                g.firstWave > 4500, "攒大部队", g.retreat > 1.65f, "死战", g.raid > 0.08f, g.feint > 0.5f ? "佯攻" : "断矿",
                g.proxy > 0.1f, "敌后偷建", g.swap > 0.05f, "换家", g.bait > 0.05f, "假撤退"};
        for (int i = 0; i < t.length; i += 2)
            if ((Boolean) t[i]) s.append(s.length() > 0 ? "＋" : "").append(t[i + 1]);
        return s.length() == 0 ? "稳健运营" : s.toString();
    }
    private static String pct(double logit) { return Math.round(100 / (1 + Math.exp(-logit))) + "%"; }
    /** Mean of the networks minus their disagreement: do not fall for a setting only one of them believes in. */
    private double value(float[] x, float[] u) {
        double s = 0, q = 0;
        for (Net n : nets) {
            double v = n.run(x, u);
            s += v;
            q += v * v;
        }
        int c = nets.size();
        s /= c;
        return s - 0.7 * Math.sqrt(Math.max(0, q / c - s * s));
    }

    private static float lg(double v) { return (float) (Math.log(1 + Math.max(0, v) / 500)); }
    /**
     * What we may legally know. The first OWN numbers are about ourselves only (the training referee uses them from both sides).
     */
    static final int OWN = 13, NX = 28;
    float[] look(int tick) {
        Eyes e = b.eyes;
        int t1 = 0, t2 = 0, t3 = 0, land = 0, air = 0, sea = 0, better = 0;
        float wing = 0, ships = 0, tur = 0;
        for (y u : e.extractors) {
            String n = Info.of(u).name;
            if (n.startsWith("extractorT3"))
                t3++;
            else if (n.equals("extractorT2"))
                t2++;
            else
                t1++;
        }
        for (y f : e.factories) {
            String n = Info.of(f).name;
            if (n.startsWith("land"))
                land++;
            else if (n.startsWith("air"))
                air++;
            else if (n.startsWith("sea"))
                sea++;
            if (Game.canMake(f, Macro.t("heavyTank"))) better = 1;
        }
        for (y u : e.air) wing += Info.power(u);
        for (y u : e.ships) ships += Info.power(u);
        for (y u : e.turrets) tur += Info.power(u);
        float etur = 0, eair = e.enemyAir(), enav = 0;
        int emines = 0, efac = 0, last = 0;
        for (Eyes.Seen s : e.memory.values()) {
            if (s.info.turret) etur += s.power;
            if (s.info.extractor) emines++;
            if (s.info.name.contains("Factory")) efac++;
            if (s.info.naval) enav += s.power;
            if (Game.dist(s.x, s.y, b.enemyX, b.enemyY) < 700) last = Math.max(last, s.tick);
        }
        float gap = e.home == null ? 0 : Game.dist(e.home.eo, e.home.ep, b.enemyX, b.enemyY);
        return new float[] {lg(b.me.o), t1, t2, t3, e.builders.size(), land, air, sea, better, lg(e.armyPower), lg(wing),
                lg(ships), lg(tur), tick / 36000f, lg(e.enemyLand()), lg(eair), lg(enav), lg(etur), emines, efac,
                lg(b.army.threat), Math.min(5, (tick - last) / 3600f), b.macro.byLand ? 1 : 0, b.overWater ? 1 : 0,
                b.macro.openCount(), gap / 1000, Game.width() * Game.height() / 1e7f, Math.min(5, minesLost)};
    }

    private void row(int tick) {
        nextRow = tick + 60 * 30;
        String dir = System.getProperty("rwbrain.log");
        if (dir == null || !Boolean.getBoolean("rwbrain.rows")) {
            fresh = false;
            return;
        }
        try {
            if (out == null) {
                new File(dir).mkdirs();
                out = new OutputStreamWriter(new FileOutputStream(new File(dir, "team" + b.me.k + ".rows.csv")), "UTF-8");
            }
            StringBuilder s = new StringBuilder().append(tick / 60).append(',').append(fresh ? 1 : 0);
            for (float v : now) s.append(',').append(Math.round(v * 1000) / 1000f);
            float[] x = look(tick);
            if (Boolean.getBoolean("rwbrain.lost")) x[NX - 1] = Math.min(5, lost);
            for (float v : x) s.append(',').append(Math.round(v * 1000) / 1000f);
            float worth = 0;
            for (y u : b.eyes.buildings) worth += Info.of(u).cost; // more of our own books for the training referee
            s.append(',').append(Math.round(b.eyes.income() * 10) / 10f).append(',').append(Math.round(worth / 100) / 10f);
            out.write(s.append('\n').toString());
            out.flush();
            fresh = false;
        } catch (IOException x) {
            nextRow = Integer.MAX_VALUE;
        }
    }

    /** Small fully connected network: normalise, tanh layers, one number out (log-odds of winning). */
    static final class Net {
        final float[] mean, std;
        final List<float[][]> w = new ArrayList<float[][]>();
        final List<float[]> bias = new ArrayList<float[]>();
        Net(BufferedReader r) throws IOException {
            int layers = Integer.parseInt(r.readLine().trim());
            mean = nums(r);
            std = nums(r);
            for (int l = 0; l < layers; l++) {
                int rows = Integer.parseInt(r.readLine().trim());
                float[][] m = new float[rows][];
                for (int i = 0; i < rows; i++) m[i] = nums(r);
                w.add(m);
                bias.add(nums(r));
            }
        }
        private static float[] nums(BufferedReader r) throws IOException {
            String[] p = r.readLine().trim().split(" ");
            float[] v = new float[p.length];
            for (int i = 0; i < p.length; i++) v[i] = Float.parseFloat(p[i]);
            return v;
        }
        double run(float[] x, float[] u) {
            float[] a = new float[x.length + u.length];
            for (int i = 0; i < x.length; i++) a[i] = Math.max(-4, Math.min(4, (x[i] - mean[i]) / std[i]));
            for (int i = 0; i < u.length; i++) a[x.length + i] = 2 * u[i] - 1;
            for (int l = 0; l < w.size(); l++) {
                float[][] m = w.get(l);
                float[] o = bias.get(l).clone();
                for (int i = 0; i < a.length; i++)
                    if (a[i] != 0)
                        for (int j = 0; j < o.length; j++) o[j] += a[i] * m[i][j];
                if (l < w.size() - 1)
                    for (int j = 0; j < o.length; j++) o[j] = (float) Math.tanh(o[j]);
                a = o;
            }
            return a[0];
        }
    }
}
