// 药材「药品详情 / 主要功用」公共组件：首页图鉴与识别结果共用同一份弹层
(function () {
  const modal = document.getElementById("herbModal");
  if (!modal) return;

  const titleEl = document.getElementById("hmTitle");
  const subEl = document.getElementById("hmSub");
  const factsEl = document.getElementById("hmFacts");
  const funcsEl = document.getElementById("hmFuncs");
  const appsEl = document.getElementById("hmApps");
  const usageEl = document.getElementById("hmUsage");
  const cautionEl = document.getElementById("hmCaution");
  const bodyEl = document.getElementById("hmBody");
  const closeBtn = modal.querySelector(".hm-close");

  const byPinyin = {};
  let catalogPromise = null;
  let lastFocus = null;

  function indexCatalog(data) {
    ((data && data.herbs) || []).forEach(function (item) {
      if (!item) return;
      const key = String(item.pinyin || item.en || "").toLowerCase();
      if (key) byPinyin[key] = item;
    });
  }

  function load() {
    if (!catalogPromise) {
      catalogPromise = fetch("/api/herbs")
        .then(function (response) { return response.json(); })
        .then(function (data) { indexCatalog(data); return byPinyin; })
        .catch(function () { return byPinyin; });
    }
    return catalogPromise;
  }

  function fillFacts(pairs) {
    factsEl.textContent = "";
    pairs.forEach(function (pair) {
      if (!pair[1]) return;
      const dt = document.createElement("dt");
      dt.textContent = pair[0];
      const dd = document.createElement("dd");
      dd.textContent = pair[1];
      factsEl.appendChild(dt);
      factsEl.appendChild(dd);
    });
  }

  function fillList(node, values, fallback) {
    node.textContent = "";
    const list = Array.isArray(values) ? values.filter(Boolean) : [];
    const items = list.length ? list : [fallback];
    items.forEach(function (text) {
      const li = document.createElement("li");
      li.textContent = text;
      node.appendChild(li);
    });
  }

  function fillTags(node, values) {
    node.textContent = "";
    const list = Array.isArray(values) ? values.filter(Boolean) : [];
    if (!list.length) {
      const tag = document.createElement("span");
      tag.className = "hm-tag hm-tag-empty";
      tag.textContent = "暂无记录";
      node.appendChild(tag);
      return;
    }
    list.forEach(function (text) {
      const tag = document.createElement("span");
      tag.className = "hm-tag";
      tag.textContent = text;
      node.appendChild(tag);
    });
  }

  function open(pinyin, nameFallback) {
    const key = String(pinyin || "").toLowerCase();
    lastFocus = document.activeElement;
    load().then(function () {
      const item = byPinyin[key] || {};
      const profile = item.profile || {};

      titleEl.textContent = item.zh || nameFallback || "药材详情";
      subEl.textContent = [key || item.pinyin, profile.category].filter(Boolean).join(" · ") || "—";

      fillFacts([
        ["别名", profile.alias],
        ["类别", profile.category],
        ["性味归经", profile.nature],
        ["样本图", item.samples ? item.samples + " 张" : ""],
      ]);
      fillTags(funcsEl, profile.functions);
      fillList(appsEl, profile.applications, "暂无应用记录");
      usageEl.textContent = profile.usage || "—";
      cautionEl.textContent = profile.caution || "—";

      modal.hidden = false;
      document.body.classList.add("hm-open");
      bodyEl.scrollTop = 0;
      if (closeBtn) closeBtn.focus();
    });
  }

  function close() {
    if (modal.hidden) return;
    modal.hidden = true;
    document.body.classList.remove("hm-open");
    if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
  }

  // 把某个拼音对应的主要功用摘要填进指定节点，并把按钮挂上详情入口
  function attach(pinyin, name, summaryEl, buttonEl) {
    if (buttonEl) {
      buttonEl.dataset.herbDetail = pinyin || "";
      buttonEl.dataset.herbName = name || "";
    }
    return load().then(function () {
      const item = byPinyin[String(pinyin || "").toLowerCase()] || {};
      const profile = item.profile || {};
      if (summaryEl) summaryEl.textContent = profile.summary || "暂无功用记录";
      return profile;
    });
  }

  document.addEventListener("click", function (event) {
    const trigger = event.target.closest("[data-herb-detail]");
    if (!trigger) return;
    event.preventDefault();
    open(trigger.dataset.herbDetail, trigger.dataset.herbName);
  });

  modal.addEventListener("click", function (event) {
    if (event.target.closest("[data-close]")) close();
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") close();
  });

  window.HerbDetail = { open: open, close: close, attach: attach, load: load };

  // 预热：打开页面即取一次，点开详情时无需等待
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", load);
  } else {
    load();
  }
})();
