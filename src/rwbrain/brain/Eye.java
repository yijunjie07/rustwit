package rwbrain.brain;

import java.io.*;
import java.util.*;

/**
 * Looks at the opening and decides how to play this game: starting from a way that is good in general, a few learned steps, each
 * pointing to where games with such an opening were won more often (bench/world.py). Nothing in here says what is good on water;
 * the steps were learned from thousands of games on hundreds of openings. The same arithmetic as in bench/world.py, file made by
 * bench/eye.py.
 */
final class Eye {
    static final int MAGIC = 0x45594553;
    private final int dim, main;
    private final int[] at;
    private final float[][] start, axes, role;
    private final float[] size, sd;
    private final float[][][] pull;
    private final float[][] curb;
    private final float step, fact;
    private final String[] genes, flags;
    private final float[] base, by, rest;
    private final boolean[] never;
    private final String[] habits;
    private final float[][] shows;

    Eye(DataInputStream i) throws IOException {
        dim = i.readInt();
        at = new int[i.readInt()];
        for (int k = 0; k < at.length; k++) at[k] = i.readInt();
        main = at[1];
        step = i.readFloat();
        fact = i.readFloat();
        start = table(i);
        size = table(i)[0];
        axes = table(i);
        sd = table(i)[0];
        role = table(i);
        pull = new float[i.readInt()][][];
        curb = new float[pull.length][];
        for (int k = 0; k < pull.length; k++) {
            pull[k] = table(i);
            curb[k] = table(i)[0];
        }
        genes = new String[i.readInt()];
        base = new float[genes.length];
        by = new float[genes.length];
        rest = new float[genes.length];
        for (int k = 0; k < genes.length; k++) {
            genes[k] = i.readUTF();
            base[k] = i.readFloat();
            by[k] = i.readFloat();
            rest[k] = i.readFloat();
        }
        flags = new String[i.readInt()];
        never = new boolean[flags.length];
        for (int k = 0; k < flags.length; k++) {
            flags[k] = i.readUTF();
            never[k] = i.readBoolean();
        }
        habits = new String[i.readInt()];
        for (int k = 0; k < habits.length; k++) habits[k] = i.readUTF();
        shows = table(i);
        wet = i.available() > 0 ? i.readUTF() : "";
    }
    /** More genes where there is no way to them over land: crossing the water is of no use, and does harm, anywhere else. */
    final String wet;
    private static float[][] table(DataInputStream i) throws IOException {
        float[][] r = new float[i.readInt()][i.readInt()];
        for (float[] p : r)
            for (int k = 0; k < p.length; k++) p[k] = i.readFloat();
        return r;
    }

    /** What of a point really has an effect, every part about 1 in size (atlas_fit.effect). */
    private double[] effect(double[] z) {
        double[] e = new double[dim];
        double share = 0, far = z[at[6] + 2], keep = 0;
        for (int k = at[4]; k < at[5]; k++) share += z[k] / (at[5] - at[4]);
        for (int k = 0; k < flags.length; k++)
            if (flags[k].equals("keep")) keep = z[at[6] + k];
        for (int k = 0; k < at[1]; k++) e[k] = z[k] / 3.3;
        for (int k = at[1]; k < at[2]; k++) e[k] = z[k] * share / 1.5;
        for (int k = at[2]; k < at[3]; k++) e[k] = z[k] / 2;
        for (int k = at[3]; k < at[4]; k++) e[k] = z[k] * share / .8;
        for (int k = at[4]; k < at[5]; k++) e[k] = z[k] / .27;
        for (int k = at[5]; k < at[6]; k++) e[k] = z[k];
        for (int k = at[6]; k < at[7]; k++) e[k] = 2 * z[k] * (flags[k - at[6]].equals("ahead") ? keep : 1);
        e[at[7]] = z[at[7]] / .2;
        e[at[7] + 1] = z[at[7] + 1] * far;
        for (int k = at[7] + 2; k < at[8]; k++) e[k] = z[k] / 1.5;
        for (int k = at[8]; k < dim; k++) e[k] = Math.min(z[k], 3);
        return e;
    }
    private double worth(double[] z, double[] g, float[] q) {
        double[] e = effect(z);
        double r = 0;
        for (int k = 0; k < dim; k++) r += e[k] * g[k] - e[k] * e[k] * q[k];
        return r;
    }
    double[] look(float[] f) {
        double[] z = new double[dim];
        for (int k = 0; k < dim; k++) z[k] = start[f[1] > 0 ? 1 : 0][k];
        for (int r = 0; r < pull.length; r++) {
            double[] g = new double[dim], d = new double[dim];
            for (int k = 0; k < f.length; k++)
                for (int j = 0; j < dim; j++) g[j] += f[k] * pull[r][k][j];
            double norm = 0;
            for (int j = 0; j < dim; j++) {
                double was = z[j];
                z[j] = was + 1e-2;
                double up = worth(z, g, curb[r]);
                z[j] = was - 1e-2;
                d[j] = (up - worth(z, g, curb[r])) / 2e-2 * size[j];
                z[j] = was;
                norm += d[j] * d[j];
            }
            for (int j = 0; j < dim; j++) z[j] += step * d[j] / (Math.sqrt(norm) + 1e-9) * size[j];
            for (int k = at[4]; k < at[5]; k++) z[k] = Math.max(0, Math.min(.9, z[k]));
            for (int k = at[6]; k < at[7]; k++) z[k] = never[k - at[6]] ? 0 : Math.max(0, Math.min(1, z[k]));
            z[at[7]] = 0;
        }
        for (int k = 0; k < dim; k++) z[k] = Math.round(z[k] * 100) / 100.0;
        return z;
    }

    /** From the point to what the brain understands: the tempers of buyer and general, the places, the numbers. */
    void way(double[] z, float[][] buy, float[][] go, float[][] second, float[][] site) {
        double[] w = new double[axes.length];
        for (int k = 0; k < w.length; k++) {
            for (int j = 0; j < main; j++) w[k] += axes[k][j] * z[j];
            w[k] = Math.round(w[k] * sd[k] * 100) / 100.0;
        }
        for (int p = 0; p < 3; p++) {
            for (int k = 0; k < Buyer.A; k++) buy[p][k] = (float) w[Buyer.A * p + k];
            for (int k = at[7] + 1; k < at[8]; k++) buy[p][Buyer.A + k - at[7] - 1] = (float) (fact * z[k]);
            for (int k = 0; k < General.C; k++) {
                int c = 3 * Buyer.A + General.C * p + k;
                double extra = 0;
                for (int j = at[1]; j < at[2]; j++) extra += role[c - 3 * Buyer.A][j - at[1]] * z[j];
                go[p][k] = (float) w[c];
                second[p][k] = (float) (w[c] + extra * sd[c]);
            }
            for (int k = at[2]; k < at[3]; k++) go[p][General.C + k - at[2]] = (float) (fact * z[k]);
            for (int k = at[3]; k < at[4]; k++) second[p][General.C + k - at[3]] = (float) (fact * z[k]);
            if (z[dim - 1] < 6)
                for (int k = at[8]; k < dim; k++) site[p][k - at[8]] = (float) (2 * z[k]);
        }
    }
    String numbers(double[] z) {
        StringBuilder r = new StringBuilder();
        for (int k = 0; k < genes.length; k++) {
            double v = z[at[5] + k];
            r.append(genes[k]).append('=').append(
                    rest[k] != 0 && v >= rest[k] ? "0" : String.format(Locale.ROOT, "%.4g", base[k] * Math.pow(2, by[k] * v)));
            r.append(',');
        }
        String[] split = {"splitSlow", "splitFast", "splitHover"};
        for (int k = 0; k < 3; k++) r.append(split[k]).append('=').append(z[at[4] + k]).append(',');
        for (int k = 0; k < flags.length; k++) r.append(flags[k]).append('=').append(Math.round(z[at[6] + k])).append(',');
        return r.append("fund=").append(z[at[7]]).toString();
    }
    /** What one will most likely see her do more or less than usual. */
    String words(double[] z) {
        final double[] v = new double[habits.length];
        List<Integer> o = new ArrayList<Integer>();
        for (int k = 0; k < v.length; k++) {
            for (int j = 0; j < dim; j++) v[k] += z[j] * shows[j][k];
            o.add(k);
        }
        Collections.sort(o, new Comparator<Integer>() {
            public int compare(Integer a, Integer b) { return Double.compare(Math.abs(v[b]), Math.abs(v[a])); }
        });
        StringBuilder r = new StringBuilder();
        for (int k = 0; k < Math.min(3, o.size()); k++)
            r.append(k > 0 ? "，" : "").append(habits[o.get(k)].split("\\|")[v[o.get(k)] > 0 ? 0 : 1]);
        return r.toString();
    }
}
