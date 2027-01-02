package sk.redimo.domov;

import android.app.ActivityManager;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.os.PersistableBundle;
import android.os.SystemClock;
import java.util.Collections;
import java.util.List;

/** Aktualizácia zariadenia, na ktorom aplikáciu práve nikto nemá otvorenú, napríklad telefónu v noci. Obrazovka na stene si o ňu povie sama, keď je pri nej pokoj.
 *  Beží vo vlastnom procese: keď nová verzia padá, systém jej hlavnému procesu prácu na pozadí prestane spúšťať, tomuto nie, a oprava sa nainštaluje aj tak.
 *  Každú štvrťhodinu dozrie aj na beh na pozadí, keby ho systém ukončil a znova nespustil. */
public final class Udrzba extends JobService {
    private static final int PRACA = 1, DOZOR = 2, PO_PADE_PROCESU = 3, PO_PADE_OBRAZOVKY = 4, HNED = 5;
    private static final long MINUTA = 60_000, KROK = 6 * 60 * MINUTA, STVRTHODINA = 15 * MINUTA, OKNO = 5 * MINUTA;
    private static final long PO_POKUSE = 30 * MINUTA, PO_POKUSE_PO_PADE = 5 * MINUTA, CERSTVE = 2 * MINUTA, DRUHY_POHLAD = 20_000;
    private static final String KEDY = "kedy";
    /** Kto beží tak dlho, ten pri štarte nespadol. Musí byť kratšie než čas do prvého pokusu po páde (desať minút). */
    static final long NABEHNUTE = 5 * MINUTA;

    // ------------------------------------------------------------ plánovanie, volá ho hlavný proces
    static void naplanuj(Context c) {
        JobScheduler p = c.getSystemService(JobScheduler.class);
        if (p == null) return;
        if (p.getPendingJob(PRACA) == null) p.schedule(praca(c, PRACA).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPeriodic(KROK).setPersisted(true).build());
        if (!Sluzba.zapnuta(c)) p.cancel(DOZOR);
        else if (p.getPendingJob(DOZOR) == null) p.schedule(praca(c, DOZOR).setPeriodic(STVRTHODINA).setPersisted(true).build());
    }

    /** Hlavný proces sa práve spúšťa. Naplánuje opravu pre prípad, že hneď spadne, a zruší ju, keď nabehne. */
    static void nabeh(Context c) {
        try {
            poPade(c, PO_PADE_PROCESU);
            new Handler(Looper.getMainLooper()).postDelayed(() -> nabehol(c), NABEHNUTE);
            naplanuj(c);
            Aktualizacia.id(c);
        } catch (RuntimeException e) { /* bez plánu sa aplikácia aj tak musí otvoriť */ }
    }

    static void nabehol(Context c) { zrus(c, PO_PADE_PROCESU); }

    /** Obrazovka má vlastnú poistku. Služba, ktorá v tom istom procese beží dobre, nesmie zakryť, že obrazovka padá. */
    static void otvaraSa(Context c) {
        try { poPade(c, PO_PADE_OBRAZOVKY); } catch (RuntimeException e) { /* bez plánu sa obrazovka aj tak musí otvoriť */ }
    }

    static void otvorilaSa(Context c) { zrus(c, PO_PADE_OBRAZOVKY); nabehol(c); }

    /** Prvý pokus príde po desiatich až pätnástich minútach a opakuje sa, kým sa aplikácia neotvorí v poriadku. Čakajúci pokus sa neodkladá, inak by ho každý ďalší pád posunul.
     *  Sieť si nežiada: Android by čakal na overený internet, dom však v domácej sieti odpovie aj bez neho. */
    private static void poPade(Context c, int ktora) {
        JobScheduler p = c.getSystemService(JobScheduler.class);
        if (p != null && p.getPendingJob(ktora) == null) p.schedule(praca(c, ktora).setPeriodic(STVRTHODINA, OKNO).setPersisted(true).build());
    }

    private static void zrus(Context c, int ktora) {
        JobScheduler p = c.getSystemService(JobScheduler.class);
        if (p != null) p.cancel(ktora);
    }

    /** Pri obrazovke je pokoj a vydanie sa smie vymeniť, aj keď ju vidno. Keď sa žiadosť zdrží, prepadne, pokoj už platiť nemusí. Ani tu sa nečaká na internet, dom sa práve ozval. */
    static void hned(Context c) {
        JobScheduler p = c.getSystemService(JobScheduler.class);
        if (p == null || p.getPendingJob(HNED) != null) return;
        PersistableBundle b = new PersistableBundle();
        b.putLong(KEDY, SystemClock.elapsedRealtime());
        p.schedule(praca(c, HNED).setMinimumLatency(0).setExtras(b).build());
    }

    private static JobInfo.Builder praca(Context c, int ktora) { return new JobInfo.Builder(ktora, new ComponentName(c, Udrzba.class)); }

    // ------------------------------------------------------------ práca vo vlastnom procese
    @Override
    public boolean onStartJob(JobParameters p) {
        int ktora = p.getJobId();
        if (ktora == DOZOR) { Sluzba.prikaz(getApplicationContext()); return false; }
        boolean hned = ktora == HNED;
        if (hned && SystemClock.elapsedRealtime() - p.getExtras().getLong(KEDY) > CERSTVE) return false;
        // Telefón nesmie obnoviť otvorenú aplikáciu ani pri oneskorenom spustení úlohy.
        boolean stena = Spravca.vlastnik(this) || getResources().getConfiguration().smallestScreenWidthDp >= 600;
        return Aktualizacia.skus(getApplicationContext(), hned && stena, ktora == PO_PADE_PROCESU || ktora == PO_PADE_OBRAZOVKY ? PO_POKUSE_PO_PADE : PO_POKUSE, () -> jobFinished(p, false));
    }

    @Override
    public boolean onStopJob(JobParameters p) { return true; }

    /** Má človek aplikáciu práve otvorenú? Keď ju vidno, pozrie sa o chvíľu znova. Volať mimo hlavného vlákna. */
    static boolean otvorena(Context c) {
        int prvy = naOciach(c);
        if (prvy == 0) return false;
        SystemClock.sleep(DRUHY_POHLAD);
        return Otvorena.otvorena(prvy, naOciach(c));
    }

    /** Číslo hlavného procesu, keď jeho obrazovku práve vidno, inak nula. */
    static int naOciach(Context c) {
        String hlavny = c.getApplicationInfo().processName;
        for (ActivityManager.RunningAppProcessInfo p : procesy(c)) if (Otvorena.vidno(p.processName, p.importance, hlavny)) return p.pid;
        return 0;
    }

    static List<ActivityManager.RunningAppProcessInfo> procesy(Context c) {
        List<ActivityManager.RunningAppProcessInfo> p = c.getSystemService(ActivityManager.class).getRunningAppProcesses();
        return p == null ? Collections.emptyList() : p;
    }
}
