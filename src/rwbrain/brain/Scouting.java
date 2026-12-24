package rwbrain.brain;

import com.corrodinggames.rts.game.units.y;
import java.util.*;

/** Scouts are built for a question ("what does the enemy have?"), look, and come home. They never fight. */
final class Scouting {
    private final Brain b;
    private int lastIntel, lastBuilt = -99999;
    private final Map<Long, Integer> leg = new LinkedHashMap<Long, Integer>();
    boolean wantScout;

    Scouting(Brain b) { this.b = b; }

    void step(int tick) {
        Eyes e = b.eyes;
        if (Game.visible(b.me, b.enemyX, b.enemyY)) lastIntel = tick;
        for (Eyes.Seen s : e.visible)
            if (Game.d2(s.x, s.y, b.enemyX, b.enemyY) < 500 * 500) lastIntel = tick;
        boolean stale = tick - lastIntel > 60 * 240;
        wantScout = b.enemyKnown && tick > 60 * 75 && stale && e.scouts.isEmpty() && tick - lastBuilt > 60 * 300
                && e.extractors.size() >= 3;
        for (y s : e.scouts) drive(s, tick);
    }
    void built(int tick) { lastBuilt = tick; }

    private void drive(y s, int tick) {
        Eyes e = b.eyes;
        float hx = e.home == null ? s.eo : e.home.eo, hy = e.home == null ? s.ep : e.home.ep;
        // run from anything that can shoot us
        for (Eyes.Seen o : e.visible)
            if (o.info.ground && Game.d2(o.x, o.y, s.eo, s.ep) < sq(o.info.range + 130)) {
                leg.put(s.eh, 1);
                Game.move(b.me, Collections.singletonList(s), hx, hy);
                return;
            }
        Integer l = leg.get(s.eh);
        boolean go = l == null || l == 0;
        if (go && Game.d2(s.eo, s.ep, b.enemyX, b.enemyY) < 380 * 380) {
            leg.put(s.eh, 1);
            go = false;
        }
        if (!go && tick - lastIntel > 60 * 150 && s.cu > s.cv * 0.6f && Game.d2(s.eo, s.ep, hx, hy) < 300 * 300) {
            leg.put(s.eh, 0);
            go = true;
        }
        if (s.aq() || tick % 120 < 10) {
            if (go)
                Game.move(b.me, Collections.singletonList(s), b.enemyX + (hx - b.enemyX) * 0.08f,
                        b.enemyY + (hy - b.enemyY) * 0.08f);
            else if (Game.d2(s.eo, s.ep, hx, hy) > 200 * 200)
                Game.move(b.me, Collections.singletonList(s), hx + 80, hy + 80);
        }
    }
    static float sq(float v) { return v * v; }
}
