package sk.redimo.domov;

/** Kedy sa má telefón ozvať domu. Čistý výpočet bez Androidu, aby sa dal preskúšať. Polohu nepozná, vie len, v ktorej Wi-Fi telefón je.
 *  Či je to domáca sieť, rozhodne server podľa toho, odkiaľ hlásenie prišlo. Krátky výpadok Wi-Fi odchod nie je a pri neúspechu sa čas udalosti nestratí. */
final class Pritomnost {
    static final long ODCHOD_MS = 90_000, TEP_MS = 15 * 60_000;
    private static final long[] ZNOVA_MS = {10_000, 30_000, 2 * 60_000, 5 * 60_000};

    static final class Sprava {
        /** „wifi“: telefón sa pripojil, „bezwifi“: odpojil sa a nevrátil, „tep“: stále žije. */
        final String co;
        final long kedy;
        private final long siet;
        private Sprava(String co, long kedy, long siet) { this.co = co; this.kedy = kedy; this.siet = siet; }
    }

    private long siet, hlasena = -1, zmena, odoslana = Long.MIN_VALUE / 2, najskor = Long.MIN_VALUE / 2;
    private int pokus;

    /** Odkedy to platilo pred spustením, telefón nevie. Ráta od spustenia, nie od svojho zapnutia, to mohlo byť aj pred týždňom. */
    Pritomnost(long teraz) { zmena = teraz; }

    /** `nova` je číslo Wi-Fi siete, 0 = telefón v žiadnej nie je. */
    void wifi(long nova, long teraz) {
        if (nova == siet) return;
        siet = nova;
        zmena = teraz;
        pokus = 0;
        najskor = teraz;  // nová sieť je nová šanca, na odklad po neúspechu sa nečaká
    }

    private long kedy() {
        if (siet == hlasena) return odoslana + TEP_MS;
        return siet != 0 || hlasena < 0 ? zmena : zmena + ODCHOD_MS;  // Wi-Fi sa možno len prepája
    }

    /** Čo je práve na rade, null = nič. */
    Sprava naRade(long teraz) {
        if (teraz < Math.max(kedy(), najskor)) return null;
        return siet == hlasena ? new Sprava("tep", teraz, siet) : new Sprava(siet != 0 ? "wifi" : "bezwifi", zmena, siet);
    }

    /** O koľko milisekúnd sa má pozrieť znova. */
    long dalej(long teraz) { return Math.max(0, Math.max(kedy(), najskor) - teraz); }

    void odoslane(Sprava s, boolean ok, long teraz) {
        if (ok) { hlasena = s.siet; odoslana = teraz; pokus = 0; najskor = teraz; }
        else najskor = teraz + ZNOVA_MS[Math.min(pokus++, ZNOVA_MS.length - 1)];
    }
}
