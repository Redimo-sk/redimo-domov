package sk.redimo.domov;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.nio.ByteBuffer;
import java.util.Collections;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Čo je v QR kóde, ktorý správca ukázal zariadeniu. Prijme sa len odkaz na pridanie tabletu a pozvánka servera inej domácnosti, nič iné sa neotvorí. */
final class Kod {
    static final String ADRESA = "(?=.{4,190}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,24}(:[0-9]{2,5})?";
    private static final Pattern ODKAZ = Pattern.compile("https://([a-z0-9.:-]{4,190})/tablet#[A-Za-z0-9_-]{43}");
    private static final Pattern POZVANKA = Pattern.compile("redimo-domov://pozvanka\\?v=1&dom=(d_[a-z2-7]{20})&meno=([a-z0-9.-]{4,190})&ip=([0-9.]{7,15})&odtlacok=([A-Za-z0-9_-]{43})&kod=([A-Za-z0-9_-]{32})");
    private static final Pattern IP = Pattern.compile("((25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])(\\.(?!$)|$)){4}");
    /** Pozvánka smie viesť len do domácej siete. Verejná autorita na také meno ani adresu certifikát vydať nesmie, cudzí server by sa teda za domácnosť nevydal ani s certifikátom, ktorému Android verí. */
    private static final Pattern DOMA_MENO = Pattern.compile("[a-z0-9.-]+\\.local"), DOMA_IP = Pattern.compile("(10|192\\.168|172\\.(1[6-9]|2[0-9]|3[01]))\\..+");

    private Kod() { }

    /** Text QR kódu zo šedého obrazu, null, keď v ňom nijaký nie je. */
    static String text(ByteBuffer jas, int sirka, int vyska, int krok) {
        byte[] body = new byte[krok * vyska];
        ByteBuffer b = jas.duplicate();
        b.rewind();
        b.get(body, 0, Math.min(body.length, b.remaining()));
        try {
            return new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(new PlanarYUVLuminanceSource(body, krok, vyska, 0, 0, sirka, vyska, false))),
                Collections.singletonMap(DecodeHintType.TRY_HARDER, Boolean.TRUE)).getText();
        } catch (ReaderException | RuntimeException e) { return null; }  // pokazený obraz z kamery nesmie zhodiť obrazovku
    }

    /** Prihlásenie od portálu: náhodných 43 znakov, trvalé má pred nimi druh a verziu účtu. */
    private static final Pattern RELACIA = Pattern.compile("(z\\.[0-9]{1,10}\\.|[pt]\\.)?[A-Za-z0-9_-]{43}");

    /** Dal už dom zariadeniu prihlásenie? Rozhoduje celé meno sušienky aj tvar hodnoty. Portál ju dá až po prihlásení, prázdna ani hocijaká iná hodnota prihlásením nie je. */
    static boolean prihlasene(String susienky, String meno) {
        if (susienky != null) for (String s : susienky.split(";")) { s = s.trim(); if (s.startsWith(meno + "=") && RELACIA.matcher(s.substring(meno.length() + 1)).matches()) return true; }
        return false;
    }

    /** Adresa domu z odkazu na pridanie tabletu, null pri čomkoľvek inom. */
    static String domov(String odkaz) {
        Matcher z = odkaz == null ? null : ODKAZ.matcher(odkaz);
        return z != null && z.matches() && z.group(1).matches(ADRESA) ? z.group(1) : null;
    }

    /** Meno balíka samo osebe nepreukazuje pôvod ani možnosť otvoriť odkaz. */
    static boolean maChrome(boolean podpis, boolean vlastnaAktivita, boolean povolena, boolean verejna) {
        return podpis && vlastnaAktivita && povolena && verejna;
    }

    /** `ziadost` je čas a číslo, ktoré si aplikácia zapísala, keď otvorila prehliadač. Hodiny vrátené dozadu platnosť nepredĺžia. */
    static boolean odpoved(String ziadost, String cislo, long teraz) {
        int i = ziadost.indexOf(' ');
        if (i < 1 || cislo.length() != 43 || !cislo.equals(ziadost.substring(i + 1))) return false;
        long vek = teraz - Long.parseLong(ziadost.substring(0, i));
        return vek >= 0 && vek < 600_000;
    }

    /** Pozvánka servera, ktorý prihlasuje kľúčom zariadenia. `stranke` je to, čo z nej dostane aplikácia za mriežkou. */
    static final class Pozvanka {
        final String meno, ip, odtlacok, stranke;
        private Pozvanka(Matcher z) {
            meno = z.group(2);
            ip = z.group(3);
            odtlacok = z.group(4);
            stranke = "#pozvanka?v=1&dom=" + z.group(1) + "&odtlacok=" + odtlacok + "&kod=" + z.group(5);
        }
    }

    /** Null pri inej verzii, chýbajúcom alebo cudzom poli, inej dĺžke a pri nezmyselnej adrese. */
    static Pozvanka pozvanka(String odkaz) {
        Matcher z = odkaz == null ? null : POZVANKA.matcher(odkaz);
        return z != null && z.matches() && z.group(2).matches(ADRESA) && DOMA_MENO.matcher(z.group(2)).matches() && IP.matcher(z.group(3)).matches() && DOMA_IP.matcher(z.group(3)).matches() ? new Pozvanka(z) : null;
    }
}
