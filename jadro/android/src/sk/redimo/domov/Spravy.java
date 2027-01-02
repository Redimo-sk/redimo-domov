package sk.redimo.domov;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationChannelGroup;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.net.Network;
import android.os.Build;
import android.os.PowerManager;
import android.os.SystemClock;
import android.provider.Settings;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Správy z domu bez služby Googlu. Telefón drží jedno otvorené spojenie so serverom domu a správu ukáže hneď, ako príde. Po výpadku sa spojí znova a povie číslo
 *  poslednej, ktorú naozaj dostal, server mu pošle ostatné. Čo smie ukázať zamknutá aplikácia, rozhoduje server. Kľúč ani text sa nikam nezapisujú. */
final class Spravy extends Thread {
    /** Stránka domu, ktorú má obrazovka otvoriť po ťuknutí na správu. */
    static final String KAM = "kam";
    /** Číslo poslednej prijatej správy, v nastaveniach aplikácie. */
    static final String CISLO = "spravy_cislo";
    private static final String BEZNE = "spravy", POPLACH = "poplach";
    private static final int OZNAM = 2;

    private final Context c;
    private final NotificationManager oznamy;
    private final PowerManager.WakeLock zamok;
    private volatile boolean koniec;
    private volatile HttpsURLConnection spojenie;
    private volatile long ozvalo;
    static final String NEZOBRAZENE = "spravy_nezobrazene";
    private Network siet;
    private boolean hned;
    private int pokus, poradie;

    Spravy(Context c) {
        super("spravy");
        this.c = c;
        oznamy = c.getSystemService(NotificationManager.class);
        zamok = c.getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "domov:spravy");
        zamok.setReferenceCounted(false);
        NotificationChannel bezne = new NotificationChannel(BEZNE, "Správy z domu", NotificationManager.IMPORTANCE_HIGH);
        bezne.setDescription("Pripomienky, otvorené dvere, dobehnutá práčka a podobne.");
        NotificationChannel poplach = new NotificationChannel(POPLACH, "Poplach", NotificationManager.IMPORTANCE_HIGH);
        poplach.setDescription("Únik vody, oheň a poplach. Znie ako budík.");
        poplach.setSound(Settings.System.DEFAULT_ALARM_ALERT_URI, new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build());
        poplach.enableVibration(true);
        poplach.setBypassDnd(oznamy.isNotificationPolicyAccessGranted());  // režim Nerušiť smie prerušiť, len keď to človek aplikácii v Androide povolil
        for (NotificationChannel k : new NotificationChannel[] {bezne, poplach}) {
            k.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE);
            oznamy.createNotificationChannel(k);
        }
    }

    /** Bity v hlavičkách prúdu: 1 bežné, 2 poplach, 3 oba druhy. */
    static int vypnute(NotificationManager m) {
        if (!m.areNotificationsEnabled()) return 3;
        int stav = 0;
        for (String k : new String[] {BEZNE, POPLACH}) {
            NotificationChannel x = m.getNotificationChannel(k);
            if (x == null) continue;
            NotificationChannelGroup skupina = Build.VERSION.SDK_INT >= 28 && x.getGroup() != null ? m.getNotificationChannelGroup(x.getGroup()) : null;
            if (x.getImportance() == NotificationManager.IMPORTANCE_NONE || (skupina != null && skupina.isBlocked()))
                stav |= POPLACH.equals(k) ? 2 : 1;
        }
        return stav;
    }

    static boolean ukaze(Context c) {
        return vypnute(c.getSystemService(NotificationManager.class)) == 0;
    }

    /** Po odhlásení na telefóne z domu nič neostane. */
    static void zabudni(Context c) { c.getSystemService(NotificationManager.class).cancelAll(); }

    // ------------------------------------------------------------ kedy sa spojiť
    @Override
    public void run() {
        while (!koniec) {
            long o;
            try { o = spoj(); } catch (IOException | RuntimeException e) { o = dalsi(); }
            pockaj(o);
        }
    }

    private synchronized long dalsi() { return Udalosti.odklad(pokus++); }

    private synchronized void pockaj(long ms) {
        long dokedy = SystemClock.elapsedRealtime() + ms;
        try {
            for (long o = ms; !hned && !koniec && o > 0; o = dokedy - SystemClock.elapsedRealtime()) wait(o);
        } catch (InterruptedException e) { koniec = true; }
        hned = false;
    }

    /** Aplikácia správy práve zapla alebo má telefón nový kľúč. */
    void znova() {
        synchronized (this) { pokus = 0; hned = true; notifyAll(); }
        odpoj();
    }

    /** Nová sieť: staré spojenie cez ňu nejde, aj keď sa ešte tvári, že áno. */
    void siet(Network s) {
        boolean ina;
        synchronized (this) {
            ina = siet != null && !siet.equals(s);
            siet = s;
            if (ina || spojenie == null) { pokus = 0; hned = true; notifyAll(); }
        }
        if (ina) odpoj();
    }

    /** Spiacemu telefónu časovače stoja. Služba sa zobudí každú štvrťhodinu a pri tom pozrie, či spojenie žije a či už nie je čas na ďalší pokus. */
    void pozri() {
        if (SystemClock.elapsedRealtime() - ozvalo > Udalosti.TICHO_MS) odpoj();
        synchronized (this) { notifyAll(); }
    }

    void skonci() {
        koniec = true;
        synchronized (this) { notifyAll(); }
        odpoj();
    }

    private void odpoj() {
        HttpsURLConnection h = spojenie;
        if (h != null) h.disconnect();
    }

    // ------------------------------------------------------------ spojenie
    /** Drží spojenie, kým ide. Vráti, o koľko milisekúnd skúsiť ďalšie. */
    private long spoj() throws IOException {
        Map<String, ?> dom = Sluzba.domov(c);
        if (dom == null) return Udalosti.VYPNUTE_MS;
        String tajny = (String) dom.get(Sluzba.POZADIE);
        SharedPreferences u = c.getSharedPreferences(Obrazovka.ULOZENE, Context.MODE_PRIVATE);
        HttpsURLConnection h = null;
        zamok.acquire(30_000);
        try {
            String kluc = Sejf.odomkni(tajny);
            if (kluc == null) return Udalosti.VYPNUTE_MS;  // postará sa o to hlásenie príchodu
            h = Sluzba.spojenie(c, dom, null, "/app/pozadie/prud");
            h.setReadTimeout((int) Udalosti.TICHO_MS);
            h.setRequestProperty("X-Pozadie", kluc);
            h.setRequestProperty("Accept", "text/event-stream");
            h.setRequestProperty("Accept-Encoding", "identity");
            int stav = vypnute(oznamy);
            h.setRequestProperty("Last-Event-ID", String.valueOf(dom.containsKey(CISLO) ? dom.get(CISLO) : 0));
            h.setRequestProperty("X-Vypnute", String.valueOf(stav));
            h.setRequestProperty("X-Nezobrazene", String.valueOf(dom.containsKey(NEZOBRAZENE) ? dom.get(NEZOBRAZENE) : 0));
            ozvalo = SystemClock.elapsedRealtime();
            spojenie = h;
            if (koniec) return 0;
            int kod = h.getResponseCode();
            if (kod == 401) Sluzba.zahod(c, tajny);  // dom tento telefón odhlásil
            if (kod == 401 || kod == 403) return Udalosti.VYPNUTE_MS;
            if (kod == 200) citaj(h, u, tajny, stav);
            return dalsi();
        } finally {
            spojenie = null;
            if (h != null) h.disconnect();
            zamok.release();
        }
    }

    private void citaj(HttpsURLConnection h, SharedPreferences u, String tajny, int stav) throws IOException {
        int nezobrazene = 0;
        poradie = 0;
        Udalosti udalosti = new Udalosti();
        try (BufferedReader r = new BufferedReader(new InputStreamReader(h.getInputStream(), StandardCharsets.UTF_8))) {
            for (String riadok; (riadok = r.readLine()) != null && !koniec; ) {
                ozvalo = SystemClock.elapsedRealtime();
                synchronized (this) { pokus = 0; }
                if (!riadok.isEmpty() && riadok.charAt(0) != ':') zamok.acquire(10_000);  // ozvena telefón nedrží hore, správa áno
                Udalosti.Udalost x = udalosti.riadok(riadok);
                if (x != null) {
                    nezobrazene |= spracuj(x);
                    if ("sprava".equals(x.druh)) poradie++;
                    if (x.cislo > 0) {  // číslo patrí celej dávke, aj keď mieša oba druhy
                        poradie = 0;
                        synchronized (Sluzba.ZMENA) {
                            if (!tajny.equals(u.getString(Sluzba.POZADIE, null))) return;
                            u.edit().putLong(CISLO, x.cislo).putInt(NEZOBRAZENE, nezobrazene).apply();
                        }
                        if (nezobrazene != 0 || stav != vypnute(oznamy)) { znova(); return; }
                    }
                } else if (riadok.startsWith(":") && stav != vypnute(oznamy)) {
                    znova();  // aj bez novej správy pri najbližšej ozvene
                    return;
                }
                if (riadok.isEmpty()) zamok.release();
            }
        }
    }

    // ------------------------------------------------------------ oznámenie
    private int spracuj(Udalosti.Udalost x) {
        try {
            JSONObject m = new JSONObject(x.data);
            if ("sprava".equals(x.druh)) {
                int druh = m.optBoolean("dolezite") ? 2 : 1;
                try {
                    if ((vypnute(oznamy) & druh) != 0) return druh;
                    ukaz(m);
                } catch (RuntimeException e) {
                    return 4 << poradie;  // výnimka patrí iba tejto správe, dolné dva bity sú kanály
                }
            } else if ("zavri".equals(x.druh)) {
                JSONArray z = m.getJSONArray("znacky");
                for (int i = 0; i < z.length(); i++) oznamy.cancel(z.getString(i), OZNAM);
            }
        } catch (JSONException | RuntimeException e) { /* jedna nečitateľná správa nesmie zastaviť ostatné */ }
        return 0;
    }

    private void ukaz(JSONObject m) throws JSONException {
        String znacka = m.getString("znacka"), text = m.getString("text");
        boolean dolezite = m.optBoolean("dolezite");
        long cas = Math.round(m.optDouble("cas", 0) * 1000);  // zamknutá aplikácia čas nedostane
        Intent otvor = new Intent(c, Obrazovka.class).setAction("sprava:" + znacka).putExtra(KAM, Udalosti.kam(m.optString("url"))).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        Notification.Builder o = new Notification.Builder(c, dolezite ? POPLACH : BEZNE).setSmallIcon(R.drawable.odznak).setContentTitle(m.getString("nadpis")).setContentText(text)
            .setStyle(new Notification.BigTextStyle().bigText(text)).setCategory(dolezite ? Notification.CATEGORY_ALARM : Notification.CATEGORY_MESSAGE).setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(c, 0, otvor, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE)).setVisibility(Notification.VISIBILITY_PRIVATE).setShowWhen(cas > 0);
        if (cas > 0) o.setWhen(cas);
        if (m.optBoolean("ticho")) o.setGroup("ticho").setGroupAlertBehavior(Notification.GROUP_ALERT_SUMMARY);  // celý text po odomknutí, druh už telefón ohlásil nahlas
        oznamy.notify(znacka, OZNAM, o.build());
    }
}
