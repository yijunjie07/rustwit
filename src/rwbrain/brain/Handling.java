package rwbrain.brain;

import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.y;
import java.io.File;
import java.util.*;

/**
 * Where the small net meets the real game: it takes a unit in hand when armed enemies are close, and gives it back when they are
 * gone or when the brain wants the unit elsewhere.
 */
final class Handling {
    static final Handling[] OF = new Handling[128];
    private final Brain b;
    private final Micro.Net net;
    private final Map<am, Micro.Mind> minds = new IdentityHashMap<am, Micro.Mind>();
    private final Map<am, Integer> away = new IdentityHashMap<am, Integer>();
    boolean speaking;
    int taken;
    Handling(Brain b) {
        this.b = b;
        Micro.Net n = null;
        String f = System.getProperty("rwbrain.micro." + b.me.k, System.getProperty("rwbrain.micro", ""));
        if (!f.isEmpty()) try {
                n = Micro.Net.load(new File(f));
            } catch (java.io.IOException e) {
                System.out.println("MICRO " + e);
            }
        net = n;
        OF[b.me.k] = n == null ? null : this;
        if (n != null && Boolean.getBoolean("rwbrain.sync"))
            Runtime.getRuntime().addShutdownHook(new Thread() {
                public void run() { System.out.println("MICRO took " + taken + " " + pace()); }
            });
    }

    /** They can hit each other; and a ship only counts for tanks that have it in range already, they will not get any closer. */
    private static boolean duel(y u, am f) {
        Info i = Info.of(u), q = Info.of(f);
        if (!i.hits(q) || !q.hits(i)) return false;
        float near = i.range + 60;
        return !q.naval || i.naval || i.hover || i.flies || Game.d2(f.eo, f.ep, u.eo, u.ep) < near * near;
    }
    /** Is the small net moving this unit right now? */
    boolean holds(y u) { return minds.containsKey(u); }

    void step(int tick) {
        if (net == null || b.eyes.home == null) return;
        if (tick % Micro.EVERY != 0) {
            if (at < now.size()) some(tick);
            return;
        }
        List<am> foes = new ArrayList<am>(), armed = new ArrayList<am>();
        for (Eyes.Seen s : b.eyes.visible)
            if (s.unit != null && !s.unit.bV && s.unit.cu > 0) {
                foes.add(s.unit);
                if (s.info.attacks) armed.add(s.unit);
            }
        List<y> army = b.eyes.army;
        now.clear();
        at = 0;
        all = new Micro.Orders();
        this.foes = foes;
        friends = new ArrayList<y>(army);
        if (!armed.isEmpty())
            for (y u : army) {
                if (u.bV || b.raids.has(u) || b.coach != null && b.coach.held.contains(u)) continue;
                Integer a = away.get(u);
                if (a != null && a > tick) continue;
                float reach = minds.containsKey(u) ? b.g.grab + 70 : b.g.grab;
                for (am f : armed)
                    if (Game.d2(f.eo, f.ep, u.eo, u.ep) < reach * reach && (b.g.duel < .5f || duel(u, f))) {
                        now.add(u);
                        break;
                    }
            }
        minds.keySet().retainAll(new HashSet<am>(now));
        if (away.size() > 400) away.clear();
        if (!now.isEmpty()) some(tick);
    }
    /** A big battle is thought through over a few frames, and the orders go out together at the end. */
    private static final int AT_ONCE = 60;
    private final List<y> now = new ArrayList<y>();
    private List<am> foes;
    private List<y> friends;
    private Micro.Orders all;
    private int at;
    private long spent, worst;
    private int turns;
    String pace() {
        return turns == 0 ? "" : String.format("%.2f ms, at worst %.2f ms, x %d", spent / 1e6 / turns, worst / 1e6, turns);
    }
    private void some(int tick) {
        for (Iterator<am> i = foes.iterator(); i.hasNext();)
            if (i.next().bV) i.remove();
        if (foes.isEmpty()) {
            at = now.size();
            return;
        }
        long t0 = System.nanoTime();
        int end = Math.min(now.size(), at + AT_ONCE);
        speaking = true;
        try {
            for (; at < end; at++) {
                y u = now.get(at);
                if (u.bV) continue;
                Integer a = away.get(u);
                if (a != null && a > tick) continue;
                Micro.Mind m = minds.get(u);
                if (m == null) minds.put(u, m = new Micro.Mind());
                Micro.View v = Micro.see(b.me, u, m, friends, foes, minds);
                if (v == null) continue;
                all.add(b.me, u, m, v, Micro.best(net.run(v)), tick);
                taken++;
            }
            if (at >= now.size()) all.send(b.me, tick);
        } finally {
            speaking = false;
        }
        long t = System.nanoTime() - t0;
        spent += t;
        turns++;
        if (turns > 200) worst = Math.max(worst, t);
    }
    /**
     * An order from the brain: "go and fight there" is what the unit is doing already; "go there" means it is wanted elsewhere.
     */
    List<y> filter(List<y> us, boolean leave) {
        if (speaking || minds.isEmpty()) return us;
        List<y> r = new ArrayList<y>();
        for (y u : us) {
            if (!minds.containsKey(u)) {
                r.add(u);
                continue;
            }
            if (leave) {
                minds.remove(u);
                away.put(u, Game.tick() + 90);
                r.add(u);
            }
        }
        return r;
    }
}
