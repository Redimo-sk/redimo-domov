package sk.redimo.domov;

import com.sun.net.httpserver.HttpsConfigurator;
import com.sun.net.httpserver.HttpsServer;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import javax.net.ssl.KeyManagerFactory;
import javax.net.ssl.SSLContext;

/** Spojenie prijme len server s kľúčom z pozvánky. Skúša sa na skutočnom TLS spojení v tomto počítači, kľúče vzniknú pri skúške a hneď zaniknú. */
public final class SkuskaOdtlacku {
    /** Verejný certifikát a odtlačok jeho kľúča, ako ho počíta server domácnosti (Python, SPKI v tvare DER). */
    private static final String CERTIFIKAT = "MIIBGzCBw6ADAgECAgEBMAoGCCqGSM49BAMCMBgxFjAUBgNVBAMMDWRvbW92LmV4YW1wbGUwHhcNMjYwMTAxMDAwMDAwWhcNMjYwMTMxMDAwMDAwWjAYMRYwFAYDVQQDDA1kb21vdi5leGFtcGxlMFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE"
        + "FCCfT18/+1JdetYbkqGQUssFb7RvEqQbbOfFMfNMbGniTo49PoQPXdfqydGu563PfHbkpxTAUXV9f0oi+BJnzzAKBggqhkjOPQQDAgNHADBEAiAuTjOjF9LNbtrytWroE8ZAfVeu5/0B5A11XqIsT/ShqwIgQU5XEk/PeXwvu4aVyxcZBdm4aUfMJb+pr6bizbYvTdI=",
        ODTLACOK = "G7nd1eYc80y4CJris-4HR0T38xu3d6s_PrY0GyIuXuo";
    private static final String HESLO = UUID.randomUUID().toString();
    private static final AtomicInteger PRISLO = new AtomicInteger();

    private static void over(String co, Object ma, Object je) {
        if (!java.util.Objects.equals(ma, je)) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    private static void keytool(Path sklad, String... co) throws Exception {
        List<String> p = new ArrayList<>(List.of(Path.of(System.getProperty("java.home"), "bin", "keytool").toString()));
        p.addAll(List.of(co));
        p.addAll(List.of("-keystore", sklad.toString(), "-storetype", "PKCS12", "-storepass:env", "SKUSKA_HESLO", "-alias", "server", "-validity", "2"));
        ProcessBuilder b = new ProcessBuilder(p).redirectErrorStream(true).redirectOutput(ProcessBuilder.Redirect.DISCARD);
        b.environment().put("SKUSKA_HESLO", HESLO);
        if (b.start().waitFor() != 0) throw new AssertionError("keytool " + co[0]);
    }

    private static KeyStore nacitaj(Path sklad) throws Exception {
        KeyStore k = KeyStore.getInstance("PKCS12");
        try (InputStream z = Files.newInputStream(sklad)) { k.load(z, HESLO.toCharArray()); }
        return k;
    }

    private static String odtlacok(KeyStore k) throws Exception {
        return Base64.getUrlEncoder().withoutPadding().encodeToString(MessageDigest.getInstance("SHA-256").digest(k.getCertificate("server").getPublicKey().getEncoded()));
    }

    private static HttpsServer server(KeyStore k, int kod) throws Exception {
        KeyManagerFactory kluce = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        kluce.init(k, HESLO.toCharArray());
        SSLContext c = SSLContext.getInstance("TLS");
        c.init(kluce.getKeyManagers(), null, null);
        HttpsServer s = HttpsServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        s.setHttpsConfigurator(new HttpsConfigurator(c));
        s.createContext("/app/", x -> { PRISLO.incrementAndGet(); x.sendResponseHeaders(kod, -1); x.close(); });
        s.start();
        return s;
    }

    private static boolean odpoveda(KeyStore k, int kod, String cakany) throws Exception {
        HttpsServer s = server(k, kod);
        PRISLO.set(0);
        try { return Odtlacok.odpoveda("127.0.0.1:" + s.getAddress().getPort(), cakany); } finally { s.stop(0); }
    }

    public static void main(String[] a) throws Exception {
        byte[] der = Base64.getDecoder().decode(CERTIFIKAT);
        over("odtlačok rovnaký ako zo servera", true, Odtlacok.sediCertifikat(der, ODTLACOK));
        for (String zly : new String[] {null, "", ODTLACOK.substring(1), ODTLACOK + "=", ODTLACOK.toLowerCase(), "H" + ODTLACOK.substring(1)})
            over("odmietnutý odtlačok: " + zly, false, Odtlacok.sediCertifikat(der, zly));
        over("žiadny certifikát", false, Odtlacok.sediCertifikat(null, ODTLACOK));
        over("poškodený certifikát", false, Odtlacok.sediCertifikat(new byte[] {48, 3, 1, 2, 3}, ODTLACOK));

        Path sklad = Files.createTempFile("skuska", ".p12"), iny = Files.createTempFile("skuska", ".p12");
        try {
            for (Path p : new Path[] {sklad, iny}) {
                Files.delete(p);  // keytool si súbor vytvorí sám
                keytool(p, "-genkeypair", "-keyalg", "EC", "-groupname", "secp256r1", "-dname", "CN=domov.example");
            }
            KeyStore nas = nacitaj(sklad), cudzi = nacitaj(iny);
            String kluc = odtlacok(nas);
            over("náš server", true, odpoveda(nas, 200, kluc));
            over("požiadavka prišla", 1, PRISLO.get());
            over("cudzí server", false, odpoveda(cudzi, 200, kluc));
            over("cudziemu sa nič neposlalo", 0, PRISLO.get());
            over("bez odtlačku nikto", false, odpoveda(nas, 200, null));
            over("bez odtlačku sa nič neposlalo", 0, PRISLO.get());
            over("náš server bez aplikácie", false, odpoveda(nas, 404, kluc));
            keytool(sklad, "-selfcert", "-dname", "CN=obnoveny.example");
            KeyStore obnoveny = nacitaj(sklad);
            over("certifikát je naozaj iný", false, obnoveny.getCertificate("server").equals(nas.getCertificate("server")));
            over("obnovený certifikát s tým istým kľúčom", true, odpoveda(obnoveny, 200, kluc));
            over("nikto nepočúva", false, Odtlacok.odpoveda("127.0.0.1:1", kluc));
        } finally { Files.deleteIfExists(sklad); Files.deleteIfExists(iny); }
    }
}
