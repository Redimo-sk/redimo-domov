package sk.redimo.domov;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.security.MessageDigest;
import java.util.Arrays;

/** Ktoré vydanie sa smie nainštalovať a že poškodený, kratší ani dlhší balík neprejde. */
public final class SkuskaVydania {
    private static void over(String co, Object ma, Object je) {
        if (!java.util.Objects.equals(ma, je)) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    private static boolean prenes(Vydanie v, byte[] balik) throws Exception {
        ByteArrayOutputStream kam = new ByteArrayOutputStream();
        boolean sedi = v.prenes(new ByteArrayInputStream(balik), kam);
        if (sedi && !Arrays.equals(balik, kam.toByteArray())) throw new AssertionError("zapísalo sa niečo iné");
        return sedi;
    }

    public static void main(String[] a) throws Exception {
        byte[] balik = new byte[50_001];
        new java.util.Random(7).nextBytes(balik);
        String odtlacok = String.format("%064x", new java.math.BigInteger(1, MessageDigest.getInstance("SHA-256").digest(balik)));
        Vydanie v = Vydanie.z("7 " + balik.length + " " + odtlacok + " 26\n");
        over("novšie", true, v.novsie(6, 30));
        over("rovnaké sa neinštaluje", false, v.novsie(7, 30));
        over("staršie sa neinštaluje", false, v.novsie(8, 30));
        over("na príliš starý Android nie", false, v.novsie(6, 25));
        over("celý balík", true, prenes(v, balik));
        over("kratší balík", false, prenes(v, Arrays.copyOf(balik, balik.length - 1)));
        over("dlhší balík", false, prenes(v, Arrays.copyOf(balik, balik.length + 1)));
        byte[] zly = balik.clone();
        zly[30_000] ^= 1;
        over("zmenený jeden bit", false, prenes(v, zly));
        over("prázdny balík", false, prenes(v, new byte[0]));
        for (String zlyRiadok : new String[] {null, "", "7", "0 5 " + odtlacok + " 26", "7 0 " + odtlacok + " 26", "-7 5 " + odtlacok + " 26", "7 5 " + odtlacok.toUpperCase() + " 26", "7 999999999 " + odtlacok + " 26",
            "7 5 " + odtlacok + " 26 navyše", "7 5 " + odtlacok.substring(1) + " 26", "<html>prihlásenie</html>", "99999999999 5 " + odtlacok + " 26"}) over("odmietnuté: " + (zlyRiadok == null ? "nič" : zlyRiadok.replace(odtlacok, "…")), null, Vydanie.z(zlyRiadok));
    }
}
