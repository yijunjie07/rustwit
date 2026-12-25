package rwbrain.arena;

import android.graphics.Point;
import com.corrodinggames.rts.game.n;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.gameFramework.l;

/** What a map looks like before anybody moves: ground, start positions, pools. For choosing openings (bench/openings.py). */
public final class Openings {
    public static void main(String[] args) throws Exception {
        l engine = Arena.open(args[0], 1, 0, 0);
        com.corrodinggames.rts.game.b.b m = engine.bL;
        System.out.println("MAP " + (int) (m.C * m.n) + " " + (int) (m.D * m.o));
        for (int i = 0; i < am.bE.size(); i++) {
            am u = am.bE.a()[i];
            if (u != null && u.bX != null && u.bX.k >= 0 && !u.bV)
                System.out.println("AT " + u.bX.k + " " + u.r().i() + " " + (int) u.eo + " " + (int) u.ep);
        }
        for (Object o : m.A) {
            Point p = (Point) o;
            m.a(p.a, p.b);
            System.out.println("POOL " + (int) (m.T + m.p) + " " + (int) (m.U + m.q));
        }
        Arena.ground();
        System.exit(0);
    }
}
