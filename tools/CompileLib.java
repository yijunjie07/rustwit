import java.io.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;

/**
 * The obfuscated jar has classes and packages with the same name, which javac rejects.
 *  Writes a compile-only copy without those classes and without members that mention them.
 */
public class CompileLib {
    static final Set<String> DROP = new HashSet<>(
            Arrays.asList("com/corrodinggames/rts/game/a", "com/corrodinggames/rts/game/b", "com/corrodinggames/rts/game/units/a",
                    "com/corrodinggames/rts/game/units/d", "com/corrodinggames/rts/gameFramework/a"));
    static boolean bad(String desc) {
        for (String d : DROP)
            if (desc != null && desc.contains("L" + d + ";")) return true;
        return false;
    }
    public static void main(String[] a) throws Exception {
        try (ZipFile in = new ZipFile(a[0]); ZipOutputStream out = new ZipOutputStream(new FileOutputStream(a[1]))) {
            for (Enumeration<? extends ZipEntry> e = in.entries(); e.hasMoreElements();) {
                ZipEntry z = e.nextElement();
                String n = z.getName();
                if (!n.endsWith(".class") || DROP.contains(n.substring(0, n.length() - 6))) continue;
                byte[] b = in.getInputStream(z).readAllBytes();
                ClassWriter w = new ClassWriter(0);
                new ClassReader(b).accept(new ClassVisitor(Opcodes.ASM9, w) {
                    public MethodVisitor visitMethod(int c, String m, String d, String s, String[] x) {
                        return bad(d) ? null : super.visitMethod(c, m, d, null, x);
                    }
                    public FieldVisitor visitField(int c, String m, String d, String s, Object v) {
                        return bad(d) ? null : super.visitField(c, m, d, null, v);
                    }
                    public void visitInnerClass(String m, String o, String i, int c) {}
                    public void visitOuterClass(String o, String m, String d) {}
                }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
                out.putNextEntry(new ZipEntry(n));
                out.write(w.toByteArray());
                out.closeEntry();
            }
        }
    }
}
