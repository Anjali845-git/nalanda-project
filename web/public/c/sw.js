/* NGIS phone capture — service worker.
   1. Keeps the capture page on the phone, so it opens instantly with no signal.
   2. Uploads queued photos in the background when the network comes back
      (Background Sync on Android Chrome; the page itself retries elsewhere). */
importScripts("/c/q.js");

var CACHE = "ngis-c-v2";
var ASSETS = ["/c/", "/c/q.js", "/c/manifest.webmanifest", "/c/icon.svg", "/c/icon-192.png"];

self.addEventListener("install", function (e) {
  e.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(ASSETS); }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener("activate", function (e) {
  e.waitUntil(caches.keys().then(function (keys) {
    return Promise.all(keys.filter(function (k) { return k !== CACHE; }).map(function (k) { return caches.delete(k); }));
  }).then(function () { return self.clients.claim(); }));
});

// Stale-while-revalidate for the page's own files; never touch /api.
self.addEventListener("fetch", function (e) {
  var url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || !url.pathname.startsWith("/c/")) return;
  var key = url.pathname === "/c" || url.pathname === "/c/index.html" ? "/c/" : url.pathname;
  e.respondWith(caches.open(CACHE).then(function (cache) {
    return cache.match(key).then(function (hit) {
      var fresh = fetch(e.request).then(function (res) {
        if (res.ok) cache.put(key, res.clone());
        return res;
      }).catch(function () { return hit; });
      return hit || fresh;
    });
  }));
});

self.addEventListener("sync", function (e) {
  if (e.tag !== "ngis-upload") return;
  e.waitUntil(self.NGISQ.flush().then(function (r) {
    if (r.offline) throw new Error("still offline"); // browser will retry later
    return self.clients.matchAll().then(function (cs) {
      cs.forEach(function (c) { c.postMessage({ type: "flushed", result: r }); });
    });
  }));
});
