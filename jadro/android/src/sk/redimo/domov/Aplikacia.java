package sk.redimo.domov;

import android.app.ActivityManager;
import android.app.Application;
import android.os.Build;
import android.os.Process;

/** Prvý kód každého procesu. V hlavnom naplánuje opravu skôr, než môže čokoľvek spadnúť. V procese údržby nerobí nič, lebo pád tu by zastavil aj ju. */
public final class Aplikacia extends Application {
    @Override
    public void onCreate() {
        super.onCreate();
        if (getApplicationInfo().processName.equals(proces())) Udrzba.nabeh(this);
    }

    private String proces() {
        if (Build.VERSION.SDK_INT >= 28) return getProcessName();
        for (ActivityManager.RunningAppProcessInfo p : Udrzba.procesy(this)) if (p.pid == Process.myPid()) return p.processName;
        return null;
    }
}
