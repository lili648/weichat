// 识别页交互：选图 / 拖拽 / 上传 / 渲染 top-k 概率
const drop = document.getElementById("drop");
const fileInput = document.getElementById("file");
const preview = document.getElementById("preview");
const hint = document.getElementById("hint");
const button = document.getElementById("btn");
const errorBox = document.getElementById("err");
const emptyBox = document.getElementById("empty");
const outBox = document.getElementById("out");

let picked = null;

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = false;
}

function hideError() {
  errorBox.hidden = true;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[ch]);
}

function percent(prob) {
  return (prob * 100).toFixed(1);
}

function setFile(file) {
  if (!file) return;
  if (!file.type.startsWith("image/")) {
    showError("请选择图片文件");
    return;
  }
  picked = file;
  preview.src = URL.createObjectURL(file);
  preview.hidden = false;
  hint.hidden = true;
  button.disabled = false;
  hideError();
}

drop.addEventListener("click", () => fileInput.click());
drop.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") fileInput.click();
});
fileInput.addEventListener("change", () => setFile(fileInput.files[0]));

["dragenter", "dragover"].forEach((name) => {
  drop.addEventListener(name, (event) => {
    event.preventDefault();
    drop.classList.add("over");
  });
});
["dragleave", "drop"].forEach((name) => {
  drop.addEventListener(name, (event) => {
    event.preventDefault();
    drop.classList.remove("over");
  });
});
drop.addEventListener("drop", (event) => setFile(event.dataTransfer.files[0]));

function runnerRow(item) {
  return `
    <div class="runner">
      <span class="rank">${escapeHtml(item.rank)}</span>
      <span class="name">${escapeHtml(item.zh)} <span class="muted">${escapeHtml(item.en)}</span></span>
      <span class="prob">${percent(item.prob)}%</span>
      <span class="bar"><i style="width:${Math.max(1, item.prob * 100)}%"></i></span>
    </div>`;
}

function allRow(item) {
  return `
    <div class="all-row">
      <span class="nm">${escapeHtml(item.zh)}</span>
      <span class="bar"><i style="width:${Math.max(0.6, item.prob * 100)}%"></i></span>
      <span class="pv">${percent(item.prob)}%</span>
    </div>`;
}

function render(data) {
  emptyBox.hidden = true;
  outBox.hidden = false;

  const top = data.topk[0];
  document.getElementById("top-name").textContent = top.zh;
  document.getElementById("top-en").textContent = top.en;
  document.getElementById("top-prob").textContent = percent(top.prob);
  document.getElementById("top-bar").style.width = `${Math.max(1, top.prob * 100)}%`;
  document.getElementById("runners").innerHTML = data.topk.slice(1).map(runnerRow).join("");
  document.getElementById("all-list").innerHTML = data.all.map(allRow).join("");
  document.getElementById("meta").textContent =
    `推理耗时 ${data.elapsed_ms} ms · ${data.model.device} · ${data.model.weights} · epoch ${data.model.epoch ?? "-"}`;

  // 结果附带该药材的主要功用，并提供「药品详情」入口（数据来自 /api/herbs）
  const funcBox = document.getElementById("top-func");
  const funcText = document.getElementById("top-func-text");
  const detailBtn = document.getElementById("top-detail");
  if (funcBox && detailBtn && window.HerbDetail) {
    funcBox.hidden = false;
    window.HerbDetail.attach(top.en, top.zh, funcText, detailBtn);
  }
}

button.addEventListener("click", async () => {
  if (!picked) return;
  button.disabled = true;
  button.textContent = "识别中…";
  hideError();

  const body = new FormData();
  body.append("image", picked);

  try {
    const response = await fetch("/api/predict", { method: "POST", body });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || "识别失败");
    render(data);
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "开始识别";
  }
});

/* ---------- 手机拍照识别：调起后置摄像头，拍完自动识别 ---------- */

const shotInput = document.getElementById("shot-input");
const shotButton = document.getElementById("shot");

// 手机原图常有 4-12 MB，直接上传会超限或很慢，先等比缩到长边 1600 再转 JPEG
function shrinkPhoto(file, maxSide = 1600, quality = 0.88) {
  return new Promise((resolve) => {
    const shrinkable = /^image\/(jpeg|png|webp)$/.test(file.type);
    if (!shrinkable || file.size <= 1.2 * 1024 * 1024) return resolve(file);
    const objectUrl = URL.createObjectURL(file);
    const image = new Image();
    const fallback = () => {
      URL.revokeObjectURL(objectUrl);
      resolve(file);
    };
    image.onload = () => {
      try {
        const scale = Math.min(1, maxSide / Math.max(image.width, image.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(image.width * scale);
        canvas.height = Math.round(image.height * scale);
        canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
        canvas.toBlob((blob) => {
          URL.revokeObjectURL(objectUrl);
          if (!blob || blob.size >= file.size) return resolve(file);
          resolve(new File([blob], "shot.jpg", { type: "image/jpeg" }));
        }, "image/jpeg", quality);
      } catch (error) {
        fallback();
      }
    };
    image.onerror = fallback;
    image.src = objectUrl;
  });
}

if (shotInput && shotButton) {
  shotButton.addEventListener("click", () => shotInput.click());

  shotInput.addEventListener("change", async () => {
    const raw = shotInput.files && shotInput.files[0];
    shotInput.value = "";
    if (!raw) return;

    shotButton.disabled = true;
    shotButton.textContent = "处理中…";
    let file = raw;
    try {
      file = await shrinkPhoto(raw);
    } catch (error) {
      file = raw;
    } finally {
      shotButton.disabled = false;
      shotButton.textContent = "拍照识别";
    }

    setFile(file);
    if (!button.disabled) button.click();
  });
}
