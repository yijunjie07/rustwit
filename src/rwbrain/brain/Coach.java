package rwbrain.brain;

import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/**
 * Training only: somebody outside the game plays this team. Every so often the game stops, writes down what this team may know,
 * and waits for orders. Orders, one per line: "buy kind-or-=name:strength ...", "knob name=value,...", "army
 * charge|hold|small|big|bold|timid|free", "wait seconds", "alert seconds" (stop this often while armed enemies are near, and list
 * every unit), "unit 3,4|army|air move x y / fight x y / hit 17 / free": those units obey only the coach until freed.
 * -Drwbrain.coach.N = folder
 */
final class Coach {
    static Coach of(Brain b) {
        String d = System.getProperty("rwbrain.coach." + b.me.k, "");
        return d.isEmpty() ? null : new Coach(b, new File(d));
    }
    private final Brain b;
    private final File dir;
    private int next = 60 * 5, turn;
    String army = "";
    final List<String[]> buy = new ArrayList<String[]>();
    private final Map<String, Integer> lost = new TreeMap<String, Integer>(), had = new HashMap<String, Integer>();
    static final Coach[] OF = new Coach[128];
    final Set<am> held = Collections.newSetFromMap(new IdentityHashMap<am, Boolean>());
    private final Map<am, Integer> nr = new IdentityHashMap<am, Integer>();
    private final Map<Integer, am> by = new HashMap<Integer, am>();
    private boolean speaking;
    private int alert, last;
    private Coach(Brain b, File d) {
        this.b = b;
        dir = d;
        d.mkdirs();
        OF[b.me.k] = this;
    }
    List<y> filter(List<y> us) {
        if (speaking || held.isEmpty()) return us;
        List<y> r = new ArrayList<y>();
        for (y u : us)
            if (!held.contains(u)) r.add(u);
        return r;
    }
    private int id(am u) {
        Integer i = nr.get(u);
        if (i == null) {
            nr.put(u, i = nr.size() + 1);
            by.put(i, u);
        }
        return i;
    }
    private List<y> mine() {
        List<y> r = new ArrayList<y>(b.eyes.army);
        r.addAll(b.eyes.air);
        r.addAll(b.eyes.ships);
        return r;
    }
    private boolean contact() {
        for (Eyes.Seen s : b.eyes.visible)
            if (s.info.attacks && s.unit != null && !s.unit.bV)
                for (y u : mine())
                    if (Game.d2(u.eo, u.ep, s.unit.eo, s.unit.ep) < 420 * 420) return true;
        return false;
    }
    private void unit(String s) {
        String[] p = s.split("\\s+");
        List<y> us = new ArrayList<y>();
        if (p[0].equals("army"))
            us.addAll(b.eyes.army);
        else if (p[0].equals("air"))
            us.addAll(b.eyes.air);
        else
            for (String q : p[0].split(",")) {
                am u = by.get(Integer.parseInt(q));
                if (u instanceof y && u.bX == b.me && !u.bV) us.add((y) u);
            }
        if (us.isEmpty()) return;
        if (p[1].equals("free")) {
            held.removeAll(us);
            return;
        }
        held.addAll(us);
        speaking = true;
        try {
            if (p[1].equals("hit")) {
                am t = by.get(Integer.parseInt(p[2]));
                boolean seen = false;
                for (Eyes.Seen q : b.eyes.visible)
                    if (q.unit == t) seen = true;
                if (seen && !t.bV) Game.attack(b.me, us, t);
            } else if (p[1].equals("move"))
                Game.move(b.me, us, Float.parseFloat(p[2]), Float.parseFloat(p[3]));
            else
                Game.attackMove(b.me, us, Float.parseFloat(p[2]), Float.parseFloat(p[3]));
        } finally {
            speaking = false;
        }
    }
    private String close() {
        StringBuilder s = new StringBuilder();
        if (b.eyes.home != null)
            s.append(String.format(
                    "  home %.0f,%.0f  enemy base %.0f,%.0f\n", b.eyes.home.eo, b.eyes.home.ep, b.enemyX, b.enemyY));
        s.append("  our units:");
        for (y u : mine()) {
            Info i = Info.of(u);
            s.append(String.format(" [%d %s %.0f,%.0f hp%.0f/%.0f r%.0f%s]", id(u), i.name, u.eo, u.ep, u.cu, u.cv, i.range,
                    held.contains(u) ? " mine" : ""));
        }
        s.append("\n  seen now:");
        for (Eyes.Seen q : b.eyes.visible)
            if (q.unit != null && !q.unit.bV)
                s.append(String.format(" [%d %s %.0f,%.0f hp%.0f/%.0f%s]", id(q.unit), q.info.name, q.unit.eo, q.unit.ep,
                        q.unit.cu, q.unit.cv, q.info.attacks ? " r" + (int) q.info.range : ""));
        return s.append('\n').toString();
    }
    void step(int tick) {
        if (tick < next && !(alert > 0 && tick >= last + 60 * alert && contact())) return;
        last = tick;
        turn++;
        held.retainAll(new ArrayList<y>(mine()));
        int pause = 45;
        try {
            File tmp = new File(dir, "tmp");
            PrintWriter w = new PrintWriter(tmp, "UTF-8");
            w.print(report(tick));
            if (alert > 0) w.print(close());
            w.close();
            tmp.renameTo(new File(dir, "report-" + turn + ".txt"));
            File o = new File(dir, "order-" + turn + ".txt");
            long t = System.currentTimeMillis();
            while (!o.exists()) {
                if (System.currentTimeMillis() - t > 1800000) {
                    System.out.println("COACH gone");
                    System.exit(3);
                }
                Thread.sleep(50);
            }
            BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(o), "UTF-8"));
            for (String s; (s = r.readLine()) != null;) {
                String[] p = s.trim().split("\\s+", 2);
                if (p.length < 2) continue;
                if (p[0].equals("buy")) {
                    buy.clear();
                    if (!p[1].equals("free"))
                        for (String q : p[1].split("\\s+")) buy.add(q.split(":"));
                } else if (p[0].equals("knob"))
                    b.g.set(p[1]);
                else if (p[0].equals("army"))
                    army = p[1].equals("free") ? "" : p[1];
                else if (p[0].equals("alert"))
                    alert = Integer.parseInt(p[1]);
                else if (p[0].equals("unit"))
                    unit(p[1]);
                else if (p[0].equals("wait"))
                    pause = Integer.parseInt(p[1]);
            }
            r.close();
        } catch (Exception x) {
            System.out.println("COACH " + x);
        }
        next = tick + 60 * pause;
    }
    private static void put(Map<String, Integer> m, String k) {
        Integer n = m.get(k);
        m.put(k, n == null ? 1 : n + 1);
    }
    private String report(int tick) {
        Eyes e = b.eyes;
        StringBuilder s = new StringBuilder();
        Map<String, Integer> us = new TreeMap<String, Integer>(), seen = new TreeMap<String, Integer>(),
                             base = new TreeMap<String, Integer>();
        float mine = 0, x = 0, y = 0, n = 0;
        for (List<y> l : Arrays.asList(e.buildings, e.builders, e.scouts, e.ferries, e.army, e.air, e.ships))
            for (y u : l) {
                put(us, Info.of(u).name);
                if (Info.of(u).combat) {
                    mine += Info.power(u);
                    x += u.eo;
                    y += u.ep;
                    n++;
                }
            }
        float close = 0;
        for (Eyes.Seen q : e.memory.values()) {
            put(q.info.building ? base : seen, q.info.name + (q.visible ? "" : "?"));
            if (e.home != null && q.info.combat && Game.dist(q.x, q.y, e.home.eo, e.home.ep) < 700) close += q.power;
        }
        s.append(String.format("%d:%02d money %d income %.0f/s army %.0f state=%s threat=%.0f", tick / 3600, tick / 60 % 60,
                (int) b.me.o, e.income(), mine, b.army.state, b.army.threat));
        if (n > 0 && e.home != null) {
            float d = Game.dist(e.home.eo, e.home.ep, b.enemyX, b.enemyY);
            s.append(String.format(" army is %.0f%% of the way (distance %.0f, by land %s)",
                    100 * Game.dist(x / n, y / n, e.home.eo, e.home.ep) / d, d,
                    Game.reach(b.me, e.home.eo, e.home.ep, b.enemyX, b.enemyY, Game.LAND)));
        }
        int open = 0;
        for (int k = 0; k < b.macro.pools.size(); k++)
            if (b.macro.open(k, tick)) open++;
        return s.append(" free mines ")
                .append(open)
                .append("\n  us   ")
                .append(us)
                .append("\n  foe  ")
                .append(seen)
                .append("  near our base ")
                .append((int) close)
                .append("\n  foe buildings ")
                .append(base)
                .append('\n')
                .toString();
    }
}
