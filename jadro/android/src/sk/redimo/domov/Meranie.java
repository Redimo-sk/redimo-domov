package sk.redimo.domov;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.hardware.Sensor;
import android.hardware.SensorManager;
import android.hardware.TriggerEvent;
import android.hardware.TriggerEventListener;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.regex.Pattern;
import java.util.regex.Matcher;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import javax.net.ssl.HttpsURLConnection;

/** Poloha telefónu, len keď ju človek v aplikácii potvrdil a Android ju povolil. Kedy merať, vie Poloha, kto ju uvidí, rozhoduje dom. Bez služieb Googlu.
 *  Beží na vlákne služby. Súradnice nejdú do záznamu telefónu ani do oznámenia. */
final class Meranie implements LocationListener {
    private static final Pattern OBDOBIE = Pattern.compile("\"obdobie\": ?\"([A-Za-z0-9_-]{1,32})\"");
    /** Príjemcovia, ktorým človek potvrdil zdieľanie polohy. Kým tu nič nie je, nemeria sa. */
    static final String KOMU = "poloha_komu";
    private static final String CAKAJU = "poloha";

    private final Sluzba c;
    private final Handler praca;
    private final LocationManager miesto;
    private final SensorManager snimace;
    private Poloha poloha;
    /** Na čo je telefón práve nastavený, aby sa to isté nenastavovalo znova. -1 = nemeria. */
    private long nastavene = -1;
    // Rovnaké monotónne hodiny ako Location. Po reštarte čakáme na nové meranie,
    // aj keď Android doručí údaj z pamäte alebo sa zmení čas na telefóne.
    private long odMeraniaNs;
    /** Zašifrovaný kľúč, s ktorým išlo posledné odoslanie. */
    private String pouzity;

    Meranie(Sluzba c, Handler praca) {
        this.c = c;
        this.praca = praca;
        miesto = c.getSystemService(LocationManager.class);
        snimace = c.getSystemService(SensorManager.class);
    }

    static boolean chcena(Context c) { return c.getSharedPreferences(Obrazovka.ULOZENE, Context.MODE_PRIVATE).contains(KOMU); }

    private static boolean ma(Context c, String povolenie) { return c.checkSelfPermission(povolenie) == PackageManager.PERMISSION_GRANTED; }

    static boolean presna(Context c) { return ma(c, Manifest.permission.ACCESS_FINE_LOCATION); }

    /** Android dáva presnú polohu aj vtedy, keď aplikácia nie je otvorená. */
    static boolean vzdy(Context c) { return presna(c) && (Build.VERSION.SDK_INT < 29 || ma(c, Manifest.permission.ACCESS_BACKGROUND_LOCATION)); }

    /** Pre stránku domu: „vypnuta“, „ide“, alebo „povolit“, keď ju Android nedáva alebo je v telefóne vypnutá. */
    static String stav(Context c) {
        if (!chcena(c)) return "vypnuta";
        LocationManager m = c.getSystemService(LocationManager.class);
        return vzdy(c) && m != null && (Build.VERSION.SDK_INT < 28 || m.isLocationEnabled()) ? "ide" : "povolit";
    }

    /** `komu` sú mená ľudí, null zdieľanie ukončí a zahodí aj body, ktoré ešte čakali. */
    static void nastav(Context c, String komu) {
        SharedPreferences.Editor e = c.getSharedPreferences(Obrazovka.ULOZENE, Context.MODE_PRIVATE).edit();
        if (komu == null) e.remove(KOMU); else e.putString(KOMU, komu);
        e.commit();
        if (komu == null) new File(c.getFilesDir(), CAKAJU).delete();
        Sluzba.spusti(c);
    }

    // ------------------------------------------------------------ volá služba, vždy na svojom vlákne
    /** Zapne, prestaví alebo vypne meranie podľa toho, čo platí teraz. */
    @SuppressLint("MissingPermission")
    void uprav() {
        if (miesto == null || !chcena(c) || !vzdy(c)) { zastav(); poloha = null; return; }
        long teraz = System.currentTimeMillis();
        if (poloha == null) {
            odMeraniaNs = android.os.SystemClock.elapsedRealtimeNanos();
            poloha = new Poloha(teraz);
            poloha.obnov(citaj());
        }
        long chcem = poloha.interval(c.slabaBateria());
        if (chcem == nastavene) return;
        zastav();
        nastavene = chcem;
        if (chcem > 0) {
            if (Build.VERSION.SDK_INT >= 31 && miesto.hasProvider(LocationManager.FUSED_PROVIDER)) pocuvaj(LocationManager.FUSED_PROVIDER, chcem);
            else { pocuvaj(LocationManager.GPS_PROVIDER, chcem); pocuvaj(LocationManager.NETWORK_PROVIDER, chcem); }
            return;
        }
        // Pokoj: GPS nebeží. Pohyb ohlási snímač, odpojená Wi-Fi alebo lacný bod zo siete.
        pocuvaj(LocationManager.PASSIVE_PROVIDER, Poloha.BOD_MS);
        pocuvaj(LocationManager.NETWORK_PROVIDER, Poloha.POKOJ_MS);
        Sensor s = snimace == null ? null : snimace.getDefaultSensor(Sensor.TYPE_SIGNIFICANT_MOTION);
        if (s != null) snimace.requestTriggerSensor(naPohyb, s);
    }

    @SuppressLint("MissingPermission")
    private void pocuvaj(String zdroj, long kazdych) {
        try { if (miesto.getAllProviders().contains(zdroj)) miesto.requestLocationUpdates(zdroj, kazdych, 0, this, praca.getLooper()); }
        catch (SecurityException | IllegalArgumentException e) { /* povolenie medzitým zmizlo alebo zdroj telefón nemá */ }
    }

    void zastav() {
        if (nastavene < 0) return;
        nastavene = -1;
        miesto.removeUpdates(this);
        Sensor s = snimace == null ? null : snimace.getDefaultSensor(Sensor.TYPE_SIGNIFICANT_MOTION);
        if (s != null) snimace.cancelTriggerSensor(naPohyb, s);
    }

    /** Snímač sa po každom ohlásení sám vypne, znova ho zapne až ďalší pokoj. Volá ho hlavné vlákno. */
    private final TriggerEventListener naPohyb = new TriggerEventListener() {
        @Override public void onTrigger(TriggerEvent u) { praca.post(() -> pohni()); }
    };

    void pohni() {
        if (poloha == null) return;
        poloha.pohni(System.currentTimeMillis());
        uprav();
        c.pozriSa();
    }

    void spojenie() { if (poloha != null) poloha.spojenie(System.currentTimeMillis()); }

    /** Pošle, čo je na rade, a vráti, o koľko milisekúnd sa má pozrieť znova. */
    long krok() {
        uprav();
        if (poloha == null) return Long.MAX_VALUE;
        long teraz = System.currentTimeMillis();
        List<Poloha.Bod> davka = poloha.naRade(teraz);
        if (davka != null) {
            int kod = posli(davka, teraz);
            if (kod == 401) { Sluzba.zahod(c, pouzity); return Long.MAX_VALUE; }  // dom tento telefón odhlásil. Kľúč, ktorý ho medzitým nahradil, ostáva
            if (kod == 403) { zastav(); poloha = null; nastav(c, null); return Long.MAX_VALUE; }  // zdieľanie niekto vypol v aplikácii inde
            poloha.vybavene(davka, kod, System.currentTimeMillis());
            uloz(poloha.cakajuce());
        }
        // Aj bez dávky môže naRade prejsť do pokoja. Povolenie sa počas siete mohlo zmeniť.
        uprav();
        return poloha == null ? Long.MAX_VALUE : poloha.dalej(System.currentTimeMillis());
    }

    private int posli(List<Poloha.Bod> davka, long teraz) {
        Map<String, ?> u = Sluzba.domov(c);  // kľúč aj adresa z jednej chvíle
        if (u == null) return 0;
        pouzity = (String) u.get(Sluzba.POZADIE);
        HttpsURLConnection h = null;
        try {
            String kluc = Sejf.odomkni(pouzity);
            if (kluc == null) return 0;  // postará sa o to hlásenie príchodu
            h = Sluzba.spojenie(c, u, null, "/app/pozadie/poloha");
            h.setReadTimeout(15_000);
            h.setRequestProperty("Origin", "https://" + u.get(Obrazovka.ADRESA));
            h.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            h.setDoOutput(true);
            byte[] telo = ("kluc=" + kluc + "&obdobie=" + poloha.obdobie() + (davka.isEmpty() ? "&co=rovnaka" : "&co=body&body=" + URLEncoder.encode(Poloha.telo(davka, teraz), "UTF-8"))).getBytes(StandardCharsets.US_ASCII);
            h.setFixedLengthStreamingMode(telo.length);
            try (OutputStream o = h.getOutputStream()) { o.write(telo); }
            int kod = Poloha.odpoved(h.getResponseCode(), h.getHeaderField("X-Portal-Chyba"));
            if (kod == Poloha.NOVE_OBDOBIE) {
                byte[] b = new byte[200];
                int n = 0;
                try (InputStream i = h.getErrorStream()) { for (int k; i != null && n < b.length && (k = i.read(b, n, b.length - n)) > 0; ) n += k; }
                Matcher m = OBDOBIE.matcher(new String(b, 0, n, StandardCharsets.US_ASCII));
                if (!m.find()) return 0;
                odMeraniaNs = android.os.SystemClock.elapsedRealtimeNanos();
                poloha.nove(m.group(1), System.currentTimeMillis());
            }
            return kod;
        } catch (IOException | RuntimeException e) {
            return 0;
        } finally { if (h != null) h.disconnect(); }
    }

    // ------------------------------------------------------------ čakajúce body, súkromné úložisko aplikácie
    private String citaj() {
        File f = new File(c.getFilesDir(), CAKAJU);
        if (!f.exists()) return "";
        try (FileInputStream i = new FileInputStream(f)) {
            byte[] b = new byte[(int) Math.min(f.length(), 200_000)];
            int n = 0;
            for (int k; n < b.length && (k = i.read(b, n, b.length - n)) > 0; ) n += k;
            return new String(b, 0, n, StandardCharsets.US_ASCII);
        } catch (IOException e) { return ""; }
    }

    private void uloz(String text) {
        File f = new File(c.getFilesDir(), CAKAJU);
        if (text.isEmpty()) { f.delete(); return; }
        try (FileOutputStream o = new FileOutputStream(f)) { o.write(text.getBytes(StandardCharsets.US_ASCII)); }
        catch (IOException e) { /* po páde by body chýbali, meranie ide ďalej */ }
    }

    // ------------------------------------------------------------ body od Androidu
    @Override
    public void onLocationChanged(Location l) {
        if (poloha == null || !l.hasAccuracy() || !chcena(c) || !vzdy(c)) return;
        long merane = l.getElapsedRealtimeNanos(), terazNs = android.os.SystemClock.elapsedRealtimeNanos();
        if (merane <= odMeraniaNs || merane > terazNs) return;
        long teraz = System.currentTimeMillis();
        boolean predtym = poloha.vPohybe();
        poloha.bod(new Poloha.Bod(teraz - (terazNs - merane) / 1_000_000L,
            l.getLatitude(), l.getLongitude(), l.getAccuracy()), teraz);
        if (poloha.vPohybe() != predtym) uprav();
        c.pozriSa();
    }

    @Override public void onProviderEnabled(String zdroj) { nastavene = nastavene < 0 ? -1 : Long.MAX_VALUE; uprav(); }
    @Override public void onProviderDisabled(String zdroj) { /* stránka domu to povie človeku */ }
    @Deprecated @Override public void onStatusChanged(String zdroj, int stav, Bundle b) { /* staršie Androidy ju volajú */ }
}
