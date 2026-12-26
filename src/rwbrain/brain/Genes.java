package rwbrain.brain;

import java.lang.reflect.Field;

/**
 * Every number that shapes a style of play. Training changes these; the rules stay the same.
 *  Set with -Drwbrain.plan="name=value,..." for all teams or -Drwbrain.plan.0=... for one.
 */
final class Genes {
    // economy
    float workersEarly = 2, workersMax = 5, factoryAt = 2, factory2At = 5, factoryMoney = 2400, factoryMax = 6, airEvery = 3;
    float upgradeAt = 4, mineUpgrade = 5, factoryUpgrade = 8, t3Power = 6000, t3Ratio = 1.2f, saveShare = 0.4f, saveArmy = 1500;
    /**
     * Seconds during which spare money must not go into upgrades while pools are free: a new mine pays back in 1 minute, an
     * upgrade in 4.
     */
    float expandFirst = 0;
    // army make-up
    float heavy = 10, light = 5, hover = 3.5f, artillery = 3, artilleryShare = 0.25f, artilleryAt = 2000;
    // fighting
    float firstWave = 2400, waveStep = 900, waveRatio = 1.25f, retreat = 1.35f, guard = 0.8f, join = 1600, wing = 2400,
          wingRisk = 0.45f;
    // tricks: share of the army sent to cut mines, and whether the main attack waits until the raid has drawn the enemy away
    float raid = 0, raidSize = 4, feint = 0;
    /** Minute at which a worker sneaks off to build a hidden factory behind the enemy; 0 = never. */
    float proxy = 0;
    /** Base trade: go for their base once their field army is this many times ours, instead of dying at home; 0 = never. */
    float swap = 0;
    /** Feigned retreat: lure them onto the reserve when it is worth this share of the wave; 0 = never. */
    float bait = 0;
    // limits that used to be fixed numbers; the atlas experiments (bench/atlas.py) let her try others
    /** Seconds she keeps saving for one thing before thinking again, and how many seconds of income a choice may cost. */
    float patience = 12, reach = 120;
    /** Into about how many squads the land army splits, and how strong the ships must be before they leave the dock. */
    float squads = 5, fleet = 2600;
    /**
     * How many times everything the enemy has on land one squad should be worth, so that we go in many ways when we are far
     * ahead and in one when we are not; 0 = always the same number of squads.
     */
    float enough = 0;
    /** Above 0.5: aircraft and ships are squads like the others, led by the same net, instead of by fixed rules. */
    float one = 0;
    /** Division of labour: the share of the slow, fast and hover squads that follow a second temper; 0 = all alike. */
    float splitSlow = 0, splitFast = 0, splitHover = 0;
    /**
     * Above 0.5: squads may also be sent around the left or the right; new units come from the idle factory closest to the
     * enemy.
     */
    float flank = 0, forward = 0;
    /** The share of the income laid aside for something big while everything else goes on; 0 = stop buying and wait for it. */
    float fund = 0;
    /**
     * Above 0.5: for a building that a worker is still walking to, only the money is kept that the mines will not have made by
     * the time it gets there; 0 = its whole price, although the game takes it only on arrival.
     */
    float keep = 0;
    /** Above 0.5, and only with keep: a worker sets out for a free pool as soon as the money will be there when it arrives. */
    float ahead = 0;
    /** Above 0.5: factories and turrets may also be put up near the enemy, where nobody is known to look. */
    float hidden = 0;
    /** Above 0.5: once we clearly rule the map and know of nothing left, the squads look for what is hiding. */
    float mop = 0;
    /** Above 0.5: the free pools the buyer is told of include those that only a ship can get to. */
    float seas = 0;
    /**
     * Above 0.5: what is to be built goes to a worker who can walk there. The first idle one on the list used to get it, and with
     * him on another island nothing at home was ever built again.
     */
    float hire = 0;
    /**
     * Above 0.5: a mine across the water is one thing to decide on, ship included; the crossing itself needs no more thinking.
     */
    float over = 0;
    /**
     * Above 0.5: nobody is sent after what he cannot hit (a gunship after a submarine), and nobody to a home of theirs that is
     * seen to be empty.
     */
    float able = 0;
    /** 1: see what our allies have and see, and leave their mines alone; 2: also count on them in a fight; 3: also join them. */
    float allies = 0;
    /**
     * Above 0.5, with allies: squads may also go to an ally's home and guard its mines, and attack any enemy, not just the
     * nearest.
     */
    float aid = 0;
    // more numbers nobody ever questioned, for the big screening. Randomness of buying and leading, and seconds a squad keeps
    // to its order: 0 = as given on the command line
    float heat = 0, calm = 0, hold = 0;
    /** Ticks between two questions to the squads; how far a unit may stray from its squad, and from how far it joins one. */
    float ask = 60, leash = 700, joinFar = 400;
    /**
     * Ticks before a unit that is still carrying out an order hears the same order again. The game looks for a new way each time,
     * and an army told the same thing every 40 ticks hardly gets moving; 40 = as it always was.
     */
    float nag = 40;
    /**
     * Builders at one site, from how far they come to help, how much danger they stand, seconds before a failed site is tried
     * again.
     */
    float help = 2, helpFar = 350, flee = 1, ban = 15;
    /** How far from home and from the front line buildings are put, and from how far the small net takes over a unit. */
    float homeFar = 450, frontFar = 260, grab = 360;
    /**
     * Above 0.5: the small net only takes over a unit that has a real opponent near, one that can hit it and that it can hit. A
     * whole army used to stand at the shore looking at one submarine.
     */
    float duel = 0;
    /**
     * Above 0.5: aircraft that know of no target fly to the enemy's start position to have a look. It used to be: no scout, no
     * target, and a hundred helicopters stayed at home for the whole game.
     */
    float seek = 0;

    static Genes of(int team) {
        Genes g = new Genes();
        g.set(System.getProperty("rwbrain.plan." + team, System.getProperty("rwbrain.plan", "")));
        return g;
    }
    void copy(Genes o) {
        try {
            for (Field f : Genes.class.getDeclaredFields()) f.setFloat(this, f.getFloat(o));
        } catch (IllegalAccessException x) {
            throw new IllegalStateException(x);
        }
    }
    void set(String s) {
        for (String kv : s.split(",")) {
            int i = kv.indexOf('=');
            if (i < 0) continue;
            try {
                Field f = Genes.class.getDeclaredField(kv.substring(0, i).trim());
                f.setFloat(this, Float.parseFloat(kv.substring(i + 1)));
            } catch (Exception x) {
                throw new IllegalArgumentException("bad gene " + kv);
            }
        }
    }
}
