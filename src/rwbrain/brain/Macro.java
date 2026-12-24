package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.units.a.s;
import com.corrodinggames.rts.game.units.*;
import java.util.*;

/** Economy and production: decide the next purchase, save for it, and never leave money or factories idle. */
final class Macro {
    private final Brain b;
    private final a me;
    final List<float[]> pools;
    /** builder id -> {x, y, tick ordered} of the job it is walking to */
    private final Map<Long, float[]> jobs = new LinkedHashMap<Long, float[]>();
    private final Map<Long, Integer> upgrading = new LinkedHashMap<Long, Integer>();
    private final Map<Integer, Integer> avoid = new LinkedHashMap<Integer, Integer>();
    String goal = "";
    boolean byLand;
    private int open;
    int idleFactorySamples, factorySamples;
    double bankSum;
    int bankSamples;

    /** Null: the old hand-written rules below decide. Otherwise this class only provides the hands. */
    private final Buyer buyer, watcher;
    void watch(int tick) {
        if (watcher != null) watcher.watch(tick);
    }
    boolean learned() { return buyer != null; }
    Macro(Brain b) {
        this.b = b;
        me = b.me;
        pools = Game.pools();
        buyer = Buyer.of(b);
        watcher = buyer == null ? Buyer.watcher(b) : null;
    }

    private static as type(String n) {
        for (Object o : ar.ae)
            if (((as) o).i().equals(n)) return (as) o;
        return null;
    }
    private static final Map<String, as> TYPES = new HashMap<String, as>();
    static as t(String n) {
        as r = TYPES.get(n);
        if (r == null) TYPES.put(n, r = type(n));
        return r;
    }

    void step(int tick) {
        Eyes e = b.eyes;
        for (Iterator<Map.Entry<Long, float[]>> it = jobs.entrySet().iterator(); it.hasNext();) {
            Map.Entry<Long, float[]> j = it.next();
            y w = null;
            for (y u : e.builders)
                if (u.eh == j.getKey()) w = u;
            if (w == null || tick - j.getValue()[2] > 90 && w.aq()) it.remove();
        }
        double money = me.o, reserve = 0;
        bankSum += money;
        bankSamples++;
        goal = "army";
        boolean pressed = b.army.threat > Math.max(400, e.armyPower * 0.8f);
        int fac = count("landFactory") + count("mechFactory") + count("airFactory") - (denUp ? 1 : 0);
        if (tick % 300 < 10 || tick < 20)
            byLand = e.home == null || !b.enemyKnown || Game.reach(me, e.home.eo, e.home.ep, b.enemyX, b.enemyY, Game.LAND);
        open = openPools(tick);
        if (tick % 120 < 10 || tick < 20) sea = overseas(tick);

        if (buyer != null) {
            List<y> hands = idleBuilders(tick);
            for (Iterator<y> it = hands.iterator(); it.hasNext();) {
                y w = it.next();
                if (b.ferry.booked(w) || help(w, tick)) it.remove();
            }
            buyer.step(tick, hands);
            buyer.tell(tick);
            for (y f : e.factories)
                if (f != e.home) {
                    factorySamples++;
                    if (((com.corrodinggames.rts.game.units.d.l) f).dy()) idleFactorySamples++;
                }
            return;
        }

        // 1. free builders help finish what is started, then expand
        reserve += expand(tick, money, fac, pressed);
        // 2. workers
        int wantWorkers = tick < 60 * 40 ? Math.round(b.g.workersEarly) : Math.min(Math.round(b.g.workersMax), 2 + open / 2);
        if (!sea.isEmpty() && (!byLand || e.armyPower > 5000) && e.ferries.size() < (sea.size() > 6 ? 2 : 1))
            for (y f : e.factories)
                if (Info.of(f).name.startsWith("seaFactory")) {
                    if (Game.produce(me, f, t("hovercraft"))) {
                        money -= 600;
                        break;
                    } else if (money < 600)
                        reserve += 600;
                }
        if (e.builders.size() + b.ferry.aboard() < wantWorkers + (e.ferries.isEmpty() ? 0 : Math.min(3, sea.size())) && !pressed)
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
        if (subs && e.ships.size() < 5 && count("seaFactory") > 0 && !pressed && (b.hunt.lastOnes() || e.armyPower > 6000)) {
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
            factorySamples++;
            if (((com.corrodinggames.rts.game.units.d.l) f).dy()) {
                as u = pick(f);
                if (u != null && (money - u.c() >= reserve || pressed) && Game.produce(me, f, u))
                    money -= u.c();
                else
                    idleFactorySamples++;
            }
        }
    }

    private float navy() {
        float p = 0;
        for (Eyes.Seen s : b.eyes.memory.values())
            if (s.info.naval) p += s.power;
        return p;
    }
    int openCount() { return open; }
    int count(String prefix) {
        int c = 0;
        for (y u : b.eyes.buildings)
            if (Info.of(u).name.startsWith(prefix)) c++;
        return c;
    }

    private int near = -1;
    /** Our own land has a single pool: waiting there for a second one would mean waiting forever. */
    private boolean lone() {
        y h = b.eyes.home;
        if (h == null) return false;
        if (near < 0) {
            near = 0;
            for (float[] p : pools)
                if (Game.reach(me, h.eo, h.ep, p[0], p[1], Game.LAND)) near++;
        }
        return near < 2;
    }
    private int openPools(int tick) {
        int c = 0;
        for (int i = 0; i < pools.size(); i++)
            if (free(i, tick)) c++;
        return c;
    }
    private boolean free(int i, int tick) {
        float[] p = pools.get(i);
        y h = b.eyes.home;
        return open(i, tick) && (h == null || Game.reach(me, h.eo, h.ep, p[0], p[1], Game.LAND));
    }
    void avoid(int pool, int until) { avoid.put(pool, until); }
    /** Builders that could be given something to do right now. */
    List<y> unemployed() {
        List<y> r = new ArrayList<y>();
        for (y w : b.eyes.builders)
            if (!jobs.containsKey(w.eh) && w.aq() && !b.ferry.booked(w)) r.add(w);
        return r;
    }
    float[] job(long id) { return jobs.get(id); }
    boolean busyWith(y w) { return jobs.containsKey(w.eh); }
    boolean hasLandPool(y w, int tick) {
        for (int i = 0; i < pools.size(); i++)
            if (open(i, tick) && Game.reach(me, w.eo, w.ep, pools.get(i)[0], pools.get(i)[1], Game.LAND)) return true;
        return false;
    }
    boolean open(int i, int tick) {
        float[] p = pools.get(i);
        for (y x : b.eyes.extractors)
            if (Game.d2(x.eo, x.ep, p[0], p[1]) < 900) return false;
        for (float[] j : jobs.values())
            if (Game.d2(j[0], j[1], p[0], p[1]) < 900) return false;
        for (Eyes.Seen s : b.eyes.memory.values())
            if (s.info.building && Game.d2(s.x, s.y, p[0], p[1]) < 900) return false;
        Integer a = avoid.get(i);
        return a == null || tick >= a;
    }
    /** Free pools that only a ship can get to. */
    private List<float[]> overseas(int tick) {
        List<float[]> r = new ArrayList<float[]>();
        y h = b.eyes.home;
        if (h != null)
            for (int i = 0; i < pools.size(); i++) {
                float[] p = pools.get(i);
                if (!Game.reach(me, h.eo, h.ep, p[0], p[1], Game.LAND) && open(i, tick)) r.add(p);
            }
        return r;
    }
    private List<float[]> sea = new ArrayList<float[]>();

    boolean mine(y w, as ty, int pool, int tick) {
        float[] p = pools.get(pool);
        if (Game.build(me, w, ty, p[0], p[1])) {
            jobs.put(w.eh, new float[] {p[0], p[1], tick});
            return true;
        }
        avoid.put(pool, tick + 600);
        return false;
    }
    /** Finish what is started nearby. */
    private boolean help(y w, int tick) {
        for (y c : b.eyes.buildings)
            if (!c.bT() && c.cN == null && Game.d2(c.eo, c.ep, w.eo, w.ep) < 350 * 350 && helpers(c) < 2) {
                Game.repair(me, w, c);
                jobs.put(w.eh, new float[] {c.eo, c.ep, tick});
                return true;
            }
        return false;
    }
    /** Builders without a job; those in danger run home. */
    private List<y> idleBuilders(int tick) {
        Eyes e = b.eyes;
        List<y> free = new ArrayList<y>();
        for (y w : e.builders) {
            float d = e.visiblePower(w.eo, w.ep, 260);
            if (d > 0 && d > e.ownPower(w.eo, w.ep, 300) && e.home != null
                    && Game.d2(w.eo, w.ep, e.home.eo, e.home.ep) > 250 * 250) {
                float[] j = jobs.remove(w.eh);
                if (j != null)
                    for (int i = 0; i < pools.size(); i++)
                        if (Game.d2(pools.get(i)[0], pools.get(i)[1], j[0], j[1]) < 900) avoid.put(i, tick + 60 * 60);
                Game.move(me, Collections.singletonList(w), e.home.eo, e.home.ep + 90);
            } else if (!jobs.containsKey(w.eh) && w.aq())
                free.add(w);
        }
        return free;
    }
    private double expand(int tick, double money, int fac, boolean pressed) {
        Eyes e = b.eyes;
        double reserve = 0;
        int ex = e.extractors.size(), factories = 0;
        boolean settled = open == 0 && (ex >= 2 || ex >= 1 && lone()) || money > 2500;
        for (y f : e.factories)
            if (f != e.home) factories++;
        List<y> free = idleBuilders(tick);
        sneak(free, tick);
        for (y w : free) {
            if (b.ferry.booked(w)) continue;
            boolean away = e.home != null && !Game.reach(me, e.home.eo, e.home.ep, w.eo, w.ep, Game.LAND);
            if (help(w, tick)) continue;
            boolean needFactory = !away
                    && (fac == 0 && (ex >= Math.round(b.g.factoryAt) || ex >= 1 && lone())
                            || fac == 1 && (ex >= Math.round(b.g.factory2At) || settled)
                            || fac >= 2 && fac < (money > 9000 ? 10 : b.g.factoryMax) && money > b.g.factoryMoney
                                    && (busy() || b.overWater && count("airFactory") < 3));
            if (needFactory && jobsFor() < 1) {
                String kind = !byLand && count("airFactory") == 0
                                || fac >= (b.g.airEvery < 2 ? 1 : 2)
                                        && count("airFactory") * (b.overWater ? Math.min(1.6f, b.g.airEvery) : b.g.airEvery) < fac
                        ? "airFactory"
                        : "landFactory";
                if (money >= t(kind).c()) {
                    if (place(w, kind, tick, 110, 330, false)) {
                        fac++;
                        money -= t(kind).c();
                    }
                    continue;
                }
                reserve += t(kind).c();
                goal = "factory";
                continue;
            }
            boolean subs = b.hunt.lastOnes(),
                    colonies = !away && tick >= noSea && open <= 1 && (ex >= 2 || lone()) && fac >= 1 && sea.size() >= 2
                    && count("seaFactory") == 0 && (!byLand || e.armyPower > 7000);
            if (colonies) {
                if (money < 1000) {
                    reserve += 1000;
                    goal = "seaFactory";
                    continue;
                }
                if (placeSea(w, tick)) {
                    money -= 1000;
                    continue;
                }
            }
            for (Eyes.Seen q : e.memory.values())
                if (q.info.naval) subs = true;
            if (!away && tick >= noSea && subs && count("seaFactory") == 0 && (b.hunt.lastOnes() || money > 5000)) {
                if (money < 1000) {
                    reserve += 1000;
                    goal = "seaFactory";
                } else if (placeSea(w, tick)) {
                    money -= 1000;
                    continue;
                }
            }
            if (!away && count("airFactory") < (b.airOnly ? Math.min(8, 3 + (int) (money / 4000)) : b.hunt.lastOnes() ? 2 : 0)) {
                if (money < 1000) {
                    reserve += 1000;
                    goal = "airFactory";
                } else if (place(w, "airFactory", tick, 110, 420, false)) {
                    money -= 1000;
                    continue;
                }
            }
            float air = e.enemyAir();
            if (!away && air > 700 && count("antiAirTurret") < Math.min(3, 1 + air / 2500) && money > 700) {
                if (place(w, "antiAirTurret", tick, 80, 220, false)) {
                    money -= 600;
                    continue;
                }
            }
            int best = -1;
            float bs = Float.MAX_VALUE;
            for (int i = 0; i < pools.size(); i++)
                if (open(i, tick) && !b.ferry.target(i)) {
                    float[] p = pools.get(i);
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
                    float[] p = pools.get(best);
                    if (Game.build(me, w, t("extractorT1"), p[0], p[1])) {
                        jobs.put(w.eh, new float[] {p[0], p[1], tick});
                        money -= 700;
                    } else
                        avoid.put(best, tick + 600);
                } else {
                    reserve += 700;
                    goal = "extractor";
                }
            } else if (!away && fac >= 3 && money > 9000
                    && count("fabricator") < 8) { // no pool left within reach: make money without one
                if (place(w, "fabricatorT1", tick, 90, 420, false)) money -= t("fabricatorT1").c();
            } else if (!away && money > 1200 && !e.turrets.isEmpty() == false && e.extractors.size() >= 4 && front() != null) {
                y f = front();
                if (Game.dist(f.eo, f.ep, w.eo, w.ep) < 900) {
                    if (placeNear(w, "c_turret_t1", tick, f.eo, f.ep, 60, 140)) money -= 500;
                }
            }
        }
        return reserve;
    }
    private int helpers(y c) {
        int n = 0;
        for (float[] j : jobs.values())
            if (Game.d2(j[0], j[1], c.eo, c.ep) < 400) n++;
        return n;
    }
    private int jobsFor() {
        int n = 0;
        for (float[] j : jobs.values())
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
            for (float[] j : jobs.values()) coming |= isDen(j[0], j[1]);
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
        if (b.g.proxy <= 0.1f || tick < b.g.proxy * 3600 || tick < denAt || !byLand || !b.enemyKnown || e.home == null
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
                for (float[] p : pools) mine = Math.min(mine, Game.dist(p[0], p[1], x, y0));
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
        jobs.put(w.eh, new float[] {spot[0], spot[1], tick});
        free.remove(w);
        b.story.tell(tick, "派一个工程兵绕到敌后，偷建工厂");
    }

    private int noSea, spotAt;
    private final List<float[]> spots = new ArrayList<float[]>();
    /** Shipyard: search the whole coast, nearest to home first, on water that leads to where we need ships. */
    boolean searching() { return spotAt > 0; }
    boolean placeSea(y w, int tick) {
        y h = b.eyes.home;
        as ty = t("seaFactory");
        List<float[]> want = new ArrayList<float[]>();
        for (Eyes.Seen s : b.eyes.memory.values())
            if (s.info.naval) want.add(new float[] {s.x, s.y});
        float bx = 0, by = 0, bs = Float.MAX_VALUE;
        // nearest first, a few hundred spots a turn: checking a whole big map at once froze the game for half a second
        if (h != null && spots.isEmpty())
            for (float x = 50; x < Game.width(); x += 40)
                for (float y0 = 50; y0 < Game.height(); y0 += 40)
                    spots.add(new float[] {
                            x, y0, Game.dist(x, y0, h.eo, h.ep) + (Game.dist(x, y0, b.enemyX, b.enemyY) < 700 ? 3000 : 0)});
        if (spotAt == 0)
            Collections.sort(spots, new Comparator<float[]>() {
                public int compare(float[] p, float[] q) { return Float.compare(p[2], q[2]); }
            });
        for (int n = 0; spotAt < spots.size(); n++) {
            if (n >= 300) return false;
            float[] c = spots.get(spotAt++);
            float x = c[0], y0 = c[1];
            if (!Game.canPlace(me, ty, x, y0) || !Game.reach(me, w.eo, w.ep, x, y0, Game.LAND)) continue;
            boolean ok = want.isEmpty();
            for (float[] p : want)
                if (!ok) ok = Game.reach(me, x, y0, p[0], p[1], Game.WATER);
            if (!ok || b.eyes.danger(x, y0, 400, tick) > 600) continue;
            boolean crowded = false;
            for (y o : b.eyes.buildings)
                if (Game.d2(o.eo, o.ep, x, y0) < 85 * 85) {
                    crowded = true;
                    break;
                }
            if (!crowded) {
                bs = c[2];
                bx = x;
                by = y0;
                break;
            }
        }
        spots.clear();
        spotAt = 0;
        if (bs < Float.MAX_VALUE && Game.build(me, w, ty, bx, by)) {
            jobs.put(w.eh, new float[] {bx, by, tick, 1});
            return true;
        }
        noSea = tick + 60 * 120;
        return false;
    }

    private boolean place(y w, String kind, int tick, float r0, float r1, boolean front) {
        y h = b.eyes.home;
        return h != null && placeNear(w, kind, tick, h.eo, h.ep, r0, r1);
    }
    private boolean placeNear(y w, String kind, int tick, float cx, float cy, float r0, float r1) {
        return placeNear(w, t(kind), tick, cx, cy, r0, r1);
    }
    boolean placeNear(y w, as ty, int tick, float cx, float cy, float r0, float r1) {
        for (int k = 0; k < 24; k++) {
            double ang = Math.random() * Math.PI * 2, r = r0 + Math.random() * (r1 - r0);
            float x = cx + (float) (Math.cos(ang) * r), y0 = cy + (float) (Math.sin(ang) * r);
            boolean crowded = false;
            for (y o : b.eyes.buildings)
                if (Game.d2(o.eo, o.ep, x, y0) < 85 * 85) {
                    crowded = true;
                    break;
                }
            for (float[] p : pools)
                if (Game.d2(p[0], p[1], x, y0) < 60 * 60) crowded = true;
            if (crowded || !Game.canPlace(me, ty, x, y0) || !Game.reach(me, w.eo, w.ep, x, y0, w.h())) continue;
            if (Game.build(me, w, ty, x, y0)) {
                jobs.put(w.eh, new float[] {x, y0, tick, 1});
                return true;
            }
        }
        return false;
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
                || money > 2500 && (open == 0 || tick > b.g.expandFirst * 60)
                || open == 0 && e.extractors.size() >= (lone() ? 1 : 2);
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
        goal = "upgrade " + Info.of(best).name;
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
}
