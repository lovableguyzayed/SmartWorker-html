package com.smartworker.bridge;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * An alarm of our own, or one of the moments after which Android has forgotten
 * it: a restart, an update of the app, a changed clock or time zone.
 */
public class ReminderReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        final Context ctx = context.getApplicationContext();
        final PendingResult hold = goAsync();
        new Thread(() -> {
            try {
                Reminders.due(ctx);
            } finally {
                hold.finish();
            }
        }).start();
    }
}
