package sk.redimo.domov;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.os.Process;

/** Spustí aplikáciu odznova. Úložisko WebView sa dá zvoliť len pred jeho prvým použitím, preto pri zmene domácnosti musí starý proces skončiť. Beží vo vlastnom procese, aby ho prežila. */
public final class Znova extends Activity {
    private static final String STARY = "stary";

    static void spusti(Activity a) {
        a.startActivity(new Intent(a, Znova.class).putExtra(STARY, Process.myPid()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
    }

    @Override
    protected void onCreate(Bundle stav) {
        super.onCreate(stav);
        int stary = getIntent().getIntExtra(STARY, 0);
        if (stary > 0) Process.killProcess(stary);
        startActivity(new Intent(this, Obrazovka.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
        Runtime.getRuntime().exit(0);
    }
}
