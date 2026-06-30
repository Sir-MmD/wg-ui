/* WG-UI front-end behaviour: theme, clipboard, live stats, install console. */
(function () {
  "use strict";

  // --- Theme ---------------------------------------------------------------
  const root = document.documentElement;
  const stored = localStorage.getItem("wgui-theme");
  if (stored) root.setAttribute("data-theme", stored);
  else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    root.setAttribute("data-theme", "dark");
  }
  const toggle = document.getElementById("theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      localStorage.setItem("wgui-theme", next);
    });
  }

  // --- Copy to clipboard ---------------------------------------------------
  document.addEventListener("click", function (e) {
    const btn = e.target.closest("[data-copy]");
    if (!btn) return;
    const sel = btn.getAttribute("data-copy");
    const el = document.querySelector(sel);
    if (!el) return;
    const text = el.innerText || el.value || "";
    navigator.clipboard.writeText(text).then(function () {
      const original = btn.innerHTML;
      btn.innerHTML = "Copied!";
      setTimeout(function () { btn.innerHTML = original; }, 1400);
    });
  });

  // --- Confirm before submit ----------------------------------------------
  document.addEventListener("submit", function (e) {
    const msg = e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // --- Live stats polling (dashboard + peers) ------------------------------
  function fmtBytes(n) {
    if (!n) return "0 B";
    const u = ["B", "KiB", "MiB", "GiB", "TiB"];
    let i = 0, v = n;
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return (i === 0 ? v.toFixed(0) : v.toFixed(2)) + " " + u[i];
  }
  function fmtAgo(ts) {
    if (!ts) return "never";
    let d = Math.floor(Date.now() / 1000) - ts;
    if (d < 0) d = 0;
    if (d < 60) return d + "s ago";
    if (d < 3600) return Math.floor(d / 60) + "m ago";
    if (d < 86400) return Math.floor(d / 3600) + "h ago";
    return Math.floor(d / 86400) + "d ago";
  }

  const statsHost = document.querySelector("[data-live-stats]");
  if (statsHost) {
    const poll = function () {
      fetch("/api/stats", { headers: { "Accept": "application/json" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data) return;
          const oc = document.querySelector("[data-online-count]");
          if (oc) oc.textContent = data.peers_online;
          Object.keys(data.peers).forEach(function (id) {
            const p = data.peers[id];
            const row = document.querySelector('[data-peer="' + id + '"]');
            if (!row) return;
            const status = row.querySelector("[data-peer-status]");
            if (status) {
              if (!p.enabled) {
                status.className = "badge badge-muted";
                status.innerHTML = '<span class="dot"></span>Disabled';
              } else if (p.online) {
                status.className = "badge badge-green";
                status.innerHTML = '<span class="dot"></span>Online';
              } else {
                status.className = "badge badge-muted";
                status.innerHTML = '<span class="dot"></span>Offline';
              }
            }
            const hs = row.querySelector("[data-peer-handshake]");
            if (hs) hs.textContent = fmtAgo(p.handshake);
            const tx = row.querySelector("[data-peer-transfer]");
            if (tx) tx.textContent = "↓ " + fmtBytes(p.rx) + "  ↑ " + fmtBytes(p.tx);
          });
        })
        .catch(function () {});
    };
    poll();
    setInterval(poll, 5000);
  }

  // --- Detect public IP (Server page) --------------------------------------
  window.wguiDetectIp = function () {
    const input = document.getElementById("endpoint_host");
    const btn = document.getElementById("detect-ip-btn");
    if (!input) return;
    const label = btn ? btn.querySelector("span") : null;
    const restore = label ? label.textContent : "";
    if (label) label.textContent = "Detecting…";
    if (btn) btn.disabled = true;
    fetch("/api/public-ip", { headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (data && data.ip) {
          input.value = data.ip;
          if (label) label.textContent = "Detected ✓";
        } else {
          if (label) label.textContent = "Not found";
        }
      })
      .catch(function () { if (label) label.textContent = "Failed"; })
      .finally(function () {
        if (btn) btn.disabled = false;
        if (label) setTimeout(function () { label.textContent = restore; }, 1800);
      });
  };

  // --- Install / deploy console (SSE) --------------------------------------
  window.wguiStream = function (url, opts) {
    opts = opts || {};
    const consoleEl = document.getElementById(opts.console || "console");
    const startBtn = opts.button ? document.getElementById(opts.button) : null;
    if (!consoleEl) return;
    consoleEl.textContent = "";
    if (startBtn) startBtn.disabled = true;

    const append = function (text, cls) {
      const span = document.createElement("span");
      if (cls) span.className = cls;
      span.textContent = text + "\n";
      consoleEl.appendChild(span);
      consoleEl.scrollTop = consoleEl.scrollHeight;
    };

    const es = new EventSource(url);
    es.onmessage = function (ev) {
      let line = ev.data;
      try { line = JSON.parse(ev.data); } catch (e) {}
      let cls = "";
      if (line.indexOf("$ ") === 0) cls = "cmd";
      else if (line.indexOf("!!") === 0) cls = "err";
      append(line, cls);
    };
    es.addEventListener("done", function (ev) {
      es.close();
      if (startBtn) startBtn.disabled = false;
      if (ev.data === "ok") {
        append("✓ Completed successfully. Reloading…", "ok");
        setTimeout(function () { window.location.reload(); }, 1600);
      } else {
        append("✗ Finished with errors. See output above.", "err");
      }
    });
    es.onerror = function () {
      es.close();
      if (startBtn) startBtn.disabled = false;
      append("✗ Connection lost.", "err");
    };
  };
})();
