import java.io.*;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.*;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import java.util.regex.*;
import java.util.zip.*;
/** 帮手：向训练的那台 Mac 领练习局，打完把记录交回去。只在自己的文件夹里写东西；只运行签过名的局。 */
public class Worker {
    static final boolean WIN = System.getProperty("os.name").startsWith("Windows");
    static final String KEY = System.getenv("RW_TOKEN"), WHO = HexFormat.of().formatHex(SecureRandom.getSeed(6));
    static final Path HOME = Path.of("").toAbsolutePath(), CACHE = HOME.resolve("cache"), WORK = HOME.resolve("work");
    static final List<String> ADDR = new ArrayList<>();
    static volatile String at;
    static final HttpClient WEB = HttpClient.newBuilder()
                                          .version(HttpClient.Version.HTTP_1_1)
                                          .proxy(HttpClient.Builder.NO_PROXY)
                                          .connectTimeout(Duration.ofSeconds(4))
                                          .build();
    static final AtomicInteger won = new AtomicInteger(), busy = new AtomicInteger(), bad = new AtomicInteger();
    static volatile boolean linked;
    static final Set<Process> games = ConcurrentHashMap.newKeySet();

    public static void main(String[] a) throws Exception {
        ADDR.addAll(List.of(a));
        at = a[0];
        Files.createDirectories(CACHE);
        wipe(WORK);
        Files.createDirectories(WORK);
        long ram = ((com.sun.management.OperatingSystemMXBean) java.lang.management.ManagementFactory.getOperatingSystemMXBean())
                           .getTotalMemorySize()
                >> 20;
        int cores = Runtime.getRuntime().availableProcessors();
        int n = (int) Math.max(1, Math.min(cores > 4 ? cores - 1 : cores, (ram - 3000) / 600));
        if (System.getenv("RW_SLOTS") != null) n = Integer.parseInt(System.getenv("RW_SLOTS"));
        Runtime.getRuntime().addShutdownHook(new Thread(() -> games.forEach(Process::destroyForcibly)));
        if (WIN) awake();
        System.out.println("最多同时打 " + n + " 局。关掉这个窗口就停止帮忙。");
        for (int k = 0; k < n; k++) {
            Thread t = new Thread(Worker::loop);
            t.setDaemon(true);
            t.start();
        }
        String last = "";
        for (int k = 0;; k++) {
            if (k % 5 == 0 && linked) try {
                    ask("/beat", new byte[0], 10);
                } catch (IOException x) {}
            String s = linked ? "已打完 " + won + " 局，正在打 " + busy + " 局" + (bad.get() > 0 ? "，失败 " + bad : "")
                              : "等那台 Mac 开始训练";
            if (!s.equals(last)) {
                System.out.print("\r" + s + "          ");
                System.out.flush();
                last = s;
            }
            Thread.sleep(1000);
        }
    }
    static void loop() {
        while (true) try {
                HttpResponse<byte[]> r = ask("/take", new byte[0], 40);
                linked = true;
                if (r.statusCode() != 200) continue;
                String j = new String(r.body(), StandardCharsets.UTF_8);
                busy.incrementAndGet();
                try {
                    byte[] b = play(j);
                    if (b == null)
                        bad.incrementAndGet();
                    else {
                        ask("/done/" + one(j, "id"), b, 60);
                        won.incrementAndGet();
                    }
                } finally {
                    busy.decrementAndGet();
                }
            } catch (IOException x) {
                linked = false;
                at = ADDR.get((ADDR.indexOf(at) + 1) % ADDR.size());
                nap(3000);
            } catch (Exception x) {
                bad.incrementAndGet();
                nap(3000);
            }
    }
    static void nap(int ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException x) {}
    }

    // ---------- 来往 ----------
    static String hex(byte[] b) { return HexFormat.of().formatHex(b); }
    static String sha(byte[] b) {
        try {
            return hex(MessageDigest.getInstance("SHA-256").digest(b));
        } catch (GeneralSecurityException x) {
            throw new IllegalStateException(x);
        }
    }
    static String sign(String... a) {
        try {
            javax.crypto.Mac m = javax.crypto.Mac.getInstance("HmacSHA256");
            m.init(new javax.crypto.spec.SecretKeySpec(KEY.getBytes(), "HmacSHA256"));
            return hex(m.doFinal(String.join("\n", a).getBytes(StandardCharsets.UTF_8)));
        } catch (GeneralSecurityException x) {
            throw new IllegalStateException(x);
        }
    }
    static HttpResponse<byte[]> ask(String path, byte[] body, int seconds) throws IOException {
        String t = Long.toString(System.currentTimeMillis()), s = sign(path, WHO, t, sha(body));
        try {
            HttpResponse<byte[]> r = WEB.send(HttpRequest.newBuilder(URI.create("http://" + at + ":8765" + path))
                                                      .timeout(Duration.ofSeconds(seconds))
                                                      .header("X-Who", WHO)
                                                      .header("X-Time", t)
                                                      .header("X-Sig", s)
                                                      .POST(HttpRequest.BodyPublishers.ofByteArray(body))
                                                      .build(),
                    HttpResponse.BodyHandlers.ofByteArray());
            if (!MessageDigest.isEqual(
                        r.headers().firstValue("X-Sig").orElse("").getBytes(), sign("reply", s, sha(r.body())).getBytes()))
                throw new IOException("对方的暗号不对");
            return r;
        } catch (InterruptedException x) {
            throw new IOException(x);
        }
    }
    static String one(String j, String k) {
        Matcher m = Pattern.compile("\"" + k + "\": \"([0-9a-f]+)\"").matcher(j);
        if (!m.find()) throw new IllegalArgumentException(k);
        return m.group(1);
    }
    /** 只会有 python json.dumps 写出来的字符串数组 */
    static List<String> many(String j, String k) {
        int i = j.indexOf("\"" + k + "\": [") + k.length() + 5;
        List<String> r = new ArrayList<>();
        if (i < k.length() + 5) throw new IllegalArgumentException(k);
        while (j.charAt(i) != ']') {
            if (j.charAt(i) != '"') {
                i++;
                continue;
            }
            StringBuilder s = new StringBuilder();
            for (i++; j.charAt(i) != '"'; i++) {
                char c = j.charAt(i);
                if (c != '\\') {
                    s.append(c);
                    continue;
                }
                c = j.charAt(++i);
                if (c == 'u') {
                    s.append((char) Integer.parseInt(j.substring(i + 1, i + 5), 16));
                    i += 4;
                } else
                    s.append(c == 'n' ? '\n' : c == 't' ? '\t' : c);
            }
            r.add(s.toString());
            i++;
        }
        return r;
    }
    static synchronized Path blob(String h) throws IOException { // 按指纹领文件，领过的留着
        Path p = CACHE.resolve(h);
        if (Files.exists(p)) return p;
        byte[] b = ask("/blob/" + h, new byte[0], 600).body();
        if (!sha(b).equals(h)) throw new IOException("文件不完整");
        Path t = CACHE.resolve(h + ".part");
        Files.write(t, b);
        return Files.move(t, p, StandardCopyOption.REPLACE_EXISTING);
    }
    static synchronized Path folder(String h) throws IOException {
        Path d = CACHE.resolve(h + ".d");
        if (Files.exists(d)) return d;
        Path t = CACHE.resolve(h + ".tmp");
        wipe(t);
        try (ZipInputStream z = new ZipInputStream(new BufferedInputStream(Files.newInputStream(blob(h))))) {
            for (ZipEntry e; (e = z.getNextEntry()) != null;) {
                Path q = t.resolve(e.getName()).normalize();
                if (!q.startsWith(t)) throw new IOException("路径不对");
                Files.createDirectories(q.getParent());
                Files.copy(z, q);
            }
        }
        return Files.move(t, d);
    }

    // ---------- 打一局 ----------
    static byte[] play(String j) throws Exception {
        Path game = folder(one(j, "game")), build = folder(one(j, "build"));
        for (String f : many(j, "files")) blob(f);
        Path d = WORK.resolve(one(j, "id"));
        Files.createDirectories(d.resolve("log"));
        try {
            try (DirectoryStream<Path> l = Files.newDirectoryStream(game)) {
                for (Path p : l) link(d.resolve(p.getFileName()), p);
            }
            List<String> c = new ArrayList<>(List.of(Path.of(System.getProperty("java.home"), "bin", "java").toString()));
            for (String x : many(j, "args"))
                c.add(x.replace("{B}", "../../cache/" + build.getFileName())
                                .replace("{F}", "../../cache/")
                                .replace("{D}", ".")
                                .replace("{;}", File.pathSeparator));
            Process p = new ProcessBuilder(c)
                                .directory(d.toFile())
                                .redirectErrorStream(true)
                                .redirectOutput(d.resolve("out.txt").toFile())
                                .start();
            games.add(p);
            p.getOutputStream().close();
            try {
                if (!p.waitFor(300, TimeUnit.SECONDS)) {
                    p.destroyForcibly().waitFor();
                    return null;
                }
            } finally {
                games.remove(p);
            }
            ByteArrayOutputStream b = new ByteArrayOutputStream();
            try (ZipOutputStream z = new ZipOutputStream(b)) {
                put(z, "out.txt", d.resolve("out.txt"));
                try (DirectoryStream<Path> l = Files.newDirectoryStream(d.resolve("log"))) {
                    for (Path q : l) put(z, "log/" + q.getFileName(), q);
                }
            }
            return b.toByteArray();
        } finally {
            try {
                wipe(d);
            } catch (IOException x) {}
        }
    }
    static void put(ZipOutputStream z, String n, Path p) throws IOException {
        z.putNextEntry(new ZipEntry(n));
        Files.copy(p, z);
        z.closeEntry();
    }
    /** 每局一个文件夹，游戏文件不重复拷贝。Windows 上普通用户建不了符号链接，用目录联接和硬链接 */
    static void link(Path to, Path from) throws Exception {
        if (!WIN) {
            Files.createSymbolicLink(to, from);
            return;
        }
        if (!Files.isDirectory(from)) {
            Files.createLink(to, from);
            return;
        }
        Process p =
                new ProcessBuilder("cmd", "/c", "mklink", "/J", to.toString(), from.toString()).redirectErrorStream(true).start();
        p.getInputStream().readAllBytes();
        if (p.waitFor() != 0) throw new IOException("mklink");
    }
    /** 删自己建的临时文件夹；碰到链接只删链接，绝不进去 */
    static void wipe(Path d) throws IOException {
        if (!Files.exists(d, LinkOption.NOFOLLOW_LINKS)) return;
        if (Files.isDirectory(d, LinkOption.NOFOLLOW_LINKS)
                && d.toRealPath().equals(d.getParent().toRealPath().resolve(d.getFileName())))
            try (DirectoryStream<Path> l = Files.newDirectoryStream(d)) {
                for (Path p : l) wipe(p);
            }
        Files.delete(d);
    }
    /** 帮忙时别让 Windows 自己睡着；窗口一关就失效 */
    static void awake() {
        String s = "Add-Type -Name S -Namespace W -MemberDefinition '[DllImport(\"kernel32.dll\")] public static extern uint "
                   + "SetThreadExecutionState(uint e);'; [void][W.S]::SetThreadExecutionState([uint32]\"0x80000001\"); "
                   + "Wait-Process -Id "
                + ProcessHandle.current().pid();
        try {
            new ProcessBuilder("powershell", "-NoProfile", "-EncodedCommand",
                    Base64.getEncoder().encodeToString(s.getBytes(StandardCharsets.UTF_16LE)))
                    .redirectErrorStream(true)
                    .redirectOutput(ProcessBuilder.Redirect.DISCARD)
                    .start();
        } catch (IOException x) {}
    }
}
