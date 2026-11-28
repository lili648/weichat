// 识别记录页：搜索筛选、同药材合并、详情弹层、导出报告
(function () {
  const seedNode = document.getElementById("recSeed");
  const list = document.getElementById("recList");
  const emptyBox = document.getElementById("recEmpty");
  const totalChip = document.getElementById("recTotal");
  const clearBtn = document.getElementById("recClear");
  const tip = document.getElementById("recTip");

  function setTip(msg, state) {
    if (!tip) return;
    tip.textContent = msg;
    tip.dataset.state = state || "ok";
    clearTimeout(setTip._t);
    setTip._t = setTimeout(function () {
      if (tip) { tip.textContent = ""; delete tip.dataset.state; }
    }, 6000);
  }
  const searchInput = document.getElementById("recSearch");
  const confSelect = document.getElementById("recConf");
  const groupToggle = document.getElementById("recGroup");
  const filterTip = document.getElementById("recFilterTip");
  if (!list) return;

  const modal = document.getElementById("recModal");
  const rmTitle = document.getElementById("rmTitle");
  const rmSub = document.getElementById("rmSub");
  const rmBody = document.getElementById("rmBody");
  const rmPrint = document.getElementById("rmPrint");
  const rmAsk = document.getElementById("rmAsk");

  // 导出报告：手机端必须保持单页跳转（新标签页在微信/手机浏览器中返回会落到空白页），
  // 桌面端才额外开新标签，避免离开记录页。
  if (rmPrint) {
    rmPrint.addEventListener("click", function (ev) {
      const href = rmPrint.getAttribute("href") || "";
      if (!href || href === "#") {
        ev.preventDefault();
        return;
      }
      const ua = navigator.userAgent || "";
      const isMobile =
        /Android|iPhone|iPad|iPod|Mobile|HarmonyOS|MicroMessenger|WeChat/i.test(ua) ||
        (window.matchMedia && window.matchMedia("(max-width: 820px)").matches);
      if (!isMobile) {
        ev.preventDefault();
        window.open(href, "_blank", "noopener");
      }
    });
  }

  let records = [];
  try {
    records = JSON.parse((seedNode && seedNode.textContent) || "[]");
  } catch (e) {
    records = [];
  }
  if (!Array.isArray(records)) records = [];

  const catalog = {};
  let current = null;
  let askAbort = null;

  function loadCatalog() {
    return fetch("/api/herbs")
      .then(function (r) { return r.json(); })
      .then(function (d) {
        (d.herbs || []).forEach(function (h) { catalog[h.pinyin] = h; });
        if (current) fillProfile(current);
      })
      .catch(function () {});
  }

  function profileOf(record) {
    const top = record.top || {};
    const hit = catalog[top.en || ""];
    return (hit && hit.profile) || {};
  }

  function loadCatalogOnce() {
    if (!Object.keys(catalog).length) loadCatalog();
  }
  loadCatalogOnce();

  function escapeHtml(value) {
    return String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  function percent(prob) {
    const value = Number(prob);
    return isFinite(value) ? (value * 100).toFixed(1) + "%" : "—";
  }

  function thumbUrl(record) {
    return "/history/thumb/" + encodeURIComponent(record.thumb || "");
  }

  function confLevel(prob) {
    const v = Number(prob) || 0;
    if (v >= 0.85) return "high";
    if (v >= 0.6) return "mid";
    return "low";
  }

  // ---------------- 筛选 ----------------
  function filterRecords() {
    const kw = (searchInput && searchInput.value || "").trim().toLowerCase();
    const level = confSelect ? confSelect.value : "all";
    return records.filter(function (record) {
      const top = record.top || (record.topk && record.topk[0]) || {};
      if (level !== "all" && confLevel(top.prob) !== level) return false;
      if (!kw) return true;
      const hay = [
        top.zh, top.en, record.filename, record.ts,
        (record.topk || []).map(function (i) { return (i.zh || "") + " " + (i.en || ""); }).join(" ")
      ].join(" ").toLowerCase();
      return hay.indexOf(kw) !== -1;
    });
  }

  // ---------------- 渲染 ----------------
  function row(record, options) {
    const opts = options || {};
    const top = record.top || (record.topk && record.topk[0]) || {};
    const others = (record.topk || [])
      .slice(1, 5)
      .map(function (item) {
        return "<span>" + escapeHtml(item.zh || item.en) + " " + percent(item.prob) + "</span>";
      })
      .join("");

    const li = document.createElement("li");
    li.className = "rec-item";
    li.dataset.id = record.id || "";
    li.tabIndex = 0;
    li.innerHTML =
      '<a class="rec-photo" href="' + thumbUrl(record) + '" target="_blank" rel="noopener" data-stop="1">' +
      '<img src="' + thumbUrl(record) + '" alt="' + escapeHtml(record.filename) + '" loading="lazy">' +
      "</a>" +
      '<div class="rec-main">' +
      '<div class="rec-head">' +
      '<span class="rec-title">' + escapeHtml(top.zh || top.en || "未知") + "</span>" +
      '<span class="rec-prob lv-' + confLevel(top.prob) + '">' + percent(top.prob) + "</span>" +
      (opts.count ? '<span class="rec-count">共 ' + opts.count + " 次</span>" : "") +
      "</div>" +
      (others ? '<div class="rec-others">' + others + "</div>" : "") +
      '<div class="rec-meta">' +
      escapeHtml(record.ts || "") +
      " · " + escapeHtml(record.filename || "未命名图片") +
      (record.size_kb ? " · " + escapeHtml(record.size_kb) + " KB" : "") +
      (record.elapsed_ms ? " · " + escapeHtml(record.elapsed_ms) + " ms" : "") +
      "</div>" +
      '<div class="rec-hint">点击查看详细报告 →</div>' +
      "</div>";

    li.addEventListener("click", function (event) {
      if (event.target.closest("[data-stop]")) return;
      openDetail(record);
    });
    li.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openDetail(record);
      }
    });
    return li;
  }

  function render() {
    const items = filterRecords();
    list.innerHTML = "";

    if (groupToggle && groupToggle.checked) {
      const buckets = {};
      const order = [];
      items.forEach(function (record) {
        const top = record.top || {};
        const key = top.en || top.zh || "unknown";
        if (!buckets[key]) { buckets[key] = []; order.push(key); }
        buckets[key].push(record);
      });
      order.forEach(function (key) {
        const group = buckets[key].slice().sort(function (a, b) {
          return (Number((b.top || {}).prob) || 0) - (Number((a.top || {}).prob) || 0);
        });
        list.appendChild(row(group[0], { count: group.length }));
        if (group.length > 1) {
          group.slice(1).forEach(function (record) {
            const extra = row(record);
            extra.classList.add("rec-sub");
            list.appendChild(extra);
          });
        }
      });
    } else {
      items.forEach(function (record) {
        list.appendChild(row(record));
      });
    }

    const hasAny = items.length > 0;
    if (emptyBox) {
      emptyBox.hidden = hasAny;
      const reMsg = document.getElementById("reMsg");
      const reBtn = document.getElementById("reBtn");
      const reTitle = emptyBox.querySelector(".re-title");
      if (!hasAny && records.length) {
        if (reTitle) reTitle.textContent = "没有符合条件的记录";
        if (reMsg) reMsg.textContent = "试试放宽置信度筛选，或清空搜索关键词。";
        if (reBtn) reBtn.hidden = true;
      } else if (!hasAny) {
        if (reTitle) reTitle.textContent = "还没有识别记录";
        if (reMsg) reMsg.textContent = "去「照片识别」页上传一张中药饮片照片，识别成功后会自动留档在这里。";
        if (reBtn) reBtn.hidden = false;
      }
    }
    if (totalChip) totalChip.textContent = "共 " + records.length + " 条记录";
    if (filterTip) {
      filterTip.textContent = items.length === records.length ? "" : "筛选后 " + items.length + " / " + records.length + " 条";
    }
    if (clearBtn) clearBtn.disabled = records.length === 0;
  }

  // ---------------- 详情弹层 ----------------
  function fillProfile(record) {
    const box = rmBody.querySelector("#rmProfile");
    if (!box) return;
    const p = profileOf(record);
    if (!p || !Object.keys(p).length) {
      box.innerHTML = '<p class="rm-empty">档案未收录该药材的详细条目。</p>';
      return;
    }
    const tags = (p.functions || []).map(function (f) { return "<span>" + escapeHtml(f) + "</span>"; }).join("");
    const apps = (p.applications || []).map(function (a) { return "<li>" + escapeHtml(a) + "</li>"; }).join("");
    box.innerHTML =
      '<dl class="rm-facts">' +
      (p.alias ? "<dt>别名</dt><dd>" + escapeHtml(p.alias) + "</dd>" : "") +
      (p.category ? "<dt>类别</dt><dd>" + escapeHtml(p.category) + "</dd>" : "") +
      (p.nature ? "<dt>性味归经</dt><dd>" + escapeHtml(p.nature) + "</dd>" : "") +
      "</dl>" +
      (tags ? '<div class="rm-tags">' + tags + "</div>" : "") +
      (apps ? '<ul class="rm-list">' + apps + "</ul>" : "") +
      (p.usage ? '<p class="rm-line"><b>用法用量</b>' + escapeHtml(p.usage) + "</p>" : "") +
      (p.caution ? '<p class="rm-line rm-caution"><b>使用注意</b>' + escapeHtml(p.caution) + "</p>" : "");
  }

  function openDetail(record) {
    if (!modal) return;
    current = record;
    const top = record.top || (record.topk && record.topk[0]) || {};
    if (rmTitle) rmTitle.textContent = top.zh || top.en || "未知药材";
    if (rmSub) {
      rmSub.textContent = [
        top.en || "",
        "置信度 " + percent(top.prob),
        record.ts || ""
      ].filter(Boolean).join(" · ");
    }
    if (rmPrint) rmPrint.href = "/history/record/" + encodeURIComponent(record.id || "");

    const candidates = (record.topk || []).map(function (item) {
      const width = Math.max(0, Math.min(100, (Number(item.prob) || 0) * 100));
      return (
        '<li><span class="rm-cn">' + escapeHtml(item.zh || item.en) + "</span>" +
        '<span class="rm-bar"><span style="width:' + width.toFixed(1) + '%"></span></span>' +
        '<span class="rm-cp">' + percent(item.prob) + "</span></li>"
      );
    }).join("");

    if (rmBody) {
      rmBody.innerHTML =
        '<div class="rm-top">' +
        '<img class="rm-img" src="' + thumbUrl(record) + '" alt="' + escapeHtml(record.filename) + '">' +
        '<dl class="rm-meta">' +
        "<dt>识别时间</dt><dd>" + escapeHtml(record.ts || "—") + "</dd>" +
        "<dt>原始文件</dt><dd>" + escapeHtml(record.filename || "—") + "</dd>" +
        "<dt>文件大小</dt><dd>" + (record.size_kb ? escapeHtml(record.size_kb) + " KB" : "—") + "</dd>" +
        "<dt>推理耗时</dt><dd>" + (record.elapsed_ms ? escapeHtml(record.elapsed_ms) + " ms" : "—") + "</dd>" +
        "<dt>记录编号</dt><dd class='rm-mono'>" + escapeHtml(record.id || "—") + "</dd>" +
        "</dl></div>" +
        (candidates ? '<section class="rm-sec"><h3>候选结果</h3><ul class="rm-cand">' + candidates + "</ul></section>" : "") +
        '<section class="rm-sec"><h3>药材档案</h3><div id="rmProfile"><p class="rm-empty">加载中…</p></div></section>' +
        '<section class="rm-sec"><h3>AI 药师解读</h3>' +
        '<div class="rm-ai" id="rmAi"><p class="rm-empty">点击右下角「AI 药师解读」生成说明，生成后可继续追问。</p></div>' +
        '<div class="ai-thread rm-thread" id="rmThread" hidden></div>' +
        '<form class="ai-ask rm-askform" id="rmAskForm" hidden>' +
        '<input id="rmAskInput" type="text" autocomplete="off" maxlength="300" placeholder="继续追问，例如：这味药能和枸杞一起泡水吗？">' +
        '<button id="rmAskSend" type="submit">追问</button>' +
        "</form></section>";
    }
    fillProfile(record);
    resetAsk();
    resetAskThread();
    modal.hidden = false;
    document.body.classList.add("rm-open");
  }

  function closeDetail() {
    if (!modal) return;
    if (askAbort) { try { askAbort.abort(); } catch (e) {} askAbort = null; }
    resetAskThread();
    modal.hidden = true;
    document.body.classList.remove("rm-open");
    current = null;
  }

  // ---------------- AI 追问（多轮） ----------------
  const askState = { history: [], asking: false };

  function askThread() { return document.getElementById("rmThread"); }
  function askForm() { return document.getElementById("rmAskForm"); }

  function scrollAskThread() {
    const thread = askThread();
    if (thread) thread.scrollTop = thread.scrollHeight;
    if (rmBody) rmBody.scrollTop = rmBody.scrollHeight;
  }

  function askBubble(tag, text) {
    const thread = askThread();
    if (!thread) return null;
    thread.hidden = false;
    const turn = document.createElement("div");
    turn.className = "ai-turn";
    const label = document.createElement("span");
    label.className = "ai-turn-tag";
    label.textContent = tag;
    const content = document.createElement("div");
    content.className = "ai-turn-text";
    content.textContent = text;
    turn.appendChild(label);
    turn.appendChild(content);
    thread.appendChild(turn);
    scrollAskThread();
    return content;
  }

  function revealAskForm() {
    const form = askForm();
    if (form) form.hidden = false;
  }

  function resetAskThread() {
    askState.history = [];
    askState.asking = false;
    const thread = askThread();
    if (thread) { thread.innerHTML = ""; thread.hidden = true; }
    const form = askForm();
    if (form) {
      form.hidden = true;
      const input = form.querySelector("input");
      if (input) input.value = "";
      const btn = form.querySelector("button");
      if (btn) btn.disabled = false;
    }
  }

  function askStream(question, onDelta) {
    const top = current.top || (current.topk && current.topk[0]) || {};
    const controller = new AbortController();
    askAbort = controller;
    return fetch("/api/llm/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        zh: top.zh || "",
        pinyin: top.en || "",
        prob: top.prob || 0,
        question: question,
        history: askState.history.slice(0, -1)
      }),
      signal: controller.signal
    }).then(function (resp) {
      if (!resp.ok || !resp.body) throw new Error("HTTP " + resp.status);
      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let failed = "";
      function pump() {
        return reader.read().then(function (res) {
          if (res.done) {
            if (failed) throw new Error(failed);
            return;
          }
          buffer += decoder.decode(res.value, { stream: true });
          const parts = buffer.split("\n");
          buffer = parts.pop();
          for (let i = 0; i < parts.length; i += 1) {
            const line = parts[i].trim();
            const tag = "da" + "ta:";
            if (line.indexOf(tag) === 0) {
              try {
                const ev = JSON.parse(line.slice(5).trim());
                if (ev.error) failed = String(ev.error);
                else if (ev.delta) onDelta(ev.delta);
              } catch (e) {}
            }
          }
          return pump();
        });
      }
      return pump();
    });
  }

  function resetAsk() {
    if (!rmAsk) return;
    rmAsk.disabled = false;
    rmAsk.textContent = "AI 药师解读";
  }

  function askAI() {
    if (!current || !rmAsk) return;
    const box = document.getElementById("rmAi");
    const top = current.top || {};
    resetAskThread();
    rmAsk.disabled = true;
    rmAsk.textContent = "生成中…";
    if (box) box.innerHTML = '<p class="rm-empty">正在请求本地大模型…</p>';

    const controller = new AbortController();
    askAbort = controller;
    let acc = "";

    fetch("/api/llm/explain", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ zh: top.zh || "", pinyin: top.en || "", prob: top.prob || 0 }),
      signal: controller.signal
    })
      .then(function (resp) {
        if (!resp.ok || !resp.body) throw new Error("HTTP " + resp.status);
        const reader = resp.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";
        function pump() {
          return reader.read().then(function (res) {
            if (res.done) return;
            buffer += decoder.decode(res.value, { stream: true });
            const lines = buffer.split("\n");
            buffer = lines.pop();
            lines.forEach(function (line) {
              line = line.trim();
              if (!line.indexOf("data:")) {
                const payload = line.slice(5).trim();
                if (!payload) return;
                try {
                  const ev = JSON.parse(payload);
                  if (ev.delta) {
                    acc += ev.delta;
                    if (box) box.innerHTML = '<p class="rm-ai-text">' + escapeHtml(acc) + "</p>";
                  }
                  if (ev.error && box) box.innerHTML = '<p class="rm-empty">解读失败：' + escapeHtml(ev.error) + "</p>";
                } catch (e) {}
              }
            });
            return pump();
          });
        }
        return pump();
      })
      .catch(function (err) {
        if (err && err.name === "AbortError") return;
        if (box) box.innerHTML = '<p class="rm-empty">解读失败，请确认 Ollama 与本地大模型是否就绪。</p>';
      })
      .then(function () {
        rmAsk.disabled = false;
        rmAsk.textContent = acc ? "重新生成" : "AI 药师解读";
        if (acc) revealAskForm();
        askAbort = null;
      });
  }

  if (modal) {
    modal.addEventListener("click", function (event) {
      if (event.target.closest("[data-rm-close]") || event.target === modal) closeDetail();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !modal.hidden) closeDetail();
    });
  }
  function sendAsk(question) {
    const text = (question || "").trim();
    if (!text || !current || askState.asking) return;
    const form = askForm();
    const input = form ? form.querySelector("input") : null;
    const btn = form ? form.querySelector("button") : null;
    askBubble("\u95ee", text);
    askState.history.push({ role: "user", content: text });
    const answer = askBubble("\u7b54", "\u2026");
    if (input) input.value = "";
    if (btn) btn.disabled = true;
    askState.asking = true;
    let acc = "";
    askStream(text, function (delta) {
      acc += delta;
      if (answer) answer.textContent = acc;
      scrollAskThread();
    })
      .then(function () {
        if (acc) askState.history.push({ role: "assistant", content: acc });
        else if (answer) answer.textContent = "（没有返回内容）";
      })
      .catch(function (err) {
        if (err && err.name === "AbortError") return;
        if (answer) answer.textContent = "追问失败：" + (err && err.message ? err.message : String(err));
      })
      .then(function () {
        askState.asking = false;
        if (btn) btn.disabled = false;
        askAbort = null;
        scrollAskThread();
      });
  }

  if (rmAsk) rmAsk.addEventListener("click", askAI);
  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!form || form.id !== "rmAskForm") return;
    event.preventDefault();
    const input = form.querySelector("input");
    sendAsk(input ? input.value : "");
  });

  // ---------------- 筛选事件 ----------------
  if (searchInput) {
    let timer = null;
    searchInput.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(render, 120);
    });
  }
  if (confSelect) confSelect.addEventListener("change", render);
  if (groupToggle) groupToggle.addEventListener("change", render);

  // ---------------- 清空 ----------------
  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      if (!records.length) return;
      if (!window.confirm("将删除本机保存的 " + records.length + " 条识别记录及其缩略图，是否继续？")) return;
      clearBtn.disabled = true;
      fetch("/api/history/clear", { method: "POST" })
        .then(function (response) { return response.json(); })
        .then(function (data) {
          if (data && data.ok) {
            records = [];
            render();
            setTip("已清空 " + (data.cleared || 0) + " 条记录", "ok");
          } else {
            setTip("清空失败，请稍后重试", "err");
            clearBtn.disabled = false;
          }
        })
        .catch(function () {
          setTip("清空失败，请检查服务是否在运行", "err");
          clearBtn.disabled = false;
        });
    });
  }

  render();
})();
