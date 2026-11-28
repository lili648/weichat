// AI 药师：识别成功后调用本机 Qwen2.5-7B 流式生成解读，并支持围绕该药材追问。
// 独立于 app.js / recognize.js，只拦截 /api/predict 的成功响应取值，不改变原有识别逻辑。
(function () {
  const panel = document.getElementById("aiPanel");
  if (!panel || !window.fetch) return;

  const textBox = document.getElementById("aiText");
  const tipBox = document.getElementById("aiTip");
  const form = document.getElementById("aiForm");
  const input = document.getElementById("aiQ");
  const sendBtn = document.getElementById("aiSend");
  const thread = document.getElementById("aiThread");
  const subject = document.getElementById("aiSubject");
  const regenBtn = document.getElementById("aiRegen");
  const statusChip = document.querySelector(".ai-chip");
  const READY = !!(statusChip && statusChip.dataset.state === "on");

  const state = { zh: "", pinyin: "", prob: null, history: [] };

  function showTip(message) {
    tipBox.textContent = message;
    tipBox.hidden = false;
  }

  function percent(value) {
    return typeof value === "number" ? " · 置信度 " + (value * 100).toFixed(1) + "%" : "";
  }

  // ---------------------------------------------------------------- SSE 读取
  function streamPost(url, payload, onDelta) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }).then(function (response) {
      if (!response.ok) {
        return response
          .json()
          .catch(function () { return {}; })
          .then(function (data) {
            throw new Error(data.error || "请求失败（" + response.status + "）");
          });
      }
      if (!response.body || !response.body.getReader) throw new Error("浏览器不支持流式输出");

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      function pump() {
        return reader.read().then(function (chunk) {
          if (chunk.done) return;
          buffer += decoder.decode(chunk.value, { stream: true });
          let cut;
          while ((cut = buffer.indexOf("\n\n")) >= 0) {
            const line = buffer.slice(0, cut).trim();
            buffer = buffer.slice(cut + 2);
            if (line.indexOf("data:") !== 0) continue;
            let event;
            try {
              event = JSON.parse(line.slice(5).trim());
            } catch (err) {
              continue;
            }
            if (event.error) throw new Error(event.error);
            if (event.delta) onDelta(event.delta);
          }
          return pump();
        });
      }
      return pump();
    });
  }

  // ---------------------------------------------------------------- 一次解读
  let generating = false;

  function explain() {
    if (generating || (!state.zh && !state.pinyin)) return;
    panel.hidden = false;
    form.hidden = true;
    tipBox.hidden = true;
    thread.innerHTML = "";
    state.history = [];

    if (!READY) {
      textBox.className = "ai-text";
      textBox.textContent = "";
      showTip("本机大模型未就绪：请确认 Ollama 正在运行且已拉取模型（ollama pull qwen2.5:7b-instruct）。识别功能不受影响。");
      return;
    }

    generating = true;
    regenBtn.disabled = true;
    textBox.className = "ai-text typing";
    textBox.textContent = "";
    let acc = "";

    streamPost("/api/llm/explain", { zh: state.zh, pinyin: state.pinyin, prob: state.prob }, function (delta) {
      acc += delta;
      textBox.textContent = acc;
    })
      .then(function () {
        if (!acc.trim()) showTip("模型没有返回内容，可点「重新生成」再试一次。");
        form.hidden = false;
      })
      .catch(function (err) {
        showTip("生成失败：" + err.message);
      })
      .then(function () {
        generating = false;
        regenBtn.disabled = false;
        textBox.className = "ai-text";
      });
  }

  // ---------------------------------------------------------------- 追问
  function bubble(tag, text) {
    const wrap = document.createElement("div");
    wrap.className = "ai-turn";
    const label = document.createElement("span");
    label.className = "ai-turn-tag";
    label.textContent = tag;
    const body = document.createElement("p");
    body.className = "ai-turn-text";
    body.textContent = text;
    wrap.appendChild(label);
    wrap.appendChild(body);
    thread.appendChild(wrap);
    thread.scrollTop = thread.scrollHeight;
    return body;
  }

  function ask(question) {
    if (!question.trim()) return;
    const history = state.history.slice();
    state.history.push({ role: "user", content: question });
    bubble("问", question);
    const answer = bubble("答", "…");
    input.value = "";
    sendBtn.disabled = true;
    let acc = "";

    streamPost(
      "/api/llm/chat",
      { zh: state.zh, pinyin: state.pinyin, prob: state.prob, question: question, history: history },
      function (delta) {
        acc += delta;
        answer.textContent = acc;
        thread.scrollTop = thread.scrollHeight;
      }
    )
      .then(function () {
        if (acc.trim()) state.history.push({ role: "assistant", content: acc });
        else answer.textContent = "（没有返回内容）";
      })
      .catch(function (err) {
        answer.textContent = "生成失败：" + err.message;
      })
      .then(function () {
        sendBtn.disabled = false;
        input.focus();
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    ask(input.value);
  });
  regenBtn.addEventListener("click", explain);

  // ---------------------------------------------------- 拦截识别结果触发解读
  const nativeFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    const promise = nativeFetch(input, init);
    if (url.indexOf("/api/predict") === -1) return promise;

    panel.hidden = true;  // 新一轮识别先收起旧解读
    promise
      .then(function (response) {
        if (!response.ok || !response.clone) return;
        response
          .clone()
          .json()
          .then(function (data) {
            if (!data || !data.ok) return;
            const top = (data.topk || data.all || [])[0];
            if (!top) return;
            state.zh = top.zh || "";
            state.pinyin = top.en || "";
            state.prob = typeof top.prob === "number" ? top.prob : null;
            subject.textContent = (state.zh || state.pinyin) + percent(state.prob);
            explain();
          })
          .catch(function () {});
      })
      .catch(function () {});
    return promise;
  };
})();
