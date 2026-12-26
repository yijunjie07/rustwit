package rwbrain.brain;

import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/**
 * Which way to play this game, and when to change to another one. She knows a number of ways to play that are about equally
 * strong; how good each of them is in which situation was learned from thousands of games in which the way was changed at random
 * (bench/when.py). There is no rule in here about what is good when, and the ways have no names. She draws among the good ones,
 * so that nobody can know beforehand which it will be. -Drwbrain.ways.N = file (bench/ways.py).
 */
final class Plan {
    private static final int PARTS = 3, S = Commander.NX + 2;
    private static final class Way {
        final float[][] buy = new float[PARTS][Buyer.A + Buyer.MORE], go = new float[PARTS][General.C + General.MORE],
                        second = new float[PARTS][General.C + General.MORE], site = new float[PARTS][Buyer.P];
        boolean picks; // does it choose places for turrets and factories?
        String genes, words;
        float start, worth;
        final float[] when = new float[S];
        final Map<String, Float> here = new HashMap<String, Float>();
    }
    private final Brain b;
    private final List<Way> ways = new ArrayList<Way>();
    private final float[] mean = new float[S], spread = new float[S];
    private final String[] facts = new String[S];
    private final Eye eye;
    private final float heat, margin;
    private final int every, from;
    final int[] cuts = {240 * 60, 600 * 60};
    private Way now;
    private int next;

    static Plan of(Brain b) {
        String f = System.getProperty("rwbrain.ways." + b.me.k, System.getProperty("rwbrain.ways", ""));
        return f.isEmpty() ? null : new Plan(b, f);
    }
    private Plan(Brain b, String file) {
        this.b = b;
        try {
            DataInputStream i = new DataInputStream(new BufferedInputStream(new FileInputStream(file), 1 << 16));
            int kind = i.readInt();
            if (kind == Eye.MAGIC) { // no book of ways, but an eye for openings
                eye = new Eye(i);
                i.close();
                heat = margin = 0;
                every = from = 0;
                return;
            }
            eye = null;
            if (kind != 0x57415953) throw new IOException("not a book of ways");
            int n = i.readInt();
            heat = i.readFloat();
            margin = i.readFloat();
            every = i.readInt();
            from = i.readInt();
            for (int k = 0; k < S; k++) {
                facts[k] = i.readUTF();
                mean[k] = i.readFloat();
                spread[k] = i.readFloat();
            }
            for (int k = 0; k < n; k++) {
                Way w = new Way();
                w.words = i.readUTF();
                w.genes = i.readUTF();
                for (float[][] t : new float[][][] {w.buy, w.go, w.second, w.site})
                    for (float[] p : t)
                        for (int j = 0; j < p.length; j++) p[j] = i.readFloat();
                for (float v : w.site[0]) w.picks |= v != 0;
                w.start = i.readFloat();
                for (int m = i.readInt(); m > 0; m--) {
                    String at = i.readUTF();
                    w.here.put(at, i.readFloat());
                }
                w.worth = i.readFloat();
                for (int j = 0; j < S; j++) w.when[j] = i.readFloat();
                ways.add(w);
            }
            i.close();
        } catch (IOException x) {
            throw new IllegalStateException("cannot read ways " + file, x);
        }
    }

    float[][] buy() { return now == null ? null : now.buy; }
    float[][] site() { return now == null || !now.picks ? null : now.site; }
    float[][] go(int role) { return now == null ? null : role == 1 ? now.second : now.go; }

    /** What she knows of the situation, the same numbers as in the records the ways were judged by. */
    private float[] see(int tick) {
        float[] s = Arrays.copyOf(b.commander.look(tick), S);
        float worth = 0;
        for (y u : b.eyes.buildings) worth += Info.of(u).cost;
        s[Commander.NX - 1] = Math.min(5, b.commander.lost);
        s[S - 2] = b.eyes.income();
        s[S - 1] = worth / 1000;
        for (int k = 0; k < S; k++) s[k] = Math.max(-3, Math.min(3, (s[k] - mean[k]) / spread[k]));
        return s;
    }
    void step(int tick) {
        if (tick < next || b.eyes.home == null) return;
        if (eye != null) {
            if (now == null && b.enemyKnown) look(tick);
            return;
        }
        if (now == null) {
            String map = new File(String.valueOf(com.corrodinggames.rts.gameFramework.l.B().dl)).getName() + "|" + b.me.k;
            double[] q = new double[ways.size()];
            for (int k = 0; k < q.length; k++) {
                Float here = ways.get(k).here.get(map);
                q[k] = here != null ? here : ways.get(k).start;
            }
            take(draw(q), tick, null);
            next = 60 * from;
            return;
        }
        next = tick + 60 * every;
        float[] s = see(tick);
        double[] q = new double[ways.size()];
        double best = -1e9, stay = 0;
        for (int k = 0; k < q.length; k++) {
            Way w = ways.get(k);
            q[k] = w.worth;
            for (int j = 0; j < S; j++) q[k] += w.when[j] * s[j];
            if (w == now) stay = q[k];
            best = Math.max(best, q[k]);
        }
        if (best - stay < margin) return;
        Way w = draw(q);
        if (w == now) return;
        // what speaks for it most, compared with going on as before
        int top = 0;
        for (int j = 1; j < S; j++)
            if ((w.when[j] - now.when[j]) * s[j] > (w.when[top] - now.when[top]) * s[top]) top = j;
        take(w, tick, facts[top] + (s[top] > 0 ? "比平常多" : "比平常少"));
    }
    /** Reads the opening off the map and plays accordingly for the whole game. */
    private void look(int tick) {
        long t0 = System.nanoTime();
        y h = b.eyes.home;
        Opening o = new Opening(b.me, h.eo, h.ep, b.enemyX, b.enemyY, b.macro.pools);
        double[] z = eye.look(o.f);
        now = new Way();
        eye.way(z, now.buy, now.go, now.second, now.site);
        for (float v : now.site[0]) now.picks |= v != 0;
        now.genes = eye.numbers(z) + (o.f[1] > 0 && !eye.wet.isEmpty() ? "," + eye.wet : "");
        b.g.set(now.genes);
        b.story.tell(tick, "看开局：" + o.words() + "。这局打算：" + eye.words(z));
        if (Boolean.getBoolean("rwbrain.sync"))
            System.out.println("EYE " + b.me.k + " " + Arrays.toString(o.f).replace(" ", "") + " "
                    + Arrays.toString(z).replace(" ", "") + " " + now.genes + " ms=" + (System.nanoTime() - t0) / 1000000);
    }
    private void take(Way w, int tick, String why) {
        now = w;
        b.g.set(w.genes);
        b.story.tell(tick, (why == null ? "这局打算：" : "换打算（因为" + why + "）：") + w.words);
        System.out.println("WAY " + b.me.k + " " + tick / 60 + " " + ways.indexOf(w) + (why == null ? "" : " " + why));
    }
    /** The better, the likelier; how much likelier is the heat. */
    private Way draw(double[] q) {
        double top = -1e9, sum = 0;
        for (double v : q) top = Math.max(top, v);
        for (int k = 0; k < q.length; k++) sum += q[k] = Math.exp((q[k] - top) / heat);
        double r = Math.random() * sum;
        for (int k = 0; k < q.length; k++)
            if ((r -= q[k]) <= 0) return ways.get(k);
        return ways.get(q.length - 1);
    }
}
