package sk.redimo.domov;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import android.service.notification.StatusBarNotification;
import java.io.IOException;
import java.io.OutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import javax.net.ssl.HttpsURLConnection;

/** Beh na pozadí v telefóne človeka, aby dom vedel, kedy prišiel a odišiel, a aby správy z domu prišli hneď (Spravy). Na to stačí, v ktorej sieti
 *  telefón je. Polohu meria len vtedy, keď jej zdieľanie človek potvrdil (Meranie).
 *  Po páde ju systém spustí znova sám, po zapnutí telefónu a po aktualizácii Start a každú štvrťhodinu na ňu dozrie Udrzba. Zapína aj vypína ju človek v aplikácii. */
public final class Sluzba extends Service {
    /** Kľúč, ktorý dom vydal tomuto telefónu. Dá sa ním len ohlásiť a prevziať správy pre jeho človeka, nič neovládne. Kým nie je, služba nebeží. */
    static final String POZADIE = "pozadie";
    /** Kľúč a domov, ku ktorému patrí, sa menia len pod týmto zámkom. Overenie a zápis sa tak nerozdelia ani medzi vláknom služby a obrazovkou. */
    static final Object ZMENA = new Object();
    static final String KANAL = "pozadie";
    private static final int OZNAM = 1;
    // Platí len do zániku tejto inštancie služby.
    private Notification oznam;
    private boolean sPolohou, skryty;
    private static volatile Sluzba ja;

    private final Pritomnost pritomnost = new Pritomnost(SystemClock.elapsedRealtime());
    private final Runnable krok = this::krok;
    private HandlerThread vlakno;
    private Handler praca;
    private ConnectivityManager siete;
    private PowerManager.WakeLock zamok;
    private Network wifi;
    private Spravy spravy;
    private Meranie meranie;

    static boolean zapnuta(Context c) {
        SharedPreferences u = c.getSharedPreferences(Obrazovka.ULOZENE, MODE_PRIVATE);
        return u.contains(POZADIE) && !u.contains(Obrazovka.PREDOSLA);
    }

    static void spusti(Context c) {
        if (zapnuta(c)) prikaz(c);
    }

    /** Len príkaz, služba beží vždy v hlavnom procese. Údržba ho posiela zo svojho a nastavenia pritom neotvára, vypnutá služba sa skončí sama. */
    static void prikaz(Context c) {
        try { c.startForegroundService(new Intent(c, Sluzba.class)); }
        catch (IllegalStateException | SecurityException e) { /* štart z pozadia Android teraz nedovolil, skúsi to ďalšia údržba alebo otvorenie aplikácie */ }
    }

    /** Uloží kľúč zašifrovaný a spustí beh na pozadí, bez kľúča ho ukončí. */
    static void nastav(Context c, String kluc) {
        String tajny = kluc == null ? null : Sejf.zamkni(kluc);
        synchronized (ZMENA) {
            SharedPreferences.Editor e = c.getSharedPreferences(Obrazovka.ULOZENE, MODE_PRIVATE).edit();
            e.remove(Spravy.CISLO).remove(Spravy.NEZOBRAZENE);
            if (tajny == null) e.remove(POZADIE).remove(Meranie.KOMU); else e.putString(POZADIE, tajny);
            e.commit();
        }
        Udrzba.naplanuj(c);
        if (tajny == null) { c.stopService(new Intent(c, Sluzba.class)); Spravy.zabudni(c); } else spravy(c);
    }

    /** Správy z domu sa majú spojiť hneď: človek ich práve zapol alebo má telefón nový kľúč. */
    static void spravy(Context c) {
        Sluzba s = ja;
        spusti(c);
        if (s != null) s.praca.post(s.spravy::znova);
    }

    /** Kľúč, adresa a odtlačok servera z jednej chvíle. Keď človek počas odosielania prejde do inej domácnosti, kľúč pôvodnej ide aj tak len na jej adresu. Null = niet sa kam hlásiť. */
    static Map<String, ?> domov(Context c) {
        Map<String, ?> u = c.getSharedPreferences(Obrazovka.ULOZENE, MODE_PRIVATE).getAll();
        return u.containsKey(POZADIE) && u.containsKey(Obrazovka.ADRESA) && !u.containsKey(Obrazovka.PREDOSLA) ? u : null;
    }

    /** Dom kľúč odmietol alebo sa už prečítať nedá. Zahodí sa len vtedy, keď ho medzitým nenahradil nový. */
    static void zahod(Context c, String tajny) {
        synchronized (ZMENA) {
            if (tajny.equals(c.getSharedPreferences(Obrazovka.ULOZENE, MODE_PRIVATE).getString(POZADIE, null))) nastav(c, null);
        }
    }

    /** Spojenie s domom pre službu na pozadí. S odtlačkom z pozvánky odpovie len server s tým kľúčom, bez neho platia certifikáty Androidu. */
    static HttpsURLConnection spojenie(Context c, Map<String, ?> u, Network kadial, String cesta) throws IOException {
        String odtlacok = (String) u.get(Obrazovka.ODTLACOK);
        URL url = new URL("https://" + u.get(Obrazovka.ADRESA) + cesta);
        HttpsURLConnection h = (HttpsURLConnection) (kadial == null ? url.openConnection() : kadial.openConnection(url));
        if (odtlacok != null) Odtlacok.strazi(h, odtlacok);
        h.setConnectTimeout(10_000);
        h.setInstanceFollowRedirects(false);
        h.setUseCaches(false);
        h.setRequestProperty("User-Agent", Aktualizacia.hlavicka(c));
        return h;
    }

    /** Či systém službu nechá bežať aj v noci, keď telefón šetrí batériu. */
    static boolean bezSetrenia(Context c) { return c.getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(c.getPackageName()); }

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationChannel k = new NotificationChannel(KANAL, "Beh na pozadí", NotificationManager.IMPORTANCE_LOW);
        k.setDescription("Drží aplikáciu spustenú, aby dom vedel, kedy prídete a odídete, a správy z domu prišli hneď.");
        k.setSound(null, null);
        k.enableVibration(false);
        k.setShowBadge(false);
        getSystemService(NotificationManager.class).createNotificationChannel(k);
        ukaz();
        zamok = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "domov:pozadie");
        zamok.setReferenceCounted(false);
        vlakno = new HandlerThread("pozadie");
        vlakno.start();
        praca = new Handler(vlakno.getLooper());
        meranie = new Meranie(this, praca);
        spravy = new Spravy(this);
        spravy.start();
        siete = getSystemService(ConnectivityManager.class);
        siete.registerNetworkCallback(new NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build(), naWifi, praca);
        siete.registerDefaultNetworkCallback(naSiet, praca);
        ja = this;
    }

    @Override
    public int onStartCommand(Intent i, int priznaky, int id) {
        ukaz();
        if (zapnuta(this)) hned(); else stopSelf();
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        ja = null;
        siete.unregisterNetworkCallback(naWifi);
        siete.unregisterNetworkCallback(naSiet);
        praca.removeCallbacksAndMessages(null);
        praca.post(meranie::zastav);
        praca.post(spravy::skonci);  // zatvorenie spojenia ide po sieti, to Android na hlavnom vlákne nedovolí
        vlakno.quitSafely();
        getSystemService(AlarmManager.class).cancel(budik());
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent i) { return null; }

    // ------------------------------------------------------------ siete
    private final ConnectivityManager.NetworkCallback naWifi = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network s) { wifi = s; pritomnost.wifi(s.getNetworkHandle(), SystemClock.elapsedRealtime()); praca.removeCallbacks(krok); praca.postDelayed(krok, 1500); }  // sieť ešte nemusí mať internet
        @Override public void onLost(Network s) { if (!s.equals(wifi)) return; wifi = null; pritomnost.wifi(0, SystemClock.elapsedRealtime()); meranie.pohni(); hned(); }
    };
    /** Spojenie sa vrátilo: hlásenie, ktoré sa nepodarilo poslať, nečaká. */
    private final ConnectivityManager.NetworkCallback naSiet = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network s) { meranie.spojenie(); hned(); spravy.siet(s); }
    };

    // ------------------------------------------------------------ hlásenie
    /** Meranie má nový bod alebo sa telefón pohol. */
    void pozriSa() { praca.removeCallbacks(krok); praca.post(krok); }

    private void hned() { zamok.acquire(70_000); praca.removeCallbacks(krok); praca.post(krok); }

    private void krok() {
        zamok.acquire(70_000);  // telefón nesmie zaspať uprostred odosielania
        try {
            spravy.pozri();
            Pritomnost.Sprava s = pritomnost.naRade(SystemClock.elapsedRealtime());
            if (s != null) pritomnost.odoslane(s, posli(s), SystemClock.elapsedRealtime());
            long o = Math.max(1000, Math.min(meranie.krok(), pritomnost.dalej(SystemClock.elapsedRealtime())));
            praca.removeCallbacks(krok);
            praca.postDelayed(krok, o);
            // Spiaci telefón časovač zdrží, budík ho zobudí. Presnosť na sekundy netreba, preto si nepýta povolenie na presné budíky.
            getSystemService(AlarmManager.class).setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + o, budik());
        } finally { zamok.release(); }
    }

    private PendingIntent budik() { return PendingIntent.getBroadcast(this, 0, new Intent(this, Budik.class), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE); }

    /** Bežiacej službe stačí povedať, nech sa pozrie. Nový štart z pozadia by Android bez výnimky zo šetrenia batérie nedovolil. */
    public static final class Budik extends BroadcastReceiver {
        @Override public void onReceive(Context c, Intent i) {
            Sluzba s = ja;
            if (s != null) s.hned(); else spusti(c);
        }
    }

    /** True, keď dom hlásenie prijal. Hlásenie z Wi-Fi ide cez Wi-Fi, aj keby telefón uprednostnil mobilné dáta, server podľa toho pozná domácu sieť. */
    private boolean posli(Pritomnost.Sprava s) {
        Map<String, ?> u = domov(this);
        if (u == null) { stopSelf(); return true; }  // kľúč patrí domu, z ktorého zariadenie odchádza
        String adresa = (String) u.get(Obrazovka.ADRESA), tajny = (String) u.get(POZADIE);
        HttpsURLConnection h = null;
        try {
            String kluc = Sejf.odomkni(tajny);
            if (kluc == null) { zahod(this, tajny); return true; }  // aplikácia ponúkne zapnutie znova
            if (Sejf.otvoreny(tajny)) zasifruj(tajny);
            h = spojenie(this, u, wifi, "/app/pozadie/stav");
            h.setReadTimeout(15_000);
            h.setRequestProperty("Origin", "https://" + adresa);
            h.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            h.setDoOutput(true);
            byte[] telo = ("kluc=" + kluc + "&co=" + s.co + "&pred=" + (SystemClock.elapsedRealtime() - s.kedy) / 1000 + bateria()).getBytes(StandardCharsets.US_ASCII);
            h.setFixedLengthStreamingMode(telo.length);
            try (OutputStream o = h.getOutputStream()) { o.write(telo); }
            int kod = h.getResponseCode();
            if (kod == 401) { zahod(this, tajny); return true; }  // dom tento telefón odhlásil
            return kod == 200;
        } catch (IOException | RuntimeException e) {
            return false;
        } finally { if (h != null) h.disconnect(); }
    }

    private void zasifruj(String otvoreny) {
        String tajny = Sejf.zamkni(otvoreny);
        if (tajny == null) return;
        synchronized (ZMENA) {  // kľúč, ktorý medzitým prechod do inej domácnosti zahodil, sa sem už nevráti
            SharedPreferences u = getSharedPreferences(Obrazovka.ULOZENE, MODE_PRIVATE);
            if (otvoreny.equals(u.getString(POZADIE, null)) && !u.contains(Obrazovka.PREDOSLA)) u.edit().putString(POZADIE, tajny).commit();
        }
    }

    /** Pod pätnástimi percentami bez nabíjania sa poloha meria redšie. */
    boolean slabaBateria() {
        Intent b = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        return b != null && b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) == 0 && 100f * b.getIntExtra(BatteryManager.EXTRA_LEVEL, 100) / Math.max(1, b.getIntExtra(BatteryManager.EXTRA_SCALE, 100)) < 15;
    }

    private String bateria() {
        Intent b = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (b == null) return "";
        return "&percent=" + Math.round(100f * b.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / Math.max(1, b.getIntExtra(BatteryManager.EXTRA_SCALE, 100))) + "&nabija=" + (b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0 ? 1 : 0);
    }

    // ------------------------------------------------------------ stále oznámenie, bez neho Android beh na pozadí nedovolí. Z domu neprezradí nič, vidno ho aj bez odomknutia aplikácie.
    private Notification.Builder oznamenie(PendingIntent otvor) {
        Notification.Builder b = new Notification.Builder(this, KANAL).setSmallIcon(R.drawable.odznak).setContentTitle("Redimo Domov beží na pozadí")
                .setContentIntent(otvor).setOngoing(Build.VERSION.SDK_INT < 33).setBadgeIconType(Notification.BADGE_ICON_NONE)
                .setGroup("pozadie").setGroupAlertBehavior(Notification.GROUP_ALERT_SUMMARY)  // ticho aj na už vytvorenom kanáli
                .setOnlyAlertOnce(true).setShowWhen(false).setVisibility(Notification.VISIBILITY_SECRET);
        // Pri zmene typu služby potrebujeme odlíšiť zatvorené oznámenie od odloženého.
        if (Build.VERSION.SDK_INT >= 34) b.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        return b;
    }

    private boolean vidnoOznam() {
        for (StatusBarNotification n : getSystemService(NotificationManager.class).getActiveNotifications()) {
            if (n.getId() == OZNAM && n.getTag() == null) return true;
        }
        return false;
    }

    private void ukaz() {
        boolean meria = Build.VERSION.SDK_INT >= 34 && "ide".equals(Meranie.stav(this));
        if (skryty || oznam != null && sPolohou == meria) return;
        // Android 14+ vyžaduje zmenu typu cez startForeground. Po potiahnutí oznámenie nevraciame.
        if (oznam != null && !vidnoOznam()) { skryty = true; return; }
        if (oznam == null) {
            PendingIntent otvor = PendingIntent.getActivity(this, 0, new Intent(this, Obrazovka.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            // Dva samostatné objekty, oznámenie nesmie byť samo sebe verejnou verziou.
            Notification naZamknutom = oznamenie(otvor).build(), o = oznamenie(otvor).setPublicVersion(naZamknutom).build();
            oznam = o;
        }
        if (Build.VERSION.SDK_INT < 34) { startForeground(OZNAM, oznam); return; }
        try {
            startForeground(OZNAM, oznam, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE | (meria ? ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION : 0));
            sPolohou = meria;
        } catch (SecurityException e) {  // povolenie na polohu medzi otázkou a štartom zmizlo, ostatné ide ďalej
            startForeground(OZNAM, oznam, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            sPolohou = false;
        }
    }
}
