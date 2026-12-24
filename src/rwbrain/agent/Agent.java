package rwbrain.agent;

import java.lang.instrument.*;
import java.security.ProtectionDomain;
import org.objectweb.asm.*;

/** Patches the vanilla AI tick in memory; no game file is touched. */
public final class Agent {
    /** Path solver threads finish at random times; training/benchmarks solve inline so a seed replays exactly. */
    private static final String PATH = "com/corrodinggames/rts/gameFramework/k/o";
    private static final boolean SYNC = Boolean.getBoolean("rwbrain.sync");
    /** Training only: tells the arena who shot what off whom. */
    private static final String SHOT = "com/corrodinggames/rts/game/f";
    private static final boolean DEEDS = SYNC && (Boolean.getBoolean("rwbrain.rows") || Boolean.getBoolean("rwbrain.drill"));
    private static final String AI = "com/corrodinggames/rts/game/a/a";
    public static void premain(String args, Instrumentation inst) {
        inst.addTransformer(new ClassFileTransformer() {
            public byte[] transform(ClassLoader cl, String name, Class<?> c, ProtectionDomain d, byte[] b) {
                if (SYNC && PATH.equals(name)) return syncPaths(b);
                if (DEEDS && SHOT.equals(name)) return deeds(b);
                if (!AI.equals(name) && !(BODY && ZONE.equals(name))) return null;
                try {
                    return BODY ? yield(ZONE.equals(name) ? b : patch(b), name) : patch(b);
                } catch (Throwable t) {
                    t.printStackTrace();
                    return null;
                }
            }
        });
    }

    /** The one change to the game: its AI asks us first. Used in memory for training and, as a byte patch, by the installer. */
    static byte[] patch(byte[] b) {
        ClassReader r = new ClassReader(b);
        ClassWriter w = new ClassWriter(r, ClassWriter.COMPUTE_MAXS);
        final int[] hits = {0};
        r.accept(new ClassVisitor(Opcodes.ASM9, w) {
            public MethodVisitor visitMethod(int acc, String n, String desc, String sig, String[] ex) {
                MethodVisitor m = super.visitMethod(acc, n, desc, sig, ex);
                if (SYNC)
                    m = new MethodVisitor(Opcodes.ASM9, m) {
                        // unseeded new Random() -> seeded from Math.random()
                        public void visitMethodInsn(int op, String o, String mn, String md, boolean itf) {
                            if (op == Opcodes.INVOKESPECIAL && o.equals("java/util/Random") && md.equals("()V")) {
                                super.visitMethodInsn(Opcodes.INVOKESTATIC, "rwbrain/agent/Hook", "seed", "()J", false);
                                md = "(J)V";
                            }
                            super.visitMethodInsn(op, o, mn, md, itf);
                        }
                    };
                if (!n.equals("a") || !desc.equals("(F)V")) return m;
                hits[0]++;
                return new MethodVisitor(Opcodes.ASM9, m) {
                    public void visitCode() {
                        super.visitCode();
                        Label go = new Label();
                        visitVarInsn(Opcodes.ALOAD, 0);
                        visitVarInsn(Opcodes.FLOAD, 1);
                        visitMethodInsn(Opcodes.INVOKESTATIC, "rwbrain/agent/Hook", "tick", "(Ljava/lang/Object;F)Z", false);
                        visitJumpInsn(Opcodes.IFEQ, go);
                        // keep the engine's own per-team bookkeeping, skip only the vanilla decisions
                        visitVarInsn(Opcodes.ALOAD, 0);
                        visitVarInsn(Opcodes.FLOAD, 1);
                        visitMethodInsn(Opcodes.INVOKESPECIAL, "com/corrodinggames/rts/game/n", "a", "(F)V", false);
                        visitInsn(Opcodes.RETURN);
                        visitLabel(go);
                        visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                    }
                };
            }
        }, 0);
        System.out.println("AGENT patched methods=" + hits[0] + " classVersion=" + r.readUnsignedShort(6));
        return w.toByteArray();
    }

    /** Experiment: the vanilla AI keeps moving its troops, but buying (buildings, units, upgrades) is left to our brain. */
    private static final boolean BODY = Boolean.getBoolean("rwbrain.body");
    private static final String ZONE = "com/corrodinggames/rts/game/a/i";
    private static byte[] yield(byte[] b, String name) {
        final boolean zone = ZONE.equals(name);
        final String as = "Lcom/corrodinggames/rts/game/units/as;", y = "Lcom/corrodinggames/rts/game/units/y;",
                     q = "Lcom/corrodinggames/rts/game/units/a/";
        final java.util.List<String> what = zone ? java.util.Arrays.asList("g(" + as + ")Z", "a(" + as + "ZI)Z")
                                                 : java.util.Arrays.asList("a(" + y + q + "s;)Z", "a(" + y + q + "c;)V");
        ClassReader r = new ClassReader(b);
        ClassWriter w = new ClassWriter(r, ClassWriter.COMPUTE_MAXS);
        final int[] hits = {0};
        r.accept(new ClassVisitor(Opcodes.ASM9, w) {
            public MethodVisitor visitMethod(int acc, String n, final String desc, String sig, String[] ex) {
                MethodVisitor m = super.visitMethod(acc, n, desc, sig, ex);
                if (!what.contains(n + desc)) return m;
                hits[0]++;
                return new MethodVisitor(Opcodes.ASM9, m) {
                    public void visitCode() {
                        super.visitCode();
                        Label go = new Label();
                        visitVarInsn(Opcodes.ALOAD, 0);
                        if (zone) visitFieldInsn(Opcodes.GETFIELD, ZONE, "R", "L" + AI + ";");
                        visitMethodInsn(Opcodes.INVOKESTATIC, "rwbrain/agent/Hook", "buys", "(Ljava/lang/Object;)Z", false);
                        visitJumpInsn(Opcodes.IFEQ, go);
                        if (desc.endsWith("Z")) {
                            visitInsn(Opcodes.ICONST_0);
                            visitInsn(Opcodes.IRETURN);
                        } else
                            visitInsn(Opcodes.RETURN);
                        visitLabel(go);
                        visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                    }
                };
            }
        }, 0);
        System.out.println("AGENT body " + name + " " + hits[0]);
        return w.toByteArray();
    }

    private static byte[] deeds(byte[] b) {
        ClassReader r = new ClassReader(b);
        ClassWriter w = new ClassWriter(r, ClassWriter.COMPUTE_MAXS);
        final int[] hits = {0};
        final String am = "com/corrodinggames/rts/game/units/am", f = "FL" + SHOT + ";";
        r.accept(new ClassVisitor(Opcodes.ASM9, w) {
            public MethodVisitor visitMethod(int acc, String n, String desc, String sig, String[] ex) {
                MethodVisitor m = super.visitMethod(acc, n, desc, sig, ex);
                if (!n.equals("a") || !desc.equals("(L" + am + ";L" + am + ";" + f + "Z)V")) return m;
                return new MethodVisitor(Opcodes.ASM9, m) {
                    public void visitCode() {
                        super.visitCode();
                        visitVarInsn(Opcodes.ALOAD, 1);
                        super.visitMethodInsn(
                                Opcodes.INVOKESTATIC, "rwbrain/arena/Deeds", "before", "(Ljava/lang/Object;)V", false);
                    }
                    public void visitMethodInsn(int op, String o, String mn, String md, boolean itf) {
                        super.visitMethodInsn(op, o, mn, md, itf);
                        if (o.equals(am) && mn.equals("a") && md.equals("(L" + am + ";" + f + ")F")) {
                            hits[0]++;
                            visitVarInsn(Opcodes.ALOAD, 1);
                            visitVarInsn(Opcodes.ALOAD, 0);
                            super.visitMethodInsn(Opcodes.INVOKESTATIC, "rwbrain/arena/Deeds", "hurt",
                                    "(Ljava/lang/Object;Ljava/lang/Object;)V", false);
                        }
                    }
                };
            }
        }, 0);
        System.out.println("AGENT deeds " + hits[0]);
        return w.toByteArray();
    }

    private static byte[] syncPaths(byte[] b) {
        ClassReader r = new ClassReader(b);
        ClassWriter w = new ClassWriter(r, ClassWriter.COMPUTE_MAXS);
        r.accept(new ClassVisitor(Opcodes.ASM9, w) {
            public MethodVisitor visitMethod(int acc, String n, String desc, String sig, String[] ex) {
                boolean wake = n.equals("a") && desc.equals("()V"), run = n.equals("run") && desc.equals("()V");
                MethodVisitor m = super.visitMethod(acc, n, desc, sig, ex);
                if (!wake && !run) return m;
                m.visitCode();
                if (wake) {
                    m.visitVarInsn(Opcodes.ALOAD, 0);
                    m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, PATH, "b", "()V", false);
                }
                m.visitInsn(Opcodes.RETURN);
                m.visitMaxs(0, 0);
                m.visitEnd();
                return null;
            }
        }, 0);
        System.out.println("AGENT path solver inline");
        return w.toByteArray();
    }

    /** Build step: writes the patched AI class next to the original one. Args: game-lib.jar folder */
    public static void main(String[] x) throws Exception {
        java.util.zip.ZipFile z = new java.util.zip.ZipFile(x[0]);
        java.io.DataInputStream in = new java.io.DataInputStream(z.getInputStream(z.getEntry(AI + ".class")));
        java.io.ByteArrayOutputStream o = new java.io.ByteArrayOutputStream();
        byte[] q = new byte[65536];
        for (int n; (n = in.read(q)) > 0;) o.write(q, 0, n);
        z.close();
        java.io.FileOutputStream f = new java.io.FileOutputStream(x[1] + "/old.class");
        f.write(o.toByteArray());
        f.close();
        f = new java.io.FileOutputStream(x[1] + "/new.class");
        f.write(patch(o.toByteArray()));
        f.close();
    }
}
