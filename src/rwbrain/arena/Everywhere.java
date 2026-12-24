package rwbrain.arena;

import android.content.ServerContext;
import android.graphics.Point;
import com.corrodinggames.rts.game.n;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.gameFramework.l;
import com.corrodinggames.rts.gameFramework.s;
import java.util.*;

/**
 * Any map, any number of players. Args: map seed minutes sides(0 = keep the map's own teams, 2 = odd against even). Prints one
 * line per team.
 */
public final class Everywhere {
    public static void main(String[] args) throws Exception {
        long seed = Long.parseLong(args[1]);
        int max = Integer.parseInt(args[2]) * 3600;
        boolean split = args[3].equals("2");
        int level = Integer.getInteger("rwbrain.level", 0);
        l.aU = true;
        l.aB = true;
        l.aI = false;
        l.aq();
        final java.util.concurrent.Semaphore ready = new java.util.concurrent.Semaphore(0);
        Thread looper = new Thread(new Runnable() {
            public void run() {
                l.aq();
                try {
                    Class<?> c = Class.forName("android.os.Looper");
                    c.getMethod("a").invoke(null);
                    ready.release();
                    c.getMethod("c").invoke(null);
                } catch (Throwable t) {
                    ready.release();
                }
            }
        });
        looper.setDaemon(true);
        looper.start();
        ready.acquire();
        Class.forName("com.corrodinggames.rts.gameFramework.a.e")
                .getField("c")
                .set(null, Class.forName("com.corrodinggames.rts.gameFramework.a.f").getDeclaredConstructor().newInstance());
        com.corrodinggames.rts.gameFramework.am.a = new com.corrodinggames.rts.gameFramework.av();
        l.ck = new Point(800, 600);
        l engine = l.a(new ServerContext(), null);
        engine.bQ.aiDifficulty = level;
        engine.dl = args[0];
        Arena.seedAll(seed);
        engine.a(true, s.valueOf("normal"));

        List<n> teams = new ArrayList<n>();
        StringBuilder who = new StringBuilder();
        for (int k = 0; k < 20; k++) {
            n t = n.k(k);
            if (t == null || Arena.alive(t) == 0 && split) continue;
            if (!(t instanceof com.corrodinggames.rts.game.a.a)) { // the human seat is played by an AI here
                com.corrodinggames.rts.game.a.a x = new com.corrodinggames.rts.game.a.a(k, true);
                x.r = t.r;
                x.o = t.o;
                x.z = Integer.valueOf(level);
                am[] us = am.bE.a();
                for (int i = 0; i < am.bE.size(); i++)
                    if (us[i] != null && us[i].bX != null && us[i].bX.k == k) us[i].bX = x;
                if (engine.bs == t) engine.bs = x;
                who.append(" seat=").append(k);
                t = x;
            }
            if (split) t.r = teams.size() % 2;
            teams.add(t);
        }
        if (split) {
            engine.bL.E = true;
            engine.bL.F = true;
        }
        if (engine.bL.E)
            for (n t : teams) {
                t.N = new byte[engine.bL.C][engine.bL.D];
                for (byte[] r : t.N) Arrays.fill(r, (byte) 10);
            }
        Arena.seedAll(seed);
        com.corrodinggames.rts.game.i game = (com.corrodinggames.rts.game.i) engine;
        int tick = 1;
        boolean fought = false;
        long wall = System.nanoTime(), slow = 0;
        int[] out = new int[teams.size()], first = new int[teams.size()];
        for (int i = 0; i < first.length; i++) first[i] = Arena.alive(teams.get(i));
        for (; tick <= max; tick++) {
            long t0 = System.nanoTime();
            game.a(1.0f);
            if (tick > 600) slow = Math.max(slow, System.nanoTime() - t0);
            if (tick % 600 != 0) continue;
            for (int i = 0; i < out.length; i++)
                if (out[i] == 0 && Arena.alive(teams.get(i)) == 0) out[i] = tick / 60;
            boolean war = false;
            for (int i = 0; i < out.length; i++)
                if (out[i] > 0 && Arena.alive(teams.get(i)) > 0) out[i] = 0; // waves arrive later
            for (int i = 0; i < out.length; i++)
                for (int j = 0; j < i; j++)
                    if (out[i] == 0 && out[j] == 0 && teams.get(i).c(teams.get(j))) war = true;
            if (war)
                fought = true;
            else if (fought || split)
                break;
        }
        for (int i = 0; i < out.length; i++) {
            n t = teams.get(i);
            com.corrodinggames.rts.game.a.a a = (com.corrodinggames.rts.game.a.a) t;
            int w = 0;
            am[] us = am.bE.a();
            for (int q = 0; q < am.bE.size(); q++)
                if (us[q] != null && !us[q].bV && us[q].bX == t) w += us[q].r().c();
            System.out.println("TEAM " + t.k + " ally=" + t.r + " start=" + first[i] + " units=" + Arena.alive(t) + " worth=" + w
                    + " money=" + (int) t.o + " out=" + out[i] + " off=" + a.aX + " basic=" + a.aY);
        }
        System.out.println("EVERY teams=" + teams.size() + " tick=" + Math.min(tick, max)
                + " ms=" + (System.nanoTime() - wall) / 1000000 + " slowest=" + slow / 1000000 + " fog=" + engine.bL.E + who);
        System.exit(0);
    }
}
