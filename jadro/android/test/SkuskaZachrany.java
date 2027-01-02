package sk.redimo.domov;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Map;

/** Oprava padajúcej verzie bez telefónu: kedy je aplikácia otvorená, kedy sa smie skúsiť znova a že čítanie cudzích nastavení nič nezmení ani uprostred zápisu. */
public final class SkuskaZachrany {
    private static final String HLAVNY = "sk.redimo.domov", CELE = "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n    <string name=\"adresa\">%s</string>\n"
        + "    <string name=\"pozadie\">a&amp;b&lt;c</string>\n    <boolean name=\"pohyb\" value=\"true\" />\n    <int name=\"bola_na_ociach\" value=\"7\" />\n</map>\n";

    private static void over(String co, Object ma, Object je) {
        if (!java.util.Objects.equals(ma, je)) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    private static void zapis(File f, String co) throws Exception { Files.write(f.toPath(), co.getBytes(StandardCharsets.UTF_8)); }

    private static String text(File f) throws Exception { return new String(Files.readAllBytes(f.toPath()), StandardCharsets.UTF_8); }

    public static void main(String[] a) throws Exception {
        over("obrazovku pred človekom vidno", true, Otvorena.vidno(HLAVNY, 100, HLAVNY));
        over("samotná služba na pozadí nie je otvorená aplikácia", false, Otvorena.vidno(HLAVNY, 125, HLAVNY));
        over("odložená aplikácia nie je otvorená", false, Otvorena.vidno(HLAVNY, 400, HLAVNY));
        over("proces údržby sa neráta", false, Otvorena.vidno(HLAVNY + ":udrzba", 100, HLAVNY));

        over("človek ju používa", true, Otvorena.otvorena(41, 41));
        over("medzitým ju zavrel", false, Otvorena.otvorena(41, 0));
        over("padla a spustila sa odznova", false, Otvorena.otvorena(41, 57));
        over("nebeží", false, Otvorena.otvorena(0, 0));
        over("naskočila až pri druhom pohľade", false, Otvorena.otvorena(0, 57));

        long m = 60_000, teraz = 1_800_000_000_000L;
        over("prvý pokus", true, Otvorena.uzMoze(0, teraz, 30 * m));
        over("po pokuse počká", false, Otvorena.uzMoze(teraz - 30 * m + 1, teraz, 30 * m));
        over("po odstupe smie", true, Otvorena.uzMoze(teraz - 30 * m, teraz, 30 * m));
        over("hodiny posunuté dozadu nezdržia", true, Otvorena.uzMoze(teraz + 5 * m, teraz, 30 * m));

        File priecinok = new File(a[0]), kde = new File(priecinok, "shared_prefs"), subor = new File(kde, "obal.xml"), zaloha = new File(kde, "obal.xml.bak");
        over("bez súboru prázdne", 0, Nastavenia.citaj(priecinok, "obal").size());
        if (!kde.mkdirs()) throw new AssertionError("priečinok");
        zapis(subor, String.format(CELE, "novy.example"));
        Map<String, String> n = Nastavenia.citaj(priecinok, "obal");
        over("adresa", "novy.example", n.get("adresa"));
        over("znaky sa vrátia, ako boli", "a&b<c", n.get("pozadie"));
        over("áno/nie", "true", n.get("pohyb"));
        over("číslo", "7", n.get("bola_na_ociach"));
        over("čo tam nie je", null, n.get("odtlacok"));

        // Uprostred zápisu: starý súbor je odložený ako záloha a nový ešte nie je celý.
        zapis(zaloha, String.format(CELE, "stary.example"));
        zapis(subor, "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n    <string name=\"adre");
        String rozpisany = text(subor), odlozeny = text(zaloha);
        over("počas zápisu platí záloha", "stary.example", Nastavenia.citaj(priecinok, "obal").get("adresa"));
        over("rozpísaný súbor ostal", rozpisany, text(subor));
        over("záloha ostala", odlozeny, text(zaloha));
        if (!zaloha.delete()) throw new AssertionError("záloha");
        over("neúplný súbor sa nepoužije", 0, Nastavenia.citaj(priecinok, "obal").size());
        zapis(subor, String.format(CELE, "hotovy.example"));
        over("dopísaný sa prečíta čerstvý", "hotovy.example", Nastavenia.citaj(priecinok, "obal").get("adresa"));
    }
}
