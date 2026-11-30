package io.typingbridge.mobile;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public final class UpdateCleanup extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(intent.getAction())) {
            ReleaseUpdater.clearUpdateCache(context, null);
        }
    }
}
