package rwbrain.brain;

import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.y;
import java.util.*;

/**
 * Training only: what is an order to the army worth? At one moment the land army is split at random into one to three groups,
 * each is sent to a random place this team knows about, and kept at it for a while; then the usual command takes over again.
 * Nothing here knows a tactic. -Drwbrain.trial.N = "seed:second:seconds"; the same seed at the same moment always gives the same
 * orders (bench/orders.py).
 */
final class Trial {
    static final Trial[] OF = new Trial[128];
    private static final class Group {
        final List<y> us = new ArrayList<y>();
        float x, y;
    }
    private final Brain b;
    private final long seed;
    private final int from, until;
    private List<Group> groups;
    private final Set<am> held = Collections.newSetFromMap(new IdentityHashMap<am, Boolean>());
    private int next;

    private Trial(Brain b, String[] p) {
        this.b = b;
        seed = Long.parseLong(p[0]);
        from = Integer.parseInt(p[1]) * 60;
        until = from + Integer.parseInt(p[2]) * 60;
    }
    static void of(Brain b) {
        String s = System.getProperty("rwbrain.trial." + b.me.k, "");
        OF[b.me.k] = s.isEmpty() ? null : new Trial(b, s.split(":"));
    }
    /** The usual command has no say over these units for now; the small net still handles them in a fight. */
    List<y> filter(List<y> us) {
        if (held.isEmpty() || Handling.OF[b.me.k] != null && Handling.OF[b.me.k].speaking) return us;
        List<y> r = new ArrayList<y>();
        for (y u : us)
            if (!held.contains(u)) r.add(u);
        return r;
    }
    void step(int tick) {
        if (tick < from || tick < next) return;
        next = tick + 40;
        held.clear();
        if (tick >= until) {
            next = Integer.MAX_VALUE;
            return;
        }
        if (groups == null) draw();
        for (Group g : groups) {
            for (Iterator<y> it = g.us.iterator(); it.hasNext();) {
                y u = it.next();
                if (u.bV || u.bX != b.me) it.remove();
            }
            Game.attackMove(b.me, g.us, g.x, g.y);
        }
        for (Group g : groups) held.addAll(g.us);
    }
    private void draw() {
        Random r = new Random(new Random(seed * 0x9E3779B97F4A7C15L).nextLong()); // neighbouring seeds must not look alike
        groups = new ArrayList<Group>();
        List<y> army = new ArrayList<y>(b.eyes.army);
        final double turn = r.nextDouble() * Math.PI * 2;
        final float cos = (float) Math.cos(turn), sin = (float) Math.sin(turn);
        Collections.sort(army, new Comparator<y>() { // neighbours end up in the same group
            public int compare(y p, y q) { return Float.compare(p.eo * cos + p.ep * sin, q.eo * cos + q.ep * sin); }
        });
        int n = Math.min(army.size(), 1 + r.nextInt(3));
        for (int k = 0, at = 0; k < n; k++) {
            int end = k == n - 1 ? army.size()
                                 : Math.min(army.size() - (n - 1 - k), at + 1 + r.nextInt(Math.max(1, army.size() - at)));
            Group g = new Group();
            g.us.addAll(army.subList(at, end));
            at = end;
            float[] p = place(g.us.get(0), r);
            g.x = p[0];
            g.y = p[1];
            groups.add(g);
        }
        StringBuilder s = new StringBuilder("TRIAL");
        for (Group g : groups) s.append(' ').append(g.us.size()).append('>').append((int) g.x).append(',').append((int) g.y);
        System.out.println(s);
    }
    /** Home, a mine, or anything of the enemy's we have seen; each as likely as the next, as long as it can be walked to. */
    private float[] place(y lead, Random r) {
        List<float[]> all = new ArrayList<float[]>(b.macro.pools);
        if (b.eyes.home != null) all.add(new float[] {b.eyes.home.eo, b.eyes.home.ep + 120});
        all.add(new float[] {b.enemyX, b.enemyY});
        for (Eyes.Seen s : b.eyes.memory.values())
            if (s.info.building || s.info.builder) all.add(new float[] {s.x, s.y});
        for (Iterator<float[]> it = all.iterator(); it.hasNext();) {
            float[] p = it.next();
            if (!Game.reach(b.me, lead.eo, lead.ep, p[0], p[1], lead.h())) it.remove();
        }
        return all.isEmpty() ? new float[] {lead.eo, lead.ep} : all.get(r.nextInt(all.size()));
    }
}
