package com.smartworker.bridge;

import android.app.AlarmManager;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.os.Build;
import android.service.notification.StatusBarNotification;
import android.webkit.CookieManager;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.DateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.HashSet;
import java.util.Iterator;
import java.util.Set;

/**
 * The plan of reminders, kept on the phone, and the alarms that show it.
 *
 * What to say and when is decided by the server (reminders.py) and handed over
 * by the page as a list for the next seven days. This keeps the list, sets one
 * alarm for the next thing in it, and shows what has come due. So it works
 * with the app closed, with no internet and while the server sleeps.
 *
 * When an alarm goes off it first asks the server again, for a few seconds: if
 * the munshi has marked everybody meanwhile, nobody is told that he has not.
 * With no answer the kept list is used, and the message says from when it is.
 *
 * Never logged: anything from the plan, or the session cookie.
 */
final class Reminders {
    private static final String KEPT = "reminders";
    private static final int NOTE = 71;
    private static final int NET_JOB = 71;
    private static final long MINUTE = 60_000L;
    private static final int QUIET_FROM = 21;
    private static final int QUIET_TO = 8;

    /** Set by the plugin: nobody has to be told of what is in front of him. */
    static volatile boolean inFront = false;

    private Reminders() { }

    private static SharedPreferences kept(Context ctx) {
        return ctx.getSharedPreferences(KEPT, Context.MODE_PRIVATE);
    }

    private static JSONObject read(Context ctx, String key) {
        try {
            String text = kept(ctx).getString(key, null);
            return text == null ? null : new JSONObject(text);
        } catch (JSONException e) {
            return null;
        }
    }

    // ── From the page ──────────────────────────────────────────────────────

    static synchronized void plan(Context ctx, JSONObject plan, String origin, String address) {
        JSONObject before = read(ctx, "plan");
        if (before != null && !before.optString("user").equals(plan.optString("user"))) {
            forget(ctx);        // somebody else has signed in
        }
        kept(ctx).edit().putString("plan", plan.toString())
                .putString("origin", origin).putString("address", address).apply();
        // The sign-in is written to the phone every half minute only. An app
        // closed before that would wake up signed out, and forget the plan.
        CookieManager.getInstance().flush();
        show(ctx, true, true);
    }

    static synchronized void waiting(Context ctx, JSONObject waiting) {
        SharedPreferences.Editor edit = kept(ctx).edit();
        JobScheduler jobs = (JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        if (waiting == null) {
            edit.remove("waiting").apply();
            jobs.cancel(NET_JOB);
        } else {
            edit.putString("waiting", waiting.toString()).apply();
            if (!online(ctx)) {
                // Goes off by itself when there is a network, app open or not.
                jobs.schedule(new JobInfo.Builder(NET_JOB, new ComponentName(ctx, ReminderJob.class))
                        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPersisted(true).build());
            }
        }
        show(ctx, true, false);
    }

    /** Signed out, or turned off: no message, no alarm, nothing kept. */
    static synchronized void forget(Context ctx) {
        notes(ctx).cancelAll();
        noAlarm(ctx);
        ((JobScheduler) ctx.getSystemService(Context.JOB_SCHEDULER_SERVICE)).cancel(NET_JOB);
        kept(ctx).edit().clear().commit();
    }

    static boolean allowed(Context ctx) {
        return NotificationManagerCompat.from(ctx).areNotificationsEnabled();
    }

    // ── From the phone: an alarm, a restart, an update, a changed clock ────

    /** Not on the main thread: it asks the server. */
    static void due(Context ctx) {
        if (read(ctx, "plan") == null) {
            return;
        }
        // Whatever happens to the question, the kept list is shown: Android
        // stops a receiver that takes longer than ten seconds.
        final boolean[] fresh = {false};
        Thread question = new Thread(() -> fresh[0] = askAgain(ctx));
        question.start();
        try {
            question.join(7000);
        } catch (InterruptedException e) { /* shown from the kept list */ }
        synchronized (Reminders.class) {
            if (read(ctx, "plan") != null) {
                show(ctx, false, fresh[0]);
            }
        }
    }

    static synchronized void internetIsBack(Context ctx) {
        JSONObject waiting = read(ctx, "waiting");
        if (waiting == null || inFront || quiet(System.currentTimeMillis())) {
            return;             // sent already, being sent, or night: the ten o'clock one will say it
        }
        JSONObject item = new JSONObject();
        try {
            item.put("id", "on_phone:back").put("channel", "safety").put("title", waiting.optString("back"))
                    .put("body", waiting.optString("open")).put("url", waiting.optString("url", "/"));
        } catch (JSONException e) {
            return;
        }
        // Instead of the one that says they are waiting, not beside it.
        for (StatusBarNotification note : notes(ctx).getActiveNotifications()) {
            if (note.getTag() != null && note.getTag().startsWith("on_phone:")) {
                notes(ctx).cancel(note.getTag(), NOTE);
            }
        }
        put(ctx, item, null, true);
    }

    private static boolean askAgain(Context ctx) {
        SharedPreferences kept = kept(ctx);
        String origin = kept.getString("origin", "");
        HttpURLConnection line = null;
        try {
            String cookie = CookieManager.getInstance().getCookie(origin);
            if (cookie == null || !online(ctx)) {
                return false;
            }
            line = (HttpURLConnection) new URL(origin + kept.getString("address", "")).openConnection();
            line.setConnectTimeout(4000);
            line.setReadTimeout(5000);
            line.setInstanceFollowRedirects(false);
            line.setRequestProperty("Cookie", cookie);
            line.setRequestProperty("Accept", "application/json");
            int code = line.getResponseCode();
            JSONObject said = new JSONObject(text(code < 400 ? line.getInputStream() : line.getErrorStream()));
            if (said.optBoolean("signed_out")) {
                forget(ctx);
                return false;
            }
            JSONObject before = read(ctx, "plan");
            if (code != 200 || before == null || !said.optString("user").equals(before.optString("user"))) {
                return false;
            }
            kept.edit().putString("plan", said.toString()).apply();
            return true;
        } catch (Throwable e) {
            // No signal, the server is asleep, or the phone is just now
            // updating its WebView, where the sign-in is kept.
            return false;
        } finally {
            if (line != null) {
                line.disconnect();
            }
        }
    }

    private static String text(InputStream in) throws java.io.IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] part = new byte[8192];
        for (int n = in.read(part); n != -1; n = in.read(part)) {
            out.write(part, 0, n);
        }
        return out.toString("UTF-8");
    }

    // ── Showing ────────────────────────────────────────────────────────────

    /**
     * Shows what has come due, takes away what no longer holds, and sets the
     * alarm for what comes next.
     *
     * @param open the page is open: what is due is not thrown at somebody who
     *             has just opened the app, but waits a minute.
     */
    private static void show(Context ctx, boolean open, boolean fresh) {
        long now = System.currentTimeMillis();
        JSONObject plan = read(ctx, "plan");
        JSONArray items = items(ctx, plan, now);
        JSONObject shown = shown(ctx, now);
        Set<String> holds = new HashSet<>();
        long next = Long.MAX_VALUE;

        for (int i = 0; i < items.length(); i++) {
            JSONObject item = items.optJSONObject(i);
            String id = item.optString("id");
            long at = item.optLong("at");
            boolean soon = item.optBoolean("now");
            if (soon && quiet(now)) {
                at = morning(now);
            }
            if (at > now) {
                next = Math.min(next, at);
                continue;
            }
            if (item.optLong("until") <= now) {
                continue;
            }
            holds.add(id);
            if (shown.has(id)) {
                if (onScreen(ctx, id)) {
                    put(ctx, item, plan, false);      // the figures may have changed
                }
            } else if (item.optBoolean("fresh") && !fresh) {
                continue;                             // what it would say is not known
            } else if (open && !soon) {
                if (now - at < 60 * MINUTE) {
                    next = Math.min(next, now + MINUTE);
                }
            } else {
                put(ctx, item, plan, true);
                try {
                    shown.put(id, now);
                } catch (JSONException e) { /* a string and a number */ }
            }
        }

        for (StatusBarNotification note : notes(ctx).getActiveNotifications()) {
            String id = note.getTag();
            if (id != null && !holds.contains(id) && !id.startsWith("test")
                    && !(id.equals("on_phone:back") && read(ctx, "waiting") != null)) {
                notes(ctx).cancel(id, NOTE);          // done, or past
            }
        }
        kept(ctx).edit().putString("shown", shown.toString()).apply();

        noAlarm(ctx);
        if (next != Long.MAX_VALUE) {
            // Not an exact alarm: Android asks people for that separately. Two
            // instead. The first comes within ten minutes, but not from a phone
            // lying still for an hour; the second comes then too, up to an
            // hour late. Whichever is second finds everything shown.
            alarm(ctx).setWindow(AlarmManager.RTC_WAKEUP, next, 10 * MINUTE, alarmIntent(ctx, 0));
            alarm(ctx).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next, alarmIntent(ctx, 1));
        }
    }

    private static void noAlarm(Context ctx) {
        alarm(ctx).cancel(alarmIntent(ctx, 0));
        alarm(ctx).cancel(alarmIntent(ctx, 1));
    }

    /** The server's list, and the phone's own: entries still waiting here. */
    private static JSONArray items(Context ctx, JSONObject plan, long now) {
        JSONArray all = new JSONArray();
        JSONArray given = plan == null ? null : plan.optJSONArray("items");
        for (int i = 0; given != null && i < given.length(); i++) {
            all.put(given.optJSONObject(i));
        }
        JSONObject waiting = read(ctx, "waiting");
        JSONArray hours = waiting == null ? null : waiting.optJSONArray("hours");
        for (int day = 0; hours != null && day < 7; day++) {
            for (int h = 0; h < hours.length(); h++) {
                Calendar at = Calendar.getInstance();
                at.setTimeInMillis(now);
                at.add(Calendar.DATE, day);
                at.set(Calendar.HOUR_OF_DAY, hours.optInt(h));
                at.set(Calendar.MINUTE, 0);
                at.set(Calendar.SECOND, 0);
                at.set(Calendar.MILLISECOND, 0);
                try {
                    all.put(new JSONObject().put("id", "on_phone:" + at.getTimeInMillis() / MINUTE)
                            .put("channel", "safety").put("at", at.getTimeInMillis())
                            .put("until", at.getTimeInMillis() + 119 * MINUTE)
                            .put("title", waiting.optString("title")).put("body", waiting.optString("body"))
                            .put("url", waiting.optString("url", "/")));
                } catch (JSONException e) { /* strings and numbers */ }
            }
        }
        return all;
    }

    /** What has been shown once is not shown again. Two months are kept. */
    private static JSONObject shown(Context ctx, long now) {
        JSONObject shown = read(ctx, "shown");
        if (shown == null) {
            return new JSONObject();
        }
        for (Iterator<String> ids = shown.keys(); ids.hasNext(); ) {
            if (now - shown.optLong(ids.next()) > 60L * 24 * 60 * MINUTE) {
                ids.remove();
            }
        }
        return shown;
    }

    private static boolean onScreen(Context ctx, String id) {
        for (StatusBarNotification note : notes(ctx).getActiveNotifications()) {
            if (id.equals(note.getTag())) {
                return true;
            }
        }
        return false;
    }

    static void put(Context ctx, JSONObject item, JSONObject plan, boolean sound) {
        if (!allowed(ctx)) {
            return;
        }
        JSONObject words = plan != null ? plan : read(ctx, "plan");
        String id = item.optString("id");
        String channel = item.optString("channel", "work");
        channel(ctx, channel, words);

        String body = item.optString("body");
        long made = plan == null ? 0 : plan.optLong("made");
        if (made > 0 && System.currentTimeMillis() - made > 60 * MINUTE) {
            String when = DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT).format(new Date(made));
            body += "\n" + plan.optString("as_of", "%s").replace("%s", when);
        }

        Intent open = new Intent().setComponent(ctx.getPackageManager()
                .getLaunchIntentForPackage(ctx.getPackageName()).getComponent());
        // An action of its own for each, or Android hands every one of them
        // the address of the last.
        open.setAction("reminder:" + id).putExtra("reminder_url", item.optString("url", "/"));
        open.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent press = PendingIntent.getActivity(ctx, id.hashCode(), open,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        // No names and no sums on a locked phone.
        NotificationCompat.Builder locked = note(ctx, channel).setContentTitle("SmartWorker")
                .setContentText(words == null ? "" : words.optString("locked"));

        NotificationCompat.Builder note = note(ctx, channel)
                .setContentTitle(item.optString("title")).setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setContentIntent(press).setAutoCancel(true).setOnlyAlertOnce(true)
                .setVisibility(NotificationCompat.VISIBILITY_PRIVATE).setPublicVersion(locked.build())
                // Each in a group of its own. Android bundles four or more by
                // itself, and pressing the bundle opens Home and not the work.
                .setGroup("reminder:" + id);
        if (!sound) {
            note.setSilent(true);
        }
        try {
            notes(ctx).notify(id, NOTE, note.build());
        } catch (SecurityException e) { /* the permission was taken back this moment */ }
    }

    private static NotificationCompat.Builder note(Context ctx, String channel) {
        return new NotificationCompat.Builder(ctx, channel)
                .setSmallIcon(ctx.getResources().getIdentifier("ic_reminder", "drawable", ctx.getPackageName()))
                .setColor(0xFF0062CC).setCategory(NotificationCompat.CATEGORY_REMINDER)
                .setPriority(NotificationCompat.PRIORITY_DEFAULT);
    }

    /** One switch each in the phone's own settings, in the app's language. */
    private static void channel(Context ctx, String id, JSONObject words) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        JSONObject names = words == null ? null : words.optJSONObject("channels");
        String name = names == null ? id : names.optString(id, id);
        NotificationChannel channel = new NotificationChannel(id, name, NotificationManager.IMPORTANCE_DEFAULT);
        channel.setLockscreenVisibility(NotificationCompat.VISIBILITY_PRIVATE);
        notes(ctx).createNotificationChannel(channel);
    }

    // ── Small things ───────────────────────────────────────────────────────

    private static boolean quiet(long now) {
        Calendar at = Calendar.getInstance();
        at.setTimeInMillis(now);
        int hour = at.get(Calendar.HOUR_OF_DAY);
        return hour >= QUIET_FROM || hour < QUIET_TO;
    }

    private static long morning(long now) {
        Calendar at = Calendar.getInstance();
        at.setTimeInMillis(now);
        if (at.get(Calendar.HOUR_OF_DAY) >= QUIET_TO) {
            at.add(Calendar.DATE, 1);
        }
        at.set(Calendar.HOUR_OF_DAY, QUIET_TO);
        at.set(Calendar.MINUTE, 0);
        at.set(Calendar.SECOND, 0);
        return at.getTimeInMillis();
    }

    @SuppressWarnings("deprecation")        // the newer call needs Android 6 and says the same
    private static boolean online(Context ctx) {
        ConnectivityManager net = (ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
        return net != null && net.getActiveNetworkInfo() != null && net.getActiveNetworkInfo().isConnected();
    }

    private static NotificationManager notes(Context ctx) {
        return (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
    }

    private static AlarmManager alarm(Context ctx) {
        return (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
    }

    private static PendingIntent alarmIntent(Context ctx, int which) {
        return PendingIntent.getBroadcast(ctx, which, new Intent(ctx, ReminderReceiver.class).setAction("reminders.due"),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }
}
