// 图鉴／药材详情的 AI 药师解读：复用 /api/llm/explain 与 /api/llm/chat，
// 交互与视觉（ai-* 样式）与首页识别结果区的 AI 面板保持一致。
(function () {
  const modal = document.getElementById("herbModal");
  const panel = document.getElementById("hdAiPanel");
  if (!modal || !panel) return;

  const titleEl = document.getElementById("hmTitle");
  const bodyEl = document.getElementById("hmBody");
  const textBox = document.getElementById("hdAiText");
  const tipBox = document.getElementById("hdAiTip");
  const form = document.getElementById("hdAiForm");
  const input = document.getElementById("hdAiQ");
  const sendBtn = document.getElementById("hdAiSend");
  const thread = document.getElementById("hdAiThread");
  const subject = document.getElementById("hdAiSubject");
  const regenBtn = document.getElementById("hdAiRegen");

  const state = { zh: "", pinyin: "", prob: null, history: [], generating: false, seq: 0 };
  let statusPromise = null;
  let lastKey = "";
  let lastAt = 0;

  function percent(value) {
    if (typeof value !== "number" || !isFinite(value)) return "";
    return " · 置信度 " + (value * 100).toFixed(1) + "%";
  }

  function showTip(message) {
    if (!message) {
      tipBox.textContent = "";
      tipBox.hidden = true;
      return;
    }
    tipBox.textContent = message;
    tipBox.hidden = false;
  }

  function llmStatus() {
    if (!statusPromise) {
      statusPromise = fetch("/api/llm/status", { headers: { Accept: "application/json" } })
        .then(function (response) {
          return response && response.ok ? response.json() : null;
        })
        .catch(function () {
          return null;
        });
    }
    return statusPromise;
  }

  // 逐块读取 SSE：每行形如 `data: {"delta":"..."}` 或 `data: {"error":"..."}`
  function streamPost(url, payload, onDelta) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }).then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      if (!response.body || !response.body.getReader) throw new Error("浏览器不支持流式输出");

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      function pump() {
        return reader.read().then(function (chunk) {
          if (chunk.done) return;
          buffer += decoder.decode(chunk.value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";
          for (let i = 0; i < lines.length; i += 1) {
            const line = lines[i].replace(/\r$/, "");
            if (line.indexOf("data:") !== 0) continue;
            let event = null;
            try {
              event = JSON.parse(line.slice(5).trim());
            } catch (err) {
              continue;
            }
            if (!event) continue;
            if (event.error) throw new Error(event.error);
            if (event.delta) onDelta(event.delta);
          }
          return pump();
        });
      }

      return pump();
    });
  }

  function scrollThread() {
    if (thread) thread.scrollTop = thread.scrollHeight;
  }

  function scrollBottom() {
    scrollThread();
    if (bodyEl) bodyEl.scrollTop = bodyEl.scrollHeight;
  }

  function bubble(tag, text) {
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
    scrollBottom();
    return content;
  }

  function resetPanel() {
    panel.hidden = false;
    form.hidden = true;
    thread.innerHTML = "";
    textBox.textContent = "";
    textBox.className = "ai-text";
    state.history = [];
    showTip("");
  }

  function currentZh(fallback) {
    const name = (fallback || "").trim();
    if (name) return name;
    const shown = titleEl ? (titleEl.textContent || "").trim() : "";
    return shown === "—" ? "" : shown;
  }

  async function explain() {
    if (state.generating) return;
    if (!state.zh && !state.pinyin) return;

    state.seq += 1;
    const seq = state.seq;
    resetPanel();
    subject.textContent = (state.zh || state.pinyin) + percent(state.prob);

    const info = await llmStatus();
    if (seq !== state.seq) return;
    if (!info || info.ready === false) {
      showTip(
        "本机大模型未就绪：请确认 Ollama 正在运行且已拉取模型（ollama pull qwen2.5:7b-instruct）。图鉴浏览与药材详情不受影响。"
      );
      return;
    }

    state.generating = true;
    regenBtn.disabled = true;
    textBox.className = "ai-text typing";
    textBox.textContent = "";

    let acc = "";
    try {
      await streamPost(
        "/api/llm/explain",
        { zh: state.zh, pinyin: state.pinyin, prob: state.prob },
        function (delta) {
          if (seq !== state.seq) return;
          acc += delta;
          textBox.textContent = acc;
        }
      );
      if (seq !== state.seq) return;
      if (acc) {
        form.hidden = false;
      } else {
        showTip("模型没有返回内容，可点「重新生成」再试一次。");
      }
    } catch (err) {
      if (seq === state.seq) {
        showTip("生成失败：" + (err && err.message ? err.message : err));
      }
    } finally {
      if (seq === state.seq) {
        state.generating = false;
        regenBtn.disabled = false;
        textBox.className = "ai-text";
      }
    }
  }

  async function ask(question) {
    const text = (question || "").trim();
    if (!text) return;
    if (!state.zh && !state.pinyin) return;
    if (sendBtn.disabled) return;

    state.history.push({ role: "user", content: text });
    bubble("问", text);
    const answer = bubble("答", "…");
    input.value = "";
    sendBtn.disabled = true;

    let acc = "";
    try {
      await streamPost(
        "/api/llm/chat",
        {
          zh: state.zh,
          pinyin: state.pinyin,
          prob: state.prob,
          question: text,
          history: state.history
        },
        function (delta) {
          acc += delta;
          answer.textContent = acc;
          scrollThread();
        }
      );
      if (acc) {
        state.history.push({ role: "assistant", content: acc });
      } else {
        answer.textContent = "（没有返回内容）";
      }
    } catch (err) {
      answer.textContent = "生成失败：" + (err && err.message ? err.message : err);
    } finally {
      sendBtn.disabled = false;
      scrollBottom();
      input.focus();
    }
  }

  function begin(pinyin, nameFallback) {
    const zh = currentZh(nameFallback);
    const key = (pinyin || "") + "|" + zh;
    const now = Date.now();
    if (key === lastKey && now - lastAt < 150) return;
    lastKey = key;
    lastAt = now;

    state.zh = zh;
    state.pinyin = (pinyin || "").trim();
    state.prob = null;
    state.history = [];
    state.generating = false;
    state.seq += 1;
    regenBtn.disabled = false;
    explain();
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    ask(input.value);
  });

  regenBtn.addEventListener("click", function () {
    explain();
  });

  // 图鉴卡片点击：herb_detail.js 的监听器已同步完成弹层填充，这里接着接入 AI
  document.addEventListener("click", function (event) {
    const trigger = event.target.closest ? event.target.closest("[data-herb-detail]") : null;
    if (!trigger) return;
    begin(trigger.dataset.herbDetail || "", trigger.dataset.herbName || "");
  });

  // 程序化调用 HerbDetail.open 的场景（如识别结果页跳转）
  function hook() {
    const hd = window.HerbDetail;
    if (!hd || typeof hd.open !== "function" || hd.__aiDetailHooked) return;
    const original = hd.open;
    hd.open = function (pinyin, nameFallback) {
      const result = original.apply(this, arguments);
      begin(pinyin, nameFallback);
      return result;
    };
    hd.__aiDetailHooked = true;
  }

  hook();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", hook);
  }

  window.HerbAiDetail = { explain: explain, ask: ask, reset: resetPanel, hook: hook };
})();
