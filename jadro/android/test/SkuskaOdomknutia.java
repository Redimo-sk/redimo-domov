package sk.redimo.domov;

import java.nio.charset.StandardCharsets;
import java.util.Base64;

/** Telefón podpisuje presne to, čo overí server, a svoj kľúč volá rovnako ako on. */
public final class SkuskaOdomknutia {
    /** Verejný kľúč a jeho id, ako ho počíta server. */
    private static final String SPKI = "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEKRncdrlny7V7g7Re51d20LVpmNwlRHA1GK2vi3OoRu_4EN3K9TjophxncVh6QlrMMZexGsb2CGwLDJ9U6boXUg";
    private static final String ID = "o.xFHkp6tNU5caOJz28Lva-LvevhWhsDJ5ogRXW5JcGXU";

    private static void over(String co, Object ma, Object je) {
        if (!ma.equals(je)) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    public static void main(String[] a) throws Exception {
        byte[] spki = Base64.getUrlDecoder().decode(SPKI);
        over("id kľúča ako na serveri", ID, Odomknutie.id(spki));
        over("zápis bez výplne", SPKI, Odomknutie.b64(spki));
        over("podpisovaný text", "redimo-domov/odomknutie/v1\nhttps://domov.example.sk:8443\nVYZVA", new String(Odomknutie.sprava("domov.example.sk:8443", "VYZVA"), StandardCharsets.UTF_8));
        for (int chyba : new int[] {7, 9}) over("priveľa pokusov " + chyba, "zamknute", Odomknutie.preco(chyba));
        for (int chyba : new int[] {1, 2, 3, 5, 10, 11}) over("zrušené alebo nejde " + chyba, "zrusene", Odomknutie.preco(chyba));
    }
}
