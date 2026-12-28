package com.smartworker.bridge;

import android.Manifest;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.MediaScannerConnection;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.provider.MediaStore;
import android.provider.Settings;
import android.webkit.CookieManager;
import android.webkit.WebSettings;
import android.webkit.WebView;

import androidx.core.content.FileProvider;

import org.apache.cordova.CallbackContext;
import org.apache.cordova.CordovaPlugin;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * The few things the app's own pages need from Android.
 *
 * 1. The bridge, for the deployed site and only for it. Cordova's default
 *    lets only the launch page (https://localhost/...) talk to native code.
 *    Returning null for every other URL keeps that default, so nothing else
 *    the WebView might show gains access.
 *
 * 2. "share": hand a file the app has just saved to Android's share sheet,
 *    so a payslip can go straight to WhatsApp. The WebView cannot share
 *    files itself (no Web Share API in an Android WebView).
 *
 * 3. "print": window.print() does nothing in an Android WebView, so the
 *    payslip's and the worker report's Print buttons were dead in the app,
 *    and the report had no way onto paper at all. This prints the page the
 *    way Chrome does, with its print stylesheet, through Android's print
 *    service - which also offers "Save as PDF", giving a real text PDF.
 *
 * 4. "saveToDownloads": copy a file the app has just written into the phone's
 *    Downloads. The app's own folder, where cordova-plugin-file writes, has
 *    been hidden from file managers since Android 11, so a payslip or an ID
 *    card was saved where its owner could never find it.
 *
 * 5. "remind…": reminders with the app closed. See Reminders.java.
 */
public class RemoteBridge extends CordovaPlugin {

    private String allowedPrefix() {
        String origin = preferences.getString("RemoteBridgeOrigin", "");
        if (origin == null || origin.isEmpty()) {
            return null;
        }
        // "https://example.com" must not also match "https://example.com.evil.net".
        return origin.endsWith("/") ? origin : origin + "/";
    }

    /** Two fingers make the page bigger. An Android WebView does not, unless
     *  it is told to; the +/- buttons it would draw for it stay off. */
    private void allowZoom() {
        cordova.getActivity().runOnUiThread(() -> {
            WebSettings page = ((WebView) webView.getView()).getSettings();
            page.setSupportZoom(true);
            page.setBuiltInZoomControls(true);
            page.setDisplayZoomControls(false);
        });
    }

    @Override
    public Boolean shouldAllowBridgeAccess(String url) {
        String prefix = allowedPrefix();
        if (prefix != null && url != null && url.startsWith(prefix)) {
            return true;
        }
        return null;
    }

    @Override
    public boolean execute(String action, JSONArray args, final CallbackContext callback)
            throws JSONException {
        if ("print".equals(action)) {
            final String job = args.optString(0, "SmartWorker");
            cordova.getActivity().runOnUiThread(() -> {
                try {
                    WebView view = (WebView) webView.getView();
                    PrintManager printer = (PrintManager) cordova.getActivity()
                            .getSystemService(Context.PRINT_SERVICE);
                    PrintDocumentAdapter adapter = view.createPrintDocumentAdapter(job);
                    printer.print(job, adapter, new PrintAttributes.Builder()
                            .setMediaSize(PrintAttributes.MediaSize.ISO_A4)
                            .build());
                    callback.success();
                } catch (Exception e) {
                    callback.error(e.getMessage());
                }
            });
            return true;
        }
        if ("saveToDownloads".equals(action)) {
            saveToDownloads(args, callback);
            return true;
        }
        if (action.startsWith("remind")) {
            return remind(action, args, callback);
        }
        if (!"share".equals(action)) {
            return false;
        }
        final String fileUrl = args.getString(0);
        final String mime = args.optString(1, "*/*");
        final String text = args.optString(2, "");

        cordova.getThreadPool().execute(() -> {
            try {
                Context ctx = cordova.getContext();
                File file = new File(Uri.parse(fileUrl).getPath());
                if (!file.isFile()) {
                    callback.error("No such file: " + fileUrl);
                    return;
                }
                // Only what the app itself wrote: its own storage folders.
                // Without this a page could ask to share any readable file.
                if (!insideAppStorage(ctx, file)) {
                    callback.error("Not an app file: " + fileUrl);
                    return;
                }
                // The provider cordova-plugin-file-opener2 declares; its paths
                // cover the folders cordova-plugin-file saves into.
                Uri uri = FileProvider.getUriForFile(
                        ctx, ctx.getPackageName() + ".fileOpener2.provider", file);

                Intent send = new Intent(Intent.ACTION_SEND);
                send.setType(mime);
                send.putExtra(Intent.EXTRA_STREAM, uri);
                if (!text.isEmpty()) {
                    send.putExtra(Intent.EXTRA_TEXT, text);
                }
                send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                final Intent chooser = Intent.createChooser(send, null);
                chooser.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);

                cordova.getActivity().runOnUiThread(() -> {
                    try {
                        cordova.getActivity().startActivity(chooser);
                        callback.success();
                    } catch (Exception e) {
                        callback.error(e.getMessage());
                    }
                });
            } catch (Exception e) {
                callback.error(e.getMessage());
            }
        });
        return true;
    }

    // ── Reminders (Reminders.java) ─────────────────────────────────────────

    private static final int ASK_NOTIFY = 72;
    private CallbackContext waitingAnswer;

    /** Where a pressed reminder leads, until a page has taken it. */
    private String opened;

    private boolean remind(String action, JSONArray args, CallbackContext callback) throws JSONException {
        final Context ctx = cordova.getContext().getApplicationContext();
        switch (action) {
            case "remindState":
                callback.success(state(ctx));
                return true;
            case "remindAsk":
                if (Build.VERSION.SDK_INT >= 33
                        && !cordova.hasPermission(Manifest.permission.POST_NOTIFICATIONS)) {
                    waitingAnswer = callback;
                    cordova.requestPermission(this, ASK_NOTIFY, Manifest.permission.POST_NOTIFICATIONS);
                } else {
                    callback.success(state(ctx));
                }
                return true;
            case "remindPlan": {
                // The plan names only paths; the origin has to be ours.
                String origin = args.getString(1);
                String address = args.getString(2);
                if (!(origin + "/").equals(allowedPrefix()) || !isPath(address)) {
                    callback.error("not this app's address");
                    return true;
                }
                final JSONObject plan = args.getJSONObject(0);
                cordova.getThreadPool().execute(() -> {
                    Reminders.plan(ctx, plan, origin, address);
                    callback.success();
                });
                return true;
            }
            case "remindWaiting": {
                final JSONObject waiting = args.optJSONObject(0);
                cordova.getThreadPool().execute(() -> {
                    Reminders.waiting(ctx, waiting);
                    callback.success();
                });
                return true;
            }
            case "remindForget":
                Reminders.forget(ctx);
                opened = null;
                callback.success();
                return true;
            case "remindShow": {
                JSONObject item = args.getJSONObject(0);
                item.put("id", "test:" + System.currentTimeMillis());
                Reminders.put(ctx, item, null, true);
                callback.success();
                return true;
            }
            case "remindSettings": {
                Intent phone = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                        ? new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                                .putExtra(Settings.EXTRA_APP_PACKAGE, ctx.getPackageName())
                        : new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                Uri.fromParts("package", ctx.getPackageName(), null));
                cordova.getActivity().startActivity(phone);
                callback.success();
                return true;
            }
            case "remindOpened":
                callback.success(opened == null ? "" : opened);
                opened = null;
                return true;
            default:
                return false;
        }
    }

    private static JSONObject state(Context ctx) throws JSONException {
        return new JSONObject().put("allowed", Reminders.allowed(ctx));
    }

    private static boolean isPath(String path) {
        return path != null && path.startsWith("/") && !path.startsWith("//") && !path.contains("\\");
    }

    /** The address inside a pressed reminder, once. */
    private String take(Intent intent) {
        String path = intent == null ? null : intent.getStringExtra("reminder_url");
        if (path != null) {
            intent.removeExtra("reminder_url");     // or a turned phone would open it again
        }
        return isPath(path) ? path : null;
    }

    @Override
    protected void pluginInitialize() {
        opened = take(cordova.getActivity().getIntent());
        allowZoom();
    }

    /** Pressed while the app was open or behind: go there at once. */
    @Override
    public void onNewIntent(Intent intent) {
        String path = take(intent);
        if (path == null) {
            return;
        }
        opened = path;
        final String prefix = allowedPrefix();
        cordova.getActivity().runOnUiThread(() -> {
            WebView view = (WebView) webView.getView();
            if (prefix != null && view.getUrl() != null && view.getUrl().startsWith(prefix)) {
                view.evaluateJavascript("window.openReminder ? (openReminder(" + JSONObject.quote(path)
                        + "), 1) : 0", done -> {
                    if ("1".equals(done)) {
                        opened = null;
                    }
                });
            }
        });
    }

    @Override
    public void onResume(boolean multitasking) {
        Reminders.inFront = true;
    }

    @Override
    public void onPause(boolean multitasking) {
        Reminders.inFront = false;
        // Whoever has signed in, or out, a moment ago: Android writes that down
        // every half minute, and an app swiped away sooner came back with
        // whoever was signed in before.
        CookieManager.getInstance().flush();
    }

    @Override
    public void onStart() {
        Reminders.inFront = true;
    }

    private static final int ASK_STORAGE = 71;
    private JSONArray waitingArgs;
    private CallbackContext waitingCallback;

    private void saveToDownloads(JSONArray args, CallbackContext callback) {
        // From Android 10 an app may add to Downloads without asking. Before
        // that it is a permission, asked for the first time a file is saved.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q
                && !cordova.hasPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)) {
            waitingArgs = args;
            waitingCallback = callback;
            cordova.requestPermission(this, ASK_STORAGE,
                    Manifest.permission.WRITE_EXTERNAL_STORAGE);
            return;
        }
        cordova.getThreadPool().execute(() -> {
            try {
                Context ctx = cordova.getContext();
                File file = new File(Uri.parse(args.getString(0)).getPath());
                String mime = args.optString(1, "application/octet-stream");
                // A name, never a path.
                String name = new File(args.optString(2, file.getName())).getName();
                if (!file.isFile() || !insideAppStorage(ctx, file)) {
                    callback.error("Not an app file: " + args.getString(0));
                    return;
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    addToDownloads(ctx, file, mime, name);
                } else {
                    copyToDownloads(ctx, file, mime, name);
                }
                callback.success(name);
            } catch (Exception e) {
                callback.error(String.valueOf(e.getMessage()));
            }
        });
    }

    @Override
    public void onRequestPermissionResult(int request, String[] permissions, int[] results) {
        if (request == ASK_NOTIFY && waitingAnswer != null) {
            CallbackContext answer = waitingAnswer;
            waitingAnswer = null;
            try {
                answer.success(state(cordova.getContext()));
            } catch (JSONException e) {
                answer.error("no answer");
            }
            return;
        }
        if (request != ASK_STORAGE || waitingCallback == null) {
            return;
        }
        JSONArray args = waitingArgs;
        CallbackContext callback = waitingCallback;
        waitingArgs = null;
        waitingCallback = null;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            saveToDownloads(args, callback);
        } else {
            callback.error("Storage permission refused");
        }
    }

    /** Android 10 and later. A second file of the same name becomes "name (1)". */
    @androidx.annotation.RequiresApi(Build.VERSION_CODES.Q)
    private static void addToDownloads(Context ctx, File file, String mime, String name)
            throws IOException {
        ContentResolver resolver = ctx.getContentResolver();
        ContentValues entry = new ContentValues();
        entry.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        entry.put(MediaStore.MediaColumns.MIME_TYPE, mime);
        entry.put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
        entry.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri target = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, entry);
        if (target == null) {
            throw new IOException("Downloads did not accept the file");
        }
        try (InputStream in = new FileInputStream(file);
             OutputStream out = resolver.openOutputStream(target)) {
            copy(in, out);
        } catch (IOException | RuntimeException e) {
            resolver.delete(target, null, null);
            throw e;
        }
        ContentValues finished = new ContentValues();
        finished.put(MediaStore.MediaColumns.IS_PENDING, 0);
        resolver.update(target, finished, null, null);
    }

    /** Android 7 to 9. */
    private static void copyToDownloads(Context ctx, File file, String mime, String name)
            throws IOException {
        File folder = Environment.getExternalStoragePublicDirectory(
                Environment.DIRECTORY_DOWNLOADS);
        if (!folder.isDirectory() && !folder.mkdirs()) {
            throw new IOException("No Downloads folder");
        }
        int dot = name.lastIndexOf('.');
        String stem = dot > 0 ? name.substring(0, dot) : name;
        String ending = dot > 0 ? name.substring(dot) : "";
        File target = new File(folder, name);
        for (int n = 1; target.exists(); n++) {
            target = new File(folder, stem + " (" + n + ")" + ending);
        }
        try (InputStream in = new FileInputStream(file);
             OutputStream out = new FileOutputStream(target)) {
            copy(in, out);
        }
        MediaScannerConnection.scanFile(ctx, new String[] { target.getPath() },
                new String[] { mime }, null);
    }

    private static void copy(InputStream in, OutputStream out) throws IOException {
        if (out == null) {
            throw new IOException("Downloads could not be opened");
        }
        byte[] buffer = new byte[64 * 1024];
        for (int read = in.read(buffer); read != -1; read = in.read(buffer)) {
            out.write(buffer, 0, read);
        }
    }

    private static boolean insideAppStorage(Context ctx, File file) throws IOException {
        String path = file.getCanonicalPath();
        File[] roots = new File[] {
            ctx.getFilesDir(), ctx.getCacheDir(),
            ctx.getExternalFilesDir(null), ctx.getExternalCacheDir(),
        };
        for (File root : roots) {
            if (root != null && path.startsWith(root.getCanonicalPath() + File.separator)) {
                return true;
            }
        }
        return false;
    }
}
