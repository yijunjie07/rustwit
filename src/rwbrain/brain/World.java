package rwbrain.brain;

import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/**
 * The battlefield as a list of groups: what, whose, where, how many, seen when. Only what this team may know. No advice in here.
 */
final class World {
    static final int T = 30, MOST = 96;
    private final Brain b;
    World(Brain b) { this.b = b; }
    private static final class Group {
        final float[] f = new float[T];
        Info i;
        float x, y, n, cost, hp, age;
        int side;
        boolean raw;
    }

    float[][] look(int tick) {
        for (float cell = 320;; cell *= 1.5f) {
            Map<String, Group> m = gather(tick, cell);
            if (m.size() <= MOST || cell > 6000) {
                float[][] r = new float[Math.min(MOST, m.size())][];
                int k = 0;
                for (Group g : m.values())
                    if (k < r.length) r[k++] = facts(g);
                return r;
            }
        }
    }
    private Map<String, Group> gather(int tick, float cell) {
        Map<String, Group> m = new LinkedHashMap<String, Group>();
        Eyes e = b.eyes;
        for (List<y> l : Arrays.asList(e.buildings, e.builders, e.scouts, e.ferries, e.army, e.air, e.ships))
            for (y u : l) add(m, cell, 0, Info.of(u), u.eo, u.ep, u.cu / u.cv, 0, !u.bT());
        for (Eyes.Seen s : e.memory.values())
            add(m, cell, 1, s.info, s.x, s.y,
                    s.unit == null             ? 1
                            : s.info.cost == 0 ? 1
                                               : Math.min(1, s.power / Math.max(1, s.info.power)),
                    (tick - s.tick) / 3600f, false);
        for (int k = 0; k < b.macro.pools.size(); k++)
            if (b.macro.open(k, tick)) {
                float[] p = b.macro.pools.get(k);
                add(m, cell, 2, null, p[0], p[1], 1, 0, false);
            }
        add(m, cell, 3, null, b.enemyX, b.enemyY, 1, 0, false);
        return m;
    }
    private void add(Map<String, Group> m, float cell, int side, Info i, float x, float y, float hp, float age, boolean raw) {
        String key = side + (i == null ? "" : i.name) + raw + (int) (x / cell) + "," + (int) (y / cell);
        Group g = m.get(key);
        if (g == null) {
            m.put(key, g = new Group());
            g.i = i;
            g.side = side;
            g.raw = raw;
        }
        g.x += x;
        g.y += y;
        g.n++;
        g.hp += hp;
        g.age += age;
        if (i != null) g.cost += i.cost;
    }
    private static float lg(double v) { return (float) Math.log(1 + Math.max(0, v) / 500); }
    private float[] facts(Group g) {
        y h = b.eyes.home;
        float hx = h == null ? b.enemyX : h.eo, hy = h == null ? b.enemyY : h.ep, x = g.x / g.n - hx, y = g.y / g.n - hy,
              dx = b.enemyX - hx, dy = b.enemyY - hy, d = Math.max(300, (float) Math.sqrt(dx * dx + dy * dy));
        dx /= d;
        dy /= d;
        float[] f = g.f;
        int k = 0;
        Info i = g.i;
        f[g.side] = 1;
        k = 4;
        f[k++] = (x * dx + y * dy) / d;
        f[k++] = Math.abs(y * dx - x * dy) / d;
        f[k++] = (float) Math.sqrt(x * x + y * y) / 1500;
        f[k++] = Game.dist(x, y, dx * d, dy * d) / 1500;
        f[k++] = (float) Math.log(1 + g.n) / 2;
        f[k++] = lg(g.cost) / 2;
        f[k++] = g.hp / g.n;
        f[k++] = Math.min(4, g.age / g.n);
        f[k++] = g.raw ? 1 : 0;
        if (i != null) {
            f[k++] = i.building ? 1 : 0;
            f[k++] = i.extractor ? 1 : 0;
            f[k++] = i.name.contains("Factory") ? 1 : 0;
            f[k++] = i.turret ? 1 : 0;
            f[k++] = i.builder ? 1 : 0;
            f[k++] = i.combat ? 1 : 0;
            f[k++] = i.flies ? 1 : 0;
            f[k++] = i.naval ? 1 : 0;
            f[k++] = i.hover ? 1 : 0;
            f[k++] = i.ground ? 1 : 0;
            f[k++] = i.air ? 1 : 0;
            f[k++] = i.deep ? 1 : 0;
            f[k++] = i.range / 200;
            f[k++] = i.speed;
            f[k++] = Math.min(3, i.hp / Math.max(100, i.cost));
            f[k++] = lg(i.cost) / 2;
            f[k++] = i.name.contains("T3") ? 1 : i.name.contains("T2") ? .5f : 0;
        }
        for (k = 0; k < T; k++) f[k] = Math.max(-3.9f, Math.min(3.9f, f[k]));
        return f;
    }
    /** One byte per number, packed; the games are full of zeros. */
    static void write(DataOutputStream o, float[][] w) throws IOException {
        o.writeByte(w.length);
        for (float[] g : w)
            for (float v : g) o.writeByte(Math.round(v * 32));
    }

    /**
     * The big net: every group looks at every other one, then each possible purchase looks at the whole field. Mirrors
     * bench/grand.py.
     */
    static final class Mind {
        int d, layers, heads;
        final Map<String, float[]> w = new HashMap<String, float[]>();
        /** Told by what is inside: on a helper computer the file has no proper name. */
        static boolean is(String f) {
            if (f.equals("random")) return false;
            try {
                DataInputStream i = new DataInputStream(new FileInputStream(f));
                try {
                    return i.readInt() == 0x4d494432;
                } finally {
                    i.close();
                }
            } catch (IOException x) {
                return false;
            }
        }
        static Mind load(File f) throws IOException {
            DataInputStream i = new DataInputStream(new BufferedInputStream(new FileInputStream(f), 1 << 16));
            Mind m = new Mind();
            try {
                if (i.readInt() != 0x4d494432) throw new IOException("not a mind");
                m.d = i.readInt();
                m.layers = i.readInt();
                m.heads = i.readInt();
                int n = i.readInt();
                for (int k = 0; k < n; k++) {
                    String s = i.readUTF();
                    float[] v = new float[i.readInt()];
                    for (int j = 0; j < v.length; j++) v[j] = i.readFloat();
                    m.w.put(s, v);
                }
            } finally {
                i.close();
            }
            return m;
        }
        /**
         * x: n rows of a; returns n rows of c. Weights are stored input by input, so zeros cost nothing and the inner loop is
         * plain.
         */
        private float[] lin(String s, float[] x, int n) {
            float[] W = w.get(s + ".w"), B = w.get(s + ".b");
            int c = B != null ? B.length : d, a = W.length / c;
            float[] y = new float[n * c];
            for (int r = 0; r < n; r++) {
                int o = r * c;
                if (B != null) System.arraycopy(B, 0, y, o, c);
                int i0 = -1, i1 = -1, i2 = -1;
                for (int i = 0; i < a; i++)
                    if (x[r * a + i] != 0) {
                        if (i0 < 0)
                            i0 = i;
                        else if (i1 < 0)
                            i1 = i;
                        else if (i2 < 0)
                            i2 = i;
                        else {
                            four(y, W, i0 * c, i1 * c, i2 * c, i * c, x[r * a + i0], x[r * a + i1], x[r * a + i2], x[r * a + i],
                                    o, c);
                            i0 = i1 = i2 = -1;
                        }
                    }
                if (i0 >= 0) add(y, W, i0 * c, x[r * a + i0], o, c);
                if (i1 >= 0) add(y, W, i1 * c, x[r * a + i1], o, c);
                if (i2 >= 0) add(y, W, i2 * c, x[r * a + i2], o, c);
            }
            return y;
        }
        private static void relu(float[] x) {
            for (int k = 0; k < x.length; k++)
                if (x[k] < 0) x[k] = 0;
        }
        private float[] norm(String s, float[] x, int n) {
            float[] W = w.get(s + ".w"), B = w.get(s + ".b"), y = new float[x.length];
            for (int r = 0; r < n; r++) {
                int o = r * d;
                float m = 0, v = 0;
                for (int j = 0; j < d; j++) m += x[o + j];
                m /= d;
                for (int j = 0; j < d; j++) {
                    float q = x[o + j] - m;
                    v += q * q;
                }
                v = 1 / (float) Math.sqrt(v / d + 1e-5f);
                for (int j = 0; j < d; j++) y[o + j] = (x[o + j] - m) * v * W[j] + B[j];
            }
            return y;
        }
        private float[] attend(String s, float[] from, int n, float[] to, int m) {
            float[] q = lin(s + ".q", from, n), k = turn(lin(s + ".k", to, m), m), v = lin(s + ".v", to, m), y = new float[n * d],
                    a = new float[m];
            int h = d / heads;
            float scale = 1 / (float) Math.sqrt(h);
            for (int r = 0; r < n; r++)
                for (int e = 0; e < heads; e++) {
                    Arrays.fill(a, 0);
                    int p = r * d + e * h;
                    int j0 = 0;
                    for (; j0 + 3 < h; j0 += 4) {
                        int u = (e * h + j0) * m;
                        four(a, k, u, u + m, u + 2 * m, u + 3 * m, q[p + j0] * scale, q[p + j0 + 1] * scale,
                                q[p + j0 + 2] * scale, q[p + j0 + 3] * scale, 0, m);
                    }
                    for (; j0 < h; j0++)
                        add(a, k, (e * h + j0) * m, q[p + j0] * scale, 0,
                                m); // all groups at once, one number at a time: the old Java in the game is only fast that way
                    float top = -1e9f, sum = 0;
                    for (int c = 0; c < m; c++)
                        if (a[c] > top) top = a[c];
                    for (int c = 0; c < m; c++) sum += a[c] = a[c] < top - 12 ? 0 : exp(a[c] - top);
                    for (int c = 0; c < m; c++)
                        if (a[c] > 1e-4f) add(y, v, c * d + e * h, a[c] / sum, p, h);
                }
            return lin(s + ".o", y, n);
        }
        private float[] turn(float[] x, int n) {
            float[] y = new float[x.length];
            for (int r = 0; r < n; r++)
                for (int j = 0; j < d; j++) y[j * n + r] = x[r * d + j];
            return y;
        }
        private static void add(float[] y, float[] x, int from, float w, int at, int n) {
            for (int j = 0; j < n; j++) y[at + j] += w * x[from + j];
        }
        /** Four rows in one go: a quarter of the reading and writing of y. */
        private static void four(
                float[] y, float[] x, int f0, int f1, int f2, int f3, float w0, float w1, float w2, float w3, int at, int n) {
            for (int j = 0; j < n; j++) y[at + j] += w0 * x[f0 + j] + w1 * x[f1 + j] + w2 * x[f2 + j] + w3 * x[f3 + j];
        }
        /** e^x for x <= 0, good to one part in a million: 2^whole by its bits, the rest by a short series. */
        private static float exp(float x) {
            float z = x * 1.44269504f;
            int w = (int) Math.floor(z);
            float f = (z - w) * 0.69314718f;
            return Float.intBitsToFloat((w + 127) << 23)
                    * (1 + f * (1 + f * (.5f + f * (.16666667f + f * (.041666667f + f * (.0083333333f + f * .0013888889f))))));
        }
        private static void plus(float[] x, float[] y) {
            for (int k = 0; k < x.length; k++) x[k] += y[k];
        }
        double[] run(float[][] groups, float[] all, List<float[]> choices) {
            int n = groups.length + 1, m = choices.size();
            float[] g = new float[groups.length * T], c = new float[m * choices.get(0).length];
            for (int k = 0; k < groups.length; k++) System.arraycopy(groups[k], 0, g, k * T, T);
            for (int k = 0; k < m; k++) System.arraycopy(choices.get(k), 0, c, k * choices.get(k).length, choices.get(k).length);
            float[] x = new float[n * d];
            System.arraycopy(lin("all", all, 1), 0, x, 0, d);
            System.arraycopy(lin("group", g, groups.length), 0, x, d, groups.length * d);
            for (int l = 0; l < layers; l++) {
                float[] z = norm("n1." + l, x, n);
                plus(x, attend("at." + l, z, n, z, n));
                z = lin("up." + l, norm("n2." + l, x, n), n);
                relu(z);
                plus(x, lin("down." + l, z, n));
            }
            x = norm("last", x, n);
            float[] o = lin("choice", c, m);
            relu(o);
            o = lin("choice2", o, m);
            plus(o, attend("cross", norm("n3", o, m), m, x, n));
            float[] both = new float[m * 2 * d];
            for (int k = 0; k < m; k++) {
                System.arraycopy(o, k * d, both, 2 * k * d, d);
                System.arraycopy(x, 0, both, (2 * k + 1) * d, d);
            }
            float[] z = lin("say1", both, m);
            relu(z);
            z = lin("say2", z, m);
            double[] r = new double[m];
            for (int k = 0; k < m; k++) r[k] = z[k];
            return r;
        }
    }
}
