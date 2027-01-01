package org.castrel.caside;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.Settings;
import org.castrel.CastrelBridge;

/** Sends "open" and the shared folder of the phone when CASIDE may use it, or "shut". */
public final class Storage extends CastrelBridge {
    private static final int ASK = 41;
    private String told = "";

    @Override
    public void call(String name, String data) {
        if (allowed()) { tell(); return; }
        if (Build.VERSION.SDK_INT < 30) {
            activity().requestPermissions(
                new String[] {Manifest.permission.WRITE_EXTERNAL_STORAGE}, ASK);
            return;
        }
        try {
            activity().startActivity(new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                Uri.parse("package:" + activity().getPackageName())));
        } catch (ActivityNotFoundException missing) {
            try {
                activity().startActivity(new Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION));
            } catch (ActivityNotFoundException none) {
                send("none");
            }
        }
    }

    @Override
    public void onResume() { tell(); }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        if (request == ASK) tell();
    }

    private boolean allowed() {
        if (Build.VERSION.SDK_INT >= 30) return Environment.isExternalStorageManager();
        return activity().checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
            == PackageManager.PERMISSION_GRANTED;
    }

    private void tell() {
        String now = allowed() ? "open " + Environment.getExternalStorageDirectory() : "shut";
        if (!now.equals(told)) send(now);
        told = now;
    }
}
