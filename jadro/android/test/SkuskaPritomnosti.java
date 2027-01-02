package sk.redimo.domov;

/** Príchod, odchod, krátky výpadok Wi-Fi, cudzia sieť, výpadok spojenia a pravidelné hlásenie, všetko bez telefónu. */
public final class SkuskaPritomnosti {
    private static final long S = 1000, M = 60 * S;
    private static Pritomnost p;

    private static void over(String co, Object ma, Object je) {
        if (!String.valueOf(ma).equals(String.valueOf(je))) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    /** Čo by telefón v tej chvíli poslal a koľko sekúnd je to stará udalosť. Pri úspechu sa to zapíše. */
    private static String krok(long teraz, boolean ok) {
        Pritomnost.Sprava s = p.naRade(teraz);
        if (s == null) return "nič";
        p.odoslane(s, ok, teraz);
        return s.co + " " + (teraz - s.kedy) / S;
    }

    public static void main(String[] a) {
        p = new Pritomnost(0);
        p.wifi(7, 0);
        over("po spustení povie, že je vo Wi-Fi", "wifi 0", krok(0, true));
        over("potom mlčí", "nič", krok(14 * M, true));
        over("raz za štvrťhodinu povie, že žije", "tep 0", krok(15 * M, true));
        over("vie, kedy sa má zobudiť", 15 * M, p.dalej(15 * M));

        p.wifi(0, 16 * M);
        over("výpadok Wi-Fi ešte nie je odchod", "nič", krok(16 * M + 60 * S, true));
        p.wifi(7, 17 * M);
        over("vrátila sa tá istá sieť, nič sa nestalo", "nič", krok(17 * M, true));

        p.wifi(0, 20 * M);
        over("zobudí sa presne na odchod", 90 * S, p.dalej(20 * M));
        over("odchod s časom, kedy sa stal", "bezwifi 90", krok(20 * M + 90 * S, true));
        p.wifi(9, 60 * M);
        over("príchod sa hlási hneď", "wifi 0", krok(60 * M, true));
        p.wifi(11, 70 * M);
        over("iná Wi-Fi je nové hlásenie, o domove rozhodne server", "wifi 0", krok(70 * M, true));

        p.wifi(0, 80 * M);
        over("bez spojenia sa hlásenie nepodarí", "bezwifi 90", krok(80 * M + 90 * S, false));
        over("po neúspechu chvíľu počká", 10 * S, p.dalej(80 * M + 90 * S));
        over("a skúsi to znova s pôvodným časom", "bezwifi 100", krok(80 * M + 100 * S, false));
        over("ďalší pokus o pol minúty", 30 * S, p.dalej(80 * M + 100 * S));
        p.wifi(7, 82 * M);
        over("návrat domov na odklad nečaká", "wifi 0", krok(82 * M, true));
        over("a odchod, ktorý sa nestihol, sa už nehlási", "nič", krok(83 * M, true));

        p = new Pritomnost(0);
        over("telefón bez Wi-Fi sa po spustení ozve tiež", "bezwifi 0", krok(0, true));

        p = new Pritomnost(10 * 24 * 60 * M);
        over("telefón zapnutý desať dní nehlási desať dní starý odchod", "bezwifi 5", krok(10 * 24 * 60 * M + 5 * S, true));
    }
}
