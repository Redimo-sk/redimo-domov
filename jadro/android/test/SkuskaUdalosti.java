package sk.redimo.domov;

/** Správy z domu po riadkoch, ozvena, viac udalostí naraz, čakanie po výpadku a cudzia adresa, všetko bez telefónu. */
public final class SkuskaUdalosti {
    private static Udalosti u = new Udalosti();

    private static void over(String co, Object ma, Object je) {
        if (!String.valueOf(ma).equals(String.valueOf(je))) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    /** Všetko, čo z riadkov vyšlo: druh, údaje a číslo. */
    private static String riadky(String... riadky) {
        StringBuilder von = new StringBuilder();
        for (String r : riadky) {
            Udalosti.Udalost x = u.riadok(r);
            if (x != null) von.append(von.length() == 0 ? "" : " | ").append(x.druh).append(' ').append(x.data.replace("\n", "\\n")).append(' ').append(x.cislo);
        }
        return von.toString();
    }

    public static void main(String[] a) {
        over("správa s číslom", "sprava {\"text\":\"Tečie voda: kúpeľňa\"} 1800000000123", riadky("event: sprava", "data: {\"text\":\"Tečie voda: kúpeľňa\"}", "id: 1800000000123", ""));
        over("ozvena nie je správa", "", riadky(": ozvena", ""));
        over("ozvena uprostred správu nepokazí", "sprava {} 0", riadky("event: sprava", ": ozvena", "data: {}", ""));
        over("dávka: číslo má až posledná", "zavri {\"znacky\":[\"a\"]} 0 | sprava {} 7", riadky("event: zavri", "data: {\"znacky\":[\"a\"]}", "", "event: sprava", "data: {}", "id: 7", ""));
        over("druh ani číslo neprejdú do ďalšej", " x 0", riadky("data: x", ""));
        over("údaje na dvoch riadkoch a bez medzery", "e a\\nb 0", riadky("event:e", "data:a", "data: b", ""));
        over("neznáme pole a zlé číslo sa preskočia", "e  0", riadky("retry: 5", "event: e", "id: x1", "id: -5", "id: 99999999999999999999", "data", ""));
        over("prerušená správa sa neukáže", "", riadky("event: sprava", "data: {"));
        u = new Udalosti();
        over("po novom spojení sa začína načisto", "sprava {} 0", riadky("event: sprava", "data: {}", ""));

        over("čakanie po výpadku", "5000 15000 60000 300000 300000", Udalosti.odklad(0) + " " + Udalosti.odklad(1) + " " + Udalosti.odklad(2) + " " + Udalosti.odklad(3) + " " + Udalosti.odklad(900));

        for (String nasa : new String[] {"/app/", "/kamery", "/clenovia/ponuka", "/app/instalacia"}) over("otvorí " + nasa, nasa, Udalosti.kam(nasa));
        for (String cudzia : new String[] {null, "", "/", "//zle.sk", "/\\zle.sk", "https://zle.sk/", "javascript:alert(1)", "kamery", "/tablet#kluc", "/app/?x=1", "/a/../b", "/app/\nx"})
            over("neotvorí " + (cudzia == null ? "nič" : cudzia.trim()), "/app/", Udalosti.kam(cudzia));
    }
}
