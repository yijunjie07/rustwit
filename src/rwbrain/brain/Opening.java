package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import java.util.*;

/**
 * The plain facts of an opening that anybody can read off the map before the first move: is there a way over land, how far is it,
 * who is closer to which pools, how big is the map. The same numbers as in bench/starts.py and bench/world.py.
 */
final class Opening {
    static final int K = 10, CELL = 40;
    private static final float FAR = 9000, NONE = Float.POSITIVE_INFINITY;
    final float[] f = new float[K];
    final boolean land, hover;
    private final float middle, second;
    private final int w, h;

    Opening(a me, float x, float y, float ex, float ey, List<float[]> pools) {
        w = (int) Math.ceil((Game.width() - CELL / 2) / CELL);
        h = (int) Math.ceil((Game.height() - CELL / 2) / CELL);
        boolean[] dry = new boolean[w * h], any = new boolean[w * h];
        for (int j = 0; j < h; j++)
            for (int i = 0; i < w; i++) {
                float px = CELL / 2 + i * CELL, py = CELL / 2 + j * CELL;
                dry[j * w + i] = me.a(px, py, px, py, Game.LAND);
                any[j * w + i] = dry[j * w + i] || me.a(px, py, px, py, Game.WATER);
            }
        float[] mine = walk(dry, x, y), theirs = walk(dry, ex, ey), over = walk(any, x, y);
        float way = near(mine, ex, ey), line = Game.dist(x, y, ex, ey);
        land = way < NONE;
        hover = near(over, ex, ey) < NONE;
        List<Float> p = new ArrayList<Float>(), q = new ArrayList<Float>();
        int closer = 0, between = 0;
        for (float[] o : pools) {
            float s = near(mine, o[0], o[1]), t = near(theirs, o[0], o[1]);
            if (Math.min(s, t) == NONE) continue;
            s = Math.min(s, FAR);
            t = Math.min(t, FAR);
            p.add(s);
            q.add(t);
            float d = (t - s) / 1000;
            if (d > .4f)
                closer++;
            else if (d >= -.4f)
                between++;
        }
        Collections.sort(p);
        Collections.sort(q);
        float[] n = new float[3];
        for (int k = 0; k < 3; k++) n[k] = k < p.size() ? (q.get(k) - p.get(k)) / 1000 : 0;
        middle = between;
        second = n[1];
        float[] v = {1, land ? 0 : 1, land ? (Math.min(Math.min(way, FAR) / 1000, 6) - 2.3f) / 1.5f : 0,
                (Math.min(line / 1000, 5) - 2.3f) / 1.1f, (Math.min(closer, 14) - 5) / 4f, (Math.min(between, 10) - 2.4f) / 3,
                n[1] / .15f, n[2] / .21f, (Math.min(Game.width() * Game.height() / 1e7f, 4) - 1.3f) / 1.1f,
                land || hover ? 0 : 1};
        for (int k = 0; k < K; k++) f[k] = Math.max(-2, Math.min(2, v[k]));
    }
    /** For the review. */
    String words() {
        String r = land ? f[2] < -.6f ? "两家离得很近"
                        : f[2] > .9f  ? "两家离得很远"
                                      : "陆路能走到对方家"
                : hover ? "陆路不通，要靠气垫、船或飞机"
                        : "只有飞机到得了对方家";
        if (second < -.12f) r += "，近处的矿对方更顺手";
        if (second > .12f) r += "，近处的矿我更顺手";
        if (middle >= 4) r += "，中间有 " + (int) middle + " 口矿要抢";
        return r;
    }

    private float near(float[] d, float x, float y) {
        int i = (int) (x / CELL), j = (int) (y / CELL);
        float r = NONE;
        for (int b = Math.max(0, j - 2); b < Math.min(h, j + 3); b++)
            for (int a = Math.max(0, i - 2); a < Math.min(w, i + 3); a++) r = Math.min(r, d[b * w + a]);
        return r;
    }
    /** How far it is to every cell, stepping to the eight neighbours. */
    private float[] walk(final boolean[] ok, float x, float y) {
        final float[] d = new float[w * h];
        Arrays.fill(d, NONE);
        int from = Math.min(h - 1, (int) (y / CELL)) * w + Math.min(w - 1, (int) (x / CELL));
        d[from] = 0;
        PriorityQueue<double[]> q = new PriorityQueue<double[]>(256, new Comparator<double[]>() {
            public int compare(double[] a, double[] b) { return Double.compare(a[0], b[0]); }
        });
        q.add(new double[] {0, from});
        while (!q.isEmpty()) {
            double[] t = q.poll();
            int c = (int) t[1], cx = c % w, cy = c / w;
            if (t[0] > d[c] + 1e-3) continue;
            for (int j = -1; j < 2; j++)
                for (int i = -1; i < 2; i++) {
                    int nx = cx + i, ny = cy + j;
                    if (i == 0 && j == 0 || nx < 0 || ny < 0 || nx >= w || ny >= h || !ok[ny * w + nx]) continue;
                    float e = d[c] + (i != 0 && j != 0 ? CELL * 1.414f : CELL);
                    if (e < d[ny * w + nx] - 1e-3f) {
                        d[ny * w + nx] = e;
                        q.add(new double[] {e, ny * w + nx});
                    }
                }
        }
        return d;
    }
}
