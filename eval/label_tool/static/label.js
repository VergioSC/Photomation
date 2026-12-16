/* Blind labelling, client side.

   It shows one photo at a time and records keep or cull. It knows nothing the
   labeller should not: there is no score, no suggested verdict, no hint of any
   kind in anything it fetches. The only mark it shows on a photo is the
   labeller's OWN previous decision, so they can see what they have done and
   resume - never the system's.

   On open it jumps to the first photo with no verdict yet, so reopening the
   tab continues where labelling stopped rather than starting over. */

const state = {
  photos: [],          // filenames, in order
  labelled: {},        // filename -> "keep" | "cull" (the labeller's own)
  i: 0,                // current index
  last: null,          // last photo acted on, for undo
};

const el = (id) => document.getElementById(id);

async function boot() {
  const data = await (await fetch("/api/photos")).json();
  state.photos = data.photos || [];
  state.labelled = data.labelled || {};
  el("total").textContent = data.total;
  el("meta").textContent = `· ${data.split}${data.labeller ? " · " + data.labeller : ""}`;
  refreshCount();

  if (!state.photos.length) {
    el("empty").textContent = "No photos in this shoot folder.";
    return;
  }
  // Resume: first unlabelled photo, or the start if all are done.
  const firstOpen = state.photos.findIndex((n) => !state.labelled[n]);
  state.i = firstOpen === -1 ? 0 : firstOpen;
  show();
}

function refreshCount() {
  el("labelled").textContent = Object.keys(state.labelled).length;
}

function show() {
  const name = state.photos[state.i];
  if (!name) return;

  const stage = el("stage");
  stage.innerHTML = "";
  const img = new Image();
  img.alt = "";                                  // no filename leak into alt text
  img.src = `/api/photo/${encodeURIComponent(name)}?t=${Date.now()}`;
  stage.appendChild(img);

  const verdict = state.labelled[name];
  el("index").innerHTML =
    `${state.i + 1} / ${state.photos.length}` +
    (verdict ? ` <span class="done">[${verdict}]</span>` : "");
  el("prev").disabled = state.i === 0;
  el("next").disabled = state.i === state.photos.length - 1;
}

function flashSaved(text) {
  const s = el("saved");
  s.textContent = text;
  setTimeout(() => { if (s.textContent === text) s.textContent = ""; }, 900);
}

async function label(choice) {
  const name = state.photos[state.i];
  if (!name) return;
  const res = await fetch("/api/label", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, label: choice }),
  });
  if (!res.ok) { flashSaved("error"); return; }
  state.labelled[name] = choice;
  state.last = name;
  refreshCount();
  flashSaved("saved");
  advance();
}

async function undo() {
  // Undo the last labelled photo, or the current one if nothing is pending.
  const name = state.last || state.photos[state.i];
  if (!name || !state.labelled[name]) return;
  const res = await fetch("/api/undo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) return;
  delete state.labelled[name];
  state.i = state.photos.indexOf(name);
  state.last = null;
  refreshCount();
  flashSaved("undone");
  show();
}

function advance() {
  if (state.i < state.photos.length - 1) { state.i += 1; show(); }
  else { show(); }                               // stay on the last, already saved
}

function move(delta) {
  const next = state.i + delta;
  if (next >= 0 && next < state.photos.length) { state.i = next; show(); }
}

el("keep").addEventListener("click", () => label("keep"));
el("cull").addEventListener("click", () => label("cull"));
el("prev").addEventListener("click", () => move(-1));
el("next").addEventListener("click", () => move(1));

document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  switch (e.key.toLowerCase()) {
    case "k": label("keep"); break;
    case "x": label("cull"); break;
    case "u": undo(); break;
    case "s": flashSaved("saved"); break;         // every verdict already autosaves
    case "arrowleft": move(-1); break;
    case "arrowright": move(1); break;
    default: return;
  }
  e.preventDefault();
});

boot();
