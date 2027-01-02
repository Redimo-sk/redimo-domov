package sk.redimo.domov;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Kedy merať a kedy poslať polohu. Čistý výpočet bez Androidu, aby sa dal preskúšať. V pohybe je bod každú minútu, v pokoji sa nemeria a dom dostane každých desať
 *  minút len správu, že sa nič nezmenilo. Bez spojenia body počkajú, najviac deň. Časy sú z hodín telefónu, aby čakajúce body prežili aj jeho reštart. */
final class Poloha {
    static final long BOD_MS = 60_000, POKOJ_MS = 10 * 60_000, SLABA_MS = 5 * 60_000, NAJSTARSI_MS = 24 * 60 * 60_000L;
    /** Dom prijme najviac jedno hlásenie za dvadsať sekúnd. */
    static final long ROZOSTUP_MS = 25_000;
    static final int DAVKA = 60, NAJVIAC = 1500, STOJI_BODOV = 5;
    private static final double STOJI_M = 50, POHYB_M = 100, NAJHORSIA_M = 2000, DOBRA_M = 100;
    private static final long[] ZNOVA_MS = {30_000, 60_000, 2 * 60_000, 5 * 60_000};

    static final class Bod {
        final long kedy;
        final double sirka, dlzka, presnost;
        Bod(long kedy, double sirka, double dlzka, double presnost) { this.kedy = kedy; this.sirka = sirka; this.dlzka = dlzka; this.presnost = presnost; }
    }

    private final ArrayDeque<Bod> rad = new ArrayDeque<>();
    private final ArrayDeque<Bod> okno = new ArrayDeque<>();
    private boolean pohyb = true;
    private Bod posledny;
    private long odoslane, najskor, bezBodu;
    private int pokus;
    private String obdobie = "";

    /** Po spustení nevie, kde je, preto najprv meria. */
    Poloha(long teraz) { odoslane = teraz; bezBodu = teraz; }

    static double metre(Bod a, Bod b) {
        double f1 = Math.toRadians(a.sirka), f2 = Math.toRadians(b.sirka), s = Math.sin((f2 - f1) / 2), d = Math.sin(Math.toRadians(b.dlzka - a.dlzka) / 2);
        return 2 * 6371008.8 * Math.asin(Math.min(1, Math.sqrt(s * s + Math.cos(f1) * Math.cos(f2) * d * d)));
    }

    // ------------------------------------------------------------ meranie
    boolean vPohybe() { return pohyb; }

    /** Ako často treba merať, 0 = nemerať. */
    long interval(boolean slaba) { return !pohyb ? 0 : slaba ? SLABA_MS : BOD_MS; }

    /** Telefón sa pohol: povedal to snímač pohybu alebo odpojená Wi-Fi. */
    void pohni(long teraz) {
        if (pohyb) return;
        pohyb = true;
        okno.clear();
        bezBodu = teraz;
    }

    /** Nový bod z telefónu. V pokoji prichádzajú len lacné body zo siete, tie rozhodnú iba o tom, či sa človek nepohol. */
    void bod(Bod b, long teraz) {
        if (!(b.presnost >= 0 && b.presnost <= NAJHORSIA_M) || !(Math.abs(b.sirka) <= 90 && Math.abs(b.dlzka) <= 180) || b.kedy > teraz + 60_000 || teraz - b.kedy > NAJSTARSI_MS) return;
        if (posledny != null && b.kedy <= posledny.kedy) return;
        if (!pohyb) {
            if (posledny != null && metre(posledny, b) <= POHYB_M + b.presnost + posledny.presnost) return;
            pohni(teraz);
        }
        bezBodu = teraz;
        if (posledny != null && !okno.isEmpty()) {  // telefón bez spoločného zdroja posiela body z GPS aj zo siete, presný má prednosť
            boolean dobry = b.presnost <= DOBRA_M, predosly = posledny.presnost <= DOBRA_M;
            if (b.kedy - posledny.kedy < (predosly && !dobry ? 2 * BOD_MS : dobry && !predosly ? 0 : BOD_MS - 10_000)) return;
        }
        zarad(b);
        okno.add(b);
        while (okno.size() > STOJI_BODOV) okno.remove();
        if (okno.size() < STOJI_BODOV) return;
        Bod prvy = okno.peek();
        for (Bod x : okno) if (metre(prvy, x) > Math.max(STOJI_M, Math.min(200, x.presnost))) return;
        zastan();
    }

    private void zastan() { pohyb = false; okno.clear(); }

    private void zarad(Bod b) {
        rad.add(b);
        posledny = b;
        while (rad.size() > NAJVIAC) rad.remove();
    }

    // ------------------------------------------------------------ odosielanie
    /** Čo je na rade: body od najstaršieho, prázdny zoznam = správa, že sa nič nezmenilo, null = nič. */
    List<Bod> naRade(long teraz) {
        // V budove signál nemusí prísť vôbec. Kto už raz polohu mal, prestane po chvíli skúšať a počká na ďalší pohyb.
        if (pohyb && posledny != null && teraz - bezBodu > 2 * SLABA_MS) zastan();
        while (!rad.isEmpty() && teraz - rad.peek().kedy > NAJSTARSI_MS) rad.remove();
        if (najskor - teraz > 2 * POKOJ_MS) najskor = teraz;  // niekto posunul hodiny telefónu
        if (odoslane > teraz) odoslane = teraz;
        if (teraz < najskor) return null;
        if (!rad.isEmpty()) {
            List<Bod> von = new ArrayList<>();
            for (Bod b : rad) { if (von.size() == DAVKA) break; von.add(b); }
            return von;
        }
        return !pohyb && posledny != null && teraz - odoslane >= POKOJ_MS ? new ArrayList<>() : null;
    }

    /** O koľko milisekúnd sa má pozrieť znova. */
    long dalej(long teraz) {
        long kedy = !rad.isEmpty() ? najskor : pohyb ? teraz + BOD_MS : Math.max(najskor, odoslane + POKOJ_MS);
        return Math.max(1000, Math.min(POKOJ_MS, kedy - teraz));
    }

    static final int NOVE_OBDOBIE = 409;

    /** Značka, ktorú dom dal pri poslednom súhlase alebo vymazaní. Ide s každou správou. */
    String obdobie() { return obdobie; }

    /** Človek dal nový súhlas alebo vymazal históriu. Čo telefón nameral predtým, sa nikam nepošle. Aj v pokoji treba nové meranie. */
    void nove(String znacka, long teraz) {
        obdobie = znacka;
        rad.clear();
        okno.clear();
        posledny = null;
        pohyb = true;
        bezBodu = teraz;
    }

    /** Neoznačená 403 môže prísť aj od sprostredkovateľa. Dávku skúsime znova. */
    static int odpoved(int kod, String chyba) {
        return kod == 403 && !"poloha-vypnuta".equals(chyba) ? 0 : kod;
    }

    /** 0 = nedovolal sa. Pri 401 a potvrdenej 403 meranie ukončí odosielateľ. */
    void vybavene(List<Bod> davka, int kod, long teraz) {
        if (kod == 200 || kod == 400 || kod == NOVE_OBDOBIE) {  // čo dom odmietol pre tvar, by odmietol zas
            rad.removeAll(davka);
            odoslane = teraz;
            pokus = 0;
            najskor = teraz + ROZOSTUP_MS;
        } else najskor = teraz + (kod == 429 ? ROZOSTUP_MS : ZNOVA_MS[Math.min(pokus++, ZNOVA_MS.length - 1)]);
    }

    /** Telefón má zase spojenie, na odklad po neúspechu sa nečaká. */
    void spojenie(long teraz) { if (pokus > 0) { pokus = 0; najskor = teraz; } }

    static String telo(List<Bod> davka, long teraz) {
        StringBuilder s = new StringBuilder("[");
        for (Bod b : davka) s.append(s.length() > 1 ? "," : "").append(String.format(Locale.ROOT, "[%d,%.6f,%.6f,%d]", Math.max(0, (teraz - b.kedy) / 1000), b.sirka, b.dlzka, (long) Math.ceil(b.presnost)));
        return s.append(']').toString();
    }

    // ------------------------------------------------------------ čakajúce body v úložisku aplikácie
    String cakajuce() {
        StringBuilder s = new StringBuilder(obdobie.isEmpty() ? "" : "o " + obdobie + "\n");
        for (Bod b : rad) s.append(String.format(Locale.ROOT, "%d %.6f %.6f %.1f\n", b.kedy, b.sirka, b.dlzka, b.presnost));
        return s.toString();
    }

    void obnov(String text) {
        for (String riadok : text.split("\n")) {
            String[] c = riadok.split(" ");
            if (c.length == 2 && c[0].equals("o")) obdobie = c[1];
            if (c.length != 4) continue;
            try { rad.add(new Bod(Long.parseLong(c[0]), Double.parseDouble(c[1]), Double.parseDouble(c[2]), Double.parseDouble(c[3]))); }
            catch (NumberFormatException e) { /* poškodený riadok sa vynechá */ }
        }
    }
}
