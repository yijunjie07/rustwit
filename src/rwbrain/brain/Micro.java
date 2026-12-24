package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/**
 * How one single unit fights: where to step, whom to shoot. One small net shared by all units; nothing in here says what is
 * good.
 */
final class Micro {
    static final int ME = 38, IT = 18, K = 8, SEEN = ME + 2 * K * IT, STEPS = 10, ACTS = STEPS + K, EVERY = 20;
    /**
     * What one unit sees; directions are relative to the nearest enemy, so left, right, north and south need not be learned
     * apart.
     */
    static final class View {
        final float[] x = new float[SEEN];
        final boolean[] can = new boolean[ACTS];
        final am[] foes = new am[K];
        float fx, fy, tx, ty;
        int friends, enemies;
    }
    /** What a unit was last told, so that the same order is not sent again and again. */
    static final class Mind {
        int act = -1, told = -999;
        am target;
    }

    static final class Net {
        final int H, B, C;
        private final float root;
        private Net(int h, int b, int c) {
            H = h;
            B = b;
            C = c;
            root = (float) Math.sqrt(h);
            s = new float[H];
            e = new float[2 * K * H];
            t = new float[H];
            all = new float[5 * H];
            this.b = new float[B];
            this.c = new float[C];
            p = new float[H];
        }
        float[] me, mb, it, ib, two, twob, q, big, bigb, mid, midb, out, outb, point, taste;
        static Net load(File f) throws IOException {
            DataInputStream i = new DataInputStream(new BufferedInputStream(new FileInputStream(f), 1 << 16));
            try {
                int kind = i.readInt();
                if (kind != 0x4d494331 && kind != 0x4d494333) throw new IOException("not a micro net");
                Net n = kind == 0x4d494331 ? new Net(32, 96, 64) : new Net(i.readInt(), i.readInt(), i.readInt());
                int H = n.H, B = n.B, C = n.C;
                n.me = read(i, ME * H);
                n.mb = read(i, H);
                n.it = read(i, 2 * IT * H);
                n.ib = read(i, 2 * H);
                n.two = read(i, H * H);
                n.twob = read(i, H);
                n.q = read(i, 2 * H * H);
                n.big = read(i, 5 * H * B);
                n.bigb = read(i, B);
                n.mid = read(i, B * C);
                n.midb = read(i, C);
                n.out = read(i, C * STEPS);
                n.outb = read(i, STEPS);
                n.point = read(i, C * H);
                n.taste = read(i, H);
                return n;
            } finally {
                i.close();
            }
        }
        private static float[] read(DataInputStream i, int n) throws IOException {
            float[] r = new float[n];
            for (int k = 0; k < n; k++) r[k] = i.readFloat();
            return r;
        }
        /** y += W x, W stored input by input so that zeros are skipped and the inner loop is plain. */
        private static void mul(float[] w, int w0, float[] x, int x0, int n, float[] y, int y0, int m) {
            for (int i = 0; i < n; i++) {
                float v = x[x0 + i];
                if (v == 0) continue;
                int p = w0 + i * m;
                for (int j = 0; j < m; j++) y[y0 + j] += w[p + j] * v;
            }
        }
        private static void relu(float[] y, int o, int m) {
            for (int j = o; j < o + m; j++)
                if (y[j] < 0) y[j] = 0;
        }
        final float[] s, e, t, all, b, c, p;
        final float[] logit = new float[ACTS];
        float[] run(View v) {
            System.arraycopy(mb, 0, s, 0, H);
            mul(me, 0, v.x, 0, ME, s, 0, H);
            relu(s, 0, H);
            Arrays.fill(all, 0);
            System.arraycopy(s, 0, all, 0, H);
            for (int side = 0; side < 2; side++) {
                int n = side == 0 ? v.friends : v.enemies, o = (1 + 2 * side) * H;
                if (n == 0) continue;
                float[] query = p;
                Arrays.fill(query, 0);
                mul(q, side * H * H, s, 0, H, query, 0, H);
                float[] score = new float[n];
                float top = -1e9f, sum = 0;
                for (int k = 0; k < n; k++) {
                    int at = (side * K + k) * H;
                    System.arraycopy(ib, side * H, t, 0, H);
                    mul(it, side * IT * H, v.x, ME + (side * K + k) * IT, IT, t, 0, H);
                    relu(t, 0, H);
                    System.arraycopy(twob, 0, e, at, H);
                    mul(two, 0, t, 0, H, e, at, H);
                    relu(e, at, H);
                    float z = 0;
                    for (int j = 0; j < H; j++) {
                        z += query[j] * e[at + j];
                        if (e[at + j] > all[o + H + j]) all[o + H + j] = e[at + j];
                    }
                    score[k] = z / root;
                    top = Math.max(top, score[k]);
                }
                for (int k = 0; k < n; k++) sum += score[k] = (float) Math.exp(score[k] - top);
                for (int k = 0; k < n; k++) {
                    float w = score[k] / sum;
                    int at = (side * K + k) * H;
                    for (int j = 0; j < H; j++) all[o + j] += w * e[at + j];
                }
            }
            System.arraycopy(bigb, 0, b, 0, B);
            mul(big, 0, all, 0, 5 * H, b, 0, B);
            relu(b, 0, B);
            System.arraycopy(midb, 0, c, 0, C);
            mul(mid, 0, b, 0, B, c, 0, C);
            relu(c, 0, C);
            System.arraycopy(outb, 0, logit, 0, STEPS);
            mul(out, 0, c, 0, C, logit, 0, STEPS);
            System.arraycopy(taste, 0, p, 0, H);
            mul(point, 0, c, 0, C, p, 0, H);
            for (int k = 0; k < K; k++) {
                float z = 0;
                if (k < v.enemies)
                    for (int j = 0; j < H; j++) z += p[j] * e[(K + k) * H + j];
                logit[STEPS + k] = z / root;
            }
            for (int k = 0; k < ACTS; k++)
                if (!v.can[k]) logit[k] = -1e9f;
            return logit;
        }
    }

    static float gun(am u) { return u.cL == null || u.cL.length == 0 ? 0 : u.cL[0].e; }
    private static float log(float v) { return (float) Math.log(1 + v / 100) / 4; }

    /** friends and foes: everything worth looking at near the fight. */
    static View see(a me, y u, Mind mind, List<? extends am> friends, List<? extends am> foes, Map<am, Mind> minds) {
        View v = new View();
        Info i = Info.of(u);
        float[] x = v.x;
        am[] f = near(u, friends, K, x, false), e = near(u, foes, K, x, true);
        if (e[0] == null) return null;
        float d0 = Math.max(1, Game.dist(u.eo, u.ep, e[0].eo, e[0].ep));
        v.fx = (e[0].eo - u.eo) / d0;
        v.fy = (e[0].ep - u.ep) / d0;
        int n = 0;
        x[n++] = u.cu / u.cv;
        x[n++] = log(u.cv);
        x[n++] = log(i.cost);
        x[n++] = i.range / 200;
        x[n++] = i.speed;
        x[n++] = Math.min(3, gun(u) / 60);
        x[n++] = i.flies ? 1 : 0;
        x[n++] = i.naval ? 1 : 0;
        x[n++] = i.hover ? 1 : 0;
        x[n++] = i.ground ? 1 : 0;
        x[n++] = i.air ? 1 : 0;
        x[n++] = i.deep ? 1 : 0;
        float mine = 0, theirs = 0, mx = 0, my = 0, tx = 0, ty = 0, aim = 0, reach = 0;
        for (am o : friends) {
            if (o == u) continue;
            float w = Info.power(o);
            if (Game.d2(o.eo, o.ep, u.eo, u.ep) > 420 * 420) continue;
            mine += w;
            mx += w * (o.eo - u.eo);
            my += w * (o.ep - u.ep);
        }
        for (am o : foes) {
            float d = Game.dist(o.eo, o.ep, u.eo, u.ep);
            if (d > 520) continue;
            Info q = Info.of(o);
            float w = Info.power(o);
            theirs += w;
            tx += w * (o.eo - u.eo);
            ty += w * (o.ep - u.ep);
            if (q.attacks && q.hits(i) && d < q.range + 12) aim += w;
            if (i.hits(q) && d < i.range + 8) reach++;
        }
        float self = Info.power(u);
        x[n++] = log(mine + self);
        x[n++] = log(theirs);
        x[n++] = (mine + self - theirs) / (mine + self + theirs + 1);
        x[n++] = log(aim);
        x[n++] = Math.min(2, reach / 4);
        x[n++] = d0 / 300;
        if (mine > 0) {
            mx /= mine;
            my /= mine;
            x[n] = (mx * v.fx + my * v.fy) / 300;
            x[n + 1] = (my * v.fx - mx * v.fy) / 300;
        }
        n += 2;
        v.tx = e[0].eo;
        v.ty = e[0].ep;
        if (theirs > 0) {
            tx /= theirs;
            ty /= theirs;
            v.tx = u.eo + tx;
            v.ty = u.ep + ty;
            x[n] = (tx * v.fx + ty * v.fy) / 300;
            x[n + 1] = (ty * v.fx - tx * v.fy) / 300;
        }
        n += 2;
        double turn = Math.toRadians(u.cg);
        float cx = (float) Math.cos(turn), cy = (float) Math.sin(turn);
        x[n++] = cx * v.fx + cy * v.fy;
        x[n++] = cy * v.fx - cx * v.fy;
        x[n++] = mind.act < 0 ? 1 : 0;
        x[n++] = mind.act >= 0 && mind.act < 8 ? 1 : 0;
        x[n++] = mind.act == 8 ? 1 : 0;
        x[n++] = mind.act == 9 ? 1 : 0;
        x[n++] = mind.act >= STEPS ? 1 : 0;
        x[n++] = u.R != null ? 1 : 0;
        for (int k = 0; k < 8; k++) {
            float px = u.eo + turnX(v, k) * 80, py = u.ep + turnY(v, k) * 80;
            v.can[k] = px > 20 && py > 20 && px < Game.width() - 20 && py < Game.height() - 20
                    && (i.flies || me.a(u.eo, u.ep, px, py, i.move));
        }
        for (int k = 0; k < 8; k++) x[n++] = v.can[k] ? 1 : 0;
        v.can[8] = v.can[9] = true;
        if (n != ME) throw new IllegalStateException("sees " + n);
        for (int side = 0; side < 2; side++)
            for (int k = 0; k < K; k++) {
                am o = (side == 0 ? f : e)[k];
                if (o == null) break;
                if (side == 0)
                    v.friends++;
                else
                    v.enemies++;
                Info q = Info.of(o);
                float dx = o.eo - u.eo, dy = o.ep - u.ep, d = Game.dist(0, 0, dx, dy);
                int p = ME + (side * K + k) * IT, p0 = p;
                boolean hit = side == 1 && i.attacks && i.hits(q), hurts = side == 1 && q.attacks && q.hits(i);
                x[p++] = 1;
                x[p++] = (dx * v.fx + dy * v.fy) / 300;
                x[p++] = (dy * v.fx - dx * v.fy) / 300;
                x[p++] = d / 300;
                x[p++] = o.cu / o.cv;
                x[p++] = log(o.cu);
                x[p++] = log(q.cost);
                x[p++] = q.range / 200;
                x[p++] = q.speed;
                x[p++] = q.attacks ? 1 : 0;
                x[p++] = q.building ? 1 : 0;
                x[p++] = q.flies ? 1 : 0;
                x[p++] = hit ? 1 : 0;
                x[p++] = hurts ? 1 : 0;
                x[p++] = hit ? (i.range - d) / 100 : 0;
                x[p++] = hurts ? (q.range - d) / 100 : 0;
                int on = 0;
                if (side == 1)
                    for (am w : friends)
                        if (w != u) {
                            Mind m = minds.get(w);
                            if (m != null && m.target == o && m.act >= STEPS) on++;
                        }
                x[p++] = side == 1 ? Math.min(2, on / 4f) : Math.min(3, gun(o) / 60);
                x[p++] = side == 1 ? mind.target == o ? 1 : 0 : 0;
                if (p - p0 != IT) throw new IllegalStateException("item " + (p - p0));
                if (side == 1) {
                    v.foes[k] = o;
                    v.can[STEPS + k] = hit;
                }
            }
        for (int k = 0; k < SEEN; k++) x[k] = Math.max(-7.9f, Math.min(7.9f, x[k]));
        return v;
    }
    private static am[] near(y u, List<? extends am> all, int k, float[] x, boolean foe) {
        am[] r = new am[k];
        float[] d = new float[k];
        int n = 0;
        for (int i = 0; i < all.size(); i++) {
            am o = all.get(i);
            if (o == u) continue;
            float q = Game.d2(o.eo, o.ep, u.eo, u.ep);
            if (q > 560 * 560 && !(foe && n == 0) || n == k && q >= d[k - 1]) continue;
            int p = n < k ? n++ : k - 1;
            while (p > 0 && d[p - 1] > q) {
                d[p] = d[p - 1];
                r[p] = r[p - 1];
                p--;
            }
            d[p] = q;
            r[p] = o;
        }
        return r;
    }
    private static final float[] COS = new float[8], SIN = new float[8];
    static {
        for (int k = 0; k < 8; k++) {
            COS[k] = (float) Math.cos(k * Math.PI / 4);
            SIN[k] = (float) Math.sin(k * Math.PI / 4);
        }
    }
    private static float turnX(View v, int k) { return v.fx * COS[k] - v.fy * SIN[k]; }
    private static float turnY(View v, int k) { return v.fy * COS[k] + v.fx * SIN[k]; }

    /**
     * All that the units of one side decided in the same moment; those who decided the same go together in one order, so that
     * the game lines them up.
     */
    static final class Orders {
        private final List<y> push = new ArrayList<y>();
        private float px, py;
        private int fresh;
        private final Map<am, List<y>> shoot = new LinkedHashMap<am, List<y>>();
        /** 0-7 step that way, 8 stay here, 9 go for them while shooting, 10+ shoot this one. */
        void add(a me, y u, Mind m, View v, int what, int tick) {
            am target = what >= STEPS ? v.foes[what - STEPS] : null;
            boolean same = what == m.act && target == m.target;
            if (what == 9) {
                push.add(u);
                px += v.tx;
                py += v.ty;
                if (!same || tick - m.told >= 160) fresh++;
                m.act = 9;
                m.target = null;
                if (!same) m.told = tick;
                minds.add(m);
                return;
            }
            if (same && (what == 8 || tick - m.told < (what < 8 ? 40 : 100))) return;
            m.act = what;
            m.target = target;
            m.told = tick;
            List<y> one = Collections.singletonList(u);
            if (what < 8)
                Game.move(me, one, u.eo + turnX(v, what) * 80, u.ep + turnY(v, what) * 80);
            else if (what == 8)
                Game.move(me, one, u.eo, u.ep);
            else {
                List<y> l = shoot.get(target);
                if (l == null) shoot.put(target, l = new ArrayList<y>());
                l.add(u);
            }
        }
        private final List<Mind> minds = new ArrayList<Mind>();
        void send(a me, int tick) {
            for (Map.Entry<am, List<y>> e : shoot.entrySet()) Game.attack(me, e.getValue(), e.getKey());
            if (push.isEmpty() || fresh == 0) return;
            // newcomers join the push; those already in it are only told again once in a while
            boolean all = false;
            for (Mind m : minds)
                if (tick - m.told >= 160) all = true;
            List<y> l = new ArrayList<y>();
            for (int k = 0; k < push.size(); k++)
                if (all || minds.get(k).told == tick) {
                    l.add(push.get(k));
                    minds.get(k).told = tick;
                }
            Game.attackMove(me, l, px / push.size(), py / push.size());
        }
    }
    static int best(float[] l) {
        int b = 0;
        for (int k = 1; k < ACTS; k++)
            if (l[k] > l[b]) b = k;
        return b;
    }
}
