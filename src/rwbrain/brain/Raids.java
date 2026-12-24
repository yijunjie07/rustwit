package rwbrain.brain;

import com.corrodinggames.rts.game.units.y;
import java.util.*;

/** Small fast groups that burn undefended mines and builders, each going a different way, and run from real armies. */
final class Raids {
    static final class Party {
        final Set<Long> ids = new LinkedHashSet<Long>();
        long target = -1;
        int next;
    }
    private final Brain b;
    final List<Party> parties = new ArrayList<Party>();
    /** Tick until which the enemy is busy with a raid: the moment for the main attack. */
    int distracted;
    int kills;
    Raids(Brain b) { this.b = b; }
    boolean has(y u) {
        for (Party p : parties)
            if (p.ids.contains(u.eh)) return true;
        return false;
    }

    boolean atDen(y u) {
        float[] d = b.macro.rules.den;
        return d != null && Game.d2(u.eo, u.ep, d[0], d[1]) < 260 * 260;
    }

    void step(int tick) {
        Eyes e = b.eyes;
        if (b.g.raid <= 0.02f && b.macro.rules.den == null && parties.isEmpty() || e.home == null) return;
        Map<Long, y> live = new LinkedHashMap<Long, y>();
        for (y u : e.army) live.put(u.eh, u);
        float out = 0;
        for (Iterator<Party> it = parties.iterator(); it.hasNext();) {
            Party p = it.next();
            p.ids.retainAll(live.keySet());
            if (p.ids.isEmpty())
                it.remove();
            else
                for (Long i : p.ids) out += Info.power(live.get(i));
        }
        if (b.army.threat < 400 && out < e.armyPower * b.g.raid && parties.size() < 4) {
            List<y> fast = new ArrayList<y>();
            for (y u : live.values()) {
                Info i = Info.of(u);
                if (!has(u) && !b.army.inWave(u) && i.speed >= 0.95f && i.ground) fast.add(u);
            }
            int n = Math.max(2, Math.round(b.g.raidSize));
            if (fast.size() >= n) {
                Party p = new Party();
                for (int k = 0; k < n; k++) p.ids.add(fast.get(k).eh);
                parties.add(p);
                b.story.tell(tick, "派出 " + n + " 个快兵绕路断矿，不和对方主力打");
            }
        }
        List<y> behind = new ArrayList<y>();
        for (y u : live.values())
            if (atDen(u) && !has(u)) behind.add(u);
        if (behind.size() >= Math.max(3, Math.round(b.g.raidSize))) {
            Party p = new Party();
            for (y u : behind) p.ids.add(u.eh);
            parties.add(p);
            b.story.tell(tick, "敌后部队 " + behind.size() + " 个出动");
        }
        for (Party p : parties) {
            if (tick < p.next) continue;
            p.next = tick + 40;
            List<y> us = new ArrayList<y>();
            for (Long i : p.ids) us.add(live.get(i));
            y lead = us.get(0);
            float power = 0;
            for (y u : us) power += Info.power(u);
            float foes = 0;
            Eyes.Seen near = null;
            for (Eyes.Seen s : e.visible)
                if (s.info.ground && Game.d2(s.x, s.y, lead.eo, lead.ep) < 330 * 330) {
                    foes += s.power;
                    near = s;
                }
            if (foes > power * 1.1f) {
                if (foes > 1500) distracted = tick + 60 * 20;
                Eyes.Seen t = e.memory.get(p.target);
                if (t != null) shun.put(p.target, tick + 60 * 50);
                p.target = -1;
                float dx = lead.eo - near.x, dy = lead.ep - near.y, d = Math.max(1, (float) Math.sqrt(dx * dx + dy * dy));
                float rx = lead.eo + dx / d * 350, ry = lead.ep + dy / d * 350;
                if (!Game.reach(b.me, lead.eo, lead.ep, rx, ry, lead.h())) {
                    rx = e.home.eo;
                    ry = e.home.ep;
                }
                Game.move(b.me, us, rx, ry);
                continue;
            }
            Eyes.Seen t = pick(lead, power, p, tick);
            if (t != null) {
                p.target = t.unit.eh;
                if (t.visible)
                    Game.attack(b.me, us, t.unit);
                else
                    Game.attackMove(b.me, us, t.x, t.y);
            } else { // look for mines we have not seen, far from the enemy's base
                float[] best = null;
                float bs = Float.MAX_VALUE;
                for (float[] q : b.macro.pools)
                    if (!Game.visible(b.me, q[0], q[1]) && Game.reach(b.me, lead.eo, lead.ep, q[0], q[1], lead.h())
                            && Game.dist(q[0], q[1], b.enemyX, b.enemyY) > 500) {
                        float s = Game.dist(q[0], q[1], lead.eo, lead.ep) + 0.5f * Game.dist(q[0], q[1], b.enemyX, b.enemyY);
                        if (s < bs) {
                            bs = s;
                            best = q;
                        }
                    }
                if (best != null)
                    Game.attackMove(b.me, us, best[0], best[1]);
                else if (lead.aq())
                    Game.attackMove(b.me, us, e.home.eo, e.home.ep);
            }
        }
    }
    private final Map<Long, Integer> shun = new LinkedHashMap<Long, Integer>();
    private Eyes.Seen pick(y lead, float power, Party me, int tick) {
        Eyes.Seen best = null;
        float bs = 0;
        for (Map.Entry<Long, Eyes.Seen> m : b.eyes.memory.entrySet()) {
            Eyes.Seen s = m.getValue();
            if (!s.info.extractor && !s.info.builder) continue;
            Integer no = shun.get(m.getKey());
            if (no != null && tick < no) continue;
            if (b.eyes.danger(s.x, s.y, 330, tick) > power * 0.7f || !Game.reach(b.me, lead.eo, lead.ep, s.x, s.y, lead.h()))
                continue;
            float v = (s.info.extractor ? 2 : 1.4f) / (1 + Game.dist(s.x, s.y, lead.eo, lead.ep) / 800);
            for (Party o : parties)
                if (o != me && o.target == m.getKey()) v *= 0.3f; // spread out
            if (m.getKey() == me.target) v *= 1.4f;
            if (v > bs) {
                bs = v;
                best = s;
            }
        }
        return best;
    }
}
