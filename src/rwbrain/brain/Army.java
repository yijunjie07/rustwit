package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.units.y;
import java.util.*;

/** Fight only when the numbers are good: gather, strike a target we can beat, leave when it goes wrong. */
final class Army {
    private final Brain b;
    private final a me;
    float threat;
    String state = "gather";
    float targetX, targetY;
    int fights, badFights;
    private final Set<Long> wave = new LinkedHashSet<Long>();
    private int nextOrder, since, waves, swapAt, baitAt;
    private float baitX, baitY;
    private boolean fighting, crossing;

    Army(Brain b) {
        this.b = b;
        me = b.me;
    }

    boolean inWave(y u) { return wave.contains(u.eh); }
    private void to(String s, int tick) {
        if (!s.equals(state)) {
            state = s;
            since = tick;
            nextOrder = 0;
        }
    }

    /**
     * Training only: from one second to another the army is told to charge, hold, go out small or big, be bold or timid
     * ("war-charge:240:480"), to find out what that would have been worth.
     */
    private String[] whim;
    private String mood(int tick) {
        if (b.coach != null) return b.coach.army;
        if (whim == null) {
            whim = new String[0];
            for (String p : System.getProperty("rwbrain.mania." + me.k, "").split("\\+"))
                if (p.startsWith("war-")) whim = p.substring(4).split(":");
        }
        return whim.length > 2 && tick >= 60 * Integer.parseInt(whim[1]) && tick < 60 * Integer.parseInt(whim[2]) ? whim[0] : "";
    }
    void step(int tick) {
        Eyes e = b.eyes;
        if (e.home == null) return;
        // --- threat to our own buildings
        threat = 0;
        Eyes.Seen worst = null;
        float wd = Float.MAX_VALUE;
        for (Eyes.Seen s : e.visible)
            if (s.info.attacks && !s.info.building) {
                float d = Float.MAX_VALUE;
                for (y o : e.buildings) d = Math.min(d, Game.d2(o.eo, o.ep, s.x, s.y));
                if (d < 330 * 330) {
                    threat += s.power;
                    if (d < wd) {
                        wd = d;
                        worst = s;
                    }
                }
            }
        land(tick);
        List<y> attack = new ArrayList<y>(), reserve = new ArrayList<y>(), guards = new ArrayList<y>();
        Set<Long> alive = new HashSet<Long>();
        if (b.overWater != crossing) {
            crossing = b.overWater;
            wave.clear();
            to("gather", tick);
        }
        float home = 0;
        for (y u : e.army)
            if (crossing && !Info.of(u).hover) home += Info.power(u);
        for (y u : e.army) {
            alive.add(u.eh);
            if (landing.contains(u.eh)) {
                wave.remove(u.eh);
                continue;
            }
            if (b.raids.has(u) || b.raids.atDen(u) && !wave.contains(u.eh)) {
                wave.remove(u.eh);
                continue;
            }
            if (crossing && !Info.of(u).hover && !(home > 9000 && b.hunt.lastOnes())) {
                guards.add(u);
                continue;
            }
            if (wave.contains(u.eh))
                attack.add(u);
            else
                reserve.add(u);
        }
        wave.retainAll(alive);
        if (attack.isEmpty() && !state.equals("gather")) to("gather", tick);
        boolean order = tick >= nextOrder;
        if (order) nextOrder = tick + 40;

        float hx = e.home.eo, hy = e.home.ep, dx = b.enemyX - hx, dy = b.enemyY - hy,
              len = Math.max(1, (float) Math.sqrt(dx * dx + dy * dy));
        float rx = hx + dx / len * 260, ry = hy + dy / len * 260;
        y front = null;
        float fd = Float.MAX_VALUE;
        for (y x : e.extractors) {
            float d = Game.d2(x.eo, x.ep, b.enemyX, b.enemyY);
            if (d < fd && Game.d2(x.eo, x.ep, hx, hy) < 1100 * 1100) {
                fd = d;
                front = x;
            }
        }
        if (front != null && e.armyPower > 1200) {
            rx = front.eo + dx / len * 70;
            ry = front.ep + dy / len * 70;
        }
        if (!Game.reach(me, hx, hy, rx, ry, Game.LAND)) {
            rx = hx;
            ry = hy + 120;
        }

        if (order && !guards.isEmpty()) {
            if (worst != null && threat < power(guards) * 1.4f)
                Game.attackMove(me, guards, worst.x, worst.y);
            else
                go(guards, hx + dx / len * 160, hy + dy / len * 160, 260);
        }
        // --- base trade: their army is out and we would lose to it, so hit what it left behind
        if (b.g.swap > 0.05f && b.enemyKnown && !crossing) {
            if (state.equals("swap")) {
                if (attack.isEmpty() || tick - since > 60 * 90) {
                    wave.clear();
                    to("gather", tick);
                    swapAt = tick + 60 * 120;
                } else {
                    if (order) {
                        Eyes.Seen t = prize(attack.get(0), power(attack), tick);
                        if (t != null)
                            aim(t);
                        else {
                            targetX = b.enemyX;
                            targetY = b.enemyY;
                        }
                        if (t != null && t.visible)
                            Game.attack(me, attack, t.unit);
                        else
                            Game.move(me, attack, targetX, targetY);
                        if (!reserve.isEmpty()) go(reserve, hx, hy, 200);
                    }
                    return;
                }
            } else if (tick >= swapAt && tick > 60 * 150) {
                float out = 0, ours = power(attack) + power(reserve), left = e.danger(b.enemyX, b.enemyY, 650, tick);
                Eyes.Seen lead = null;
                for (Eyes.Seen s : e.visible)
                    if (s.info.combat && !s.info.flies && !s.info.naval
                            && Game.dist(s.x, s.y, hx, hy) < Game.dist(s.x, s.y, b.enemyX, b.enemyY)) {
                        out += s.power;
                        if (lead == null || Game.d2(s.x, s.y, hx, hy) < Game.d2(lead.x, lead.y, hx, hy)) lead = s;
                    }
                if (lead != null && threat > 600 && ours > 1800 && out > ours * b.g.swap && left < ours * 0.7f) {
                    wave.clear();
                    attack.clear();
                    for (y u : e.army)
                        if (!b.raids.has(u)) {
                            wave.add(u.eh);
                            attack.add(u);
                        }
                    targetX = b.enemyX;
                    targetY = b.enemyY;
                    to("swap", tick);
                    nextOrder = tick + 40;
                    Game.move(me, attack, targetX, targetY);
                    b.story.tell(tick,
                            "换家：对方主力（约 " + (int) out + "）压过来了，守家要亏，全军（" + (int) ours + "）绕去打对方老家，"
                                    + (left < 1 ? "那边还没侦察到守军" : "已知那边守军约 " + (int) left));
                    return;
                }
            }
        }
        // --- feigned retreat: the wave falls back past the hidden reserve, then both turn on whoever followed
        if (state.equals("bait")) {
            if (attack.isEmpty())
                to("gather", tick);
            else {
                y c = core(attack);
                float near = e.visiblePower(rx, ry, 430), chase = e.visiblePower(c.eo, c.ep, 480);
                if (near > 300 && Game.dist(c.eo, c.ep, rx, ry) < 330) {
                    Eyes.Seen f = null;
                    for (Eyes.Seen s : e.visible)
                        if (s.info.attacks && (f == null || Game.d2(s.x, s.y, rx, ry) < Game.d2(f.x, f.y, rx, ry))) f = s;
                    for (y u : reserve) wave.add(u.eh);
                    attack.addAll(reserve);
                    if (f != null) {
                        targetX = f.x;
                        targetY = f.y;
                    }
                    Game.attackMove(me, attack, targetX, targetY);
                    to("attack", tick);
                    nextOrder = tick + 90;
                    b.story.tell(tick, "对方追进埋伏圈（约 " + (int) near + "），回头一起打：我方 " + (int) power(attack));
                    return;
                }
                if (chase < 200 && tick - since > 60 * 6 || tick - since > 60 * 25) {
                    to("attack", tick);
                    b.story.tell(tick, "对方没有追，假撤退作罢");
                } else {
                    if (order) {
                        Game.move(me, attack, rx, ry);
                        go(reserve, rx, ry, 170);
                    }
                    return;
                }
            }
        }
        // --- reserve: defend, otherwise wait at the rally point
        if (order) {
            if (worst != null) {
                float have = power(reserve);
                if (threat > (have + 900) * 1.4f && Game.dist(worst.x, worst.y, hx, hy) > 450)
                    go(reserve, hx + dx / len * 120, hy + dy / len * 120, 150);
                else
                    Game.attackMove(me, reserve, worst.x, worst.y);
                if (threat > have * 1.2f && !attack.isEmpty() && Game.dist(cx(attack), cy(attack), hx, hy) < 900) {
                    Game.attackMove(me, attack, worst.x, worst.y);
                    return;
                }
            } else
                go(reserve, rx, ry, 170);
        }

        // --- launch a wave
        if (state.equals("gather")) {
            float have = power(reserve),
                  need = Math.max(b.g.firstWave + Math.min(waves, 8) * b.g.waveStep, e.enemyLand() * b.g.waveRatio);
            Eyes.Seen t = target(tick, have);
            // a weak enemy post on our half of the map is worth taking even early on
            if (t != null && b.enemyKnown && Game.d2(t.x, t.y, hx, hy) < Game.d2(t.x, t.y, b.enemyX, b.enemyY))
                need = Math.min(need, e.danger(t.x, t.y, 420, tick) * 1.8f + 900);
            String mood = mood(tick);
            need *= mood.equals("small") ? .5f : mood.equals("big") ? 2 : 1;
            boolean ready = have >= need || e.army.size() >= 45;
            boolean calm = worst == null || have > threat * 5;
            if (mood.equals("charge")) ready = calm = have > 0;
            if (mood.equals("hold")) ready = false;
            if (b.g.feint > 0.5f && b.raids.parties.size() > 0 && tick > b.raids.distracted && tick - since < 60 * 75)
                ready = false;
            if (calm && ready && (spread(reserve, rx, ry) < 380 || tick - since > 60 * 45 && have > need * 1.5f)
                    && (t != null || b.enemyKnown)) {
                for (y u : reserve) wave.add(u.eh);
                waves++;
                aim(t);
                to("attack", tick);
                b.story.tell(tick,
                        (tick < b.raids.distracted ? "对方主力被骗走，" : "") + "第 " + waves + " 波出击：我方 " + (int) have
                                + (e.enemyLand() < 1 ? "，没侦察到对方地面兵力" : "，估计对方地面兵力 " + (int) e.enemyLand())
                                + (t == null ? "" : "，目标 " + t.info.name));
            }
            return;
        }
        if (attack.isEmpty()) return;
        y core = core(attack);
        float ax = core.eo, ay = core.ep, mine = e.ownPower(ax, ay, 420), theirs = e.visiblePower(ax, ay, 480);
        boolean fight = theirs > 200;
        if (fight && !fighting) {
            fights++;
            if (theirs > mine * 1.5f) badFights++;
        }
        fighting = fight;
        if (state.equals("attack")) {
            float lurk = power(reserve), walk = Game.dist(ax, ay, rx, ry);
            if (b.g.bait > 0.05f && tick >= baitAt && fight && worst == null && theirs > mine * 0.5f
                    && theirs < (mine + lurk) * 0.95f && lurk > mine * b.g.bait && walk > 350 && walk < 1500
                    && e.turretPower(ax, ay, 480) < theirs * 0.3f) {
                baitAt = tick + 60 * 90;
                to("bait", tick);
                nextOrder = tick + 40;
                Game.move(me, attack, rx, ry);
                go(reserve, rx, ry, 170);
                b.story.tell(tick,
                        "假撤退：前面对方 " + (int) theirs + "，我方 " + (int) mine + "，退向埋伏的 " + (int) lurk
                                + "，引对方来追");
                return;
            }
            String mood = mood(tick);
            if ((theirs > mine * b.g.retreat
                                                * (mood.equals("bold")                 ? 2
                                                                : mood.equals("timid") ? .5f
                                                                                       : 1)
                                && !mood.equals("charge")
                        || mood.equals("hold"))
                    && Game.dist(ax, ay, hx, hy) > 500) {
                to("retreat", tick);
                order = true;
                b.story.tell(tick, "撤退：眼前对方 " + (int) theirs + "，我方只有 " + (int) mine + "，硬打会亏");
            } else if (order) {
                Eyes.Seen t = target(tick, mine);
                if (t != null)
                    aim(t);
                else if (theirs == 0 && attack.size() >= 16 && e.enemyArmy() < mine * 0.15f
                        && Game.visible(me, b.enemyX, b.enemyY) | swept) {
                    swept = true;
                    b.hunt.spreadOut(attack, Game.LAND, tick);
                    return;
                } else if (Game.d2(ax, ay, targetX, targetY) < 200 * 200 && theirs == 0)
                    sweep();
                // the main group drives on; everyone else catches up with it
                List<y> main = new ArrayList<y>(), rest = new ArrayList<y>();
                for (y u : attack)
                    if (Game.d2(u.eo, u.ep, ax, ay) < 420 * 420)
                        main.add(u);
                    else
                        rest.add(u);
                Game.attackMove(me, main, targetX, targetY);
                Game.attackMove(me, rest, ax, ay);
                // fresh units join in groups, not one by one
                if (power(reserve) > b.g.join && worst == null)
                    for (y u : reserve) wave.add(u.eh);
            }
        }
        if (state.equals("retreat")) {
            if (order) Game.move(me, attack, rx, ry);
            if (Game.dist(ax, ay, rx, ry) < 260 || tick - since > 60 * 40) {
                wave.clear();
                to("gather", tick);
            }
        }
    }

    private y core;
    /** The unit with the most friends around it, preferring groups closer to the target and the previous choice. */
    private com.corrodinggames.rts.game.units.ao how() { return crossing && landing.isEmpty() ? Game.HOVER : Game.LAND; }
    private final Set<Long> landing = new HashSet<Long>();
    private Eyes.Seen beach;
    private int landAt;
    /** What tanks cannot drive to, hover tanks take on their own: the main force would only hold them back at the shore. */
    private void land(int tick) {
        if (tick < landAt) return;
        landAt = tick + 40;
        Eyes e = b.eyes;
        List<y> us = new ArrayList<y>();
        for (y u : e.army)
            if (Info.of(u).hover && !b.raids.has(u)) us.add(u);
        float have = power(us), bs = 0;
        Eyes.Seen best = null;
        boolean was = !landing.isEmpty();
        landing.clear();
        if (have > 900 && threat < have)
            for (Eyes.Seen s : e.memory.values()) {
                if (!s.info.building && !s.info.builder || Game.reach(me, e.home.eo, e.home.ep, s.x, s.y, Game.LAND)
                        || e.stand(s, false) != null || !Game.reach(me, e.home.eo, e.home.ep, s.x, s.y, Game.HOVER))
                    continue;
                float guard = e.danger(s.x, s.y, 420, tick);
                if (have < guard * (was ? 1 : 1.3f) + 600) continue;
                float v = (s.info.name.contains("Factory")   ? 3.2f
                                          : s.info.extractor ? 3
                                          : s.info.builder   ? 1.5f
                                                             : 1)
                        / (1 + Game.dist(s.x, s.y, us.get(0).eo, us.get(0).ep) / 1000) / (1 + guard / have)
                        * (beach != null && Game.d2(s.x, s.y, beach.x, beach.y) < 100 ? 1.4f : 1);
                if (v > bs) {
                    bs = v;
                    best = s;
                }
            }
        beach = best;
        if (best == null) return;
        y mid = us.get(0);
        float ms = -1;
        for (y u : us) {
            float s = coreScore(us, u);
            if (s > ms) {
                ms = s;
                mid = u;
            }
        }
        if (e.visiblePower(mid.eo, mid.ep, 480) > e.ownPower(mid.eo, mid.ep, 420) * b.g.retreat
                && Game.dist(mid.eo, mid.ep, e.home.eo, e.home.ep) > 500) {
            landAt = tick + 60 * 20;
            beach = null;
            Game.move(me, us, e.home.eo, e.home.ep + 120);
            return;
        }
        if (!was) b.story.tell(tick, "登陆：坦克过不去，悬浮坦克（" + (int) have + "）自己去打水对面");
        List<y> main = new ArrayList<y>(), rest = new ArrayList<y>();
        for (y u : us) {
            landing.add(u.eh);
            if (Game.d2(u.eo, u.ep, mid.eo, mid.ep) < 420 * 420)
                main.add(u);
            else
                rest.add(u);
        }
        Game.attackMove(me, main, best.x, best.y);
        Game.attackMove(me, rest, mid.eo, mid.ep);
    }
    private y core(List<y> us) {
        y best = null;
        float bs = -1;
        for (int k = 0; k < us.size(); k += Math.max(1, us.size() / 40)) {
            y u = us.get(k);
            float s = coreScore(us, u);
            if (s > bs) {
                bs = s;
                best = u;
            }
        }
        if (core != null && us.contains(core) && coreScore(us, core) * 1.4f > bs) best = core;
        return core = best;
    }
    private float coreScore(List<y> us, y u) {
        float p = 0;
        for (y o : us)
            if (Game.d2(o.eo, o.ep, u.eo, u.ep) < 350 * 350) p += Info.power(o);
        float span = Math.max(1, Game.dist(b.eyes.home.eo, b.eyes.home.ep, targetX, targetY));
        return Math.min(p, 16000) * (2 - Math.min(1.5f, Game.dist(u.eo, u.ep, targetX, targetY) / span));
    }

    /** Nearest valuable thing whose remembered guard we can beat. */
    private Eyes.Seen target(int tick, float have) {
        Eyes e = b.eyes;
        Eyes.Seen best = null;
        float bs = 0;
        boolean guns = e.artillery();
        for (Eyes.Seen s : e.memory.values()) {
            if (!s.info.building && !s.info.builder
                    || !Game.reach(me, e.home.eo, e.home.ep, s.x, s.y, how()) && e.stand(s, guns) == null)
                continue;
            float guard = e.danger(s.x, s.y, 420, tick);
            if (guard > have * b.g.guard) continue;
            float value = s.info.extractor                ? 3
                    : s.info.name.endsWith("actory")      ? 3.2f
                    : s.info.name.equals("commandCenter") ? 2.4f
                    : s.info.builder                      ? 1.5f
                                                          : 1;
            float v = value / (1 + Game.dist(s.x, s.y, e.home.eo, e.home.ep) / 1500) / (1 + guard / Math.max(1, have));
            if (Game.d2(s.x, s.y, targetX, targetY) < 100) v *= 1.3f;
            if (v > bs) {
                bs = v;
                best = s;
            }
        }
        return best;
    }
    /** What hurts most in a base trade: factories first, then the headquarters and mines, close by and lightly held. */
    private Eyes.Seen prize(y from, float have, int tick) {
        Eyes.Seen best = null;
        float bs = 0;
        for (Eyes.Seen s : b.eyes.memory.values()) {
            if (!s.info.building && !s.info.builder || Game.dist(s.x, s.y, b.enemyX, b.enemyY) > 900
                    || !Game.reach(me, from.eo, from.ep, s.x, s.y, Game.LAND))
                continue;
            float v = (s.info.name.contains("Factory")                      ? 4
                                      : s.info.builder                      ? 3
                                      : s.info.name.equals("commandCenter") ? 2.5f
                                      : s.info.extractor                    ? 2
                                                                            : 1)
                    / (1 + Game.dist(s.x, s.y, from.eo, from.ep) / 500)
                    / (1 + b.eyes.danger(s.x, s.y, 300, tick) / Math.max(1, have));
            if (v > bs) {
                bs = v;
                best = s;
            }
        }
        return best;
    }
    private int sweep;
    private boolean swept;
    private void aim(Eyes.Seen t) {
        if (t != null) {
            float[] p =
                    Game.reach(me, b.eyes.home.eo, b.eyes.home.ep, t.x, t.y, how()) ? null : b.eyes.stand(t, b.eyes.artillery());
            targetX = p == null ? t.x : p[0];
            targetY = p == null ? t.y : p[1];
        } else {
            targetX = b.enemyX;
            targetY = b.enemyY;
        }
    }
    /** Nothing known is left: walk the resource pools until something shows up. */
    private void sweep() {
        List<float[]> p = Game.pools();
        for (int k = 0; k < p.size(); k++) {
            float[] q = p.get(sweep++ % p.size());
            if (!Game.visible(me, q[0], q[1])
                    && Game.reach(me, b.eyes.home.eo, b.eyes.home.ep, q[0], q[1], crossing ? Game.HOVER : Game.LAND)) {
                targetX = q[0];
                targetY = q[1];
                return;
            }
        }
        targetX = (float) (Math.random() * Game.width());
        targetY = (float) (Math.random() * Game.height());
    }
    private void go(List<y> us, float x, float y, float slack) {
        if (b.general != null)
            for (y u : us) b.general.wish(u, x, y, true);
        List<y> far = new ArrayList<y>();
        for (y u : us)
            if (Game.d2(u.eo, u.ep, x, y) > slack * slack && u.aq()) far.add(u);
        Game.attackMove(me, far, x, y);
    }
    private static float power(List<y> us) {
        float p = 0;
        for (y u : us) p += Info.power(u);
        return p;
    }
    private static float cx(List<y> us) {
        float s = 0;
        for (y u : us) s += u.eo;
        return s / us.size();
    }
    private static float cy(List<y> us) {
        float s = 0;
        for (y u : us) s += u.ep;
        return s / us.size();
    }
    private static float spread(List<y> us, float x, float y) {
        if (us.isEmpty()) return 9999;
        float s = 0;
        for (y u : us) s += Game.dist(u.eo, u.ep, x, y);
        return s / us.size();
    }
}
