/* ==========================================================================
 * One way to put a file on the user's device.
 *
 * Android's WebView is not a browser: it has no download manager, and it
 * ignores <a download>. Everything this app exported went through that
 * mechanism — jsPDF's save(), the PNG anchor click, and the two CSV links —
 * so on the APK the user tapped Export, the spinner finished, and no file
 * ever appeared. In a desktop browser the exact same code works, which is
 * why it looked fine in testing.
 *
 * SmartWorkerSave.blob() hides the difference:
 *   inside Cordova -> write with cordova-plugin-file, copy it into the
 *                     phone's Downloads (remote-bridge plugin), then hand it
 *                     to whatever app can open it (cordova-plugin-file-opener2)
 *   in a browser   -> the ordinary object-URL download
 *
 * Callers do not need to know which one they got.
 * ========================================================================== */
(function () {
    'use strict';

    function inCordova() {
        return !!(window.cordova && window.cordova.file);
    }

    /* An Android app's page and not a browser. Without the bridge a download
     * started here goes nowhere at all, and nothing reports it. */
    function inWebView() {
        return /; wv\)|SmartWorkerApp\//.test(navigator.userAgent);
    }

    /* cordova.js is there from the start, the plugins a moment later. */
    function whenReady() {
        if (inCordova() || !window.cordova) return Promise.resolve();
        return new Promise(function (resolve) {
            document.addEventListener('deviceready', resolve, { once: true });
            setTimeout(resolve, 5000);
        });
    }

    /* The app's own folder, where a file is written first. It needs no
     * permission, and the opener and the share sheet read it from there. It is
     * NOT a place anybody can find it: Android 11 and later hide
     * Android/data from the file manager. toDownloads() is what puts it where
     * the person looks. */
    function targetDir() {
        var f = window.cordova.file;
        return f.externalDataDirectory || f.dataDirectory || f.externalRootDirectory;
    }

    function browserDownload(blob, filename) {
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = filename;
        a.rel = 'noopener';
        document.body.appendChild(a);
        a.click();
        setTimeout(function () {
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        }, 2000);
        return Promise.resolve({ via: 'browser', name: filename });
    }

    /* Into the phone's own Downloads folder. Resolves false in an app built
     * before the bridge could do this. */
    function toDownloads(path, mime, filename) {
        return new Promise(function (resolve) {
            if (!window.cordova.exec) { resolve(false); return; }
            window.cordova.exec(function () { resolve(true); }, function (why) {
                console.error('Not copied to Downloads', why);
                resolve(false);
            }, 'RemoteBridge', 'saveToDownloads', [path, mime, filename]);
        });
    }

    function cordovaSave(blob, filename, mime, openAfter) {
        return new Promise(function (resolve, reject) {
            window.resolveLocalFileSystemURL(targetDir(), function (dir) {
                dir.getFile(filename, { create: true, exclusive: false }, function (entry) {
                    entry.createWriter(function (writer) {
                        writer.onwriteend = function () {
                            // nativeURL is the file:// path Android code
                            // understands. toURL() is the WebView's own
                            // https://localhost/__cdvfile... address, which
                            // neither the file opener nor the share sheet
                            // can resolve.
                            var path = entry.nativeURL || entry.toURL();
                            // Offer to open it. If nothing on the device can
                            // handle the type the file is still saved, so a
                            // failure here is not a failure to export.
                            var opener = window.cordova.plugins && window.cordova.plugins.fileOpener2;
                            if (openAfter === false) {      // on its way to the share sheet
                                resolve({ via: 'cordova', name: filename, path: path, opened: false });
                                return;
                            }
                            toDownloads(path, mime, filename).then(function (found) {
                                var done = function (opened) {
                                    resolve({ via: 'cordova', name: filename, path: path,
                                              opened: opened, inDownloads: found });
                                };
                                if (!opener) { done(false); return; }
                                opener.open(path, mime, {
                                    error: function () { done(false); },
                                    success: function () { done(true); }
                                });
                            });
                        };
                        writer.onerror = function (e) { writer.onwriteend = null; reject(e); };
                        writer.write(blob);
                    }, reject);
                }, reject);
            }, reject);
        });
    }

    /* The phone's own share sheet, from inside the app: the remote-bridge
     * plugin hands the saved file to Android's ACTION_SEND. */
    function nativeShare(path, mime, text) {
        return new Promise(function (resolve, reject) {
            window.cordova.exec(function () { resolve({ via: 'share' }); }, reject,
                                'RemoteBridge', 'share', [path, mime, text || '']);
        });
    }

    /* In the language of the page (data-texts in base.html). */
    function say(name, fallback) {
        return typeof window.syncText === 'function' ? window.syncText(name, fallback) : fallback;
    }

    var SmartWorkerSave = {
        /* Save a Blob under `filename`. Resolves once the file exists. */
        blob: function (blob, filename, mime) {
            mime = (mime || blob.type || 'application/octet-stream').split(';')[0];
            return whenReady().then(function () {
                if (inCordova() && window.resolveLocalFileSystemURL) {
                    return cordovaSave(blob, filename, mime);
                }
                if (inWebView()) {
                    // This used to start a browser download, which does nothing
                    // here, and then say "Downloaded".
                    var err = new Error('this app cannot save files');
                    err.oldApp = true;
                    throw err;
                }
                return browserDownload(blob, filename);
            });
        },

        /* Save an answer that is a file, under the name the server gave it. */
        response: function (res, filename) {
            var cd = res.headers.get('Content-Disposition') || '';
            var m = /filename="?([^"';]+)"?/i.exec(cd);
            var name = filename || (m && m[1]) || 'download';
            return res.blob().then(function (b) {
                return SmartWorkerSave.blob(b, name, res.headers.get('Content-Type'));
            });
        },

        /* Save a same-origin URL (a server-generated CSV, say).
         *
         * Fetching it rather than linking to it fixes a second bug: the SPA
         * router in app.js intercepts every same-origin link, so a plain
         * <a href> to a CSV endpoint was fetched as if it were a page and its
         * contents painted into the document body. */
        url: function (href, filename) {
            return fetch(href, { credentials: 'same-origin' })
                .then(function (res) {
                    if (!res.ok) throw new Error('HTTP ' + res.status);
                    // Signed out: what comes back is the sign-in screen, and
                    // it must not be saved under the name of a backup.
                    if (/^text\/html/i.test(res.headers.get('Content-Type') || '')) {
                        throw new Error('a page came back, not a file');
                    }
                    return SmartWorkerSave.response(res, filename);
                });
        },

        /* Share a file, the best way this device allows:
         *   phone browser -> the browser's share sheet, with the file
         *   the Android app -> saved, then Android's share sheet
         *   anything else -> the file is downloaded and WhatsApp opens with
         *                    the text, so it can be attached there.
         * Resolves {via: 'share' | 'cancelled' | 'whatsapp-text'}. Rejects
         * with err.name === 'NotAllowedError' when the browser wants a fresh
         * tap first (the PDF took too long to build); call again with the
         * same blob and it goes straight through. */
        share: function (blob, filename, mime, text, keepToo) {
            mime = mime || blob.type || 'application/octet-stream';
            var file = null;
            try { file = new File([blob], filename, { type: mime }); } catch (e) { /* old WebView */ }
            if (file && navigator.canShare && navigator.canShare({ files: [file] })) {
                return navigator.share({ files: [file], text: text }).then(
                    function () { return { via: 'share' }; },
                    function (err) {
                        if (err && err.name === 'AbortError') return { via: 'cancelled' };
                        throw err;
                    });
            }
            if (inCordova() && window.resolveLocalFileSystemURL && window.cordova.exec) {
                return cordovaSave(blob, filename, mime, false).then(function (saved) {
                    // The app is not told whether anything was sent. A file
                    // that matters is put in Downloads first (keepToo).
                    var first = keepToo ? toDownloads(saved.path, mime, filename) : Promise.resolve(false);
                    return first.then(function (found) {
                        return nativeShare(saved.path, mime, text).then(function (result) {
                            result.inDownloads = found;
                            return result;
                        });
                    });
                });
            }
            return browserDownload(blob, filename).then(function () {
                window.open('https://wa.me/?text=' + encodeURIComponent(text || filename), '_blank', 'noopener');
                return { via: 'whatsapp-text' };
            });
        },

        /* Small confirmation so a save is never silent. */
        toast: function (result) {
            var name = (result && result.name) || 'file';
            var hidden = result && result.via === 'cordova' && !result.inDownloads;
            var text = (hidden
                ? say('hiddenFile', 'This app is old: {n} was opened but is not in Downloads. Install the new app.')
                : say('inDownloads', 'Saved in Downloads: {n}')).replace('{n}', name);
            if (window.MultiSelect && typeof window.MultiSelect.toast === 'function') {
                window.MultiSelect.toast(text, hidden ? 'warning' : 'success');
            }
        },

        fail: function (err) {
            console.error('Export failed', err);
            var text = err && err.oldApp
                ? say('oldApp', 'This app is old and cannot save files. Install the new app, or open the site in Chrome.')
                : say('notSaved', 'Could not save the file. Please try again.');
            if (window.MultiSelect && typeof window.MultiSelect.toast === 'function') {
                window.MultiSelect.toast(text, 'error');
            } else {
                alert(text);
            }
        }
    };

    window.SmartWorkerSave = SmartWorkerSave;

    /* Tell the server the file is really here (data-export-saved), so that a
     * date it shows is the date of a file somebody has. Not said when the file
     * went where nobody can find it. If this does not arrive, the older date
     * stays, and that is the safe way to be wrong. */
    function tellSaved(address, result, taken) {
        if (!address || (inCordova() && !result.inDownloads)) return;
        var token = document.querySelector('meta[name="csrf-token"]');
        fetch(address, { method: 'POST', credentials: 'same-origin',
                         body: new URLSearchParams(taken ? { taken: taken } : {}),
                         headers: { 'X-CSRFToken': token ? token.getAttribute('content') : '' } })
            .then(function (res) {
                if (!res.ok) throw new Error('HTTP ' + res.status);
                return res.json();
            })
            .then(function (said) {
                document.querySelectorAll('[data-backup-due]').forEach(function (el) { el.remove(); });
                document.querySelectorAll('[data-backup-when]').forEach(function (el) { el.textContent = said.when; });
                // The kept copies of these screens still show the old date.
                ['/dashboard', '/notifications', '/profile', '/settings'].forEach(function (path) {
                    fetch(path, { credentials: 'same-origin', headers: { 'Accept': 'text/html' } }).catch(function () {});
                });
            })
            .catch(function (err) { console.error('Backup date not written', err); });
    }

    SmartWorkerSave.told = tellSaved;

    /* Any element can become an export button:
     *     <button data-export-url="/payroll/export.csv" data-export-name="pay.csv">
     * Delegated, so it survives SPA swaps. */
    document.addEventListener('click', function (e) {
        var el = e.target.closest && e.target.closest('[data-export-url]');
        if (!el) return;
        e.preventDefault();
        if (el.dataset.exporting) return;      // guard the double-tap
        el.dataset.exporting = '1';
        // A big file takes the server some seconds. The button shows it was heard.
        el.setAttribute('aria-busy', 'true');
        var done = function () { delete el.dataset.exporting; el.removeAttribute('aria-busy'); };
        SmartWorkerSave.url(el.getAttribute('data-export-url'),
                            el.getAttribute('data-export-name') || null)
            .then(function (r) {
                SmartWorkerSave.toast(r);
                done();
                tellSaved(el.getAttribute('data-export-saved'), r);
            })
            .catch(function (err) {
                done();
                // No signal: the copy this phone keeps (backupcopy.js).
                if (el.getAttribute('data-export-url').indexOf('/settings/backup') === 0 && window.lastPhoneCopy) {
                    return window.lastPhoneCopy().then(function (copy) { if (!copy) SmartWorkerSave.fail(err); });
                }
                SmartWorkerSave.fail(err);
            })
            .catch(function (err) { SmartWorkerSave.fail(err); });
    });
})();
