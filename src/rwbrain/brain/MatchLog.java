package rwbrain.brain;

import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.y;
import java.io.*;
import java.util.*;

/** One JSON line every 10 game seconds: what we knew, what we were doing. No names, no chat. */
final class MatchLog {
    private static final String DIR = System.getProperty("rwbrain.log");
    /** Games with other people are only kept when the player chose so. */
    private static final boolean NET = Boolean.getBoolean("rwbrain.log.net");
    private final Brain b;
    private Writer out, tale;
    private int next, check;
    private boolean over;
    MatchLog(Brain b) { this.b = b; }

    void step(int tick) {
        if (DIR == null || over || tick < next) return;
        if (!NET && com.corrodinggames.rts.gameFramework.l.B().bX.B) {
            next = Integer.MAX_VALUE;
            return;
        }
        next = tick + 600;
        try {
            if (out == null) {
                new File(DIR).mkdirs();
                String name = new java.text.SimpleDateFormat("yyyy-MM-dd_HH-mm-ss").format(new Date()) + "-team" + b.me.k;
                out = new OutputStreamWriter(new FileOutputStream(new File(DIR, name + ".jsonl")), "UTF-8");
                tale = new OutputStreamWriter(new FileOutputStream(new File(DIR, name + "-复盘.txt")), "UTF-8");
                out.write("{\"format\":1,\"brain\":\"" + clean(System.getProperty("rwbrain.version", "dev")) + "\",\"name\":\""
                        + clean(new File(String.valueOf(com.corrodinggames.rts.gameFramework.l.B().dl))
                                        .getName()
                                        .replaceAll("\\.tmx$", ""))
                        + "\",\"level\":"
                        + (b.me.z != null ? b.me.z.intValue() : com.corrodinggames.rts.gameFramework.l.B().bQ.aiDifficulty)
                        + ",\"against\":" + human(true) + ",\"with\":" + human(false) + ",\"map\":[" + (int) Game.width() + ","
                        + (int) Game.height() + "],\"pools\":" + Game.pools().size() + ",\"ground\":\"" + ground() + "\"}\n");
            }
            if (b.story.pending.length() > 0) {
                tale.write(b.story.pending.toString());
                tale.flush();
                b.story.pending.setLength(0);
            }
            Eyes e = b.eyes;
            StringBuilder s = new StringBuilder("{\"t\":" + tick / 60 + ",\"money\":" + (int) b.me.o + ",\"goal\":\""
                    + b.macro.goal + "\",\"state\":\"" + b.army.state + "\",\"target\":[" + (int) b.army.targetX + ","
                    + (int) b.army.targetY + "],\"threat\":" + (int) b.army.threat);
            s.append(",\"power\":" + (int) e.armyPower + ",\"seenPower\":" + (int) e.enemyArmy() + ",\"fights\":" + b.army.fights
                    + ",\"badFights\":" + b.army.badFights + ",\"idleFac\":" + b.macro.idleFactorySamples
                    + ",\"facSamples\":" + b.macro.factorySamples);
            TreeMap<String, Integer> own = new TreeMap<String, Integer>(), seen = new TreeMap<String, Integer>();
            for (List<y> l : Arrays.asList(e.buildings, e.builders, e.army, e.air, e.ships, e.ferries, e.scouts))
                for (y u : l) add(own, Info.of(u).name + (u.bT() ? "" : "*"));
            for (Eyes.Seen o : e.memory.values()) add(seen, o.info.name);
            s.append(",\"own\":")
                    .append(json(own))
                    .append(",\"seen\":")
                    .append(json(seen))
                    .append(",\"real\":")
                    .append(json(real()));
            if (!Boolean.getBoolean("rwbrain.rows")) everything(s);
            s.append("}\n");
            out.write(s.toString());
            out.flush();
        } catch (IOException x) {
            next = Integer.MAX_VALUE;
        }
    }
    /**
     * Who won, by the same rule as the arena: a side without a single unit is out. Written down only, the brain never reads it.
     */
    void finish(int tick) {
        if (out == null || over || tick < check) return;
        check = tick + 60;
        int mine = 0, theirs = 0;
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u == null || u.bV || u.u() || u.bX == null) continue;
            if (u.bX == b.me)
                mine++;
            else if (b.me.c(u.bX))
                theirs++;
        }
        if (mine > 0 && theirs > 0) return;
        over = true;
        try {
            if (b.story.pending.length() > 0) {
                tale.write(b.story.pending.toString());
                b.story.pending.setLength(0);
            }
            out.write("{\"end\":\"" + (mine > 0 ? "win" : "loss") + "\",\"at\":" + tick / 60 + "}\n");
            out.close();
            tale.close();
        } catch (IOException x) {}
    }
    /** Is a person playing against us (or with us)? Who it is does not matter and is not written down. */
    private boolean human(boolean foe) {
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u != null && u.bX != null && u.bX != b.me && u.bX.k >= 0 && !(u.bX instanceof com.corrodinggames.rts.game.a.a)
                    && b.me.c(u.bX) == foe)
                return true;
        }
        return false;
    }
    /** A coarse outline of the map, 48 squares wide, for the little map in the review: 1 land, 2 water, 0 neither. */
    private String ground() {
        float w = Game.width(), h = Game.height(), d = w / 48;
        StringBuilder s = new StringBuilder();
        for (int y = 0; y < Math.round(h / d); y++)
            for (int x = 0; x < 48; x++) {
                float px = (x + .5f) * d, py = Math.min(h - 1, (y + .5f) * d);
                s.append(b.me.a(px, py, px, py, Game.LAND) ? 1 : b.me.a(px, py, px, py, Game.WATER) ? 2 : 0);
            }
        return s.toString();
    }
    private final Map<String, Integer> kinds = new HashMap<String, Integer>();
    /**
     * Every unit on the map as "id,team,kind,x,y,health%": who was where, and who was gone the next time. New kinds are named
     * once; teams are numbers, never names.
     */
    private void everything(StringBuilder s) {
        Map<String, Integer> fresh = new TreeMap<String, Integer>(), purse = new TreeMap<String, Integer>();
        StringBuilder all = new StringBuilder();
        am[] us = am.bE.a();
        float mine = 0, theirs = 0;
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u == null || u.bV || u.u() || u.bX == null || u.bX.k < 0) continue;
            Info i2 = Info.of(u);
            if (i2.combat && u.bT()) {
                if (u.bX == b.me)
                    mine += Info.power(u);
                else if (b.me.c(u.bX))
                    theirs += Info.power(u);
            }
            String n = i2.name;
            Integer k = kinds.get(n);
            if (k == null) {
                kinds.put(n, k = kinds.size());
                fresh.put(n, k);
            }
            purse.put((u.bX == b.me ? "me" : b.me.c(u.bX) ? "foe" : "friend") + u.bX.k, (int) u.bX.o);
            all.append(all.length() > 0 ? ";" : "")
                    .append(u.eh)
                    .append(',')
                    .append(u.bX.k)
                    .append(',')
                    .append(k)
                    .append(',')
                    .append((int) u.eo)
                    .append(',')
                    .append((int) u.ep)
                    .append(',')
                    .append(u.bT() ? Math.round(100 * u.cu / Math.max(1, u.cv)) : -1);
        }
        s.append(",\"force\":[" + (int) mine + "," + (int) theirs + "]");
        s.append(",\"purse\":")
                .append(json(purse))
                .append(",\"kinds\":")
                .append(json(fresh))
                .append(",\"units\":\"")
                .append(all)
                .append('"');
    }
    /** What the other side really had, for the review after the match. Written down only: nothing in the brain ever reads it. */
    private Map<String, Integer> real() {
        Map<String, Integer> m = new TreeMap<String, Integer>();
        am[] us = am.bE.a();
        for (int i = 0; i < am.bE.size(); i++) {
            am u = us[i];
            if (u != null && !u.bV && !u.u() && u.bX != null && b.me.c(u.bX)) add(m, Info.of(u).name + (u.bT() ? "" : "*"));
        }
        return m;
    }
    private static String clean(String s) { return s.replaceAll("[\\p{Cntrl}\"\\\\]", ""); }
    private static void add(Map<String, Integer> m, String k) {
        Integer v = m.get(k);
        m.put(k, v == null ? 1 : v + 1);
    }
    private static String json(Map<String, Integer> m) {
        StringBuilder s = new StringBuilder("{");
        for (Map.Entry<String, Integer> e : m.entrySet())
            s.append(s.length() > 1 ? "," : "").append('"').append(e.getKey()).append("\":").append(e.getValue());
        return s.append("}").toString();
    }
}
