package rwbrain.agent;

/** Called from the game's AI tick. Returning true skips the vanilla decisions for this tick. */
public final class Hook {
    private static boolean broken;
    /** Installed into the game there is no command line: the settings are a small file in the game folder. */
    static {
        java.io.File f = new java.io.File("rw-brain/settings.properties");
        if (f.isFile()) try {
                java.util.Properties p = new java.util.Properties();
                java.io.Reader r = new java.io.InputStreamReader(new java.io.FileInputStream(f), "UTF-8");
                p.load(r);
                r.close();
                for (String k : p.stringPropertyNames())
                    if (k.startsWith("rwbrain.") && System.getProperty(k) == null) System.setProperty(k, p.getProperty(k));
            } catch (java.io.IOException x) {
                System.out.println("BRAIN settings " + x);
            }
    }
    public static long seed() { return Double.doubleToLongBits(Math.random()); }
    private static final boolean DRILL = Boolean.getBoolean("rwbrain.drill");
    public static boolean buys(Object ai) { return !broken && rwbrain.brain.Brain.buys(ai); }
    public static boolean tick(Object ai, float dt) {
        if (broken) return false;
        if (DRILL) return true;
        try {
            return rwbrain.brain.Brain.tick(ai);
        } catch (Throwable t) { // never take the game down: hand the team back to the vanilla AI
            broken = true;
            System.out.println("BRAIN ERROR " + t);
            t.printStackTrace();
            return false;
        }
    }
}
