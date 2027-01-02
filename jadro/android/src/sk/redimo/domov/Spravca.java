package sk.redimo.domov;

import android.Manifest;
import android.app.admin.DeviceAdminReceiver;
import android.app.admin.DevicePolicyManager;
import android.app.admin.SystemUpdatePolicy;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.PersistableBundle;
import android.os.UserManager;
import android.provider.Settings;

/** Tablet vyhradený tejto aplikácii. Pripraví sa raz: pri prvom zapnutí tabletu QR kódom z portálu, alebo príkazom „dpm set-device-owner“.
 *  Potom je obrazovka domu jediná aplikácia, spustí sa sama a aplikácia aj Android sa aktualizujú bez otázok. */
public final class Spravca extends DeviceAdminReceiver {
    static boolean vlastnik(Context c) {
        DevicePolicyManager p = c.getSystemService(DevicePolicyManager.class);
        return p != null && p.isDeviceOwnerApp(c.getPackageName());
    }

    @Override
    public void onProfileProvisioningComplete(Context c, Intent i) {
        prevezmi(c, i);
        c.startActivity(new Intent(c, Obrazovka.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }

    /** V kóde na prípravu je aj adresa domu, aby ju nikto nemusel písať. Prístup k domu z nej nevznikne, tablet pridá až správca. */
    @SuppressWarnings("deprecation")
    static void prevezmi(Context c, Intent i) {
        PersistableBundle b = i.getParcelableExtra(DevicePolicyManager.EXTRA_PROVISIONING_ADMIN_EXTRAS_BUNDLE);
        String adresa = b == null ? null : b.getString(Obrazovka.ADRESA);
        SharedPreferences ulozene = c.getSharedPreferences(Obrazovka.ULOZENE, Context.MODE_PRIVATE);
        if (adresa != null && adresa.matches(Kod.ADRESA) && !ulozene.contains(Obrazovka.ADRESA)) ulozene.edit().putString(Obrazovka.ADRESA, adresa).putBoolean("prvaAdresa", true).apply();
        nastav(c);
    }

    static void nastav(Context c) {
        if (!vlastnik(c)) return;
        DevicePolicyManager p = c.getSystemService(DevicePolicyManager.class);
        ComponentName ja = new ComponentName(c, Spravca.class);
        IntentFilter domov = new IntentFilter(Intent.ACTION_MAIN);
        domov.addCategory(Intent.CATEGORY_HOME);
        domov.addCategory(Intent.CATEGORY_DEFAULT);
        p.setLockTaskPackages(ja, new String[] {c.getPackageName()});
        p.clearPackagePersistentPreferredActivities(ja, c.getPackageName());  // inak by po každom štarte pribudol ďalší rovnaký záznam
        p.addPersistentPreferredActivity(ja, domov, new ComponentName(c, Obrazovka.class));
        // Otázku Androidu by na stene nemal kto potvrdiť. Mikrofón sa aj tak zapne len po ťuknutí v rozhovore s asistentkou. Kameru povoľuje naďalej človek.
        p.setPermissionGrantState(ja, c.getPackageName(), Manifest.permission.RECORD_AUDIO, DevicePolicyManager.PERMISSION_GRANT_STATE_GRANTED);
        p.setKeyguardDisabled(ja, true);
        if (Build.VERSION.SDK_INT >= 28) p.addUserRestriction(ja, UserManager.DISALLOW_SYSTEM_ERROR_DIALOGS);  // zaseknutú aplikáciu systém zavrie sám, okno s otázkou by na stene ostalo visieť
        p.setGlobalSetting(ja, Settings.Global.STAY_ON_WHILE_PLUGGED_IN, "7");  // sieť, USB aj bezdrôtové nabíjanie
        p.setSystemUpdatePolicy(ja, SystemUpdatePolicy.createWindowedInstallPolicy(120, 300));  // Android sa aktualizuje medzi druhou a piatou ráno
    }
}
