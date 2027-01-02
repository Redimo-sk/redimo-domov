package sk.redimo.domov;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;

/** Po zapnutí a po aktualizácii otvorí obrazovku na stene. V telefóne nič samo nevyskočí, len sa obnoví beh na pozadí. */
public final class Start extends BroadcastReceiver {
    /** Tu si to pamätali vydania, v ktorých aktualizáciu robil hlavný proces. */
    private static final String BOLA_NA_OCIACH = "bola_na_ociach";

    @Override
    public void onReceive(Context c, Intent i) {
        String co = i.getAction();
        boolean vymena = Intent.ACTION_MY_PACKAGE_REPLACED.equals(co);
        if (!vymena && !Intent.ACTION_BOOT_COMPLETED.equals(co)) return;
        Sluzba.spusti(c);
        Spravca.nastav(c);
        SharedPreferences ulozene = c.getSharedPreferences(Obrazovka.ULOZENE, Context.MODE_PRIVATE);
        boolean otvor = Spravca.vlastnik(c) || vymena && (Aktualizacia.bolaNaOciach(c) || ulozene.getBoolean(BOLA_NA_OCIACH, false));
        ulozene.edit().remove(BOLA_NA_OCIACH).apply();
        if (otvor) try {
            c.startActivity(new Intent(c, Obrazovka.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException e) {
            // Android štart z pozadia nedovolil. Domovskú aplikáciu spustí sám, inak ju otvorí človek.
        }
        if (!Sluzba.zapnuta(c)) Udrzba.nabehol(c);  // bez služby môže proces hneď zaspať a pokusy po páde by zbytočne bežali ďalej
    }
}
