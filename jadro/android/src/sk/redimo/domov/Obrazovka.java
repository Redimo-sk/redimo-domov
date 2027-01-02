package sk.redimo.domov;

import android.Manifest;
import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.SurfaceTexture;
import android.graphics.drawable.GradientDrawable;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.net.http.SslCertificate;
import android.net.http.SslError;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.provider.Settings;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebBackForwardList;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.File;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.Calendar;
import java.util.Objects;
import java.util.regex.Pattern;
import org.json.JSONException;
import org.json.JSONObject;

/** Obrazovka na stenu. Vnútri je tá istá aplikácia, ktorú otvára telefón. Obal pridáva len to, čo prehliadač nevie: štart po zapnutí,
 *  stále svietiacu obrazovku, nočný jas, prebudenie pri priblížení a uzamknutie na jednu aplikáciu. O právach rozhoduje server. */
public final class Obrazovka extends Activity {
    /** `ODTLACOK` je kľúč servera z pozvánky. Patrí vždy k uloženej adrese, s novou adresou sa nahradí alebo zmaže. */
    static final String ULOZENE = "obal", ADRESA = "adresa", ODTLACOK = "odtlacok";
    /** Stránka, ktorá sa otvorí pri najbližšom štarte jediný raz: pridanie tabletu alebo pozvánka. */
    /** Domácnosť, z ktorej zariadenie odchádza. Kým ho nová neprijme, ostáva uložené jej prihlásenie aj kľúče a dá sa k nej vrátiť. Novej sa nič z toho nepovie. */
    static final String PREDOSLA = "predosla";
    private static final String PRIHLASENIE = "__Host-kardea_portal";  // sušienka, ktorú dom dá prihlásenému zariadeniu
    private static final String RAZ = "raz", ZIADOST = "ziadost", CHROME = "com.android.chrome";
    private static boolean oddelene;
    private static final String POHYB = "pohyb", UVOD = "file:///android_asset/uvod.html";
    private static final Pattern PLATNA = Pattern.compile(Kod.ADRESA), KLUC = Pattern.compile("[A-Za-z0-9_-]{43}");
    private static final int[] ODKLADY_S = {3, 5, 10, 20, 30};
    private static final long MINUTA = 60_000, BEZ_ODPOVEDE = 3 * MINUTA, DEN = 20 * 60 * MINUTA, POKOJ = 10 * MINUTA;
    private static final float JAS_NOC = 0.01f, JAS_NOC_PRI_CLOVEKU = 0.12f;
    private static final int ZIADOST_POHYB = 7, ZIADOST_KOD = 8, ZIADOST_HLAS = 9, ZIADOST_OZNAMY = 10, ZIADOST_POLOHA = 11, ZIADOST_VZDY = 12, ZIADOST_BATERIA = 13;
    private static final long CITANIE = 2 * MINUTA, NASTAVENIA = 5 * MINUTA, SPRAVA = 5 * MINUTA;

    private final Handler hodiny = new Handler(Looper.getMainLooper());
    private final Runnable znova = this::otvor, kontrola = this::skontroluj, spat = this::vratSa, rozsviet = this::rozsviet, otvorila = () -> Udrzba.otvorilaSa(this);
    private SharedPreferences ulozene;
    private FrameLayout koren;
    private WebView web;
    private Pohyb pohyb;
    private Citacka citacka;
    private View okno, zaves;
    private AlertDialog navrat;
    private boolean cerstvo;  // práve sa otvoril kód novej domácnosti, na návrat je priskoro
    private Biometria biometria;  // len v telefóne s Androidom 11 a novším
    private PermissionRequest hlas;  // stránka čaká, kým človek povolí mikrofón
    private ConnectivityManager siet;
    private PowerManager.WakeLock napajanie;
    private int pokus;
    private long dotyk, odpovedala, nacitana, aktualizovana;
    private boolean aktualizaciaPoSkryti;
    private boolean noc, zobudena, viditelna, nasa, cakam, novyDom;
    private volatile boolean lenOdomknut;
    private boolean ziadane;  // o práve otvorený odkaz si aplikácia sama povedala, človek ho už potvrdil odtlačkom v prehliadači
    /** Tablet na stene svieti stále a cez celú obrazovku. Telefón zhasína, zamyká sa a horný pruh s hodinami mu ostáva ako pri každej inej aplikácii. */
    private boolean stena;

    // ------------------------------------------------------------ život obrazovky
    @Override
    protected void onCreate(Bundle stav) {
        super.onCreate(stav);
        Udrzba.otvaraSa(this);  // oprava musí prísť, aj keby čokoľvek ďalej spadlo
        hodiny.postDelayed(otvorila, Udrzba.NABEHNUTE);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        stena = Spravca.vlastnik(this) || getResources().getConfiguration().smallestScreenWidthDp >= 600;
        if (stena) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(true); setTurnScreenOn(true); }  // zamknutý telefón nesmie dom ovládať nikomu
        }
        ulozene = getSharedPreferences(ULOZENE, MODE_PRIVATE);
        obnovOtazky();
        if (!stena && Build.VERSION.SDK_INT >= 30) biometria = new Biometria(this, ulozene);
        if (!stena && Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(false);  // snímku obrazovky si človek urobiť smie, preto nie FLAG_SECURE
        koren = new FrameLayout(this);
        koren.setBackgroundColor(Color.rgb(5, 11, 18));
        setContentView(koren);
        if (Build.VERSION.SDK_INT >= 30) {
            // Klávesnica obrazovku nezmenší, stránka len dostane jej výšku. Inak by sa počas písania zmenšilo celé písmo.
            getWindow().setDecorFitsSystemWindows(false);
            koren.setOnApplyWindowInsetsListener((v, i) -> {
                Insets l = stena ? Insets.NONE : i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
                v.setPadding(l.left, l.top, l.right, l.bottom);
                klavesnica(Math.max(0, i.getInsets(WindowInsets.Type.ime()).bottom - l.bottom));
                return WindowInsets.CONSUMED;
            });
        }
        pohyb = new Pohyb(this, () -> hodiny.post(this::niektoPrisiel));
        siet = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        siet.registerDefaultNetworkCallback(naSiet, hodiny);
        registerReceiver(zhaslo, new IntentFilter(Intent.ACTION_SCREEN_OFF));
        Sluzba.spusti(this);
        Spravca.nastav(this);
        oddelUlozisko();
        novyWeb();
        prijmi(getIntent());
        hodiny.postDelayed(kontrola, MINUTA);
    }

    @Override
    protected void onStart() {
        super.onStart();
        viditelna = true;
        if (okno == null && ulozene.getBoolean(POHYB, false)) pohyb.spusti();
    }

    @Override
    protected void onResume() { super.onResume(); odkry(); hodiny.removeCallbacks(spat); web.onResume(); celaObrazovka(); zamkni(); obalSaZmenil(); Sluzba.spusti(this); hodiny.postDelayed(naPolohu, 700); }

    @Override
    protected void onPause() { super.onPause(); hodiny.removeCallbacks(naPolohu); zakry(); }

    @Override
    public void onTopResumedActivityChanged(boolean hore) { super.onTopResumedActivityChanged(hore); if (hore) odkry(); else zakry(); }

    @Override
    protected void onStop() {
        super.onStop();
        viditelna = false;
        if (aktualizaciaPoSkryti && !isChangingConfigurations()) {
            aktualizaciaPoSkryti = false;
            Udrzba.hned(this);
        }
        koniecCitania();
        pohyb.zastav();
        if (biometria != null) biometria.zrus();
        // Po prihlásení cez fetch nemusí prísť ďalšie onPageFinished. Dobeh uloženia
        // už vydaných cookies nemení ich dobu platnosti ani voľbu dôvery používateľa.
        if (!stena && naDome()) {
            CookieManager cookies = CookieManager.getInstance();
            java.util.concurrent.ForkJoinPool.commonPool().execute(cookies::flush);
        }
        otvorila.run();
    }

    /** Prehľad spustených aplikácií ukazuje chvíľu živý obraz okna, zákaz snímky naň neplatí (Android 15). Domov v telefóne preto pri odchode zakryje prázdna plocha. */
    private void zakry() {
        if (stena || zaves != null) return;
        zaves = new View(this);
        zaves.setBackgroundColor(Color.rgb(5, 11, 18));
        koren.addView(zaves, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
    }

    private void odkry() {
        if (zaves != null) koren.removeView(zaves);
        zaves = null;
    }

    @Override
    protected void onDestroy() {
        hodiny.removeCallbacksAndMessages(null);
        siet.unregisterNetworkCallback(naSiet);
        unregisterReceiver(zhaslo);
        pohyb.zastav();
        zahodWeb();
        super.onDestroy();
    }

    /** Tlačidlo domov: zo stránky portálu späť na obrazovku. */
    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (prijmi(i)) return;
        if (nasa && !naStene()) otvor();
    }

    /** Je na obrazovke samotná aplikácia? Podrobná správa domu žije na stránkach portálu. */
    private boolean naStene() {
        String kde = web.getUrl();
        return kde == null || "/app/".equals(Uri.parse(kde).getPath());
    }

    /** Je na obrazovke úvodná stránka obalu? Je súčasťou balíka, server domácnosti ju ani otvoriť, ani zmeniť nevie. */
    private boolean naUvode() {
        String kde = web == null ? null : web.getUrl();
        return kde != null && kde.startsWith(UVOD);
    }

    @Override
    public void onWindowFocusChanged(boolean ma) { super.onWindowFocusChanged(ma); if (ma) { celaObrazovka(); if (chcePolohu) hodiny.postDelayed(naPolohu, 300); } }

    @Override
    public boolean dispatchTouchEvent(MotionEvent u) { dotyk = SystemClock.elapsedRealtime(); return super.dispatchTouchEvent(u); }

    /** Späť zavrie najprv to, čo je otvorené navrchu, potom sa vráti na predošlú stránku domu. Z obrazovky na stene sa ním neodchádza, telefón sa vráti na plochu. */
    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (okno != null) { koniecCitania(); return; }
        if (!prijate()) { ponukniNavrat(); return; }
        web.evaluateJavascript("dispatchEvent(new Event('app-naspat', {cancelable: true}))", x -> {
            if (web == null || "false".equals(x)) return;
            WebBackForwardList kde = web.copyBackForwardList();
            int predosla = kde.getCurrentIndex() - 1;
            if (!nasa || naStene()) { if (!stena && !domovska()) moveTaskToBack(true); }
            else if (predosla >= 0 && nase(Uri.parse(kde.getItemAtIndex(predosla).getUrl()))) web.goBack();  // úvodná stránka ani iný dom sa z histórie vrátiť nesmú
            else otvor();
        });
    }

    private void celaObrazovka() {
        if (!stena) return;
        if (Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController o = getWindow().getInsetsController();
            if (o == null) return;
            o.hide(WindowInsets.Type.systemBars());
            o.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        } else {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
    }

    /** Uzamknutie bez otázok funguje len na tablete, ktorý správca vyhradil tejto aplikácii. Inak ostáva bežná aplikácia. */
    private void zamkni() {
        if (Spravca.vlastnik(this) && getSystemService(ActivityManager.class).getLockTaskModeState() == ActivityManager.LOCK_TASK_MODE_NONE) startLockTask();
    }

    // ------------------------------------------------------------ stránka
    private void zahodWeb() {
        if (web == null) return;
        koren.removeView(web);
        web.destroy();
        web = null;
    }

    private void novyWeb() {
        zahodWeb();
        web = new WebView(this);
        web.clearSslPreferences();  // o certifikáte servera sa rozhodne znova, predošlý mohol patriť inému domu
        web.setBackgroundColor(Color.rgb(5, 11, 18));
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setLongClickable(false);
        web.setOnLongClickListener(v -> true);
        WebSettings n = web.getSettings();
        n.setJavaScriptEnabled(true);
        n.setDomStorageEnabled(true);
        n.setAllowFileAccess(false);
        n.setAllowContentAccess(false);
        n.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        n.setTextZoom(100);
        n.setSupportZoom(false);
        n.setSupportMultipleWindows(false);
        n.setGeolocationEnabled(false);
        n.setUserAgentString(n.getUserAgentString() + " " + Aktualizacia.hlavicka(this));
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.addJavascriptInterface(new Most(), "Obal");
        web.setWebViewClient(klient);
        web.setWebChromeClient(povolenia);
        koren.addView(web, 0, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        odpovedala = SystemClock.elapsedRealtime();
        otvor();
    }

    private void otvor() {
        hodiny.removeCallbacks(znova);
        cakam = false;
        String adresa = ulozene.getString(ADRESA, null), raz = ulozene.getString(RAZ, null);
        if (raz != null) ulozene.edit().remove(RAZ).apply();
        cerstvo = raz != null;
        nacitana = SystemClock.elapsedRealtime();
        web.loadUrl(adresa == null ? UVOD : raz != null ? raz : "https://" + adresa + "/app/");
    }

    /** Každý server z pozvánky má v obale vlastné úložisko. Kľúč, sušienky ani uložený stav jednej domácnosti tak nevidí server druhej, ani keď má rovnakú adresu.
     *  Zvoliť sa dá len pred prvým použitím WebView v procese. */
    private void oddelUlozisko() {
        if (oddelene || Build.VERSION.SDK_INT < 28) return;
        oddelene = true;
        String odtlacok = ulozene.getString(ODTLACOK, null);
        if (odtlacok != null) WebView.setDataDirectorySuffix(odtlacok);
        zmazCudzie();
    }

    private static String priecinok(String odtlacok) { return odtlacok == null || odtlacok.isEmpty() ? "app_webview" : "app_webview_" + odtlacok; }

    /** Úložiská domácností, ku ktorým zariadenie už nepatrí. Tá, do ktorej sa ešte dá vrátiť, medzi ne nepatrí. */
    private void zmazCudzie() {
        if (Build.VERSION.SDK_INT < 28) return;
        String nase = priecinok(ulozene.getString(ODTLACOK, null)), p = ulozene.getString(PREDOSLA, null), nechaj = p == null ? nase : priecinok(p.substring(p.indexOf(' ') + 1));
        File[] ine = getDataDir().listFiles((kde, meno) -> meno.startsWith("app_webview") && !meno.equals(nase) && !meno.equals(nechaj));
        if (ine != null) for (File f : ine) zmaz(f);
    }

    private static void zmaz(File f) {
        File[] vnutri = f.listFiles();
        if (vnutri != null) for (File x : vnutri) zmaz(x);
        f.delete();
    }

    /** Aplikácia patrí k jednej domácnosti. Kým k nej patrí, inú adresu ani server s iným kľúčom neprijme odnikiaľ: z odkazu, z QR kódu ani z ručného zadania.
     *  Kľúče a prihlásenie pôvodnej sa tak nikdy nestretnú s adresou druhej. */
    private boolean inyDom(String adresa, String odtlacok) {
        String stara = ulozene.getString(ADRESA, null);
        return stara != null && adresa != null && !(adresa.equals(stara) && Objects.equals(odtlacok, ulozene.getString(ODTLACOK, null)));
    }

    private void odmietniDom() {
        new AlertDialog.Builder(this).setMessage("Aplikácia je pripojená k jednej domácnosti. Ak ju chcete zmeniť, odinštalujte ju a nainštalujte znova.").setPositiveButton("Rozumiem", null).show();
    }

    /** Zariadenie odteraz patrí k inému domu. So serverom s iným kľúčom sa mení aj úložisko, vtedy sa aplikácia spustí odznova. */
    private void zmenDom(String adresa, String odtlacok, String raz) {
        String stara = ulozene.getString(ADRESA, null), stary = ulozene.getString(ODTLACOK, null), predosla = ulozene.getString(PREDOSLA, null);
        if (inyDom(adresa, odtlacok)) { odmietniDom(); return; }  // skôr, než sa čokoľvek zmení
        boolean ineUlozisko = !Objects.equals(odtlacok, stary);
        if (ineUlozisko && Build.VERSION.SDK_INT < 28 && stara != null) {
            new AlertDialog.Builder(this).setMessage("Najprv vymažte údaje tejto aplikácie v nastaveniach zariadenia a kód prečítajte znova.").setPositiveButton("Rozumiem", null).show();
            return;
        }
        synchronized (Sluzba.ZMENA) {
            SharedPreferences.Editor e = ulozene.edit();
            if (predosla != null) { if (predosla.equals(dom(adresa, odtlacok))) e.remove(PREDOSLA); }  // návrat, nič sa jej medzitým nezmazalo
            else zahodKluce();  // ten istý dom s novým kódom alebo úvodná stránka
            // Starší tablet už má adresu bez tejto značky, preto ostáva uzamknutý.
            if (stena && stara == null && adresa != null) e.putBoolean("prvaAdresa", true);
            if (adresa == null) e.remove(ADRESA); else e.putString(ADRESA, adresa);
            if (odtlacok == null) e.remove(ODTLACOK); else e.putString(ODTLACOK, odtlacok);
            if (raz == null) e.remove(RAZ); else e.putString(RAZ, raz);
            e.commit();  // proces môže hneď skončiť
        }
        hodiny.removeCallbacks(znova);
        pokus = 0;
        nasa = cakam = false;
        novyDom = true;
        if (ineUlozisko && Build.VERSION.SDK_INT >= 28) Znova.spusti(this); else novyWeb();  // odznova: zmena za mriežkou by bežiacu stránku nenačítala
    }

    private static String dom(String adresa, String odtlacok) { return adresa + " " + (odtlacok == null ? "" : odtlacok); }

    /** Kľúče na hlásenie z pozadia a na odomknutie patria domu, ktorý ich vydal. */
    private void zahodKluce() {
        Sluzba.nastav(this, null);
        if (biometria != null) Biometria.zabudni();
    }

    /** Nová domácnosť zariadenie prijala, keď mu dala prihlásenie. Až teraz sa zahodí všetko, čo patrilo predošlej. Vráti false, kým ho neprijala. */
    private boolean prijate() {
        if (!ulozene.contains(PREDOSLA)) return true;
        String c = naDome() ? CookieManager.getInstance().getCookie("https://" + ulozene.getString(ADRESA, "") + "/") : null;
        if (!Kod.prihlasene(c, PRIHLASENIE)) return false;
        synchronized (Sluzba.ZMENA) {
            zahodKluce();
            ulozene.edit().remove(PREDOSLA).commit();
        }
        zmazCudzie();
        return true;
    }

    /** Kód neplatil alebo sa nová domácnosť neozýva. */
    private void ponukniNavrat() {
        String p = ulozene.getString(PREDOSLA, null);
        if (p == null || isFinishing() || navrat != null && navrat.isShowing()) return;
        int i = p.indexOf(' ');
        navrat = new AlertDialog.Builder(this).setMessage("Nová domácnosť toto zariadenie zatiaľ neprijala. Chcete sa vrátiť do pôvodnej?")
            .setPositiveButton("Vrátiť sa", (d, x) -> zmenDom(p.substring(0, i), i + 1 == p.length() ? null : p.substring(i + 1), null)).setNegativeButton("Skúšať ďalej", null).show();
    }

    /** Stránka sa neotvorila. Na obrazovke ostanú hodiny a obal to skúša ďalej, najneskôr každých tridsať sekúnd. */
    private void nejde() {
        nasa = false;
        cakam = true;
        web.loadUrl(UVOD + "#cakam");
        hodiny.removeCallbacks(znova);
        hodiny.postDelayed(znova, ODKLADY_S[Math.min(pokus++, ODKLADY_S.length - 1)] * 1000L);
        if (pokus == 3) ponukniNavrat();
    }

    private boolean nase(Uri a) {
        String adresa = ulozene.getString(ADRESA, null);
        return adresa != null && "https".equals(a.getScheme()) && adresa.equals(a.getAuthority());
    }

    /** Je na obrazovke naozaj stránka domu? Úvodná stránka obalu ani čokoľvek cudzie to nie je. */
    private boolean naDome() {
        String kde = web == null ? null : web.getUrl();
        return kde != null && nase(Uri.parse(kde));
    }

    /** Certifikát, ktorému Android neverí, platí len na uloženej adrese a len s kľúčom z pozvánky. Bez pozvánky neplatí nikdy. */
    private boolean nasServer(SslError e) {
        String odtlacok = ulozene.getString(ODTLACOK, null);
        Bundle c = SslCertificate.saveState(e.getCertificate());  // celý certifikát inak vydá až Android 10
        return odtlacok != null && c != null && nase(Uri.parse(e.getUrl())) && Odtlacok.sediCertifikat(c.getByteArray("x509-certificate"), odtlacok);
    }

    private final WebViewClient klient = new WebViewClient() {
        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return !nase(r.getUrl()); }  // cudzia stránka sa na stene neotvorí
        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) { if (r.isForMainFrame()) nejde(); }
        @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse o) { if (r.isForMainFrame() && o.getStatusCode() >= 500) nejde(); }
        @Override public void onReceivedSslError(WebView v, SslErrorHandler h, SslError e) { if (nasServer(e)) h.proceed(); else { h.cancel(); nejde(); } }
        @Override public void onPageFinished(WebView v, String url) {
            nasa = url != null && nase(Uri.parse(url));
            if (!nasa) {
                if (url != null && url.startsWith("http") && ulozene.contains(ADRESA)) nejde();  // cudzia stránka sa otvoriť nemá, stena sa vráti sama
                return;
            }
            pokus = 0;
            if (!"/tablet".equals(Uri.parse(url).getPath())) ziadane = false;
            CookieManager.getInstance().flush();
            if (!Obrazovka.this.prijate() && !cerstvo) ponukniNavrat();
            if (novyDom) { novyDom = false; v.clearHistory(); }  // k stránkam predošlej domácnosti sa tlačidlom Späť vrátiť nedá
        }
        @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
            hodiny.post(Obrazovka.this::novyWeb);  // stránke došla pamäť, obrazovka sa postaví znova
            return true;
        }
    };

    /** Stránka si pýta mikrofón po ťuknutí v rozhovore s asistentkou. Čo smie dostať, povie Hlas. Keď ho ešte nepovolil Android, opýta sa najprv človeka. */
    private final WebChromeClient povolenia = new WebChromeClient() {
        @Override public void onPermissionRequest(PermissionRequest z) {
            if (!Hlas.smie(nase(z.getOrigin()) && naDome(), z.getResources())) { z.deny(); return; }
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) { z.grant(new String[] {Hlas.ZVUK}); return; }
            if (hlas != null) hlas.deny();
            hlas = z;
            requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, ZIADOST_HLAS);
        }
        @Override public void onPermissionRequestCanceled(PermissionRequest z) { if (z == hlas) hlas = null; }
    };

    private final ConnectivityManager.NetworkCallback naSiet = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(Network s) { if (web != null) web.setNetworkAvailable(true); if (cakam) { pokus = 0; otvor(); } }
        @Override public void onLost(Network s) { if (web != null) web.setNetworkAvailable(false); }
    };

    /** Každú minútu: zaseknutá stránka sa postaví znova. Raz za deň nad ránom sa načíta načisto, keď pri nej nikto nie je. */
    private void skontroluj() {
        hodiny.postDelayed(kontrola, MINUTA);
        long ted = SystemClock.elapsedRealtime();
        if (viditelna && ted - odpovedala > BEZ_ODPOVEDE) novyWeb();
        else web.evaluateJavascript("1", x -> odpovedala = SystemClock.elapsedRealtime());
        if (!viditelna) odpovedala = ted;
        int hodina = Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
        // Vydanie bežne pýta stránka, keď je pokoj. Keby sa pokazila práve ona, obal si ho raz za deň nad ránom vypýta sám.
        if (hodina == 3 && ted - dotyk > POKOJ && (aktualizovana == 0 || ted - aktualizovana > DEN)) { aktualizovana = ted; naplanujAktualizaciu(); }
        if (nasa && hodina == 4 && ted - nacitana > DEN && ted - dotyk > POKOJ) otvor();
        // Kto odišiel od otvorenej správy domu, ten ju nezatvoril. Stena sa preto vráti sama.
        else if (nasa && viditelna && ted - dotyk > SPRAVA && !naStene() && (Spravca.vlastnik(this) || domovska())) otvor();
    }

    private void klavesnica(int body) {
        int vyska = Math.round(body / getResources().getDisplayMetrics().density);
        if (web != null) web.evaluateJavascript("document.documentElement.style.setProperty('--klavesnica','" + vyska + "px')", null);
    }

    // ------------------------------------------------------------ jas a pohyb
    private void jas() {
        WindowManager.LayoutParams p = getWindow().getAttributes();
        float chcem = !noc ? WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE : zobudena ? JAS_NOC_PRI_CLOVEKU : JAS_NOC;
        if (p.screenBrightness == chcem) return;
        p.screenBrightness = chcem;
        getWindow().setAttributes(p);
    }

    /** Vypínač na boku stlačí pri čistení ktokoľvek a obrazovka na stene má svietiť stále. Vyhradený tablet sa preto o minútu rozsvieti sám. */
    private final BroadcastReceiver zhaslo = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            if (!stena && naDome()) web.evaluateJavascript("dispatchEvent(new Event('app-zhaslo'))", null);  // vlastný telefón: odomknutie končí hneď
            if (!Spravca.vlastnik(c)) return;
            napajanie(PowerManager.PARTIAL_WAKE_LOCK, MINUTA + 5000);  // bez toho by tablet zaspal a minúta by neuplynula
            hodiny.removeCallbacks(rozsviet);
            hodiny.postDelayed(rozsviet, MINUTA);
        }
    };

    @SuppressWarnings("deprecation")
    private void rozsviet() {
        if (getSystemService(PowerManager.class).isInteractive()) return;
        napajanie(PowerManager.SCREEN_BRIGHT_WAKE_LOCK | PowerManager.ACQUIRE_CAUSES_WAKEUP, 3000);
        vratSa();
    }

    /** Naraz platí jeden zámok napájania. Drží sa v poli, lebo nedržaný by systém pri upratovaní pamäte zrušil skôr. */
    private void napajanie(int ako, long ms) {
        PowerManager.WakeLock stary = napajanie;
        napajanie = getSystemService(PowerManager.class).newWakeLock(ako, "domov:obrazovka");
        napajanie.setReferenceCounted(false);
        napajanie.acquire(ms);
        if (stary != null && stary.isHeld()) stary.release();
    }

    private void niektoPrisiel() { if (web != null && nasa) web.evaluateJavascript("dispatchEvent(new Event('app-pohyb'))", null); }

    @Override
    public void onRequestPermissionsResult(int cislo, String[] ktore, int[] ako) {
        boolean smie = ako.length > 0 && ako[0] == PackageManager.PERMISSION_GRANTED;
        if (cislo == ZIADOST_KOD && smie) citajKod();
        if (cislo == ZIADOST_POLOHA || cislo == ZIADOST_VZDY || cislo == ZIADOST_OZNAMY) {
            if (pytaSa != cislo) return;
            pytaSa = 0;
            Sluzba.spusti(this);
            if (cislo == ZIADOST_OZNAMY) {
                if (rucneOznamy && !Spravy.ukaze(this)) chyba(OZNAMY);
                else bezSetrenia(false);
            } else if (!Meranie.chcena(this)) chcePolohu = false;
            else if (!Meranie.presna(this) || cislo == ZIADOST_VZDY && !Meranie.vzdy(this)) {
                chcePolohu = false;
                chyba(Meranie.presna(this) ? VZDY : PRESNA);
            }
            obalSaZmenil();
            hodiny.postDelayed(naPolohu, 300);
        }
        if (cislo == ZIADOST_HLAS && hlas != null) {
            PermissionRequest z = hlas;
            hlas = null;
            if (smie) z.grant(new String[] {Hlas.ZVUK}); else z.deny();
        }
        if (cislo != ZIADOST_POHYB) return;
        ulozene.edit().putBoolean(POHYB, smie).apply();
        if (smie) pohyb.spusti();
        obalSaZmenil();
    }

    /** Človek potvrdil zdieľanie polohy, Android mu ju ešte musí povoliť. Pýta sa po jednom okne: oznámenia, batéria, presná poloha a nakoniec poloha vždy. */
    private boolean chcePolohu, rucneOznamy, rucneBateria, cakajuOznamy;
    private int pytaSa;
    private final Runnable naPolohu = this::povolPolohu;

    // Rozhodnutia patria telefónu. Pri prechode zo staršieho vydania zachováme aj skoršie odmietnutie.
    private static final String PRESNA = Manifest.permission.ACCESS_FINE_LOCATION, VZDY = Manifest.permission.ACCESS_BACKGROUND_LOCATION,
            OZNAMY = Manifest.permission.POST_NOTIFICATIONS, BATERIA = Manifest.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS;

    private void obnovOtazky() {
        if (ulozene.contains("otazky8")) return;
        SharedPreferences.Editor e = ulozene.edit().putBoolean("otazky8", true);
        boolean poloha = Meranie.chcena(this), pozadie = ulozene.contains(Sluzba.POZADIE);
        if (poloha || shouldShowRequestPermissionRationale(PRESNA)) e.putBoolean(PRESNA, true);
        if (Build.VERSION.SDK_INT >= 29 && (poloha || shouldShowRequestPermissionRationale(VZDY))) e.putBoolean(VZDY, true);
        if (Build.VERSION.SDK_INT >= 33 && (pozadie || shouldShowRequestPermissionRationale(OZNAMY))) e.putBoolean(OZNAMY, true);
        if (pozadie) e.putBoolean(BATERIA, true);
        e.commit();
    }

    /** Volá sa na hlavnom vlákne. Zápis musí predísť aj prerušeniu okna alebo ukončeniu procesu. */
    private boolean prvyRaz(String co) {
        return !ulozene.contains(co) && ulozene.edit().putBoolean(co, true).commit();
    }

    /** Jednorazová je len sprievodná otázka. Vlastné tlačidlo človeka funguje aj po odobratí povolenia. */
    private void povolPolohu() {
        if (!chcePolohu || pytaSa != 0 || !hasWindowFocus() || !Meranie.chcena(this)) return;
        if (!Meranie.presna(this)) {
            prvyRaz(PRESNA);
            poziadaj(ZIADOST_POLOHA, PRESNA, Manifest.permission.ACCESS_COARSE_LOCATION);
        } else if (!Meranie.vzdy(this)) {
            prvyRaz(VZDY);
            poziadaj(ZIADOST_VZDY, VZDY);
        } else {
            chcePolohu = false;
            if ("povolit".equals(Meranie.stav(this))) chyba("telefon");
            Sluzba.spusti(this);
            obalSaZmenil();
        }
    }

    private void poziadaj(int cislo, String... prava) {
        pytaSa = cislo;
        try { requestPermissions(prava, cislo); }
        catch (ActivityNotFoundException | SecurityException e) {
            pytaSa = 0;
            if (cislo != ZIADOST_OZNAMY) chcePolohu = false;
            if (cislo != ZIADOST_OZNAMY || rucneOznamy) chyba(prava[0]);
            else bezSetrenia(false);
        }
    }

    private void povolPozadie(boolean rucne) {
        // Spoločné tlačidlo zapína najprv službu, potvrdenie správ môže prísť už počas otázky na batériu.
        if (pytaSa == ZIADOST_BATERIA && !rucneBateria && rucne) cakajuOznamy = true;
        if (pytaSa == ZIADOST_OZNAMY && rucne) rucneOznamy = true;
        if (pytaSa != 0) return;
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(OZNAMY) != PackageManager.PERMISSION_GRANTED && (prvyRaz(OZNAMY) || rucne)) {
            rucneOznamy = rucne;
            poziadaj(ZIADOST_OZNAMY, OZNAMY);
        } else if (rucne && !Spravy.ukaze(this)) chyba(OZNAMY);
        else bezSetrenia(false);
    }

    private void bezSetrenia(boolean rucne) {
        if (stena || pytaSa != 0 || !Sluzba.zapnuta(this) || Sluzba.bezSetrenia(this) || !(prvyRaz(BATERIA) || rucne)) return;
        pytaSa = ZIADOST_BATERIA;
        rucneBateria = rucne;
        try { startActivityForResult(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())), ZIADOST_BATERIA); }
        catch (ActivityNotFoundException | SecurityException e) {
            pytaSa = 0;
            if (rucne) chyba(BATERIA);
        }
    }

    @Override
    protected void onActivityResult(int cislo, int vysledok, Intent data) {
        super.onActivityResult(cislo, vysledok, data);
        if (cislo != ZIADOST_BATERIA || pytaSa != cislo) return;
        pytaSa = 0;
        if (cakajuOznamy) {
            cakajuOznamy = false;
            if (Sluzba.zapnuta(this)) povolPozadie(true);
        } else if (rucneBateria && !Sluzba.bezSetrenia(this)) chyba(BATERIA);
        obalSaZmenil();
        hodiny.postDelayed(naPolohu, 300);
    }

    private boolean otvorVolbu(Intent i) {
        if (stena) return false;
        try { startActivity(i); return true; }
        catch (ActivityNotFoundException | SecurityException e) { return false; }
    }

    private void chyba(String co) {
        String veta = PRESNA.equals(co) ? "V povoleniach aplikácie zapnite presnú polohu."
                : VZDY.equals(co) ? "V povoleniach polohy vyberte možnosť Povoliť vždy."
                : OZNAMY.equals(co) ? "Aby ste videli správy z domu, povoľte oznámenia aplikácie."
                : BATERIA.equals(co) ? "Pre beh aj v noci povoľte aplikácii neobmedzené používanie batérie."
                : "Na zdieľanie polohy zapnite polohu telefónu.";
        Toast.makeText(this, veta, Toast.LENGTH_LONG).show();
        if ("telefon".equals(co)) { otvorVolbu(new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)); return; }
        if (OZNAMY.equals(co) && otvorVolbu(new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()))) return;
        if (PRESNA.equals(co) || VZDY.equals(co)) {
            // Priamu cestu niektoré telefóny vyhradzujú systému. Iná aplikácia ju nesmie prevziať.
            Intent i = new Intent("android.intent.action.MANAGE_APP_PERMISSIONS").putExtra(Intent.EXTRA_PACKAGE_NAME, getPackageName());
            ResolveInfo r = getPackageManager().resolveActivity(i, PackageManager.MATCH_SYSTEM_ONLY);
            if (r != null && r.activityInfo != null && otvorVolbu(i.setClassName(r.activityInfo.packageName, r.activityInfo.name))) return;
        }
        if (!otvorVolbu(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName()))) && BATERIA.equals(co))
            otvorVolbu(new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
    }

    private void kanalPozadia() {
        if (stena || !naDome() || !Sluzba.zapnuta(this)) return;
        try {
            startActivity(new Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                    .putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName()).putExtra(Settings.EXTRA_CHANNEL_ID, Sluzba.KANAL));
        } catch (ActivityNotFoundException | SecurityException e) {
            Toast.makeText(this, "Nastavenia kanála Beh na pozadí sa nepodarilo otvoriť.", Toast.LENGTH_LONG).show();
        }
    }

    /** Výsledok podpisu dostane len stránka domu. Nesie výzvu, na ktorú odpovedá, aby si ho stránka nepomýlila so starším. */
    private void podpisane(JSONObject o) { if (naDome()) web.evaluateJavascript("dispatchEvent(new CustomEvent('app-podpis', {detail: " + o + "}))", null); }

    private void obalSaZmenil() { if (web != null && nasa) web.evaluateJavascript("dispatchEvent(new Event('app-obal'))", null); }

    // ------------------------------------------------------------ pridanie tabletu
    /** Ťuknutie na správu z domu alebo odkaz na pridanie tabletu, ktorý obalu odovzdal prehliadač. True, keď sa ním obal zaoberá. */
    private boolean prijmi(Intent i) {
        String adresa = ulozene.getString(ADRESA, null);
        if (i != null && i.hasExtra(Spravy.KAM)) {
            String kam = Udalosti.kam(i.getStringExtra(Spravy.KAM));  // aplikáciu smie spustiť ktokoľvek, preto sa cesta overí aj tu
            i.removeExtra(Spravy.KAM);
            if (adresa == null || "/app/".equals(kam) || (i.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY) != 0) return false;
            hodiny.removeCallbacks(znova);
            cakam = false;
            web.loadUrl("https://" + adresa + kam);
            return true;
        }
        String odkaz = i != null && Intent.ACTION_VIEW.equals(i.getAction()) ? i.getDataString() : null;
        if (Kod.domov(odkaz) == null) return false;
        String cislo = i.getStringExtra(ZIADOST);
        i.setAction(Intent.ACTION_MAIN).setData(null).removeExtra(ZIADOST);  // po obnovení okna sa jednorazový odkaz neotvorí druhýkrát
        ziadane = !stena && Kod.domov(odkaz).equals(adresa) && !ulozene.contains(ODTLACOK) && ziadala(cislo);
        lenOdomknut = ziadane && maVazbu();
        if (lenOdomknut) {
            // Odpoveď z Chrome iba odomyká. Neprepíše adresu, úložisko ani kľúče.
            // Bez pôvodnej relácie server odkaz odmietne. Pozvánky idú stále cez pridaj.
            if (ulozene.contains(PREDOSLA) || !ulozene.edit().putString(RAZ, odkaz).commit()) return true;
            hodiny.removeCallbacks(znova);
            pokus = 0;
            nasa = cakam = false;
            novyWeb();
        } else if (ziadane) zmenDom(adresa, null, odkaz); else pridaj(odkaz, true);
        return true;
    }

    private void naplanujAktualizaciu() {
        if (isDestroyed()) return;
        if (!stena && viditelna) aktualizaciaPoSkryti = true;
        else Udrzba.hned(this);
    }

    private boolean maVazbu() {
        return Sluzba.zapnuta(this) || (biometria != null && Biometria.maKluc());
    }

    /** Je to odpoveď na prihlásenie, o ktoré človek pred chvíľou požiadal v tejto aplikácii? Číslo pozná len ona a stránka domu, platí raz a desať minút. */
    private boolean ziadala(String cislo) {
        String z = ulozene.getString(ZIADOST, null);
        if (cislo == null || z == null) return false;
        ulozene.edit().remove(ZIADOST).commit();
        return Kod.odpoved(z, cislo, System.currentTimeMillis());
    }

    /** Prihlasovací kľúč s odtlačkom patrí prehliadaču. Aplikácia ho preto otvorí na stránke domu a tá ju po odtlačku vráti prihlásenú. */
    private void prihlasCezPrehliadac() {
        if (stena || !naDome() || !viditelna || !maChrome()) return;  // inej aplikácii číslo nedá, vrátila by s ním cudziu pozvánku
        byte[] b = new byte[32];
        new SecureRandom().nextBytes(b);
        String cislo = Base64.getUrlEncoder().withoutPadding().encodeToString(b);
        Intent i = odkazChrome(cislo);
        if (!ulozene.edit().putString(ZIADOST, System.currentTimeMillis() + " " + cislo).commit()) {
            ulozene.edit().remove(ZIADOST).commit();
            return;
        }
        try { startActivity(i.setPackage(CHROME)); }
        catch (ActivityNotFoundException | SecurityException e) { ulozene.edit().remove(ZIADOST).commit(); }
    }

    private boolean maChrome() {
        String adresa = ulozene.getString(ADRESA, "");
        if (!PLATNA.matcher(adresa).matches()) return false;
        try {
            PackageManager pm = getPackageManager();
            android.content.pm.ResolveInfo r = pm.resolveActivity(odkazChrome(""), PackageManager.MATCH_DEFAULT_ONLY);
            android.content.pm.ActivityInfo info = r == null ? null : r.activityInfo;
            return info != null && info.applicationInfo != null &&
                Kod.maChrome(podpisChrome(pm), CHROME.equals(info.packageName) && CHROME.equals(info.applicationInfo.packageName),
                    info.enabled && info.applicationInfo.enabled, info.exported);
        } catch (PackageManager.NameNotFoundException | java.security.NoSuchAlgorithmException | RuntimeException e) {
            return false;
        }
    }

    private Intent odkazChrome(String cislo) {
        return new Intent(Intent.ACTION_VIEW, Uri.parse("https://" + ulozene.getString(ADRESA, "") + "/app/#prihlas=" + cislo))
            .addCategory(Intent.CATEGORY_BROWSABLE).setPackage(CHROME);
    }

    @SuppressWarnings("deprecation")
    private static boolean podpisChrome(PackageManager pm) throws PackageManager.NameNotFoundException, java.security.NoSuchAlgorithmException {
        // Verejný podpis com.android.chrome (release) z www.gstatic.com/gpm-passkeys-privileged-apps/apps.json.
        byte[] podpis = Base64.getDecoder().decode("8P1sW0EPJcslw7UzRsiXL64w+O50Ed+RBICtay1g24M=");
        if (Build.VERSION.SDK_INT >= 28) return pm.hasSigningCertificate(CHROME, podpis, PackageManager.CERT_INPUT_SHA256);
        android.content.pm.Signature[] podpisy = pm.getPackageInfo(CHROME, PackageManager.GET_SIGNATURES).signatures;
        return podpisy != null && podpisy.length == 1 && java.security.MessageDigest.isEqual(podpis,
            java.security.MessageDigest.getInstance("SHA-256").digest(podpisy[0].toByteArray()));
    }

    /** Tablet, ktorý už niekam patrí, sa k inému domu nepridá bez otázky. Odkaz z prehliadača alebo z inej aplikácie sa opýta vždy, mohol ho podstrčiť ktokoľvek
     *  a na jednej adrese môže byť viac domácností. */
    private void pridaj(String odkaz, boolean zvonku) {
        Kod.Pozvanka p = zvonku ? null : Kod.pozvanka(odkaz);
        if (p != null) { najdiServer(p); return; }
        String novy = Kod.domov(odkaz), stary = ulozene.getString(ADRESA, null);
        if (novy == null) return;
        if (inyDom(novy, null)) { odmietniDom(); return; }
        Runnable otvor = () -> zmenDom(novy, null, odkaz);
        if (!zvonku && (stary == null || stary.equals(novy) && !ulozene.contains(ODTLACOK))) otvor.run();
        else new AlertDialog.Builder(this).setMessage((stena ? "Pridať tento tablet k domu " : "Otvoriť v tejto aplikácii domov ") + novy + "?")
            .setNegativeButton("Nie", null).setPositiveButton("Áno", (d, k) -> otvor.run()).show();
    }

    /** Pozvánka servera inej domácnosti, len z kamery. Uloží sa adresa, na ktorej odpovedal server s kľúčom z pozvánky. Meno má prednosť, číselná adresa sa môže zmeniť. */
    private void najdiServer(Kod.Pozvanka p) {
        Toast.makeText(this, "Hľadám váš domov…", Toast.LENGTH_LONG).show();
        new Thread(() -> {
            String adresa = Odtlacok.odpoveda(p.meno, p.odtlacok) ? p.meno : Odtlacok.odpoveda(p.ip, p.odtlacok) ? p.ip : null;
            hodiny.post(() -> { if (!isDestroyed()) prijmiPozvanku(p, adresa); });
        }, "pozvanka").start();
    }

    private void prijmiPozvanku(Kod.Pozvanka p, String adresa) {
        if (adresa == null) {
            new AlertDialog.Builder(this).setMessage("Domov z pozvánky sa neozýva. Pripojte toto zariadenie k domácej Wi-Fi a prečítajte kód znova.").setPositiveButton("Rozumiem", null).show();
            return;
        }
        zmenDom(adresa, p.odtlacok, "https://" + adresa + "/app/" + p.stranke);  // iný dom odmietne. Dva sa môžu volať rovnako, rozhoduje aj kľúč
    }

    private void citajKod() {
        if (okno != null) return;
        if (!Kamera.smie(this)) { requestPermissions(new String[] {Manifest.permission.CAMERA}, ZIADOST_KOD); return; }
        pohyb.zastav();  // kameru smie mať naraz len jeden
        int medzera = Math.round(24 * getResources().getDisplayMetrics().density);
        LinearLayout stlpec = new LinearLayout(this);
        stlpec.setOrientation(LinearLayout.VERTICAL);
        stlpec.setGravity(Gravity.CENTER);
        stlpec.setBackgroundColor(Color.rgb(5, 11, 18));
        stlpec.setPadding(medzera, medzera, medzera, medzera);
        TextView veta = new TextView(this);
        veta.setText("Podržte telefón s QR kódom pred tabletom, asi na dĺžku dlane.");
        veta.setTextColor(Color.rgb(240, 246, 250));
        veta.setTextSize(24);
        veta.setGravity(Gravity.CENTER);
        TextureView obraz = new TextureView(this);
        obraz.setScaleX(-1);  // ako v zrkadle, inak by človek telefónom hýbal naopak
        Button zrus = new Button(this);
        GradientDrawable ram = new GradientDrawable();
        ram.setCornerRadius(200);
        ram.setStroke(Math.max(1, medzera / 16), Color.rgb(109, 208, 238));
        zrus.setBackground(ram);
        zrus.setText("Zrušiť");
        zrus.setAllCaps(false);
        zrus.setTextColor(Color.WHITE);
        zrus.setTextSize(20);
        zrus.setPadding(2 * medzera, medzera / 2, 2 * medzera, medzera / 2);
        zrus.setOnClickListener(v -> koniecCitania());
        int strana = Math.min(koren.getWidth(), koren.getHeight());
        stlpec.addView(veta);
        LinearLayout.LayoutParams plocha = new LinearLayout.LayoutParams(strana * 4 / 5, strana * 9 / 20);
        plocha.setMargins(0, medzera, 0, medzera);
        stlpec.addView(obraz, plocha);
        stlpec.addView(zrus, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        okno = stlpec;
        koren.addView(okno, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        obraz.setSurfaceTextureListener(new TextureView.SurfaceTextureListener() {
            @Override public void onSurfaceTextureAvailable(SurfaceTexture t, int s, int v) {
                t.setDefaultBufferSize(Citacka.SIRKA, Citacka.VYSKA);
                citacka = new Citacka(Obrazovka.this, new Surface(t), o -> hodiny.post(() -> { koniecCitania(); pridaj(o, false); }),
                    () -> hodiny.post(() -> veta.setText("Toto nie je kód na pridanie tabletu. Nájdete ho v telefóne v časti Členovia.")));
                citacka.spusti();
            }
            @Override public void onSurfaceTextureSizeChanged(SurfaceTexture t, int s, int v) { }
            @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture t) { return true; }
            @Override public void onSurfaceTextureUpdated(SurfaceTexture t) { }
        });
        hodiny.postDelayed(koniec, CITANIE);
    }

    private final Runnable koniec = this::koniecCitania;

    private void koniecCitania() {
        hodiny.removeCallbacks(koniec);
        if (citacka != null) { citacka.zastav(); citacka = null; }
        if (okno == null) return;
        koren.removeView(okno);
        okno = null;
        if (viditelna && ulozene.getBoolean(POHYB, false)) pohyb.spusti();
    }

    private void vratSa() { if (!viditelna) startActivity(new Intent(this, Obrazovka.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)); }

    /** Tablet na stene je pri zásuvke celé mesiace. Podľa týchto čísel mu dom vie nabíjanie vypnúť, aby sa batéria neničila, a zbadá, keď sa prehrieva. */
    private JSONObject bateria() throws JSONException {
        Intent b = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (b == null || !b.getBooleanExtra(BatteryManager.EXTRA_PRESENT, true)) return null;
        return new JSONObject().put("percent", Math.round(100f * b.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / Math.max(1, b.getIntExtra(BatteryManager.EXTRA_SCALE, 100))))
            .put("nabija", b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0).put("teplota", b.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0) / 10.0);
    }

    private boolean domovska() {
        ResolveInfo r = getPackageManager().resolveActivity(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), PackageManager.MATCH_DEFAULT_ONLY);
        return r != null && r.activityInfo != null && getPackageName().equals(r.activityInfo.packageName);
    }

    private boolean overSpravcu(String dom, String cookie, String telo) {
        if (cookie == null) return false;
        javax.net.ssl.HttpsURLConnection s = null;
        try {
            s = (javax.net.ssl.HttpsURLConnection) new java.net.URL(dom + "/app/pin").openConnection();
            String odtlacok = ulozene.getString(ODTLACOK, null);
            if (odtlacok != null) Odtlacok.strazi(s, odtlacok);
            s.setInstanceFollowRedirects(false);
            s.setConnectTimeout(5000);
            s.setReadTimeout(5000);
            s.setRequestProperty("Cookie", cookie);
            s.setRequestProperty("Origin", dom);
            s.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            s.setDoOutput(true);
            try (java.io.OutputStream von = s.getOutputStream()) { von.write(telo.getBytes(java.nio.charset.StandardCharsets.UTF_8)); }
            return s.getResponseCode() == 200 && "ano".equals(s.getHeaderField("X-Tablet-Spravca"));
        } catch (java.io.IOException e) { return false; }
        finally { if (s != null) s.disconnect(); }
    }

    private void otvorNastavenia(String ktore) {
        if (Spravca.vlastnik(this)) {  // po návrate sa tablet zamkne znova, a keď sa človek zabudne vrátiť, vráti sa sám
            stopLockTask();
            hodiny.postDelayed(spat, NASTAVENIA);
        }
        try { startActivity(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES.equals(ktore) ? new Intent(ktore, Uri.parse("package:" + getPackageName())) : new Intent(ktore)); } catch (ActivityNotFoundException e) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
    }

    /** Čo smie povedať stránka obalu. Volá len naša adresa alebo úvodná stránka, inú obal neotvorí. Nič z toho nečíta údaje tabletu. */
    private final class Most {
        private final WebView okno = web;

        /** Odmietnutie môže prísť ešte pred onPageFinished. Staré okno nesmie zrušiť novú väzbu. */
        @JavascriptInterface public void koniecRelacie() {
            hodiny.post(() -> {
                if (stena || okno != web || !naDome() || ulozene.contains(PREDOSLA)) return;
                ziadane = lenOdomknut = chcePolohu = false;
                ulozene.edit().remove(ZIADOST).apply();
                if (biometria != null) biometria.zrus();
                zahodKluce();
                obalSaZmenil();
            });
        }

        /** `tma`: je noc. `clovek`: niekto je pri obrazovke, stačí ju rozsvietiť mierne. */
        @JavascriptInterface public void noc(boolean tma, boolean clovek) { hodiny.post(() -> { noc = tma; zobudena = clovek; jas(); }); }

        private boolean mozeAdresu() {
            return !stena || !ulozene.contains(ADRESA) || ulozene.getBoolean("prvaAdresa", false);
        }

        @JavascriptInterface public void spojene() {
            hodiny.post(() -> {
                if (stena && okno == web && naDome() && mozeAdresu()) ulozene.edit().remove("prvaAdresa").apply();
            });
        }

        @JavascriptInterface public String stav() throws JSONException {
            return new JSONObject().put("id", Aktualizacia.id(Obrazovka.this)).put("android", Build.VERSION.RELEASE).put("cislo", Aktualizacia.cislo(Obrazovka.this)).put("aktualizacie", Aktualizacia.ako(Obrazovka.this))
                .put("vysledok", Aktualizacia.vysledok(Obrazovka.this)).put("vyhradeny", Spravca.vlastnik(Obrazovka.this)).put("bateria", bateria()).put("adresa", ulozene.getString(ADRESA, "")).put("kamera", Kamera.je(Obrazovka.this))
                .put("pohyb", ulozene.getBoolean(POHYB, false) && Kamera.smie(Obrazovka.this)).put("domovska", domovska())
                .put("mozeAdresu", mozeAdresu()).put("telefon", !stena).put("ziadane", ziadane).put("odomknutTu", ziadane && lenOdomknut).put("chrome", maChrome()).put("pozadie", Sluzba.zapnuta(Obrazovka.this)).put("poloha", Meranie.stav(Obrazovka.this)).put("setri", !Sluzba.bezSetrenia(Obrazovka.this))
                .put("kanalPozadia", true).put("pytanaPoloha", ulozene.contains(Meranie.presna(Obrazovka.this) ? VZDY : PRESNA))
                .put("oznamy", Spravy.ukaze(Obrazovka.this)).toString();
        }

        @JavascriptInterface public void pohyb(boolean ano) {
            hodiny.post(() -> {
                if (ano && !Kamera.smie(Obrazovka.this)) { requestPermissions(new String[] {Manifest.permission.CAMERA}, ZIADOST_POHYB); return; }
                ulozene.edit().putBoolean(POHYB, ano).apply();
                if (ano) pohyb.spusti(); else pohyb.zastav();
                obalSaZmenil();
            });
        }

        /** Beh na pozadí zapína človek v aplikácii a kľúč na hlásenie mu vydal dom. Prázdny ho vypne. */
        @JavascriptInterface public void pozadie(String kluc) {
            String k = kluc != null && KLUC.matcher(kluc).matches() ? kluc : null;
            hodiny.post(() -> { if (!nasa || !prijate()) return; Sluzba.nastav(Obrazovka.this, k); if (k != null) povolPozadie(false); obalSaZmenil(); });
        }

        /** Človek práve zapol správy z domu. Či naozaj chodia, vie server, telefón sa len hneď spojí a vypýta si oznámenia. */
        @JavascriptInterface public void spravy() { hodiny.post(() -> { if (!nasa) return; Sluzba.spravy(Obrazovka.this); povolPozadie(true); }); }

        /** Zdieľanie polohy potvrdil človek na stránke domu. `komu` sú mená tých, ktorí ju uvidia, prázdne ho v tomto telefóne ukončí. */
        @JavascriptInterface public void poloha(String komu) {
            String mena = komu == null ? "" : komu.replaceAll("[\\p{Cntrl}]", " ").trim();
            hodiny.post(() -> {
                if (!nasa || !prijate()) return;
                chcePolohu = !mena.isEmpty();
                Meranie.nastav(Obrazovka.this, chcePolohu ? mena.substring(0, Math.min(200, mena.length())) : null);
                obalSaZmenil();
                hodiny.postDelayed(naPolohu, 700);  // okno oznámení alebo batérie sa práve môže otvárať
            });
        }

        /** Dá sa v tomto telefóne odomykať odtlačkom alebo tvárou a má už na to kľúč? PIN kód telefónu sa neráta. */
        @JavascriptInterface public String biometria() throws JSONException {
            boolean da = biometria != null && !ulozene.contains(PREDOSLA) && Biometria.da(Obrazovka.this);
            return new JSONObject().put("da", da).put("kluc", da && Biometria.maKluc()).put("tvar", da && Biometria.tvar(Obrazovka.this)).toString();
        }

        /** Vypýta si odtlačok alebo tvár a podpíše výzvu domu. `novy` vyrobí nový kľúč. Výsledok príde udalosťou app-podpis. */
        @JavascriptInterface public void podpis(String vyzva, boolean novy) {
            hodiny.post(() -> {
                if (!naDome()) return;
                if (biometria == null || !prijate() || !viditelna || vyzva == null || !KLUC.matcher(vyzva).matches()) podpisane(Biometria.nie(vyzva, "zrusene"));
                else biometria.podpis(ulozene.getString(ADRESA, ""), vyzva, novy, Obrazovka.this::podpisane);
            });
        }

        /** Dom kľúč neuznal alebo ho človek odvolal. */
        @JavascriptInterface public void zabudniKluc() { hodiny.post(() -> { if (biometria == null || !naDome() || !prijate()) return; biometria.zahod(); obalSaZmenil(); }); }

        /** Človek ťukol na Prihlásiť sa. Otvorí prehliadač, v ktorom už prihlásený je. */
        @JavascriptInterface public void prihlas() { hodiny.post(Obrazovka.this::prihlasCezPrehliadac); }

        /** Portál má nové vydanie obalu a pri obrazovke nikto nie je. */
        @JavascriptInterface public void aktualizuj() { hodiny.post(Obrazovka.this::naplanujAktualizaciu); }

        /** Prečíta prednou kamerou QR kód z telefónu správcu. */
        @JavascriptInterface public void skenuj() { hodiny.post(Obrazovka.this::citajKod); }

        @JavascriptInterface public long uplynulo() { return SystemClock.elapsedRealtime(); }
        @JavascriptInterface public boolean snima() { return stena && pohyb != null && pohyb.snima(); }

        // Odpoveď číta priamo obal. Stránka nemôže potvrdiť správcu ani použiť staré odomknutie.
        @JavascriptInterface public void spravca(String co, String osoba, String pin, String csrf) {
            hodiny.post(() -> {
                if (!stena || okno != web || !viditelna || !naDome() || !naStene()) return;
                String ciel = "domov".equals(co) ? Settings.ACTION_HOME_SETTINGS :
                    "aktualizacie".equals(co) ? Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES : Settings.ACTION_SETTINGS;
                String dom = "https://" + ulozene.getString(ADRESA, "");
                String cookie = CookieManager.getInstance().getCookie(dom + "/");
                String telo = new Uri.Builder().appendQueryParameter("osoba", osoba).appendQueryParameter("pin", pin)
                    .appendQueryParameter("csrf", csrf).appendQueryParameter("nastavenia", "1").build().getEncodedQuery();
                long zaciatok = SystemClock.elapsedRealtime();
                new Thread(() -> {
                    boolean smie = overSpravcu(dom, cookie, telo);
                    hodiny.post(() -> {
                        if (okno != web || !viditelna || !naDome() || !naStene()) return;
                        if (smie && SystemClock.elapsedRealtime() - zaciatok < 10000) otvorNastavenia(ciel);
                        else Toast.makeText(Obrazovka.this, "Správcu sa nepodarilo overiť. Skontrolujte PIN a spojenie.", Toast.LENGTH_LONG).show();
                    });
                }).start();
            });
        }

        @JavascriptInterface public void nastavenia(String co) {
            // Tablet bez spojenia s domom správcu overiť nevie. Na úvodnej obrazovke preto ostáva cesta k Wi-Fi ako vo vydaní 8, po návrate sa zamkne.
            if (stena) { if ("wifi".equals(co)) hodiny.post(() -> { if (okno == web && naUvode()) otvorNastavenia(Settings.ACTION_WIFI_SETTINGS); }); return; }
            hodiny.post(() -> { if ("domov".equals(co)) otvorNastavenia(Settings.ACTION_HOME_SETTINGS); else if ("wifi".equals(co)) otvorNastavenia(Settings.ACTION_WIFI_SETTINGS);
                else if ("aktualizacie".equals(co)) otvorNastavenia(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES); else if ("kanalPozadia".equals(co)) kanalPozadia();
                else if ("bateria".equals(co)) bezSetrenia(true); else if ("poloha".equals(co)) otvorVolbu(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
                else if ("oznamenia".equals(co)) povolPozadie(true); else otvorNastavenia(Settings.ACTION_SETTINGS); });
        }

        /** Adresa domu z úvodnej stránky. Prázdna sa vráti na úvod. Vráti false, keď to nie je adresa.
         *  Stránka domu ju zmeniť nesmie: odviedla by zariadenie na iný server a kľúč z pozvánky by prestal platiť bez toho, aby o tom človek vedel. */
        @JavascriptInterface public boolean adresa(String a) {
            String cista = a == null ? "" : a.trim().toLowerCase(java.util.Locale.ROOT).replaceFirst("^https://", "").replaceFirst("/.*$", "");
            if (!cista.isEmpty() && !PLATNA.matcher(cista).matches()) return false;
            hodiny.post(() -> { if (okno == web && naUvode() && mozeAdresu()) zmenDom(cista.isEmpty() ? null : cista, null, null); });
            return true;
        }
    }
}
