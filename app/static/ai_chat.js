/* AI 问答页：独立对话流，走 /api/llm/ask 的 SSE 流式接口 */
(function () {
  "use strict";

  var log = document.getElementById("chatLog");
  var empty = document.getElementById("chatEmpty");
  var form = document.getElementById("chatForm");
  var input = document.getElementById("chatInput");
  var sendBtn = document.getElementById("chatSend");
  var stopBtn = document.getElementById("chatStop");
  var clearBtn = document.getElementById("chatClear");
  var stateChip = document.getElementById("chatState");
  var countChip = document.getElementById("chatCount");
  var sugg = document.getElementById("chatSugg");
  if (!form || !log || !input) return;

  var history = [];      // [{role:'user'|'assistant', content:string}]
  var busy = false;
  var abort = null;

  function scrollBottom() {
    log.scrollTop = log.scrollHeight;
  }

  function showEmpty(on) {
    if (empty) empty.hidden = !on;
  }

  function syncCount() {
    if (!countChip) return;
    var turns = history.length / 2;
    countChip.textContent = turns > 0 ? "本轮对话 " + turns + " 轮" : "尚无对话";
  }

  function setBusy(on) {
    busy = on;
    sendBtn.disabled = on;
    sendBtn.hidden = on;
    stopBtn.hidden = !on;
  }

  function bubble(role, text) {
    showEmpty(false);
    var row = document.createElement("div");
    row.className = "chat-row " + (role === "user" ? "me" : "ai");

    var avatar = document.createElement("span");
    avatar.className = "chat-avatar";
    avatar.textContent = role === "user" ? "我" : "AI";

    var box = document.createElement("div");
    box.className = "chat-bubble";

    var body = document.createElement("p");
    body.className = "chat-text";
    body.textContent = text || "";

    box.appendChild(body);
    row.appendChild(avatar);
    row.appendChild(box);
    log.appendChild(row);
    scrollBottom();
    return body;
  }

  function autoGrow() {
    input.style.height = "auto";
    var h = Math.min(input.scrollHeight, 160);
    input.style.height = h + "px";
  }

  async function ask(question) {
    question = (question || "").trim();
    if (!question || busy) return;

    showEmpty(false);
    bubble("user", question);
    input.value = "";
    autoGrow();

    var body = bubble("ai", "");
    body.classList.add("typing");
    setBusy(true);

    var answer = "";
    var failure = null;
    abort = new AbortController();

    try {
      var res = await fetch("/api/llm/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question, history: history.slice(-16) }),
        signal: abort.signal
      });
      if (!res.ok || !res.body) {
        var info = {};
        try { info = await res.json(); } catch (e) { info = {}; }
        throw new Error(info.error || ("请求失败（HTTP " + res.status + "）"));
      }

      var reader = res.body.getReader();
      var decoder = new TextDecoder("utf-8");
      var buf = "";
      var prefix = "da" + "ta:";

      while (true) {
        var step = await reader.read();
        if (step.done) break;
        buf += decoder.decode(step.value, { stream: true });
        var cut;
        while ((cut = buf.indexOf("\n\n")) >= 0) {
          var chunk = buf.slice(0, cut).trim();
          buf = buf.slice(cut + 2);
          if (chunk.indexOf(prefix) !== 0) continue;
          var ev;
          try { ev = JSON.parse(chunk.slice(prefix.length).trim()); } catch (e2) { continue; }
          if (ev.error) throw new Error(ev.error);
          if (ev.delta) {
            answer += ev.delta;
            body.textContent = answer;
            scrollBottom();
          }
        }
      }
    } catch (err) {
      failure = err;
    } finally {
      body.classList.remove("typing");
      setBusy(false);
      abort = null;
    }

    if (failure) {
      var stopped = failure.name === "AbortError";
      var note = stopped ? "已停止生成" : "生成失败：" + (failure.message || "未知错误");
      if (answer) {
        body.textContent = answer + "\n\n（" + note + "）";
        history.push({ role: "user", content: question });
        history.push({ role: "assistant", content: answer });
      } else {
        body.textContent = note;
        body.classList.add("err");
      }
    } else if (!answer.trim()) {
      body.textContent = "模型没有返回内容，请换个问法或稍后重试。";
      body.classList.add("err");
    } else {
      history.push({ role: "user", content: question });
      history.push({ role: "assistant", content: answer });
    }

    syncCount();
    scrollBottom();
    input.focus();
  }

  function submit() {
    var text = (input.value || "").trim();
    if (!text) {
      input.focus();
      return;
    }
    ask(text);
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    submit();
  });

  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (!busy) submit();
    }
  });

  input.addEventListener("input", autoGrow);

  if (stopBtn) {
    stopBtn.addEventListener("click", function () {
      if (abort) {
        try { abort.abort(); } catch (e) { /* ignore */ }
      }
    });
  }

  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      if (busy) return;
      history = [];
      Array.prototype.slice.call(log.children).forEach(function (node) {
        if (node !== empty) log.removeChild(node);
      });
      showEmpty(true);
      syncCount();
      input.focus();
    });
  }

  if (sugg) {
    sugg.addEventListener("click", function (e) {
      var btn = e.target.closest("button[data-q]");
      if (!btn || busy) return;
      ask(btn.getAttribute("data-q"));
    });
  }

  function checkStatus() {
    fetch("/api/llm/status", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (info) {
        if (info && info.ready) {
          stateChip.textContent = "模型就绪 · " + info.model;
          stateChip.setAttribute("data-state", "on");
        } else {
          stateChip.textContent = "模型未就绪 · " + ((info && info.error) || "请启动 Ollama");
          stateChip.setAttribute("data-state", "off");
        }
      })
      .catch(function () {
        stateChip.textContent = "模型状态未知";
        stateChip.setAttribute("data-state", "off");
      });
  }

  showEmpty(history.length === 0);
  syncCount();
  autoGrow();
  checkStatus();
  input.focus();
})();