package sk.redimo.domov;

import android.content.Context;
import android.media.Image;
import android.view.Surface;
import java.util.function.Consumer;

/** Hľadá v obraze prednej kamery QR kód z telefónu správcu. Prvý platný odkaz odovzdá a skončí.
 *  Na jeden bodík kódu treba aspoň štyri body obrazu, preto berie väčšie rozlíšenie než pohyb. Z menšieho by ho prečítala len celkom zblízka. */
final class Citacka extends Kamera {
    static final int SIRKA = 1280, VYSKA = 720;
    private final Consumer<String> odkaz;
    private final Runnable iny;
    private boolean hotovo;

    /** `iny` sa zavolá, keď kód prečítala, ale nie je to odkaz na pridanie tabletu ani pozvánka. */
    Citacka(Context c, Surface nahlad, Consumer<String> odkaz, Runnable iny) { super(c, SIRKA, VYSKA, 180, nahlad); this.odkaz = odkaz; this.iny = iny; }

    @Override void obraz(Image.Plane y, int sirka, int vyska) {
        String t = hotovo ? null : Kod.text(y.getBuffer(), sirka, vyska, y.getRowStride());
        if (t == null) return;
        if (Kod.domov(t) == null && Kod.pozvanka(t) == null) { iny.run(); return; }
        hotovo = true;
        odkaz.accept(t);
    }
}
