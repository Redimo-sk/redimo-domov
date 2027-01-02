package sk.redimo.domov;

import android.annotation.TargetApi;
import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.hardware.biometrics.BiometricManager;
import android.hardware.biometrics.BiometricPrompt;
import android.os.Build;
import android.os.CancellationSignal;
import android.provider.Settings;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyPermanentlyInvalidatedException;
import android.security.keystore.KeyProperties;
import java.io.IOException;
import java.security.GeneralSecurityException;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.PrivateKey;
import java.security.ProviderException;
import java.security.Signature;
import java.security.UnrecoverableKeyException;
import java.security.spec.ECGenParameterSpec;
import java.util.function.Consumer;
import org.json.JSONException;
import org.json.JSONObject;

/** Odomknutie aplikácie odtlačkom alebo tvárou. Kľúč je v bezpečnom úložisku telefónu a každý podpis si vypýta nové overenie triedy BIOMETRIC_STRONG.
 *  PIN, vzor ani heslo telefónu ho nepoužije, stráži to samotné úložisko, nie okno s otázkou. Nový odtlačok v telefóne kľúč zničí.
 *  Pred Androidom 11 sa taký kľúč vyrobiť nedá, tam ostáva heslo. Triedu preto volá len ten, kto si verziu overil. */
@TargetApi(Build.VERSION_CODES.R)
final class Biometria {
    private static final String SKLAD = "AndroidKeyStore", MENO = "odomknutie", POSLEDNY = "odomykaci_kluc";
    private static final int SILNA = BiometricManager.Authenticators.BIOMETRIC_STRONG;

    private final Activity okno;
    private final SharedPreferences ulozene;
    private CancellationSignal otazka;
    private String predosly;  // id kľúča, ktorý mal nahradiť ten práve vyrobený

    Biometria(Activity okno, SharedPreferences ulozene) { this.okno = okno; this.ulozene = ulozene; }

    static boolean da(Context c) { return c.getSystemService(BiometricManager.class).canAuthenticate(SILNA) == BiometricManager.BIOMETRIC_SUCCESS; }

    /** Android nepovie, či je silná tvár alebo odtlačok. Isté je to len v telefóne, ktorý snímač odtlačkov nemá. Inde by sľub o tvári nemusel platiť (Samsung). */
    static boolean tvar(Context c) {
        PackageManager p = c.getPackageManager();
        return p.hasSystemFeature(PackageManager.FEATURE_FACE) && !p.hasSystemFeature(PackageManager.FEATURE_FINGERPRINT);
    }

    static boolean maKluc() {
        try { return sklad().containsAlias(MENO); } catch (GeneralSecurityException | IOException e) { return false; }
    }

    static void zabudni() {
        try { sklad().deleteEntry(MENO); } catch (GeneralSecurityException | IOException e) { /* kľúč bez záznamu v dome aj tak nič neodomkne */ }
    }

    /** Dom kľúč neuložil alebo už neplatí. Po neuloženom si telefón ďalej pamätá ten predošlý, lebo v dome stále je a nabudúce treba zrušiť jeho. */
    void zahod() {
        zabudni();
        if (predosly != null) ulozene.edit().putString(POSLEDNY, predosly).apply();
        predosly = null;
    }

    private static KeyStore sklad() throws GeneralSecurityException, IOException {
        KeyStore s = KeyStore.getInstance(SKLAD);
        s.load(null);
        return s;
    }

    private static void vyrob() throws GeneralSecurityException {
        KeyPairGenerator g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, SKLAD);
        g.initialize(new KeyGenParameterSpec.Builder(MENO, KeyProperties.PURPOSE_SIGN).setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1")).setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(true).setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG).setInvalidatedByBiometricEnrollment(true).build());
        g.generateKeyPair();
    }

    /** Podpíše výzvu domu. `novy` = najprv vyrobí nový kľúč a pridá k odpovedi, čo dom potrebuje na jeho uloženie. Odpoveď príde vždy práve jedna a nesie tú istú výzvu. */
    void podpis(String adresa, String vyzva, boolean novy, Consumer<JSONObject> hotovo) {
        zrus();
        predosly = null;
        Signature podpis;
        try {
            if (novy) vyrob();
            PrivateKey kluc = (PrivateKey) sklad().getKey(MENO, null);
            if (kluc == null) { hotovo.accept(nie(vyzva, "zmena")); return; }
            podpis = Signature.getInstance("SHA256withECDSA");
            podpis.initSign(kluc);
        } catch (KeyPermanentlyInvalidatedException | UnrecoverableKeyException e) {
            zabudni();
            hotovo.accept(nie(vyzva, "zmena"));
            return;
        } catch (GeneralSecurityException | IOException | ProviderException e) {
            hotovo.accept(nie(vyzva, "zrusene"));
            return;
        }
        CancellationSignal moja = otazka = new CancellationSignal();
        new BiometricPrompt.Builder(okno).setTitle(novy ? "Zapnúť odomykanie" : "Odomknúť Redimo Domov").setAllowedAuthenticators(SILNA)
            .setNegativeButton("Použiť heslo", okno.getMainExecutor(), (d, k) -> hotovo.accept(nie(vyzva, "heslo"))).build()
            .authenticate(new BiometricPrompt.CryptoObject(podpis), moja, okno.getMainExecutor(), new BiometricPrompt.AuthenticationCallback() {
                @Override public void onAuthenticationError(int chyba, CharSequence text) { hotovo.accept(nie(vyzva, Odomknutie.preco(chyba))); }
                @Override public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult v) { hotovo.accept(podpisane(v.getCryptoObject().getSignature(), adresa, vyzva, novy)); }
            });
    }

    /** Obrazovka odišla alebo prišla nová otázka. Čakajúcej stránke príde odpoveď ako po zrušení. */
    void zrus() {
        if (otazka != null) otazka.cancel();
        otazka = null;
    }

    private JSONObject podpisane(Signature podpis, String adresa, String vyzva, boolean novy) {
        try {
            podpis.update(Odomknutie.sprava(adresa, vyzva));
            byte[] spki = sklad().getCertificate(MENO).getPublicKey().getEncoded();
            String id = Odomknutie.id(spki);
            JSONObject o = new JSONObject().put("vyzva", vyzva).put("id", id).put("podpis", Odomknutie.b64(podpis.sign()));
            if (!novy) return o;
            String stary = ulozene.getString(POSLEDNY, "");
            o.put("verejny", Odomknutie.b64(spki)).put("nazov", nazov()).put("stary", stary);
            predosly = stary;
            ulozene.edit().putString(POSLEDNY, id).apply();  // dom podľa neho nabudúce zruší kľúč, ktorý tento telefón nahradil
            return o;
        } catch (GeneralSecurityException | IOException | JSONException | ProviderException e) { return nie(vyzva, "zrusene"); }
    }

    /** Meno, ktoré dal telefónu človek, inak model. Podľa neho ho nájde v zozname na stránke Účet. */
    private String nazov() {
        String meno = Settings.Global.getString(okno.getContentResolver(), Settings.Global.DEVICE_NAME);
        return meno == null || meno.trim().isEmpty() ? Build.MODEL : meno;
    }

    static JSONObject nie(String vyzva, String preco) {
        try { return new JSONObject().put("vyzva", vyzva).put("preco", preco); } catch (JSONException e) { return new JSONObject(); }
    }
}
