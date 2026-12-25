package rwbrain.brain;

import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/**
 * What does the enemy have behind the fog? Remembers everything ever seen of them and estimates their whole force from that.
 *  How to conclude from one to the other is learned (bench/guess.py), -Drwbrain.guess.N = file; it never looks behind the fog
 * itself.
 */
final class Guess {
    /** light tanks, heavy tanks, long range, hover, air, sea, turrets, anything that can shoot at aircraft */
    static final int K = 8, E = 3 * K + 10;
    private final Brain b;
    private final List<Commander.Net> nets = new ArrayList<Commander.Net>();
    private final Map<Long, Info> ever = new HashMap<Long, Info>();
    private int next, looked, row = -1;
    private Writer out;
    float[] now = new float[K];

    Guess(Brain b) {
        this.b = b;
        KNOWS = System.getProperty("rwbrain.knows." + b.me.k, "");
        String f = System.getProperty("rwbrain.guess." + b.me.k, System.getProperty("rwbrain.guess", ""));
        if (f.length() > 0) try {
                BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(f), "UTF-8"));
                int n = Integer.parseInt(r.readLine().trim());
                for (int k = 0; k < n; k++) nets.add(new Commander.Net(r));
                r.close();
            } catch (IOException x) {
                throw new IllegalStateException("cannot read guess " + f, x);
            }
    }
    private static void add(float[] v, int at, Info i, float w) {
        if (i.combat)
            v[at + (i.flies ? 4 : i.naval ? 5 : i.range > 250 ? 2 : i.hover ? 3 : i.cost <= 450 ? 0 : 1)] += w;
        else if (i.turret)
            v[at + 6] += w;
        if (i.air && (i.combat || i.turret)) v[at + 7] += w;
    }
    private static float lg(double v) { return (float) Math.log(1 + Math.max(0, v) / 500); }
    private float[] evidence(int tick) {
        Eyes e = b.eyes;
        float[] v = new float[E];
        int k = 3 * K, land = 0, air = 0, sea = 0, mines = 0, builders = 0;
        for (Eyes.Seen s : e.memory.values()) {
            add(v, 0, s.info, s.info.cost);
            if (tick - s.tick < 60 * 45) add(v, 2 * K, s.info, s.info.cost);
            String n = s.info.name;
            if (n.startsWith("landFactory") || n.startsWith("mechFactory"))
                land++;
            else if (n.startsWith("airFactory"))
                air++;
            else if (n.startsWith("seaFactory"))
                sea++;
            if (s.info.extractor) mines++;
            if (s.info.builder) builders++;
        }
        for (Info i : ever.values()) add(v, K, i, i.cost);
        for (int i = 0; i < k; i++) v[i] = lg(v[i]);
        v[k++] = land;
        v[k++] = air;
        v[k++] = sea;
        v[k++] = mines;
        v[k++] = builders;
        v[k++] = Math.min(8, (tick - looked) / 3600f);
        v[k++] = tick / 36000f;
        v[k++] = b.macro.byLand ? 1 : 0;
        v[k++] = lg(e.armyPower);
        v[k] = Game.width() * Game.height() / 1e7f;
        return v;
    }
    /**
     * An experiment only, for two teams in the arena: what would it be worth to know everything? Or nothing?
     * -Drwbrain.knows.N=all, nothing
     */
    private final String KNOWS;
    private float[] force() {
        float[] own = new float[K];
        for (List<y> l : Arrays.asList(b.eyes.army, b.eyes.air, b.eyes.ships, b.eyes.turrets))
            for (y u : l) {
                Info i = Info.of(u);
                add(own, 0, i, i.cost);
            }
        return own;
    }
    void step(int tick) {
        Eyes e = b.eyes;
        for (Eyes.Seen s : e.visible) ever.put(s.unit.eh, s.info);
        if (Game.visible(b.me, b.enemyX, b.enemyY)) looked = tick;
        boolean log = Boolean.getBoolean("rwbrain.rows") && System.getProperty("rwbrain.log") != null && tick / 1800 != row;
        if (tick < next && !log) return;
        next = tick + 60;
        float[] v = evidence(tick);
        for (int k = 0; k < nets.size() && k < K; k++) now[k] = (float) Math.max(0, nets.get(k).run(v, NONE));
        if (KNOWS.length() > 0) {
            Brain foe = Brain.of(1 - b.me.k);
            float[] real = foe == null || KNOWS.equals("nothing") ? new float[K] : foe.guess.force();
            for (int k = 0; k < K; k++) now[k] = lg(real[k]);
        }
        if (!log) return;
        row = tick / 1800;
        float[] own = force(); // the referee's answer sheet for the other side
        try {
            if (out == null) {
                String d = System.getProperty("rwbrain.log");
                new File(d).mkdirs();
                out = new OutputStreamWriter(new FileOutputStream(new File(d, "team" + b.me.k + ".sight.csv")), "UTF-8");
            }
            StringBuilder s = new StringBuilder().append(row * 30);
            for (float x : v) s.append(',').append(Math.round(x * 100) / 100f);
            for (float x : own) s.append(',').append(Math.round(lg(x) * 100) / 100f);
            out.write(s.append('\n').toString());
            out.flush();
        } catch (IOException x) {
            row = Integer.MAX_VALUE;
        }
    }
    private static final float[] NONE = new float[0];
}
