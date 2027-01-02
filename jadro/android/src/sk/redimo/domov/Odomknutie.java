package sk.redimo.domov;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.Base64;

/** Čo telefón podpisuje pri odomknutí a pod akým menom jeho kľúč pozná dom. Rovnako to ráta server. Bez Androidu, aby sa to dalo preskúšať. */
final class Odomknutie {
    private static final String UCEL = "redimo-domov/odomknutie/v1";
    private static final int PRIVELA_POKUSOV = 7, PRIVELA_POKUSOV_TRVALO = 9;  // BiometricPrompt.BIOMETRIC_ERROR_LOCKOUT a BIOMETRIC_ERROR_LOCKOUT_PERMANENT

    private Odomknutie() { }

    /** Adresu dopĺňa obal sám podľa domu, ku ktorému patrí. Stránka dodá len výzvu, iný text si podpísať nedá. */
    static byte[] sprava(String adresa, String vyzva) { return (UCEL + "\nhttps://" + adresa + "\n" + vyzva).getBytes(StandardCharsets.UTF_8); }

    /** Bodka v mene hovorí, že sa týmto kľúčom dá len odomknúť. */
    static String id(byte[] spki) throws GeneralSecurityException { return "o." + b64(MessageDigest.getInstance("SHA-256").digest(spki)); }

    static String b64(byte[] data) { return Base64.getUrlEncoder().withoutPadding().encodeToString(data); }

    /** Prečo podpis nevznikol, slovom pre stránku. Zrušené okno a chyba snímača sú pre človeka to isté: skúsi to znova alebo použije heslo. */
    static String preco(int chyba) { return chyba == PRIVELA_POKUSOV || chyba == PRIVELA_POKUSOV_TRVALO ? "zamknute" : "zrusene"; }
}
