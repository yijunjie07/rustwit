package rwbrain.brain;

import static rwbrain.brain.Macro.t;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.units.a.s;
import com.corrodinggames.rts.game.units.*;
import java.util.*;

/**
 * The hand-written way to spend money: build order, upgrades, unit choice. Only plays when no learned brain is loaded, as a
 * yardstick and as the old "手写版"; nothing in here is ever reached by the learned brain.
 */
final class Rules {
    private final Brain b;
    private final Macro m;
    private final a me;
    private final Map<Long, Integer> upgrading = new LinkedHashMap<Long, Integer>();

    Rules(Brain b, Macro m) {
        this.b = b;
        this.m = m;
        me = b.me;
    }

    void step(int tick) {
        Eyes e = b.eyes;
        double money = me.o, reserve = 0;
        boolean pressed = b.army.threat > Math.max(400, e.armyPower * 0.8f);
        int fac = m.count("landFactory") + m.count("mechFactory") + m.count("airFactory") - (denUp ? 1 : 0);

        // 1. free builders help finish what is started, then expand
        reserve += expand(tick, money, fac, pressed);
        // 2. workers
        int wantWorkers = tick < 60 * 40 ? Math.round(b.g.workersEarly) : Math.min(Math.round(b.g.workersMax), 2 + m.open / 2);
        if (!m.sea.isEmpty() && (!m.byLand || e.armyPower > 5000) && e.ferries.size() < (m.sea.size() > 6 ? 2 : 1))
            for (y f : e.factories)
                if (Info.of(f).name.startsWith("seaFactory")) {
                    if (Game.produce(me, f, t("hovercraft"))) {
                        money -= 600;
                        break;
                    } else if (money < 600)
                        reserve += 600;
                }
        if (e.builders.size() + b.ferry.aboard() < wantWorkers + (e.ferries.isEmpty() ? 0 : Math.min(3, m.sea.size()))
                && !pressed)
            for (y f : e.factories)
                if (Game.produce(me, f, t("builder"))) {
                    money -= 500;
                    break;
                }
        // 3. one scout when intel is stale
        if (b.scouting.wantScout && !pressed && money > 900)
            for (y f : e.factories)
                if (Game.produce(me, f, t("scout"))) {
                    b.scouting.built(tick);
                    money -= 700;
                    break;
                }
        // 4. tech and extractor upgrades: save up, but not while being overrun
        if (!pressed) reserve += upgrades(tick, money);
        // ships are the only answer to submarines: keep their money apart
        boolean subs = false;
        for (Eyes.Seen q : e.memory.values())
            if (q.info.naval) subs = true;
        if (subs && e.ships.size() < 5 && m.count("seaFactory") > 0 && !pressed && (b.hunt.lastOnes() || e.armyPower > 6000)) {
            for (y f : e.factories)
                if (Info.of(f).name.startsWith("seaFactory")) {
                    as u = pick(f);
                    if (u != null && Game.produce(me, f, u)) money -= u.c();
                }
            reserve += 900;
        }
        // 5. everything else becomes army
        for (y f : e.factories) {
            if (f == e.home) continue;
            m.factorySamples++;
            if (((com.corrodinggames.rts.game.units.d.l) f).dy()) {
                as u = pick(f);
                if (u != null && (money - u.c() >= reserve || pressed) && Game.produce(me, f, u))
                    money -= u.c();
                else
                    m.idleFactorySamples++;
            }
        }
    }

    private double expand(int tick, double money, int fac, boolean pressed) {
        Eyes e = b.eyes;
        double reserve = 0;
        int ex = e.extractors.size(), factories = 0;
        boolean settled = m.open == 0 && (ex >= 2 || ex >= 1 && lone()) || money > 2500;
        for (y f : e.factories)
            if (f != e.home) factories++;
        List<y> free = m.idleBuilders(tick);
        sneak(free, tick);
        for (y w : free) {
            if (b.ferry.booked(w)) continue;
            boolean away = e.home != null && !Game.reach(me, e.home.eo, e.home.ep, w.eo, w.ep, Game.LAND);
            if (m.help(w, tick)) continue;
            boolean needFactory = !away
                    && (fac == 0 && (ex >= Math.round(b.g.factoryAt) || ex >= 1 && lone())
                            || fac == 1 && (ex >= Math.round(b.g.factory2At) || settled)
                            || fac >= 2 && fac < (money > 9000 ? 10 : b.g.factoryMax) && money > b.g.factoryMoney
                                    && (busy() || b.overWater && m.count("airFactory") < 3));
            if (needFactory && jobsFor() < 1) {
                String kind = !m.byLand && m.count("airFactory") == 0
                                || fac >= (b.g.airEvery < 2 ? 1 : 2)
                                        && m.count("airFactory") * (b.overWater ? Math.min(1.6f, b.g.airEvery) : b.g.airEvery)
                                                < fac
                        ? "airFactory"
                        : "landFactory";
                if (money >= t(kind).c()) {
                    if (place(w, kind, tick, 110, 330)) {
                        fac++;
                        money -= t(kind).c();
                    }
                    continue;
                }
                reserve += t(kind).c();
                m.goal = "factory";
                continue;
            }
            boolean subs = b.hunt.lastOnes(),
                    colonies = !away && tick >= m.noSea && m.open <= 1 && (ex >= 2 || lone()) && fac >= 1 && m.sea.size() >= 2
                    && m.count("seaFactory") == 0 && (!m.byLand || e.armyPower > 7000);
            if (colonies) {
                if (money < 1000) {
                    reserve += 1000;
                    m.goal = "seaFactory";
                    continue;
                }
                if (m.placeSea(w, tick)) {
                    money -= 1000;
                    continue;
                }
            }
            for (Eyes.Seen q : e.memory.values())
                if (q.info.naval) subs = true;
            if (!away && tick >= m.noSea && subs && m.count("seaFactory") == 0 && (b.hunt.lastOnes() || money > 5000)) {
                if (money < 1000) {
                    reserve += 1000;
                    m.goal = "seaFactory";
                } else if (m.placeSea(w, tick)) {
                    money -= 1000;
                    continue;
                }
            }
            if (!away
                    && m.count("airFactory") < (b.airOnly  ? Math.min(8, 3 + (int) (money / 4000))
                                       : b.hunt.lastOnes() ? 2
                                                           : 0)) {
                if (money < 1000) {
                    reserve += 1000;
                    m.goal = "airFactory";
                } else if (place(w, "airFactory", tick, 110, 420)) {
                    money -= 1000;
                    continue;
                }
            }
            float air = e.enemyAir();
            if (!away && air > 700 && m.count("antiAirTurret") < Math.min(3, 1 + air / 2500) && money > 700) {
                if (place(w, "antiAirTurret", tick, 80, 220)) {
                    money -= 600;
                    continue;
                }
            }
            int best = -1;
            float bs = Float.MAX_VALUE;
            for (int i = 0; i < m.pools.size(); i++)
                if (m.open(i, tick) && !b.ferry.target(i)) {
                    float[] p = m.pools.get(i);
                    if (!Game.reach(me, w.eo, w.ep, p[0], p[1], Game.LAND)) continue;
                    float home = e.home == null ? 0 : Game.dist(p[0], p[1], e.home.eo, e.home.ep),
                          enemy = b.enemyKnown ? Game.dist(p[0], p[1], b.enemyX, b.enemyY) : 9999;
                    if (enemy < 550 || e.danger(p[0], p[1], 350, tick) > 0.7f * e.ownPower(p[0], p[1], 400) + 1) continue;
                    float s = Game.dist(p[0], p[1], w.eo, w.ep) + home * 0.8f - Math.min(enemy, home * 1.5f) * 0.3f;
                    if (s < bs) {
                        bs = s;
                        best = i;
                    }
                }
            if (best >= 0) {
                if (money >= 700) {
                    float[] p = m.pools.get(best);
                    if (Game.build(me, w, t("extractorT1"), p[0], p[1])) {
                        m.jobs.put(w.eh, new float[] {p[0], p[1], tick});
                        money -= 700;
                    } else
                        m.avoid(best, tick + 600);
                } else {
                    reserve += 700;
                    m.goal = "extractor";
                }
            } else if (!away && fac >= 3 && money > 9000
                    && m.count("fabricator") < 8) { // no pool left within reach: make money without one
                if (place(w, "fabricatorT1", tick, 90, 420)) money -= t("fabricatorT1").c();
            } else if (!away && money > 1200 && !e.turrets.isEmpty() == false && e.extractors.size() >= 4 && front() != null) {
                y f = front();
                if (Game.dist(f.eo, f.ep, w.eo, w.ep) < 900) {
                    if (placeNear(w, "c_turret_t1", tick, f.eo, f.ep, 60, 140)) money -= 500;
                }
            }
        }
        return reserve;
    }

    private double upgrades(int tick, double money) {
        Eyes e = b.eyes;
        for (Iterator<Integer> it = upgrading.values().iterator(); it.hasNext();)
            if (tick - it.next() > 60 * 60) it.remove();
        if (upgrading.size() >= 2) return 0;
        y best = null;
        s act = null;
        float score = 0;
        boolean t2 = false,
                eco = e.extractors.size() >= Math.round(b.g.upgradeAt)
                || money > 2500 && (m.open == 0 || tick > b.g.expandFirst * 60)
                || m.open == 0 && e.extractors.size() >= (lone() ? 1 : 2);
        for (y f : e.factories)
            if (f != e.home && Game.canMake(f, t("heavyTank"))) t2 = true;
        for (y x : e.buildings) {
            if (!x.bT() || upgrading.containsKey(x.eh)) continue;
            Info i = Info.of(x);
            float v = 0;
            if (i.name.equals("extractorT1") && eco)
                v = b.g.mineUpgrade;
            else if (i.name.equals("extractorT2") && t2 && eco
                    && (money > 6000 || e.armyPower > Math.max(b.g.t3Power, e.enemyLand() * b.g.t3Ratio)))
                v = 2;
            else if (i.name.equals("landFactory") && eco)
                v = t2 ? (money > 3500 ? 3 : 0) : b.g.factoryUpgrade;
            else if (i.name.equals("airFactory") && eco)
                v = !b.overWater ? (money > 3500 ? 2.5f : 0) : 4;
            else if (i.name.equals("seaFactory") && eco && e.ships.size() >= 2 && (b.overWater || navy() > 1500))
                v = 3.5f;
            if (v <= score || e.danger(x.eo, x.ep, 400, tick) > 300) continue;
            s c = Game.upgrade(x);
            if (c == null) continue;
            best = x;
            act = c;
            score = v;
        }
        if (best == null) return 0;
        m.goal = "upgrade " + Info.of(best).name;
        if (money >= act.c()) {
            if (Game.run(me, best, act)) upgrading.put(best.eh, tick);
            return 0;
        }
        // keep units flowing while saving: only reserve once we have a minimal army
        return e.armyPower > b.g.saveArmy + tick * 0.03f ? act.c() : act.c() * b.g.saveShare;
    }

    private as pick(y f) {
        Eyes e = b.eyes;
        String fn = Info.of(f).name;
        if (fn.startsWith("airFactory")) {
            if (e.air.size() >= 40 && b.hunt.lastOnes()) return null;
            float mine = 0, seen = e.enemyAir();
            for (y u : e.air)
                if (Info.of(u).air) mine += Info.of(u).cost;
            String[] order = seen > mine ? new String[] {"c_interceptor", "gunShip", "c_helicopter", "lightGunship"}
                                         : new String[] {"gunShip", "c_helicopter", "lightGunship"};
            for (String n : order)
                if (t(n) != null && Game.canMake(f, t(n))) return t(n);
            return null;
        }
        if (fn.startsWith("seaFactory")) {
            int foes = 0;
            for (Eyes.Seen s : e.memory.values())
                if (s.info.naval) foes++;
            if (e.ships.size() >= (b.overWater && !b.hunt.lastOnes() ? 16 : foes == 0 ? 0 : Math.min(8, foes + 2))) return null;
        }
        if (fn.startsWith("seaFactory")) {
            int aas = 0, subs = 0;
            for (y u : e.ships)
                if (Info.of(u).name.equals("missileShip")) aas++;
            for (Eyes.Seen s : e.memory.values())
                if (s.info.name.contains("Sub")) subs++;
            // only missile ships reach submarines; against everything else a battleship is worth far more
            String[] ord = aas <= subs || aas * 3 < e.ships.size() ? new String[] {"missileShip", "battleShip", "gunBoat"}
                                                                   : new String[] {"battleShip", "missileShip", "gunBoat"};
            for (String n : ord)
                if (t(n) != null && Game.canMake(f, t(n))) return t(n);
            return null;
        }
        float air = e.enemyAir(), all = Math.max(1, e.enemyArmy()), arty = 0, aa = 0, turrets = 0;
        for (y u : e.army) {
            Info i = Info.of(u);
            if (i.range > 250) arty += i.cost;
            if (i.air) aa += i.cost;
        }
        for (Eyes.Seen s : e.memory.values())
            if (s.info.turret) turrets += s.info.cost;
        if (b.overWater) {
            float guard = 0;
            for (y u : e.army)
                if (!Info.of(u).hover) guard += Info.power(u);
            if (guard > 2500 && b.airOnly) return null;
            if (guard > 2500) {
                for (String n : new String[] {"heavyHoverTank", "hoverTank"})
                    if (t(n) != null && Game.canMake(f, t(n))) return t(n);
                return null;
            }
        }
        if (e.armyPower > (b.hunt.lastOnes() && me.o < 5000 ? 20000 : 60000) && e.enemyArmy() < e.armyPower * 0.2f)
            return null; // more tanks would only stand around
        String[] names = me.o > 7000 ? new String[] {"c_mammothTank", "c_laserTank", "heavyTank", "c_artillery"}
                                     : new String[] {"heavyTank", "c_artillery", "hoverTank", "c_tank"};
        as best = null;
        float bs = 0;
        if (isDen(f.eo, f.ep)) return t(b.g.hover > b.g.light ? "hoverTank" : "c_tank");
        if (b.g.raid > 0.02f) { // raiders have to be fast
            float fast = 0;
            for (y u : e.army) {
                Info i = Info.of(u);
                if (i.speed >= 0.95f) fast += i.cost;
            }
            if (fast < e.armyPower * b.g.raid && e.armyPower > 800) {
                as h = t("hoverTank"), l = t("c_tank"), q = b.g.hover > b.g.light ? h : l;
                if (Game.canMake(f, q)) return q;
            }
        }
        for (String n : names) {
            as ty = t(n);
            if (ty == null || !Game.canMake(f, ty)) continue;
            float v = n.equals("c_mammothTank") ? 14
                    : n.equals("c_laserTank")   ? 12
                    : n.equals("heavyTank")     ? b.g.heavy
                    : n.equals("c_tank")        ? b.g.light
                    : n.equals("hoverTank")     ? b.g.hover
                                                : b.g.artillery;
            if (n.equals("hoverTank") && aa < air) v += 4 * Math.min(1, air / all * 2);
            if (n.equals("c_artillery")) {
                if (arty > e.armyPower * b.g.artilleryShare || e.armyPower < b.g.artilleryAt)
                    v = 0;
                else
                    v += turrets > 900 ? 9 : 4;
            }
            if (v > bs) {
                bs = v;
                best = ty;
            }
        }
        return best;
    }

    /** Hidden factory behind the enemy. */
    float[] den;
    private int denAt;
    private boolean denUp;
    boolean isDen(float x, float y) { return den != null && Game.d2(x, y, den[0], den[1]) < 60 * 60; }
    private void sneak(List<y> free, int tick) {
        Eyes e = b.eyes;
        if (den != null) {
            boolean up = false, coming = false;
            for (y f : e.buildings)
                if (isDen(f.eo, f.ep)) {
                    coming = true;
                    up |= f.bT();
                }
            for (float[] j : m.jobs.values()) coming |= isDen(j[0], j[1]);
            if (up && !denUp) {
                denUp = true;
                b.story.tell(tick, "敌后工厂建成，从背后出兵打矿和工程兵");
            }
            if (!coming) {
                b.story.tell(tick, denUp ? "敌后工厂被拆了" : "偷建失败，工程兵没能到位");
                den = null;
                denUp = false;
                denAt = tick + 60 * 300;
            }
            return;
        }
        if (b.g.proxy <= 0.1f || tick < b.g.proxy * 3600 || tick < denAt || !m.byLand || !b.enemyKnown || e.home == null
                || free.isEmpty() || me.o < 700 || e.extractors.size() < 3)
            return;
        denAt = tick + 60 * 60; // look again in a minute if nothing fits
        float hx = e.home.eo, hy = e.home.ep, dx = b.enemyX - hx, dy = b.enemyY - hy,
              len = Math.max(1, (float) Math.sqrt(dx * dx + dy * dy)), bs = 0;
        float[] spot = null;
        for (float x = 60; x < Game.width() - 60; x += 50)
            for (float y0 = 60; y0 < Game.height() - 60; y0 += 50) {
                float d = Game.dist(x, y0, b.enemyX, b.enemyY);
                if (d < 650 || d > 1250 || Game.dist(x, y0, hx, hy) < d) continue;
                float side = Math.abs((x - hx) * dy - (y0 - hy) * dx) / len,
                      mine = 400; // off the road between the bases, away from pools
                for (float[] p : m.pools) mine = Math.min(mine, Game.dist(p[0], p[1], x, y0));
                float v = Math.min(side, 900) + mine - Math.abs(d - 900) * 0.3f;
                if (v <= bs || mine < 160 || e.danger(x, y0, 450, tick) > 0 || !Game.canPlace(me, t("landFactory"), x, y0)
                        || !Game.reach(me, hx, hy, x, y0, Game.LAND))
                    continue;
                bs = v;
                spot = new float[] {x, y0};
            }
        if (spot == null) return;
        y w = null;
        for (y u : free)
            if (Game.reach(me, u.eo, u.ep, spot[0], spot[1], Game.LAND)
                    && (w == null || Game.d2(u.eo, u.ep, spot[0], spot[1]) < Game.d2(w.eo, w.ep, spot[0], spot[1])))
                w = u;
        if (w == null || !Game.build(me, w, t("landFactory"), spot[0], spot[1])) return;
        den = spot;
        m.jobs.put(w.eh, new float[] {spot[0], spot[1], tick});
        free.remove(w);
        b.story.tell(tick, "派一个工程兵绕到敌后，偷建工厂");
    }

    private int near = -1;
    /** Our own land has a single pool: waiting there for a second one would mean waiting forever. */
    private boolean lone() {
        y h = b.eyes.home;
        if (h == null) return false;
        if (near < 0) {
            near = 0;
            for (float[] p : m.pools)
                if (Game.reach(me, h.eo, h.ep, p[0], p[1], Game.LAND)) near++;
        }
        return near < 2;
    }
    private float navy() {
        float p = 0;
        for (Eyes.Seen s : b.eyes.memory.values())
            if (s.info.naval) p += s.power;
        return p;
    }
    private int jobsFor() {
        int n = 0;
        for (float[] j : m.jobs.values())
            if (j.length > 3) n++;
        return n;
    }
    private boolean busy() {
        for (y f : b.eyes.factories)
            if (f != b.eyes.home && ((com.corrodinggames.rts.game.units.d.l) f).dy()) return false;
        return true;
    }
    private y front() {
        y r = null;
        float d = Float.MAX_VALUE;
        for (y x : b.eyes.extractors) {
            float q = Game.d2(x.eo, x.ep, b.enemyX, b.enemyY);
            if (q < d) {
                d = q;
                r = x;
            }
        }
        return r;
    }
    private boolean place(y w, String kind, int tick, float r0, float r1) {
        y h = b.eyes.home;
        return h != null && placeNear(w, kind, tick, h.eo, h.ep, r0, r1);
    }
    private boolean placeNear(y w, String kind, int tick, float cx, float cy, float r0, float r1) {
        return m.placeNear(w, t(kind), tick, cx, cy, r0, r1);
    }
}
