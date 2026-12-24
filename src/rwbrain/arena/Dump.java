package rwbrain.arena;

import com.corrodinggames.rts.game.n;
import com.corrodinggames.rts.game.units.*;
import com.corrodinggames.rts.game.units.a.s;
import com.corrodinggames.rts.gameFramework.l;
import java.util.ArrayList;

/** Prints engine facts: unit stats, start state, fog flags. */
final class Dump {
    static void print(l e, n t0, n t1) {
        System.out.println("MAP w=" + e.bL.C + " h=" + e.bL.D + " tile=" + e.bL.n + "x" + e.bL.o + " fogE=" + e.bL.E
                + " fogF=" + e.bL.F + " pools=" + e.bL.A.size());
        for (n t : new n[] {t0, t1}) {
            int[] h = new int[12];
            if (t.N != null)
                for (byte[] r : t.N)
                    for (byte b : r) h[Math.max(0, Math.min(11, b))]++;
            System.out.println("TEAM " + t.k + " credits=" + t.o + " income=" + t.E() + " w=" + t.w + " G=" + t.G
                    + " fog=" + (t.N == null ? "null" : java.util.Arrays.toString(h)));
        }
        com.corrodinggames.rts.game.a.a ai = (com.corrodinggames.rts.game.a.a) t0;
        am cc = null, foe = null;
        for (int i = 0; i < am.bE.size(); i++) {
            am u = (am) am.bE.get(i);
            if (u.r().i().equals("commandCenter")) {
                if (u.bX == t0)
                    cc = u;
                else
                    foe = u;
            }
        }
        for (Object o : e.bL.A) {
            android.graphics.Point p = (android.graphics.Point) o;
            e.bL.a(p.a, p.b);
            float x = e.bL.T + 10, y = e.bL.U + 10;
            StringBuilder s = new StringBuilder("POOL " + (int) x + "," + (int) y);
            for (String how : new String[] {"LAND", "HOVER"})
                for (am c : new am[] {cc, foe}) {
                    boolean ok = false;
                    for (int d = -60; d <= 60; d += 60)
                        ok |= ai.a(c.eo, c.ep + 80, x + d, y, ao.valueOf(how))
                                || ai.a(c.eo, c.ep + 80, x, y + d, ao.valueOf(how));
                    s.append(' ').append(how).append(c == cc ? "我" : "敌").append(ok ? "通" : "不通");
                }
            boolean shore = false;
            for (int dx = -100; dx <= 100; dx += 20)
                for (int dy = -100; dy <= 100; dy += 20) shore |= ai.a(x + dx, y + dy, x + dx, y + dy, ao.valueOf("WATER"));
            System.out.println(s + " 100像素内有水=" + shore);
        }
        for (int i = 0; i < am.bE.size(); i++) {
            am u = (am) am.bE.get(i);
            System.out.println("UNIT " + u.r().i() + " team=" + (u.bX == null ? "-" : "" + u.bX.k) + " at " + (int) u.eo + ","
                    + (int) u.ep + " hp=" + u.cu + "/" + u.cv + " visT0=" + u.d(t0) + " id=" + u.eh);
        }
        for (Object o : ar.ae) {
            as t = (as) o;
            am m = am.b(t);
            if (m == null) continue;
            StringBuilder b =
                    new StringBuilder("TYPE " + t.i() + " cost=" + t.c() + " move=" + t.o() + " bld=" + t.j() + " hp=" + m.cv);
            if (m instanceof y) {
                y u = (y) m;
                b.append(" spd=" + u.z() + " atk=" + u.l());
                if (u.l()) b.append(" rng=" + u.m() + " G" + u.ag() + " A" + u.af() + " S" + u.ae());
            }
            ArrayList acts = m.N();
            if (acts != null) {
                b.append(" acts=");
                for (Object x : acts) {
                    s c = (s) x;
                    b.append(c.i() == null ? "[" + c.N() + ":" + c.c() + "]" : c.i().i() + ",");
                }
            }
            System.out.println(b);
        }
    }
}
