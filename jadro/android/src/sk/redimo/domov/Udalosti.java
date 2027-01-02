package sk.redimo.domov;

import java.util.regex.Pattern;

/** Správy z domu po riadkoch (text/event-stream), kedy sa po výpadku spojiť znova a čo smie správa otvoriť. Bez Androidu, aby sa to dalo preskúšať. */
final class Udalosti {
    /** Server sa ozve najneskôr každé štyri minúty. Po šiestich je spojenie mŕtve, aj keď to telefón ešte nevie. */
    static final long TICHO_MS = 6 * 60_000;
    /** Správy sú vypnuté alebo kľúč neplatí. Skôr telefón zobudí aplikácia alebo nová sieť. */
    static final long VYPNUTE_MS = 6 * 60 * 60_000L;
    private static final long[] ZNOVA_MS = {5_000, 15_000, 60_000, 5 * 60_000};
    private static final Pattern NASA = Pattern.compile("/[a-z][A-Za-z0-9_./-]*"), CISLO = Pattern.compile("[0-9]{1,15}");

    static final class Udalost {
        final String druh, data;
        /** Číslo, ktorým telefón pri ďalšom spojení potvrdí, čo dostal. 0 = udalosť ho nemá, dávka ešte pokračuje. */
        final long cislo;
        private Udalost(String druh, String data, long cislo) { this.druh = druh; this.data = data; this.cislo = cislo; }
    }

    private final StringBuilder data = new StringBuilder();
    private String druh = "";
    private long cislo;

    /** `riadok` je bez konca riadka. Vráti udalosť, keď ňou práve skončila, inak null. Riadok s dvojbodkou na začiatku je len ozvena. */
    Udalost riadok(String riadok) {
        if (riadok.isEmpty()) {
            Udalost u = data.length() == 0 ? null : new Udalost(druh, data.substring(0, data.length() - 1), cislo);
            data.setLength(0);
            druh = "";
            cislo = 0;
            return u;
        }
        int d = riadok.indexOf(':');
        String pole = d < 0 ? riadok : riadok.substring(0, d), hodnota = d < 0 ? "" : riadok.substring(d + 1);
        if (hodnota.startsWith(" ")) hodnota = hodnota.substring(1);
        if ("event".equals(pole)) druh = hodnota;
        else if ("data".equals(pole)) data.append(hodnota).append('\n');
        else if ("id".equals(pole) && CISLO.matcher(hodnota).matches()) cislo = Long.parseLong(hodnota);
        return null;
    }

    /** O koľko skúsiť spojenie znova po `pokus` neúspechoch za sebou. */
    static long odklad(int pokus) { return ZNOVA_MS[Math.min(pokus, ZNOVA_MS.length - 1)]; }

    /** Čo sa po ťuknutí otvorí: stránka na našom serveri. Čokoľvek iné, aj cudzia adresa v podobe //cudzia, otvorí len aplikáciu. */
    static String kam(String url) { return url != null && NASA.matcher(url).matches() && !url.contains("..") ? url : "/app/"; }
}
