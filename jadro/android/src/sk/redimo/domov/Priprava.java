package sk.redimo.domov;

import android.app.Activity;
import android.app.admin.DevicePolicyManager;
import android.content.Intent;
import android.os.Bundle;
import android.os.PersistableBundle;

/** Dve otázky sprievodcu prvým zapnutím Androidu (od verzie 10): ako sa má tablet spravovať a či je všetko nastavené. Obrazovku neukazuje. */
public final class Priprava extends Activity {
    @Override
    protected void onCreate(Bundle stav) {
        super.onCreate(stav);
        Intent odpoved = new Intent();
        if ("android.app.action.GET_PROVISIONING_MODE".equals(getIntent().getAction())) {
            PersistableBundle dom = getIntent().getParcelableExtra(DevicePolicyManager.EXTRA_PROVISIONING_ADMIN_EXTRAS_BUNDLE);
            odpoved.putExtra("android.app.extra.PROVISIONING_MODE", 1);  // celé zariadenie patrí jednej aplikácii
            odpoved.putExtra(DevicePolicyManager.EXTRA_PROVISIONING_ADMIN_EXTRAS_BUNDLE, dom);  // adresu domu vráti sprievodca v druhej otázke
        } else Spravca.prevezmi(this, getIntent());
        setResult(RESULT_OK, odpoved);
        finish();
    }
}
