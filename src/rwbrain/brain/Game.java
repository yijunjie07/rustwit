package rwbrain.brain;

import android.graphics.Point;
import android.graphics.PointF;
import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.n;
import com.corrodinggames.rts.game.units.a.s;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.ao;
import com.corrodinggames.rts.game.units.as;
import com.corrodinggames.rts.game.units.y;
import com.corrodinggames.rts.gameFramework.l;
import com.corrodinggames.rts.gameFramework.e;
import java.util.*;

/** The only class that sends orders. Every order goes through the same command queue a player uses. */
final class Game {
    static final ao LAND = ao.valueOf("LAND"), AIR = ao.valueOf("AIR"), WATER = ao.valueOf("WATER"), HOVER = ao.valueOf("HOVER");
    static float d2(float x, float y, float a, float b) {
        x -= a;
        y -= b;
        return x * x + y * y;
    }
    static float dist(float x, float y, float a, float b) { return (float) Math.sqrt(d2(x, y, a, b)); }
    static int tick() { return l.B().bx; }

    static boolean visible(n me, float x, float y) {
        com.corrodinggames.rts.game.b.b map = l.B().bL;
        if (!map.E || me.N == null) return true;
        map.a(x, y);
        int tx = map.T, ty = map.U;
        return map.c(tx, ty) && me.N[tx][ty] < 5;
    }
    static List<float[]> pools() {
        com.corrodinggames.rts.game.b.b map = l.B().bL;
        List<float[]> r = new ArrayList<float[]>();
        for (Object o : map.A) {
            Point p = (Point) o;
            map.a(p.a, p.b);
            r.add(new float[] {map.T + map.p, map.U + map.q});
        }
        return r;
    }
    static float width() {
        com.corrodinggames.rts.game.b.b m = l.B().bL;
        return m.C * m.n;
    }
    static float height() {
        com.corrodinggames.rts.game.b.b m = l.B().bL;
        return m.D * m.o;
    }

    /** Teams whose troops the vanilla AI moves: our own orders to them are dropped. */
    static final boolean[] loose = new boolean[128];
    private static List<y> hands(a me, List<y> us, boolean leave, float x, float y) {
        if (General.OF[me.k] != null) us = General.OF[me.k].hear(us, x, y, !leave);
        if (Coach.OF[me.k] != null) us = Coach.OF[me.k].filter(us);
        if (Trial.OF[me.k] != null) us = Trial.OF[me.k].filter(us);
        if (Handling.OF[me.k] != null) us = Handling.OF[me.k].filter(us, leave);
        if (!loose[me.k]) return us;
        List<y> r = new ArrayList<y>();
        for (y u : us)
            if (!Info.of(u).combat) r.add(u);
        return r;
    }
    static void move(a me, List<y> us, float x, float y) {
        us = hands(me, us, true, x, y);
        if (us.isEmpty()) return;
        e c = order(me, us);
        c.a(x, y);
    }
    static void attackMove(a me, List<y> us, float x, float y) {
        us = hands(me, us, false, x, y);
        if (us.isEmpty()) return;
        e c = order(me, us);
        c.b(x, y);
    }
    static void attack(a me, List<y> us, am target) {
        us = hands(me, us, false, target.eo, target.ep);
        if (us.isEmpty()) return;
        e c = order(me, us);
        c.a(target);
    }
    static void board(a me, y passenger, am carrier) {
        e c = order(me, Collections.singletonList(passenger));
        c.e(carrier);
    }
    static void unload(a me, y carrier) {
        e c = order(me, Collections.singletonList(carrier));
        c.a(carrier.cp());
    }
    static void repair(a me, y u, am target) {
        e c = order(me, Collections.singletonList(u));
        c.b(target);
    }
    private static e order(a me, List<y> us) {
        e c = l.B().cf.a(me);
        for (y u : us) c.a(u);
        return c;
    }

    /** Training only: who writes down the orders of the hand-written rules. */
    static final Buyer[] tap = new Buyer[128];
    private static void before(a me) {
        if (tap[me.k] != null) tap[me.k].before(tick());
    }
    private static void saw(a me, y u, as t, boolean place, float x, float y) {
        if (tap[me.k] != null) tap[me.k].saw(u, t, place, x, y, tick());
    }

    static boolean canPlace(a me, as type, float x, float y) { return com.corrodinggames.rts.game.units.d.d.a(type, x, y, me); }
    /** The next order to build may be given before the money for it is there: the game only wants it when the worker arrives. */
    static boolean early;
    static boolean build(a me, y builder, as type, float x, float y) {
        s act = builder.a(type, true);
        if (act == null || !act.b(builder) || (early ? act.g(builder) : !act.a((am) builder, false))) return false;
        before(me);
        saw(me, builder, type, true, x, y);
        e c = order(me, Collections.singletonList(builder));
        if (act.A())
            c.a(act.N(), new PointF(x, y), null);
        else
            c.a(x, y, type, act.t());
        return true;
    }
    /** Queue one unit if the factory is idle and it is affordable. */
    static boolean produce(a me, y factory, as type) {
        if (!((com.corrodinggames.rts.game.units.d.l) factory).dy()) return false;
        s act = factory.e(type);
        if (act == null || act.m(factory) || !act.b(factory) || !act.a((am) factory, false)) return false;
        before(me);
        saw(me, factory, act.i() != null ? act.i() : type, false, 0, 0);
        e c = order(me, Collections.singletonList(factory));
        c.a(act.z());
        return true;
    }
    static boolean canMake(y factory, as type) {
        s act = factory.e(type);
        return act != null && !act.m(factory) && act.b(factory);
    }

    /** The next-tier upgrade of a building, or null. */
    static s upgrade(y b) {
        com.corrodinggames.rts.game.units.a.c id = b.cm();
        s act = s.c(id) ? b.a(id) : null;
        if (act == null)
            for (Object o : b.N()) {
                s c = (s) o;
                if (c.i() != null && c.i().j() && !Info.of(b).builder && c.i().i().matches(".*T[23]")) {
                    act = c;
                    break;
                }
            }
        return act == null || act.m(b) || !act.b(b) ? null : act;
    }
    static boolean run(a me, y u, s act) {
        if (!act.b(u) || !act.a((am) u, false)) return false;
        before(me);
        saw(me, u, act.i(), false, 0, 0);
        e c = order(me, Collections.singletonList(u));
        c.a(act.z());
        return true;
    }
    static boolean reach(a me, float x, float y, float tx, float ty, ao how) {
        for (int k = 0; k < 5; k++)
            if (me.a(x, y, tx + (k == 1 ? 60 : k == 2 ? -60 : 0), ty + (k == 3 ? 60 : k == 4 ? -60 : 0), how)) return true;
        return false;
    }
}
