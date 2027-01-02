package sk.redimo.domov;

import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.os.Build;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.net.ssl.HttpsURLConnection;

/** Obal sa aktualizuje sám, bez otázok a bez obchodu. Nové vydanie si berie len z portálu domu, ku ktorému zariadenie patrí.
 *  Android to dovolí zariadeniu vyhradenému tejto aplikácii a od verzie 12 aj aplikácii, ktorej človek raz povolil aktualizovať samu seba.
 *  Podvrhnúť sa vydanie nedá: spojenie je šifrované, odtlačok musí sedieť a systém prijme len rovnaký podpis a vyššie číslo.
 *  Pokus aj jeho výsledok patria procesu údržby. Spoločné nastavenia len číta a píše do vlastného súboru `UDRZBA`, odkiaľ si ich hlavný proces prečíta. */
public final class Aktualizacia extends BroadcastReceiver {
    private static final String UDRZBA = "udrzba", BOLA_NA_OCIACH = "bola_na_ociach", VYSLEDOK = "aktualizacia", NAPOSLEDY = "naposledy", ID = "id";
    private static final Pattern SKRATKA = Pattern.compile("[A-Z]+(?:_[A-Z]+)+");
    private static final AtomicBoolean IDE = new AtomicBoolean();

    /** „samy“: pôjdu bez človeka. „povolit“: treba raz povoliť. „pripravit“: starší Android to dovolí len vyhradenému tabletu. */
    static String ako(Context c) {
        if (Spravca.vlastnik(c)) return "samy";
        if (Build.VERSION.SDK_INT < 31) return "pripravit";
        return c.getPackageManager().canRequestPackageInstalls() ? "samy" : "povolit";
    }

    static int cislo(Context c) {
        try {
            PackageInfo i = c.getPackageManager().getPackageInfo(c.getPackageName(), 0);
            return Build.VERSION.SDK_INT >= 28 ? (int) i.getLongVersionCode() : staraCislo(i);
        } catch (PackageManager.NameNotFoundException e) { return Integer.MAX_VALUE; }
    }

    /** Podľa tohto server spozná obal a jeho vydanie. Prehliadač to v hlavičke nemá. */
    static String hlavicka(Context c) { return c.getPackageName() + "/" + cislo(c); }

    @SuppressWarnings("deprecation")
    private static int staraCislo(PackageInfo i) { return i.versionCode; }

    /** Pozrie sa po novom vydaní a nainštaluje ho. Volá ho len Udrzba. Naraz beží len raz a po pokuse počká `odstup`, aj keď proces medzitým skončil.
     *  `hned`: pri obrazovke je pokoj, vymení sa aj otvorená. Inak sa otvorená nemení. False, keď sa nič nezačalo, inak sa na konci zavolá `potom`. */
    static boolean skus(Context c, boolean hned, long odstup, Runnable potom) {
        if (!"samy".equals(ako(c)) || !Otvorena.uzMoze(nase(c).getLong(NAPOSLEDY, 0), System.currentTimeMillis(), odstup) || !IDE.compareAndSet(false, true)) return false;
        new Thread(() -> {
            try {
                Map<String, String> spolocne = Nastavenia.citaj(c.getDataDir(), Obrazovka.ULOZENE);
                String adresa = spolocne.get(Obrazovka.ADRESA);
                if (adresa == null || !hned && Udrzba.otvorena(c)) return;
                nase(c).edit().putLong(NAPOSLEDY, System.currentTimeMillis()).commit();
                Portal p = new Portal("https://" + adresa, spolocne.get(Obrazovka.ODTLACOK), spolocne.get(ID));
                Vydanie v = Vydanie.z(text(c, p));
                if (v != null && v.novsie(cislo(c), Build.VERSION.SDK_INT)) nainstaluj(c, p, v, hned);
            } catch (Nesedi e) {
                zapis(c, "nepodarila sa: balík nesedel s odtlačkom");
            } catch (IOException e) {
                zapis(c, "nepodarila sa: chyba spojenia alebo úložiska");
            } catch (RuntimeException e) {
                zapis(c, "nepodarila sa: " + e.getClass().getSimpleName());
            } finally { IDE.set(false); potom.run(); }
        }, "aktualizacia").start();
        return true;
    }

    /** Náhodná totožnosť tejto inštalácie. Portál podľa nej vie, ktorému zariadeniu dal nové vydanie ako prvému. O človeku nehovorí nič. Vytvorí ju hlavný proces. */
    static String id(Context c) {
        SharedPreferences ulozene = c.getSharedPreferences(Obrazovka.ULOZENE, Context.MODE_PRIVATE);
        String id = ulozene.getString(ID, null);
        if (id == null) ulozene.edit().putString(ID, id = UUID.randomUUID().toString().replace("-", "")).commit();  // musí prežiť aj pád hneď po štarte
        return id;
    }

    /** Pri 404 vráti null: portál pre toto zariadenie teraz nové vydanie nemá. S odtlačkom z pozvánky odpovie len server s tým kľúčom, bez neho platia certifikáty Androidu. */
    private static HttpURLConnection spoj(Context c, Portal p, String cesta) throws IOException {
        HttpURLConnection s = (HttpURLConnection) new URL(p.adresa + cesta).openConnection();
        if (p.odtlacok != null) Odtlacok.strazi((HttpsURLConnection) s, p.odtlacok);
        if (p.id != null) s.setRequestProperty("X-Obal", p.id);
        s.setRequestProperty("User-Agent", hlavicka(c));
        s.setConnectTimeout(10_000);
        s.setReadTimeout(20_000);
        s.setInstanceFollowRedirects(false);
        s.setUseCaches(false);
        int kod = s.getResponseCode();
        if (kod == 200) return s;
        s.disconnect();
        if (kod == 404) return null;
        throw new IOException("odpoveď portálu " + kod);
    }

    private static String text(Context c, Portal p) throws IOException {
        HttpURLConnection s = spoj(c, p, "/app/obal");
        if (s == null) return null;
        try (InputStream z = s.getInputStream(); ByteArrayOutputStream t = new ByteArrayOutputStream()) {
            byte[] cast = new byte[256];
            for (int n; t.size() < 512 && (n = z.read(cast)) > 0; ) t.write(cast, 0, n);
            return new String(t.toByteArray(), StandardCharsets.US_ASCII);
        } finally { s.disconnect(); }
    }

    private static void nainstaluj(Context c, Portal portal, Vydanie v, boolean hned) throws IOException {
        PackageInstaller p = c.getPackageManager().getPackageInstaller();
        for (PackageInstaller.SessionInfo stara : p.getMySessions()) {
            if (!c.getPackageName().equals(stara.getAppPackageName())) continue;
            // Rozbehnutá inštalácia alebo potvrdenie Androidu má prednosť pred ďalším pokusom.
            if (stara.isActive() || (Build.VERSION.SDK_INT >= 29 && stara.isCommitted())) return;
            try { p.abandonSession(stara.getSessionId()); } catch (SecurityException e) { return; }
        }
        PackageInstaller.SessionParams n = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        n.setAppPackageName(c.getPackageName());
        n.setSize(v.velkost);
        if (Build.VERSION.SDK_INT >= 31) n.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        HttpURLConnection spojenie = spoj(c, portal, "/app/redimo-domov.apk");
        if (spojenie == null) return;
        int id = -1;
        boolean odovzdane = false;
        try {
            id = p.createSession(n);
            try (PackageInstaller.Session s = p.openSession(id); InputStream z = spojenie.getInputStream()) {
                boolean sedi;
                try (OutputStream kam = s.openWrite("obal.apk", 0, v.velkost)) { sedi = v.prenes(z, kam); s.fsync(kam); }
                if (!sedi) throw new Nesedi();
                if (!hned && Udrzba.otvorena(c)) return;  // človek ju otvoril počas sťahovania
                // Systém procesy pri výmene ukončí. Nová verzia podľa svojho čísla vie, či má obrazovku znova otvoriť.
                nase(c).edit().putInt(BOLA_NA_OCIACH, hned && Udrzba.naOciach(c) != 0 ? v.cislo : 0).commit();
                s.commit(PendingIntent.getBroadcast(c, id, new Intent(c, Aktualizacia.class),
                    PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0)).getIntentSender());
                odovzdane = true;
            }
        } finally {
            spojenie.disconnect();
            if (id >= 0 && !odovzdane) p.abandonSession(id);
        }
    }

    /** Ako inštalácia dopadla. Keby systém predsa chcel potvrdenie, na obrazovke sa samo nič neotvorí, stav uvidí správca v nastaveniach tabletu. */
    @Override
    public void onReceive(Context c, Intent i) {
        int ako = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        if (ako == PackageInstaller.STATUS_SUCCESS) nase(c).edit().remove(NAPOSLEDY).commit();  // nová verzia môže byť chybná, jej oprava čakať nemá
        zapis(c, ako == PackageInstaller.STATUS_SUCCESS ? "hotová" : ako == PackageInstaller.STATUS_PENDING_USER_ACTION ? "čaká na potvrdenie" : "nepodarila sa: " + dovod(ako, i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)));
    }

    /** Dôvod slovom pre správcu a za ním skratka Androidu, podľa ktorej sa dá nájsť príčina. */
    private static String dovod(int ako, String sprava) {
        String slovom = ako == PackageInstaller.STATUS_FAILURE_BLOCKED ? "Android ju nepovolil" : ako == PackageInstaller.STATUS_FAILURE_ABORTED ? "Android ju prerušil"
            : ako == PackageInstaller.STATUS_FAILURE_CONFLICT ? "nesedí podpis" : ako == PackageInstaller.STATUS_FAILURE_STORAGE ? "chýba miesto" : "kód " + ako;
        Matcher m = SKRATKA.matcher(sprava == null ? "" : sprava);
        return m.find() ? slovom + ", " + m.group() : slovom;
    }

    /** Vlastný súbor údržby. Otvoriť ho takto smie len jej proces. */
    private static SharedPreferences nase(Context c) { return c.getSharedPreferences(UDRZBA, Context.MODE_PRIVATE); }

    private static void zapis(Context c, String co) { nase(c).edit().putString(VYSLEDOK, co).commit(); }

    private static final class Portal {
        final String adresa, odtlacok, id;
        Portal(String adresa, String odtlacok, String id) { this.adresa = adresa; this.odtlacok = odtlacok; this.id = id; }
    }

    private static final class Nesedi extends IOException { private static final long serialVersionUID = 1; }

    // ------------------------------------------------------------ čo si z údržby prečíta hlavný proces
    static String vysledok(Context c) { return Nastavenia.citaj(c.getDataDir(), UDRZBA).getOrDefault(VYSLEDOK, ""); }

    /** Bola obrazovka otvorená, keď ju údržba vymieňala za túto verziu? */
    static boolean bolaNaOciach(Context c) { return String.valueOf(cislo(c)).equals(Nastavenia.citaj(c.getDataDir(), UDRZBA).get(BOLA_NA_OCIACH)); }
}
