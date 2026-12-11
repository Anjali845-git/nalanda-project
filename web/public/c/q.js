/* NGIS phone capture — the offline queue. Shared by the page and the service
   worker (importScripts), so photos upload even after the page is closed.
   Photos wait in IndexedDB until the network returns; every photo carries a
   UUID, so if one is sent twice the server keeps it once. */
(function (g) {
  "use strict";
  var DB = "ngis-capture";

  function open() {
    return new Promise(function (res, rej) {
      var r = indexedDB.open(DB, 1);
      r.onupgradeneeded = function () {
        r.result.createObjectStore("kv");
        r.result.createObjectStore("queue", { keyPath: "id" });
      };
      r.onsuccess = function () { res(r.result); };
      r.onerror = function () { rej(r.error); };
    });
  }

  function tx(store, mode, fn) {
    return open().then(function (db) {
      return new Promise(function (res, rej) {
        var t = db.transaction(store, mode), req = fn(t.objectStore(store));
        t.oncomplete = function () { db.close(); res(req ? req.result : undefined); };
        t.onerror = function () { db.close(); rej(t.error); };
      });
    });
  }

  var Q = {
    get: function (k) { return tx("kv", "readonly", function (s) { return s.get(k); }); },
    set: function (k, v) { return tx("kv", "readwrite", function (s) { return s.put(v, k); }); },
    del: function (k) { return tx("kv", "readwrite", function (s) { return s.delete(k); }); },
    add: function (item) { return tx("queue", "readwrite", function (s) { return s.put(item); }); },
    remove: function (id) { return tx("queue", "readwrite", function (s) { return s.delete(id); }); },
    all: function () { return tx("queue", "readonly", function (s) { return s.getAll(); }); },

    /* Send everything waiting, oldest first. Stops at the first network
       failure (no point hammering a dead connection). */
    flush: async function (onSent) {
      var token = await Q.get("token");
      if (!token) return { auth: false, left: (await Q.all()).length };
      var items = (await Q.all()).sort(function (a, b) { return a.t - b.t; });
      var sent = 0;
      for (var i = 0; i < items.length; i++) {
        var it = items[i], fd = new FormData(), r;
        fd.append("file", it.blob, "letter.jpg");
        fd.append("client_uuid", it.id);
        fd.append("captured_at", new Date(it.t).toISOString());
        try {
          r = await fetch("/api/capture", { method: "POST", headers: { Authorization: "Bearer " + token }, body: fd });
        } catch (e) {
          return { offline: true, sent: sent, left: items.length - sent };
        }
        if (r.status === 401) return { auth: false, sent: sent, left: items.length - sent };
        if (r.ok || r.status === 413 || r.status === 422) {
          // 413/422 = the server can never accept this file; don't retry forever.
          await Q.remove(it.id);
          sent++;
          if (r.ok) {
            var day = "sent:" + new Date().toISOString().slice(0, 10);
            await Q.set(day, ((await Q.get(day)) || 0) + 1);
          }
          if (onSent) onSent(it, r.ok);
        } else {
          return { error: r.status, sent: sent, left: items.length - sent };
        }
      }
      return { sent: sent, left: 0 };
    },
  };
  g.NGISQ = Q;
})(self);
