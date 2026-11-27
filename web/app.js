/* Phone Monitor — клиент: микшер слева, дашборд, каталог prog справа */
(() => {
  const $ = (id) => document.getElementById(id);
  let CFG = window.PM_SETTINGS || {};
  const state = { media: null, tracks: [], mediaIndex: 0, mediaKey: null, lastArt: null, refresh: 0, theme: 0 };
  let allApps = [], categories = [], activeCat = "__all__";

  /* ---------- часы ДД/ММ/ГГ + день недели ---------- */
  const DAYS = ["Воскресенье", "Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота"];
  function tickClock() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, "0");
    $("clock-time").textContent = `${p(d.getHours())}:${p(d.getMinutes())}`;
    $("clock-date").textContent = `${p(d.getDate())}/${p(d.getMonth() + 1)}/${String(d.getFullYear()).slice(-2)}`;
    $("clock-day").textContent = DAYS[d.getDay()];
  }
  tickClock();
  setInterval(tickClock, 1000);

  const fmtGB = (bytes) => (bytes / 1073741824).toFixed(1);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* ---------- страницы: -1 — микшер, 0 — дашборд, 1 — каталог ---------- */
  let page = 0;
  let idleTimer = null;

  function armIdle() {
    clearTimeout(idleTimer);
    if (page !== 0) idleTimer = setTimeout(() => setPage(0), (CFG.idle_seconds || 10) * 1000);
  }

  function setPage(n) {
    page = Math.max(-1, Math.min(1, n));
    $("app").classList.toggle("show-mixer", page === -1);
    $("app").classList.toggle("show-catalog", page === 1);
    document.querySelectorAll(".dot-page").forEach((d) =>
      d.classList.toggle("on", Number(d.dataset.page) === page)
    );
    if (page === -1) loadAudio();
    else {
      closeDeviceModal();
      if (page === 1) renderCatalog();
    }
    armIdle();
  }

  let touchX = 0, touchY = 0;
  document.addEventListener("touchstart", (ev) => {
    touchX = ev.changedTouches[0].clientX;
    touchY = ev.changedTouches[0].clientY;
    armIdle();
  }, { passive: true });
  document.addEventListener("touchend", (ev) => {
    const dx = ev.changedTouches[0].clientX - touchX;
    const dy = ev.changedTouches[0].clientY - touchY;
    armIdle();
    if (Math.abs(dy) > 60 || Math.abs(dx) < 60) return;
    if (ev.target.closest && ev.target.closest(".dev-modal")) return;
    if (ev.target.closest && ev.target.closest(".cat-filters, .media-tabs")) return;
    if (page === -1 && dx < 0) {
      // свайп влево на микшере — возврат на дашборд
      setPage(0);
      return;
    }
    if (ev.target.closest && ev.target.closest("input, .volume, .dev-btn, .global-dev")) return;
    // движение пальца влево — страница вправо, и наоборот
    setPage(page + (dx > 0 ? -1 : 1));
  }, { passive: true });
  document.addEventListener("click", armIdle, true);
  document.addEventListener("input", armIdle, true);

  /* WebView не умеет вертикальный range — поворачиваем обычный через CSS */
  function sizeVerticalSliders() {
    document.querySelectorAll(".vol-slider, .slider-box").forEach((box) => {
      const input = box.querySelector('input[type="range"]');
      if (!input) return;
      const h = Math.max(60, Math.round(box.clientHeight));
      input.style.width = h + "px";
    });
  }
  window.addEventListener("resize", sizeVerticalSliders);

  $("apps-card").addEventListener("click", () => setPage(1));
  document.querySelectorAll(".dot-page").forEach((d) =>
    d.addEventListener("click", () => setPage(Number(d.dataset.page)))
  );

  /* ---------- загрузка: только ЦП / ОЗУ / GPU ---------- */
  function renderStats(s) {
    if (!s) return;
    const cpu = Math.round(s.cpu_pct || 0);
    $("cpu-val").textContent = cpu + "%";
    $("cpu-bar").style.width = cpu + "%";
    $("cpu-sub").textContent = s.cpu_temp ? `${Math.round(s.cpu_temp)}°C` : "загрузка";

    const ramPct = Math.round(s.ram_pct || 0);
    $("ram-val").textContent = ramPct + "%";
    $("ram-bar").style.width = ramPct + "%";
    $("ram-sub").textContent = `${fmtGB(s.ram_used)} / ${fmtGB(s.ram_total)} ГБ`;

    const gpu = s.gpu_pct == null ? null : Math.round(s.gpu_pct);
    $("gpu-val").textContent = gpu == null ? "—" : gpu + "%";
    $("gpu-bar").style.width = (gpu || 0) + "%";
    $("gpu-sub").textContent = s.gpu_mem_total
      ? `${Math.round(s.gpu_mem_used)} / ${Math.round(s.gpu_mem_total)} МБ`
      : "нет данных";
  }

  /* ---------- музыка: кнопки активных плееров над виджетом ---------- */
  const MEDIA_ICO = {
    telegram: "✈️", firefox: "🦊", chrome: "🌐", msedge: "🌐",
    yandexmusic: "🎧", spotify: "🎵", discord: "💬", vlc: "🎬",
  };

  function currentTrack() {
    return state.tracks[state.mediaIndex] || null;
  }

  function renderMedia() {
    const m = currentTrack();
    state.media = m;
    const total = state.tracks.length;
    const tabs = $("media-tabs");
    tabs.hidden = total < 2;
    if (total >= 2) {
      tabs.innerHTML = state.tracks.map((t, i) => {
        const key = (t.app || "").toLowerCase();
        const ico = MEDIA_ICO[key] || "🎵";
        const label = (t.app || "плеер").replace(/\.exe/gi, "").slice(0, 14);
        return `<button class="media-tab ${i === state.mediaIndex ? "active" : ""}"
          data-media="${i}" title="${esc(t.title || label)}">
          <span>${ico}</span>${esc(label)}
          ${t.status === "playing" ? '<i class="playing"></i>' : ""}
        </button>`;
      }).join("");
    }

    $("track-title").textContent = m ? (m.title || "Ничего не играет") : "Ничего не играет";
    $("track-artist").textContent = m ? (m.artist || "—") : "—";
    $("track-app").textContent = m ? (m.app || "") : "";
    $("btn-play").textContent = m && m.status === "playing" ? "⏸" : "▶";

    const art = m ? (m.art || "") : "";
    if (art && art !== state.lastArt) {
      state.lastArt = art;
      $("cover").src = art;
      $("cover").classList.add("show");
      $("cover-fallback").style.display = "none";
    } else if (!art) {
      state.lastArt = null;
      $("cover").classList.remove("show");
      $("cover").removeAttribute("src");
      $("cover-fallback").style.display = "flex";
    }
  }

  function setMediaIndex(i) {
    if (!state.tracks.length) return;
    state.mediaIndex = (i + state.tracks.length) % state.tracks.length;
    state.mediaKey = state.tracks[state.mediaIndex].key || null;
    renderMedia();
    loadVolume();
  }

  $("media-tabs").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-media]");
    if (!b) return;
    ev.stopPropagation();
    setMediaIndex(Number(b.dataset.media));
  });

  /* ---------- уведомления ---------- */
  function renderNotifs(list) {
    const box = $("notif-list");
    if (!list || !list.length) {
      box.innerHTML = '<div class="empty">Пока пусто</div>';
      return;
    }
    box.innerHTML = list
      .map(
        (n) => `
      <article class="card notif">
        <div class="notif-ico">${esc(n.icon || "🔔")}</div>
        <div class="notif-body">
          <div class="notif-app">${esc(n.app || "Приложение")}</div>
          ${n.title ? `<div class="notif-title">${esc(n.title)}</div>` : ""}
          ${n.text ? `<div class="notif-text">${esc(n.text)}</div>` : ""}
        </div>
        <div class="notif-time">${esc(n.time || "")}</div>
      </article>`
      )
      .join("");
  }

  /* ---------- заряд наушников / мыши / клавиатуры ---------- */
  const BAT_ICO = { headphones: "🎧", mouse: "🖱", keyboard: "⌨" };
  const BAT_NAME = { headphones: "наушники", mouse: "мышь", keyboard: "клавиатура" };
  async function loadBatteries() {
    const box = $("battery-list");
    try {
      const data = await fetch("/api/batteries").then((r) => r.json());
      const items = data.devices || [];
      if (!items.length) return;
      box.innerHTML = items
        .map((d) => {
          const level = d.level;
          const text = level == null ? "—" : level + "%";
          return `<div class="battery-item ${level != null && level <= 20 ? "low" : ""}">
            <span class="battery-ico">${BAT_ICO[d.kind] || "🔋"}</span>
            <b>${text}</b>
            <small>${esc(BAT_NAME[d.kind] || d.name || "устройство")}</small>
          </div>`;
        })
        .join("");
    } catch {}
  }

  /* ---------- prog: только запуск, без настроек ---------- */
  function appButton(a) {
    return `<button class="app-btn" data-id="${esc(a.id)}" title="${esc(a.name)}">
      <span class="app-icon-box">
        <img class="app-ico-img" src="/api/apps/icon/${encodeURIComponent(a.id)}" alt="">
        <span class="app-ico-fallback">${esc(a.icon || "🚀")}</span>
      </span>
      <span class="app-name">${esc(a.name)}${a.available ? "" : " •"}</span>
    </button>`;
  }

  function fixIcons(container) {
    container.querySelectorAll(".app-ico-img").forEach((img) => {
      const fail = () => {
        img.style.display = "none";
        const fallback = img.nextElementSibling;
        if (fallback) fallback.style.display = "block";
      };
      img.addEventListener("error", fail);
      if (img.complete && img.naturalWidth === 0) fail();
    });
  }

  function bindApps(container) {
    container.querySelectorAll(".app-btn").forEach((b) =>
      b.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        b.classList.add("launching");
        try {
          await fetch("/api/apps/launch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: b.dataset.id }),
          });
        } catch (e) {
          console.error(e);
        } finally {
          setTimeout(() => b.classList.remove("launching"), 800);
        }
      })
    );
  }

  async function loadApps() {
    try {
      const data = await fetch("/api/apps").then((r) => r.json());
      allApps = data.apps || [];
      categories = data.categories || [];
      const quick = $("apps-grid");
      const empty = '<div class="empty">Прогов пока нет</div>';

      const byId = new Map(allApps.map((a) => [a.id, a]));
      const n = Math.max(1, Math.min(8, Number(CFG.quick_apps) || 4));
      // главные 4 кнопки берём из зарезервированного раздела «Быстрый доступ»
      const fast = categories.find((c) => c.id === "quick");
      const fastApps = (fast ? fast.apps || [] : [])
        .map((id) => byId.get(id)).filter(Boolean).slice(0, 4);
      const shown = fastApps.length ? fastApps : allApps.slice(0, n);
      quick.style.gridTemplateColumns = `repeat(${n},minmax(0,1fr))`;
      quick.innerHTML = shown.length ? shown.map(appButton).join("") : empty;
      bindApps(quick);
      fixIcons(quick);
      renderCatalog();
    } catch (e) {
      console.error(e);
    }
  }

  function renderCatalog() {
    const catalog = $("apps-catalog-grid");
    const filters = $("cat-filters");
    const empty = '<div class="empty">Прогов пока нет</div>';
    if (!allApps.length) {
      filters.innerHTML = "";
      catalog.innerHTML = empty;
      return;
    }

    filters.innerHTML = [
      `<button class="cat-chip ${activeCat === "__all__" ? "on" : ""}" data-cat="__all__">📦 Все</button>`,
      ...categories.map((c) =>
        `<button class="cat-chip ${activeCat === c.id ? "on" : ""}" data-cat="${esc(c.id)}">${esc(c.emoji || "📁")} ${esc(c.name)}</button>`),
    ].join("");
    filters.querySelectorAll("[data-cat]").forEach((b) =>
      b.addEventListener("click", (ev) => {
        ev.stopPropagation();
        activeCat = b.dataset.cat;
        armIdle();
        renderCatalog();
      })
    );

    const tiles = (list) => list.map(appButton).join("");
    const byId = new Map(allApps.map((a) => [a.id, a]));
    const idsInCats = new Set();
    categories.forEach((c) => (c.apps || []).forEach((id) => idsInCats.add(id)));
    let html = "";

    if (!categories.length) {
      html = tiles(allApps);
    } else if (activeCat === "__all__") {
      categories.forEach((c) => {
        const list = (c.apps || []).map((id) => byId.get(id)).filter(Boolean);
        if (!list.length) return;
        html += `<div class="cat-group-title">${esc(c.emoji || "📁")} ${esc(c.name)}</div>`;
        html += tiles(list);
      });
      const rest = allApps.filter((a) => !idsInCats.has(a.id));
      if (rest.length) {
        html += '<div class="cat-group-title">📦 Прочее</div>';
        html += tiles(rest);
      }
    } else {
      const c = categories.find((x) => x.id === activeCat);
      const list = c ? (c.apps || []).map((id) => byId.get(id)).filter(Boolean) : [];
      html = list.length ? tiles(list)
        : '<div class="cat-group-empty">В этом разделе пока пусто</div>';
    }

    catalog.innerHTML = html;
    bindApps(catalog);
    fixIcons(catalog);
  }

  /* ---------- микшер звука ---------- */
  let audioApps = [];
  let audioDevices = [];
  let audioCurrent = null;
  let audioLoading = false;

  function deviceShort(name) {
    return (name || "?").replace(/\s*\(.*\)$/, "").slice(0, 12);
  }

  function audioCard(a) {
    const dev = audioDevices.find((d) => d.id === a.device_id);
    return `<article class="mixer-item" data-id="${esc(a.id)}">
      <div class="slider-box">
        <input type="range" min="0" max="100" value="${a.volume ?? 0}" data-vol="${esc(a.id)}" aria-label="громкость ${esc(a.name)}">
      </div>
      <div class="mixer-icon">
        <img src="/api/audio/icon/${encodeURIComponent(a.id)}" alt="" data-aicon>
        <span>🔊</span>
      </div>
      <div class="mixer-name" title="${esc(a.name)}">${esc(a.name)}</div>
      <button class="dev-btn" data-dev="${esc(a.id)}" title="${esc(dev?.name || "устройство")}">${esc(deviceShort(dev?.name))}</button>
    </article>`;
  }

  function fixAudioIcons(track) {
    track.querySelectorAll("[data-aicon]").forEach((img) => {
      const fail = () => {
        img.style.display = "none";
        const sib = img.nextElementSibling;
        if (sib) sib.style.display = "block";
      };
      img.addEventListener("error", fail);
      if (img.complete && img.naturalWidth === 0) fail();
    });
  }

  function closeDeviceModal() {
    $("dev-modal").hidden = true;
  }

  function updateGlobalDevice() {
    const d = audioDevices.find((x) => x.id === audioCurrent?.id) || audioCurrent;
    $("global-dev-name").textContent = d ? deviceShort(d.name) : "устройство…";
    $("global-dev").title = "Общий вывод звука: " + (d?.name || "—");
    $("global-dev").classList.toggle("changed", !!audioCurrent);
  }

  $("global-dev").addEventListener("click", () => openDeviceModal("__global__"));

  async function openDeviceModal(appId) {
    const global = appId === "__global__";
    const app = global ? null : audioApps.find((a) => a.id === appId);
    $("dev-modal-app").textContent = global ? "весь звук ПК" : (app ? app.name : "");
    const activeId = global ? audioCurrent?.id : app?.device_id;
    const list = $("dev-modal-list");
    list.innerHTML = '<div class="empty">Загрузка устройств…</div>';
    $("dev-modal").hidden = false;
    armIdle();

    if (!audioDevices.length) {
      try {
        audioDevices = (await fetch("/api/audio/devices").then((r) => r.json())).devices || [];
      } catch {}
    }
    list.innerHTML = audioDevices.length
      ? audioDevices.map((d) => `
          <button class="dev-opt ${d.id === activeId ? "active" : ""}" data-device="${esc(d.id)}">
            ${esc(d.name)}
          </button>`).join("")
      : '<div class="empty">Устройств нет</div>';

    list.querySelectorAll("[data-device]").forEach((b) =>
      b.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const deviceId = b.dataset.device;
        const device = audioDevices.find((d) => d.id === deviceId);
        try {
          if (global) {
            // общий вывод для всей системы, а не для одного PID
            const res = await fetch("/api/audio/default-device", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ device_id: deviceId }),
            }).then((r) => r.json());
            if (res.ok) {
              audioCurrent = res.current || { id: deviceId, name: device?.name || deviceId };
              updateGlobalDevice();
            }
          } else {
            const r = await fetch("/api/audio/device", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ id: appId, device_id: deviceId }),
            });
            const res = await r.json();
            if (res.ok) {
              if (res.app && app) Object.assign(app, res.app);
              if (app) app.device_id = deviceId;
              const btn = document.querySelector(`[data-dev="${CSS.escape(appId)}"]`);
              if (btn && device) {
                btn.textContent = deviceShort(device.name);
                btn.title = device.name;
              }
              const slider = document.querySelector(`[data-vol="${CSS.escape(appId)}"]`);
              if (slider && res.app && res.app.volume != null) {
                // без dispatch input — иначе улетит лишний POST громкости
                slider.value = res.app.volume;
              }
            }
          }
          list.querySelectorAll(".dev-opt").forEach((o) =>
            o.classList.toggle("active", o.dataset.device === deviceId)
          );
        } catch {}
        closeDeviceModal();
        armIdle();
        // сессия может переехать с задержкой — перерисовываем микшер свежими данными
        setTimeout(loadAudio, 350);
        setTimeout(loadAudio, 1300);
      })
    );
  }

  $("dev-modal-close").addEventListener("click", closeDeviceModal);
  $("dev-modal").addEventListener("click", (ev) => {
    if (ev.target === $("dev-modal")) closeDeviceModal();
  });

  function bindAudio(track) {
    track.querySelectorAll("[data-vol]").forEach((input) => {
      let timer = null;
      const send = () => {
        clearTimeout(timer);
        timer = setTimeout(async () => {
          try {
            const res = await fetch("/api/audio/volume", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ id: input.dataset.vol, value: Number(input.value) }),
            }).then((r) => r.json());
            if (res.ok === false) setTimeout(loadAudio, 200);
          } catch {}
        }, 120);
      };
      input.addEventListener("input", send);
      input.addEventListener("change", send);
    });

    track.querySelectorAll("[data-dev]").forEach((btn) => {
      btn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        openDeviceModal(btn.dataset.dev);
      });
    });
  }

  function syncScrollbar() {
    const box = $("mixer-scroll");
    const bar = $("mixer-scrollbar");
    const over = box.scrollWidth - box.clientWidth;
    bar.classList.toggle("hidden", over <= 2);
    bar.max = Math.max(1, over);
    bar.value = box.scrollLeft;
  }

  $("mixer-scroll").addEventListener("scroll", syncScrollbar, { passive: true });
  $("mixer-scrollbar").addEventListener("input", (e) => {
    $("mixer-scroll").scrollLeft = Number(e.target.value);
  });
  window.addEventListener("resize", syncScrollbar);

  async function loadAudio() {
    if (audioLoading) return;
    audioLoading = true;
    try {
      const [s, d] = await Promise.all([
        fetch("/api/audio/sessions").then((r) => r.json()),
        fetch("/api/audio/devices").then((r) => r.json()),
      ]);
      audioApps = s.apps || [];
      audioDevices = d.devices || [];
      audioCurrent = s.current || null;
      updateGlobalDevice();
      const track = $("mixer-track");
      const scrollLeft = $("mixer-scroll").scrollLeft;
      track.innerHTML = audioApps.length
        ? audioApps.map(audioCard).join("")
        : '<div class="empty">Звучащих программ нет</div>';
      bindAudio(track);
      fixAudioIcons(track);
      $("mixer-scroll").scrollLeft = scrollLeft;
      syncScrollbar();
      sizeVerticalSliders();
    } catch (e) {
      console.error(e);
    } finally {
      audioLoading = false;
    }
  }

  /* ---------- управление музыкой ---------- */
  function mediaAppQuery() {
    const m = currentTrack();
    return m && m.app_id ? "?app=" + encodeURIComponent(m.app_id) : "";
  }

  async function mediaAction(action) {
    try {
      await fetch("/api/media/" + action + mediaAppQuery(), { method: "POST" });
    } catch (e) {
      console.error(e);
    }
  }
  $("btn-play").addEventListener("click", () => mediaAction("play_pause"));
  $("btn-next").addEventListener("click", () => mediaAction("next"));
  $("btn-prev").addEventListener("click", () => mediaAction("prev"));

  /* ---------- громкость только музыкального плеера ---------- */
  const vol = $("vol");
  let volTimer = null;
  async function loadVolume() {
    try {
      const r = await fetch("/api/media/volume" + mediaAppQuery());
      const d = await r.json();
      if (d.value == null) return;
      vol.value = d.value;
      $("vol-val").textContent = d.value + "%";
    } catch {}
  }
  vol.addEventListener("input", () => {
    $("vol-val").textContent = vol.value + "%";
    clearTimeout(volTimer);
    volTimer = setTimeout(async () => {
      try {
        await fetch("/api/media/volume", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            value: Number(vol.value),
            app: currentTrack()?.app_id || null,
          }),
        });
      } catch {}
    }, 120);
  });
  loadVolume();
  setInterval(loadVolume, 5000);

  /* ---------- связь ---------- */
  function setConn(on) {
    $("conn-dot").classList.toggle("on", on);
  }

  // ПК записал новые theme.css / settings.js — подхватываем без перезапуска.
  function reloadTheme(v) {
    const link = $("theme-link");
    if (link) link.href = `/theme.css?v=${v}`;
    const old = $("settings-script");
    if (old) old.remove();
    const s = document.createElement("script");
    s.id = "settings-script";
    s.src = `/settings.js?v=${v}`;
    s.onload = () => {
      CFG = window.PM_SETTINGS || CFG;
      sizeVerticalSliders();
    };
    document.body.appendChild(s);
  }

  function applyState(data) {
    if (data.stats) renderStats(data.stats);
    const tracks = data.media_list && data.media_list.length
      ? data.media_list : (data.media ? [data.media] : []);
    if (tracks.length) {
      let idx = state.mediaKey ? tracks.findIndex((t) => t.key === state.mediaKey) : -1;
      if (idx < 0) idx = 0;
      state.tracks = tracks;
      state.mediaIndex = idx;
      state.mediaKey = tracks[idx].key || null;
    } else {
      state.tracks = [];
      state.mediaIndex = 0;
      state.mediaKey = null;
    }
    renderMedia();
    if (data.notifications) renderNotifs(data.notifications);
    if (data.theme && data.theme !== state.theme) {
      state.theme = data.theme;
      reloadTheme(data.theme);
    }
    // ПК явно попросил обновиться (старт/будильник) — перечитаем списки сразу.
    if (data.refresh && data.refresh !== state.refresh) {
      state.refresh = data.refresh;
      loadApps();
      loadAudio();
      loadBatteries();
      sizeVerticalSliders();
    }
  }

  async function poll() {
    try {
      const r = await fetch("/api/state");
      applyState(await r.json());
      setConn(true);
    } catch {
      setConn(false);
    }
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    let pollTimer = null;
    ws.onopen = () => {
      setConn(true);
      if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
      poll(); // сразу свежие метрики после будильника/переподключения
    };
    ws.onmessage = (ev) => {
      try { applyState(JSON.parse(ev.data)); } catch {}
    };
    ws.onclose = () => {
      setConn(false);
      if (!pollTimer) pollTimer = setInterval(poll, 1500);
      setTimeout(connect, 3000);
    };
    ws.onerror = () => ws.close();
  }

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  connect();
  poll();
  loadApps();
  setInterval(loadApps, 30000);
  loadAudio();
  loadBatteries();
  setInterval(loadBatteries, 15000);
  sizeVerticalSliders();
  setTimeout(sizeVerticalSliders, 500);
})();
