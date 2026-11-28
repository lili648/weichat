// 识别页增强：每次识别成功后自动写入「识别记录」（不改动 app.js 原有交互）
(function () {
  const zhMap = new Map();
  let herbsPromise = null;

  function loadHerbs() {
    if (!herbsPromise) {
      herbsPromise = fetch("/api/herbs")
        .then(function (response) { return response.json(); })
        .then(function (data) {
          (data.herbs || []).forEach(function (herb) {
            if (herb.pinyin) zhMap.set(herb.pinyin, herb.zh);
            if (herb.en) zhMap.set(herb.en, herb.zh);
          });
          return zhMap;
        })
        .catch(function () { return zhMap; });
    }
    return herbsPromise;
  }

  function escapeHtml(value) {
    return String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function notice(text, saved) {
    const out = document.getElementById("out");
    if (!out) return;
    let node = document.getElementById("saveNote");
    if (!node) {
      node = document.createElement("p");
      node.id = "saveNote";
      node.className = "meta save-note";
      out.appendChild(node);
    }
    node.innerHTML = saved
      ? escapeHtml(text) + ' · <a href="/history">查看记录</a>'
      : escapeHtml(text);
  }

  function persist(data, image) {
    const source = data.topk || data.all || [];
    const topk = source.slice(0, 5).map(function (item) {
      return {
        zh: item.zh || zhMap.get(item.en) || "",
        en: item.en || "",
        prob: item.prob,
      };
    });
    if (!topk.length) return;

    const form = new FormData();
    form.append("image", image, image.name || "upload.jpg");
    form.append(
      "result",
      JSON.stringify({
        topk: topk,
        elapsed_ms: data.elapsed_ms || data.latency_ms || null,
      })
    );

    fetch("/api/history", { method: "POST", body: form })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        notice(payload && payload.ok ? "已保存到识别记录" : "识别成功，但记录保存失败", !!(payload && payload.ok));
      })
      .catch(function () {
        notice("识别成功，但记录保存失败", false);
      });
  }

  const nativeFetch = window.fetch ? window.fetch.bind(window) : null;
  if (!nativeFetch) return;

  window.fetch = function (input, init) {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    const promise = nativeFetch(input, init);
    if (url.indexOf("/api/predict") === -1) return promise;

    const body = init && init.body;
    const image = body instanceof FormData ? body.get("image") : null;

    promise
      .then(function (response) {
        if (!response.ok || !response.clone) return;
        response
          .clone()
          .json()
          .then(function (data) {
            if (!data || !data.ok || !image) return;
            loadHerbs().then(function () { persist(data, image); });
          })
          .catch(function () {});
      })
      .catch(function () {});

    return promise;
  };
})();
