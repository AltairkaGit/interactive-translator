"use strict";
const el = (id) => document.getElementById(id);
const source = el("source"),
  output = el("output"),
  picker = el("picker");
let doc = null,
  selection = null,
  busy = false,
  requestId = 0;
const count = (text) => Array.from(text).length;
const slice = (text, a, b) => Array.from(text).slice(a, b).join("");
const message = (text) => {
  el("status").textContent = text;
};
const original = () =>
  doc ? doc.segments.map((p) => p.gap + p.source).join("") + doc.ending : "";
async function api(path, body) {
  const options = body
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    : {};
  const resp = await fetch("/api/documents" + path, options);
  const data = await resp.json();
  if (!resp.ok) {
    const err = new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Проверьте длину текста и выделение.",
    );
    err.status = resp.status;
    throw err;
  }
  return data;
}
function closePicker() {
  ++requestId;
  selection = null;
  picker.hidden = true;
}
function controls() {
  const matches = doc && original() === source.value;
  el("translate").disabled = busy || !source.value.trim();
  el("copy").disabled = busy || !matches;
  el("example").disabled = source.disabled = busy;
  el("counter").textContent = count(source.value) + " / 6000";
}
function render(next) {
  doc = next;
  output.replaceChildren();
  for (const [i, p] of doc.segments.entries()) {
    output.append(p.gap);
    const segment = document.createElement("span");
    segment.dataset.segment = i;
    let cursor = 0;
    for (const [a, b] of p.sentences) {
      segment.append(slice(p.target, cursor, a));
      const sentence = document.createElement("span");
      sentence.dataset.start = a;
      const cut = Math.min(b, Math.max(a, p.locked));
      if (cut > a) {
        const mark = document.createElement("mark");
        mark.textContent = slice(p.target, a, cut);
        sentence.append(mark);
      }
      sentence.append(slice(p.target, cut, b));
      segment.append(sentence);
      cursor = b;
    }
    segment.append(slice(p.target, cursor));
    output.append(segment);
  }
  output.append(doc.ending);
  el("legend").hidden = !doc.segments.some((p) => p.locked);
  controls();
}
async function error(err) {
  if (err.status === 409 && doc) {
    render(await api("/" + doc.id));
    closePicker();
  }
  message(err.message || "Не удалось связаться с сервером.");
}
el("translate").onclick = async () => {
  busy = true;
  controls();
  closePicker();
  message("Переводим текст…");
  try {
    const next = await api("", { text: source.value });
    render(next);
    history.replaceState(null, "", "#" + doc.id);
    message("");
  } catch (err) {
    await error(err);
  } finally {
    busy = false;
    controls();
  }
};
source.oninput = () => {
  closePicker();
  controls();
  message(
    doc && source.value !== original()
      ? "Исходник изменён. Переведите его заново."
      : "",
  );
};
el("example").onclick = () => {
  source.value = "Мы получили вашу заявку. Заявку рассмотрит комиссия.";
  source.oninput();
  source.focus();
};
el("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(output.textContent);
    message("Перевод скопирован.");
  } catch {
    message("Выделите перевод и скопируйте его вручную.");
  }
};
function sentenceOf(node) {
  return (
    node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement
  )?.closest("[data-start]");
}
function relative(sentence, node, offset) {
  const r = document.createRange();
  r.selectNodeContents(sentence);
  r.setEnd(node, offset);
  return count(r.toString());
}
function capture() {
  if (busy || !doc || original() !== source.value) return;
  const sel = window.getSelection();
  if (!sel.rangeCount || sel.isCollapsed) {
    closePicker();
    return;
  }
  const range = sel.getRangeAt(0),
    a = sentenceOf(range.startContainer),
    b = sentenceOf(range.endContainer);
  if (!a || a !== b) {
    closePicker();
    message("Выделите фрагмент внутри одного предложения.");
    return;
  }
  const raw = range.toString(),
    selected = raw.trim();
  if (!selected) {
    closePicker();
    return;
  }
  const start =
    Number(a.dataset.start) +
    relative(a, range.startContainer, range.startOffset) +
    count(raw) -
    count(raw.trimStart());
  selection = {
    revision: doc.revision,
    segment: Number(a.parentElement.dataset.segment),
    start,
    end: start + count(selected),
    selected,
  };
  const rect = range.getBoundingClientRect();
  picker.hidden = false;
  picker.style.left =
    Math.max(12, Math.min(innerWidth - picker.offsetWidth - 12, rect.left)) +
    scrollX +
    "px";
  picker.style.top = rect.bottom + scrollY + 8 + "px";
  el("style").value = "";
  el("quote").textContent = selected;
  loadChoices();
}
async function loadChoices() {
  if (!selection) return;
  const id = ++requestId;
  el("choices").textContent = "Подбираем варианты…";
  try {
    const res = await api("/" + doc.id + "/suggest", {
      ...selection,
      style: el("style").value,
    });
    if (id !== requestId) return;
    el("choices").replaceChildren();
    for (const text of res.options) {
      const btn = document.createElement("button");
      btn.className = "list-group-item list-group-item-action choice";
      btn.textContent = text;
      btn.onclick = () => apply(text);
      el("choices").append(btn);
    }
    if (!res.options.length)
      el("choices").textContent =
        "Подходящих вариантов пока нет. Уточните пожелание или измените выделение.";
  } catch (err) {
    if (id === requestId) {
      el("choices").textContent = err.message;
      await error(err);
    }
  }
}
async function apply(replacement) {
  const body = { ...selection, replacement };
  closePicker();
  busy = true;
  controls();
  window.getSelection().removeAllRanges();
  message("Сохраняем правку и переводим продолжение…");
  try {
    const next = await api("/" + doc.id + "/apply", body);
    render(next);
    message(next.notice || "Правка сохранена. Перевод обновлён.");
  } catch (err) {
    await error(err);
  } finally {
    busy = false;
    controls();
  }
}
output.addEventListener("mouseup", capture);
output.addEventListener("keyup", (e) => {
  if (e.shiftKey) capture();
});
document.addEventListener("pointerdown", (e) => {
  if (!picker.contains(e.target) && !output.contains(e.target)) closePicker();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closePicker();
});
el("refine").onsubmit = (e) => {
  e.preventDefault();
  loadChoices();
};
el("close").onclick = closePicker;
controls();
(async () => {
  if (/^#[a-f0-9]{32}$/.test(location.hash)) {
    busy = true;
    controls();
    try {
      render(await api("/" + location.hash.slice(1)));
      source.value = original();
    } catch (err) {
      message(err.message);
    } finally {
      busy = false;
      controls();
    }
  }
})();
