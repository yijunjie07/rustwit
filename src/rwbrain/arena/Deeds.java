package rwbrain.arena;

import com.corrodinggames.rts.game.units.am;
import java.io.*;
import java.util.*;

/** Training only: what did every single unit achieve? Counts the worth it shot away from the enemy, and when it was lost. */
public final class Deeds {
    private static final class Life {
        String type;
        int team, cost, born, died = -1;
        double dealt;
    }
    /** Training ground: what each unit shot away since the last look, by the same measure as its pay. */
    public static Map<am, Double> credit;
    private static final Map<am, Life> ALL = new LinkedHashMap<am, Life>();
    private static float had;
    /** Before and after every hit; the difference is the damage that really went through. */
    public static void before(Object victim) {
        am v = (am) victim;
        had = v == null ? 0 : v.cu + v.cx;
    }
    public static void hurt(Object victim, Object by) {
        float damage = had - ((am) victim).cu - ((am) victim).cx;
        if (damage > 0 && Boolean.getBoolean("rwbrain.deeds")) {
            am q = (am) victim;
            String k = by == null          ? "nobody"
                    : !(by instanceof am)  ? by.getClass().getName()
                    : ALL.get(by) == null  ? "unknown unit " + ((am) by).r().i()
                    : ((am) by).bX == q.bX ? "own side"
                                           : "ok";
            Double c = WHY.get(k);
            WHY.put(k, (c == null ? 0 : c) + damage / Math.max(1, q.cv) * q.r().c());
        }
        if (damage <= 0 || !(by instanceof am)) return;
        am v = (am) victim, a = (am) by;
        if (v.bX == null || a.bX == null || !a.bX.c(v.bX) || v.cv <= 0) return;
        if (credit != null) {
            Double c = credit.get(a);
            double q = v.r().c() * (.7 * Math.min(1, damage / v.cv) + (v.cu <= 0 && had > 0 ? .3 : 0));
            credit.put(a, c == null ? q : c + q);
            return;
        }
        double worth = Math.min(1, damage / v.cv) * v.r().c();
        Life l = ALL.get(a);
        if (l != null) l.dealt += worth;
        if (FATES) {
            mark(a.eh)[0] += worth;
            mark(v.eh)[1] += worth;
            shot(a, v, worth);
        }
    }
    /** -Drwbrain.fates: who dealt and who lost how much, every five seconds (bench/squads.py adds it up per squad). */
    private static final boolean FATES = Boolean.getBoolean("rwbrain.fates");
    private static final Map<Long, double[]> CELLS = new LinkedHashMap<Long, double[]>();
    private static final StringBuilder HITS = new StringBuilder();
    private static int now, cell;
    /** Who brought down whom, and who helped: second, team, id, type and cost of the lost one, then shooter:percent for each. */
    private static final Map<am, Map<Long, Double>> WOUNDS = new HashMap<am, Map<Long, Double>>();
    private static final StringBuilder KILLS = new StringBuilder();
    private static void shot(am a, am v, double worth) {
        Map<Long, Double> m = WOUNDS.get(v);
        if (m == null) WOUNDS.put(v, m = new TreeMap<Long, Double>());
        Double c = m.get(a.eh);
        m.put(a.eh, c == null ? worth : c + worth);
        if (v.cu > 0) return;
        WOUNDS.remove(v);
        double all = 0;
        for (double q : m.values()) all += q;
        KILLS.append(now / 60).append(',').append(v.bX.k).append(',').append(v.eh).append(',').append(v.r().i()).append(',');
        KILLS.append(v.r().c()).append(',');
        for (Map.Entry<Long, Double> e : m.entrySet())
            KILLS.append(e.getKey()).append(':').append(Math.round(100 * e.getValue() / Math.max(1e-9, all))).append(' ');
        KILLS.append('\n');
    }
    private static double[] mark(long id) {
        if (now / 300 != cell) flush();
        double[] c = CELLS.get(id);
        if (c == null) CELLS.put(id, c = new double[2]);
        return c;
    }
    private static void flush() {
        for (Map.Entry<Long, double[]> e : CELLS.entrySet())
            HITS.append(cell * 5)
                    .append(',')
                    .append(e.getKey())
                    .append(',')
                    .append(Math.round(e.getValue()[0]))
                    .append(',')
                    .append(Math.round(e.getValue()[1]))
                    .append('\n');
        CELLS.clear();
        cell = now / 300;
    }
    static void born(am u, int team, int tick) {
        Life l = new Life();
        l.type = u.r().i();
        l.team = team;
        l.cost = u.r().c();
        l.born = tick;
        ALL.put(u, l);
    }
    static void watch(int tick) {
        now = tick;
        for (Map.Entry<am, Life> e : ALL.entrySet())
            if (e.getValue().died < 0 && e.getKey().bV) e.getValue().died = tick;
    }
    private static final Map<String, Double> WHY = new TreeMap<String, Double>();
    static void write() throws IOException {
        if (!WHY.isEmpty()) {
            double lost = 0;
            for (Life l : ALL.values())
                if (l.died >= 0) lost += l.cost;
            System.out.println("DEEDS lost=" + Math.round(lost) + " " + WHY);
        }
        String dir = System.getProperty("rwbrain.log");
        if (dir == null || !Boolean.getBoolean("rwbrain.rows")) return;
        new File(dir).mkdirs();
        PrintWriter o = new PrintWriter(new OutputStreamWriter(new FileOutputStream(new File(dir, "deeds.csv")), "UTF-8"));
        for (Life l : ALL.values())
            o.println(l.team + "," + l.type + "," + l.cost + "," + l.born / 60 + "," + (l.died < 0 ? -1 : l.died / 60) + ","
                    + Math.round(l.dealt));
        o.close();
        if (!FATES) return;
        flush();
        o = new PrintWriter(new OutputStreamWriter(new FileOutputStream(new File(dir, "hits.csv")), "UTF-8"));
        o.print(HITS);
        o.close();
        o = new PrintWriter(new OutputStreamWriter(new FileOutputStream(new File(dir, "kills.csv")), "UTF-8"));
        o.print(KILLS);
        o.close();
        o = new PrintWriter(new OutputStreamWriter(new FileOutputStream(new File(dir, "units.csv")), "UTF-8"));
        for (Map.Entry<am, Life> e : ALL.entrySet()) {
            Life l = e.getValue();
            o.println(e.getKey().eh + "," + l.team + "," + l.type + "," + l.cost + "," + l.born / 60 + ","
                    + (l.died < 0 ? -1 : l.died / 60) + "," + Math.round(l.dealt));
        }
        o.close();
    }
}
