package rwbrain.brain;

import java.util.*;

/** The match told as decisions: what it saw, what it did about it. Written next to the match record. */
final class Story {
    final StringBuilder pending = new StringBuilder();
    private String last = "";
    private int lastTick;
    /** The hand-written army only thinks along now: what it says it does is not what happens. */
    boolean quiet;
    private final Set<String> once = new HashSet<String>();
    void tell(int tick, String text) {
        if (quiet) return;
        if (text.equals(last) && tick - lastTick < 60 * 60) return;
        last = text;
        lastTick = tick;
        int s = tick / 60;
        pending.append(String.format(Locale.ROOT, "%d:%02d  %s\n", s / 60, s % 60, text));
    }
    void once(int tick, String key, String text) {
        if (once.add(key)) tell(tick, text);
    }

    private float bestEnemyAir;
    private int mines, mineTick;
    private boolean pressed;
    void watch(Brain b, int tick) {
        boolean own = b.macro.learned();
        Eyes e = b.eyes;
        float air = e.enemyAir(), all = e.enemyArmy();
        if (air > 600) once(tick, "air", "看到对方出空军" + (own ? "" : "，开始补能打飞机的单位"));
        if (all > 1500 && air > all * 0.5f) once(tick, "airmain", "对方一半以上兵力是空军" + (own ? "" : "，地面推进时要带防空"));
        int turrets = 0, foeMines = 0;
        for (Eyes.Seen s : e.memory.values()) {
            if (s.info.turret && s.info.ground) turrets++;
            if (s.info.extractor) foeMines++;
        }
        if (turrets >= 5) once(tick, "turtle", "对方有 " + turrets + " 座炮塔，在缩着防守" + (own ? "" : "，改用射程更远的火炮"));
        if (foeMines >= 6 && foeMines > e.extractors.size())
            once(tick, "greed", "对方的矿比我多（至少 " + foeMines + " 口），再拖会吃亏");
        if (b.overWater)
            once(tick, "water",
                    own ? (b.airOnly ? "对方的位置只有飞机能到" : "对方在水对面")
                            : b.airOnly ? "陆军和悬浮坦克都到不了，转空军"
                                        : "剩下的目标在水对面，转悬浮坦克和军舰");
        int now = e.extractors.size();
        if (tick - mineTick > 60 * 30) {
            if (now <= mines - 2)
                tell(tick, "半分钟内丢了 " + (mines - now) + " 口矿，剩 " + now + " 口");
            else if (now >= mines + 3)
                tell(tick, "矿扩张到 " + now + " 口");
            mines = now;
            mineTick = tick;
        }
        boolean p = b.army.threat > Math.max(400, e.armyPower * 0.8f);
        if (p && !pressed)
            tell(tick,
                    "家里被攻击（对方约 " + (int) b.army.threat + "，我方陆军 " + (int) e.armyPower + "）"
                            + (own ? "" : "，先停扩张，全力造兵"));
        pressed = p;
    }
}
