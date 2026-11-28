// 首页：药材图鉴的本地搜索 + 首屏只展示一行（不发请求，纯前端处理）
(function () {
  const input = document.getElementById("herbSearch");
  const clearBtn = document.getElementById("herbClear");
  const grid = document.getElementById("herbGrid");
  const emptyBox = document.getElementById("herbEmpty");
  const countChip = document.getElementById("herbCount");
  const moreWrap = document.getElementById("herbMoreWrap");
  const moreBtn = document.getElementById("herbMore");
  if (!input || !grid) return;

  const cards = Array.prototype.slice.call(grid.querySelectorAll(".herb-card"));
  const total = cards.length;
  const PREVIEW_ROWS = 1;
  let expanded = false;

  // 当前网格一行有几列
  function perRow() {
    const tpl = (window.getComputedStyle(grid).gridTemplateColumns || "").trim();
    if (!tpl || tpl === "none") return 1;
    return tpl.split(/\s+/).filter(Boolean).length || 1;
  }

  function cap() {
    return Math.max(1, perRow() * PREVIEW_ROWS);
  }

  function render() {
    const query = (input.value || "").trim().toLowerCase();
    const searching = query !== "";
    const limit = cap();
    let matched = 0;
    let shown = 0;

    cards.forEach(function (card) {
      const key = (card.dataset.key || "").toLowerCase();
      const hit = !searching || key.indexOf(query) !== -1;
      if (hit) matched += 1;

      let visible = hit;
      if (hit && !searching && !expanded && matched > limit) visible = false;

      card.hidden = !visible;
      if (visible) shown += 1;
    });

    if (emptyBox) emptyBox.hidden = shown !== 0;

    if (countChip) {
      if (searching) {
        countChip.textContent = "匹配 " + shown + " / " + total + " 类";
      } else if (expanded || total <= limit) {
        countChip.textContent = "显示 " + total + " 类";
      } else {
        countChip.textContent = "显示 " + limit + " / " + total + " 类";
      }
    }

    const collapsible = !searching && total > limit;
    if (moreWrap) moreWrap.hidden = !collapsible;
    if (moreBtn) {
      moreBtn.hidden = !collapsible;
      moreBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
      moreBtn.innerHTML = expanded
        ? '收起 <span class="arw">▲</span>'
        : '展开全部 ' + total + ' 类<span class="arw">▼</span>';
    }
  }

  input.addEventListener("input", render);

  input.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      input.value = "";
      render();
    }
  });

  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      input.value = "";
      render();
      input.focus();
    });
  }

  if (moreBtn) {
    moreBtn.addEventListener("click", function () {
      expanded = !expanded;
      render();
      if (!expanded) {
        const hero = document.querySelector("section.hero");
        if (hero && hero.scrollIntoView) {
          hero.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      }
    });
  }

  // 窗口尺寸变化后一行能放的列数会变，重算首屏数量
  let resizeTimer = null;
  window.addEventListener("resize", function () {
    if (resizeTimer) clearTimeout(resizeTimer);
    resizeTimer = setTimeout(render, 120);
  });

  render();
})();
