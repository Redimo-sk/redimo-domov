package sk.redimo.domov;

import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.security.ProviderException;
import java.util.Base64;
import javax.crypto.AEADBadTagException;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Kľúč, ktorým sa telefón hlási domu, leží v nastaveniach aplikácie len zašifrovaný. Čím je zašifrovaný, to bezpečné úložisko Androidu nevydá nikomu. */
final class Sejf {
    private static final String SKLAD = "AndroidKeyStore", MENO = "sluzba", SIFRA = "AES/GCM/NoPadding";
    private static final int IV = 12;

    private Sejf() { }

    private static SecretKey kluc() throws GeneralSecurityException, IOException {
        KeyStore s = KeyStore.getInstance(SKLAD);
        s.load(null);
        SecretKey k = (SecretKey) s.getKey(MENO, null);
        if (k != null) return k;
        KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, SKLAD);
        g.init(new KeyGenParameterSpec.Builder(MENO, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return g.generateKey();
    }

    /** Čo sa smie uložiť, null = bezpečné úložisko teraz nejde a neuloží sa nič. */
    static String zamkni(String text) {
        try {
            Cipher c = Cipher.getInstance(SIFRA);
            c.init(Cipher.ENCRYPT_MODE, kluc());
            byte[] iv = c.getIV(), telo = c.doFinal(text.getBytes(StandardCharsets.UTF_8)), spolu = new byte[IV + telo.length];
            System.arraycopy(iv, 0, spolu, 0, IV);
            System.arraycopy(telo, 0, spolu, IV, telo.length);
            return Base64.getEncoder().encodeToString(spolu);
        } catch (GeneralSecurityException | IOException | ProviderException e) { return null; }
    }

    /** Kľúč od domu má vždy 43 znakov, zašifrovaný je dlhší. Takto ho uložila skúšobná zostava spred šifrovania, Sluzba ho pri prvom použití zašifruje. */
    static boolean otvoreny(String ulozene) { return ulozene.length() == 43; }

    /** Pôvodný text, null = prečítať sa už nedá nikdy. Keď úložisko len práve neodpovedá, vyhodí IOException a skúsi sa to neskôr. */
    static String odomkni(String ulozene) throws IOException {
        if (otvoreny(ulozene)) return ulozene;
        try {
            byte[] b = Base64.getDecoder().decode(ulozene);
            Cipher c = Cipher.getInstance(SIFRA);
            c.init(Cipher.DECRYPT_MODE, kluc(), new GCMParameterSpec(128, b, 0, IV));
            return new String(c.doFinal(b, IV, b.length - IV), StandardCharsets.UTF_8);
        } catch (AEADBadTagException | IllegalArgumentException e) { return null;
        } catch (GeneralSecurityException | ProviderException e) { throw new IOException(e); }
    }
}
