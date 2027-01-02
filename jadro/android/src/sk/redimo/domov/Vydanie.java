package sk.redimo.domov;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Riadok, ktorým portál ohlasuje vydanie obalu: „číslo veľkosť odtlačok najstarší-Android“. Čokoľvek iné sa odmietne. */
final class Vydanie {
    private static final Pattern RIADOK = Pattern.compile("([1-9][0-9]{0,8}) ([1-9][0-9]{0,7}) ([0-9a-f]{64}) ([0-9]{2,3})\\s?");
    final int cislo, android;
    final long velkost;
    private final String odtlacok;

    private Vydanie(int cislo, long velkost, String odtlacok, int android) { this.cislo = cislo; this.velkost = velkost; this.odtlacok = odtlacok; this.android = android; }

    static Vydanie z(String riadok) {
        Matcher m = RIADOK.matcher(riadok == null ? "" : riadok);
        return m.matches() ? new Vydanie(Integer.parseInt(m.group(1)), Long.parseLong(m.group(2)), m.group(3), Integer.parseInt(m.group(4))) : null;
    }

    boolean novsie(int moje, int android) { return cislo > moje && android >= this.android; }

    /** Prenesie balík do inštalácie. True, len keď sedí dĺžka aj odtlačok. Dlhší balík sa ani nedočíta. */
    boolean prenes(InputStream odkial, OutputStream kam) throws IOException {
        MessageDigest h;
        try { h = MessageDigest.getInstance("SHA-256"); } catch (NoSuchAlgorithmException e) { throw new IOException(e); }
        byte[] cast = new byte[16384];
        long spolu = 0;
        for (int n; (n = odkial.read(cast)) > 0; ) {
            if ((spolu += n) > velkost) return false;
            h.update(cast, 0, n);
            kam.write(cast, 0, n);
        }
        StringBuilder s = new StringBuilder(64);
        for (byte b : h.digest()) s.append(Character.forDigit(b >> 4 & 15, 16)).append(Character.forDigit(b & 15, 16));
        return spolu == velkost && MessageDigest.isEqual(s.toString().getBytes(), odtlacok.getBytes());
    }
}
