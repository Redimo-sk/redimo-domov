package sk.redimo.domov;

import android.content.Context;
import android.media.Image;
import android.os.SystemClock;

/** Prebudenie pri priblížení: dvakrát za sekundu sa z malého šedého obrazu spočíta rozdiel oproti predošlému. */
final class Pohyb extends Kamera {
    private static final long POKOJ_MS = 3000;
    private final Runnable niekto;
    private Rozdiel rozdiel = new Rozdiel();
    private long ohlasene;

    Pohyb(Context c, Runnable niekto) { super(c, 160, 120, 450, null); this.niekto = niekto; }

    @Override void zaciatok() { rozdiel = new Rozdiel(); }

    @Override void obraz(Image.Plane y, int sirka, int vyska) {
        long ted = SystemClock.elapsedRealtime();
        if (!rozdiel.pohyb(y.getBuffer(), sirka, vyska, y.getRowStride(), y.getPixelStride()) || ted - ohlasene < POKOJ_MS) return;
        ohlasene = ted;
        niekto.run();
    }
}
