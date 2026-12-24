package rwbrain.brain;

import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.ao;
import com.corrodinggames.rts.game.units.as;
import com.corrodinggames.rts.game.units.y;
import java.util.HashMap;

/** Static facts about one unit type. */
final class Info {
    final as type;
    final String name;
    final int cost;
    final ao move;
    final boolean factory, hover, building, builder, extractor, scout, attacks, ground, air, flies, naval, combat, turret, deep;
    boolean under;
    final float range, speed, power, hp;

    private Info(as t) {
        type = t;
        name = t.i();
        cost = t.c();
        move = t.o();
        am m = am.b(t);
        factory = name.equals("commandCenter") || name.matches("(land|air|mech|sea)Factory(T2)?");
        building = t.j();
        builder = t.m();
        extractor = t.p();
        scout = "scout".equals(name);
        boolean at = false, g = false, a = false, d = false;
        float r = 0, s = 0;
        if (m instanceof y) {
            y u = (y) m;
            at = u.l();
            s = u.z();
            if (at) {
                r = u.m();
                g = u.ag();
                a = u.af();
                d = u.ae();
            }
        }
        attacks = at;
        ground = at && g;
        air = at && a;
        deep = at && d;
        range = r;
        speed = s;
        hp = m == null ? 0 : m.cv;
        hover = move == Game.HOVER || move.name().equals("OVER_CLIFF_WATER");
        flies = move == Game.AIR;
        naval = move == Game.WATER;
        combat = !building && at && !builder && !scout;
        turret = building && at;
        // the command center shoots, but it is not worth its full price in a fight
        power = "commandCenter".equals(name) ? 900 : turret ? cost * 1.3f : combat ? cost : 0;
    }

    private static final HashMap<String, Info> CACHE = new HashMap<String, Info>();
    private static final java.util.IdentityHashMap<as, Info> FAST = new java.util.IdentityHashMap<as, Info>();
    static synchronized Info of(as t) {
        Info i = FAST.get(t);
        if (i == null) FAST.put(t, i = look(t));
        return i;
    }
    private static Info look(as t) {
        Info i = CACHE.get(t.i());
        if (i == null || i.type != t) {
            i = new Info(t);
            CACHE.put(t.i(), i);
        }
        return i;
    }
    /** Can this kind shoot at that kind at all? The same three cases as in the game: in the air, under water, everything else. */
    boolean hits(Info o) { return o.flies ? air : o.under ? deep : ground; }
    static Info of(am u) { return of(u.r()); }
    static float power(am u) { return of(u).power * (0.3f + 0.7f * Math.max(0, Math.min(1, u.cu / u.cv))); }
}
