package rwbrain.brain;

import com.corrodinggames.rts.game.a.a;
import com.corrodinggames.rts.game.n;
import com.corrodinggames.rts.game.units.am;
import com.corrodinggames.rts.game.units.y;
import com.corrodinggames.rts.gameFramework.l;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;

/** One brain per AI team. Layers only talk through the fields here, so each can be replaced on its own. */
public final class Brain {
    private static final Brain[] BY_TEAM = new Brain[128];
    private static final String TEAMS = System.getProperty("rwbrain.teams", "all");

    final a me;
    final Eyes eyes;
    final Macro macro;
    final Army army;
    final Scouting scouting;
    final Hunt hunt;
    final Genes g;
    final Raids raids;
    final Commander commander;
    final General general;
    final Plan plan;
    final Story story = new Story();
    final Ferry ferry;
    final MatchLog log;
    final Guess guess;
    final Match match = new Match(this);
    private Handling handling;
    Coach coach;
    float enemyX, enemyY;
    boolean enemyKnown;
    /** Tanks alone cannot finish this: the enemy, or what is left of it, is across water. */
    boolean overWater, airOnly;
    private int nextTerrain;
    private int next;

    /** Training only: the brain of the other side. */
    static Brain of(int k) { return k < 0 || k >= BY_TEAM.length ? null : BY_TEAM[k]; }

    /** Returns true when this team is ours and the vanilla decisions must be skipped. */
    public static boolean tick(Object ai) {
        a me = (a) ai;
        l game = l.B();
        if (me.k >= 0 && me.k < BY_TEAM.length && BY_TEAM[me.k] != null && BY_TEAM[me.k].me == me)
            BY_TEAM[me.k].log.finish(game.bx); // also for a beaten team, whose turn ends below
        if (me.k < 0 || me.k >= BY_TEAM.length || me.aX || me.aZ || game.cb.j() || game.bX.B && !game.bX.C) return false;
        // training only: keep the referee's books on a vanilla opponent too, without touching what it does
        boolean ours = TEAMS.equals("all") || ("," + TEAMS + ",").contains("," + me.k + ",");
        if (!ours && !Boolean.getBoolean("rwbrain.rows")) return false;
        Brain b = BY_TEAM[me.k];
        if (b == null || b.me != me) {
            boolean any = false;
            for (int k = 0; k < am.bE.size() && !any; k++) any = ((am) am.bE.get(k)).bX == me;
            if (!any) return false;
            BY_TEAM[me.k] = b = new Brain(me);
        }
        if (ours) {
            b.step(game.bx);
            if (b.handling == null) b.handling = new Handling(b);
            b.handling.step(game.bx);
        } else if (game.bx >= b.next) {
            b.next = game.bx + 10;
            b.eyes.scan(game.bx);
            b.guess.step(game.bx);
            b.commander.step(game.bx);
        }
        return ours && !Game.loose[me.k];
    }
    /** Experiment: the vanilla AI moves this team's troops while we do the buying. */
    public static boolean buys(Object ai) {
        a me = (a) ai;
        return me.k >= 0 && me.k < BY_TEAM.length && BY_TEAM[me.k] != null && BY_TEAM[me.k].me == me && Game.loose[me.k];
    }

    private Brain(a me) {
        this.me = me;
        plain = span(System.getProperty("rwbrain.plain." + me.k, ""));
        Game.loose[me.k] = "vanilla".equals(System.getProperty("rwbrain.body." + me.k));
        g = Genes.of(me.k);
        raids = new Raids(this);
        commander = new Commander(this);
        eyes = new Eyes(me);
        macro = new Macro(this);
        army = new Army(this);
        scouting = new Scouting(this);
        hunt = new Hunt(this);
        ferry = new Ferry(this);
        log = new MatchLog(this);
        guess = new Guess(this);
        Trial.of(this);
        general = General.of(this);
        plan = Plan.of(this);
        // Start positions are public map knowledge; everything else about the enemy has to be seen.
        for (int k = 0; k < am.bE.size(); k++) {
            am u = (am) am.bE.get(k);
            if (u.bX != null && me.c(u.bX) && Info.of(u).name.equals("commandCenter")) bases.add(new float[] {u.eo, u.ep});
        }
        foe();
    }

    /** Start positions of all enemies where something may still be standing. */
    final List<float[]> bases = new ArrayList<float[]>();
    /**
     * The enemy we are working on: the nearest start position, until we have seen with our own eyes that nothing is left there.
     */
    private void foe() {
        y h = eyes.home;
        if (bases.isEmpty()) return;
        if (h != null)
            for (Iterator<float[]> it = bases.iterator(); bases.size() > 1 && it.hasNext();) {
                float[] p = it.next();
                if (!Game.visible(me, p[0], p[1])) continue;
                boolean left = false;
                for (Eyes.Seen s : eyes.memory.values())
                    if (s.info.building && Game.d2(s.x, s.y, p[0], p[1]) < 450 * 450) {
                        left = true;
                        break;
                    }
                if (!left) {
                    it.remove();
                    story.tell(Game.tick(), "拆掉一家，换下一个对手");
                }
            }
        float[] best = bases.get(0);
        float bs = Float.MAX_VALUE;
        if (h != null)
            for (float[] p : bases) {
                float d = Game.dist(h.eo, h.ep, p[0], p[1]) * (Game.reach(me, h.eo, h.ep, p[0], p[1], Game.LAND) ? 1 : 2)
                        * (enemyKnown && p[0] == enemyX && p[1] == enemyY ? 0.8f : 1);
                if (d < bs) {
                    bs = d;
                    best = p;
                }
            }
        enemyX = best[0];
        enemyY = best[1];
        enemyKnown = true;
    }

    private void terrain() {
        foe();
        y h = eyes.home;
        if (h == null) return;
        if (enemyKnown && !Game.reach(me, h.eo, h.ep, enemyX, enemyY, Game.LAND)) {
            overWater = true;
            airOnly = !Game.reach(me, h.eo, h.ep, enemyX, enemyY, Game.HOVER);
            return;
        }
        boolean land = false, water = false, hover = false;
        for (Eyes.Seen s : eyes.memory.values())
            if (s.info.building || s.info.builder) {
                if (Game.reach(me, h.eo, h.ep, s.x, s.y, Game.LAND) || eyes.stand(s, eyes.artillery()) != null)
                    land = true;
                else {
                    water = true;
                    hover |= Game.reach(me, h.eo, h.ep, s.x, s.y, Game.HOVER);
                }
            }
        overWater = !land && water && eyes.armyPower > 6000 && eyes.enemyArmy() < eyes.armyPower * 0.5f;
        airOnly = overWater && !hover;
    }

    /**
     * To find out what a plan was worth (bench/fork.py): -Drwbrain.plain.N=from:to, seconds during which she plays as she does
     * without any plan. Never set in the game.
     */
    private final int[] plain;
    private Genes planned;
    private static int[] span(String s) {
        if (s.isEmpty()) return null;
        String[] p = s.split(":");
        return new int[] {60 * Integer.parseInt(p[0]), 60 * Integer.parseInt(p[1])};
    }
    boolean plain() {
        int t = Game.tick();
        return plain != null && t >= plain[0] && t < plain[1];
    }
    private void plainly() {
        if (plain == null) return;
        if (plain() && planned == null) {
            planned = new Genes();
            planned.copy(g);
            g.copy(new Genes());
        } else if (!plain() && planned != null) {
            g.copy(planned);
            planned = null;
        }
    }
    private static final boolean[] OMNI = {Boolean.getBoolean("rwbrain.omni.0"), Boolean.getBoolean("rwbrain.omni.1")};
    /** For exams only: from which second on this side is told where the enemy's buildings are. What would scouting be worth? */
    private static final int[] PEEK = {Integer.getInteger("rwbrain.peek.0", -1), Integer.getInteger("rwbrain.peek.1", -1)};
    private void step(int tick) {
        if (tick < next) return;
        next = tick + 10;
        plainly();
        eyes.all = OMNI[me.k & 1];
        eyes.peek = PEEK[me.k & 1] < 0 ? Integer.MAX_VALUE : 60 * PEEK[me.k & 1];
        eyes.together = g.allies > .5f;
        eyes.count = g.allies > 1.5f;
        eyes.scan(tick);
        if (eyes.home == null && eyes.builders.isEmpty()) return;
        if (tick >= nextTerrain) {
            nextTerrain = tick + 300;
            terrain();
        }
        guess.step(tick);
        commander.step(tick);
        if (plan != null) plan.step(tick);
        if (coach == null && System.getProperty("rwbrain.coach." + me.k) != null) coach = Coach.of(this);
        if (coach != null) coach.step(tick);
        if (Trial.OF[me.k] != null) Trial.OF[me.k].step(tick);
        scouting.step(tick);
        raids.step(tick);
        story.quiet = general != null && general.leads;
        army.step(tick);
        story.quiet = false;
        if (general != null) general.step(tick);
        hunt.step(tick);
        ferry.step(tick);
        macro.step(tick);
        macro.watch(tick);
        story.watch(this, tick);
        log.step(tick);
    }
}
