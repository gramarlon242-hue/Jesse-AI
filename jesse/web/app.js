"use strict";

const $ = (selector) => document.querySelector(selector);
const token = $('meta[name="jesse-token"]').content;
const active = new Set(["queued", "running", "paused", "stopping"]);
const states = {
  queued: "In wachtrij", running: "Bezig", paused: "Gepauzeerd", stopping: "Stopt",
  done: "Afgerond", failed: "Mislukt", stopped: "Gestopt", interrupted: "Onderbroken",
};
const labels = {
  chat: "Chat", activity: "Live Activity", files: "Bestanden", images: "Afbeeldingen",
  audio: "Audio", documents: "Documenten", notes: "Geheugen", models: "Modellen", computer: "Computer",
  projects: "Projecten", automations: "Automatisering", browser: "Browser", vault: "Wachtwoordkluis",
  video: "Video", music: "Muziek", transcript: "Transcriptie", workflow: "Workflows",
  plugins: "Plugins", apps: "Apps",
};
const descriptions = {
  documents: "Maak HTML, PDF, Word, Excel of PowerPoint. Gebruik CSV-tekst voor Excel en scheid dia’s met lege regels.",
  images: "Genereer een afbeelding met een lokaal model.",
  audio: "Zet tekst om in een WAV-bestand met de lokale spraakengine.",
  video: "Maak een korte MP4 met tekst, een eenvoudige animatie en eventueel een afbeelding.",
  music: "Maak instrumentale muziek. Geef een sfeer of een tempo op, bijvoorbeeld rustig, 80 BPM.",
  transcript: "Voeg audio of video toe en laat de lokale Whisper-engine de spraak uitschrijven.",
  workflow: "Bundel een PDF en voice-over. Met een audiobijlage bundelt Jesse een transcriptie en PDF.",
};
const state = {
  view: "chat", conversation: crypto.randomUUID().replaceAll("-", ""), history: [],
  session: null, watch: null, notesEditing: null, attachment: null, loading: false, liveSignature: null,
  modelCount: 0, setup: null, project: null,
};
const artifactUrls = new Map();

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, onClick, className = "subtle") {
  const node = element("button", text, className);
  node.type = "button";
  node.addEventListener("click", () => {
    Promise.resolve().then(onClick).catch(showError);
  });
  return node;
}

async function api(path, method = "GET", body) {
  const headers = {"X-Jesse-Token": token};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {method, headers, body: body === undefined ? undefined : JSON.stringify(body)});
  if (!response.ok) {
    const failure = await response.json().catch(() => ({}));
    throw new Error(failure.error || "Jesse is tijdelijk onbereikbaar.");
  }
  return path.startsWith("/api/file/") || path.startsWith("/api/backups/") ? response.blob() : response.json();
}

function showError(error) {
  const target = $("#notice");
  target.hidden = !error;
  target.textContent = error ? error.message : "";
}

function setupWindowBar() {
  if (typeof window.jesseWindowControl !== "function") return;
  const bar = $("#window-bar");
  const maximize = bar.querySelector('[data-window-action="toggle-maximize"]');
  const restart = $("#restart-app");
  const restartLabel = restart.textContent;
  const restartNow = $("#restart-now");
  let offerLocal;
  window.jesseRestartStatus = (text) => { restart.textContent = text; };
  window.jesseRestartError = (text) => {
    clearTimeout(offerLocal);
    restartNow.hidden = true;
    restartNow.disabled = false;
    restart.disabled = false;
    restart.textContent = restartLabel;
    showError(new Error(text));
  };
  restart.addEventListener("click", async () => {
    if (state.session?.tasks.some((task) => active.has(task.state)) &&
        !confirm("Jesse is nog bezig. Wil je de actieve taken onderbreken en opnieuw starten?")) return;
    showError();
    restart.disabled = true;
    restart.textContent = "Updates controleren…";
    offerLocal = setTimeout(() => { restartNow.hidden = false; }, 1200);
    try {
      await window.jesseWindowControl("restart");
    } catch (error) {
      window.jesseRestartError(error.message || "Jesse kon niet opnieuw starten.");
    }
  });
  restartNow.addEventListener("click", async () => {
    restartNow.disabled = true;
    restart.textContent = "Opnieuw starten…";
    try {
      await window.jesseWindowControl("restart-local");
    } catch (error) {
      window.jesseRestartError(error.message || "Jesse kon niet opnieuw starten.");
    }
  });
  async function action(name) {
    const maximized = await window.jesseWindowControl(name);
    const label = maximized ? "Vorig formaat" : "Maximaliseren";
    maximize.textContent = maximized ? "❐" : "□";
    maximize.title = label;
    maximize.dataset.maximized = String(maximized);
    maximize.setAttribute("aria-label", label);
  }
  bar.querySelectorAll("[data-window-action]").forEach((control) => {
    control.addEventListener("click", () => void action(control.dataset.windowAction).catch(showError));
  });
  $("#window-drag").addEventListener("pointerdown", (event) => {
    if (event.button === 0 && event.pointerType === "mouse") {
      event.preventDefault();
      void action(event.clientY < 4 && maximize.dataset.maximized !== "true" ? "resize-top" : "drag").catch(showError);
    }
  });
  let resizeTimer;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => void action("state").catch(showError), 100);
  });
  document.body.classList.add("custom-window");
  bar.hidden = false;
}

function showView(view, automatic = false) {
  if (!automatic && state.watch) state.watch.yielded = view !== "chat";
  state.view = view;
  document.querySelectorAll(".view").forEach((section) => {
    section.hidden = section.id !== "view-" + view;
  });
  document.querySelectorAll(".nav[data-view]").forEach((node) => {
    const chosen = node.dataset.view === view;
    node.classList.toggle("current", chosen);
    if (chosen) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  });
  $("#view-title").textContent = labels[view];
  if (view === "models") void refreshModels().catch(showError);
  if (view === "files") renderFiles();
  if (view === "chat") scrollChat();
  windowsWorkspace.view(view);
}

function makeToolViews(tools) {
  for (const [name, tool] of Object.entries(tools)) {
    const section = element("section", undefined, "view page tool-page");
    section.id = "view-" + name;
    section.hidden = true;
    const form = element("form", undefined, "panel stack");
    const label = element("label", tool.field);
    label.htmlFor = "field-" + name;
    const input = element("textarea");
    input.id = label.htmlFor;
    input.rows = name === "documents" ? 11 : 6;
    input.required = true;
    input.maxLength = 12000;
    if (name === "transcript") input.value = "Transcribeer deze opname.";
    let format, file;
    const actions = element("div", undefined, "button-row");
    const submit = element("button", tool.button, "primary");
    submit.type = "submit";
    submit.id = "run-" + name;
    actions.append(submit);
    form.append(label, input);
    if (name === "documents") {
      format = element("select");
      format.setAttribute("aria-label", "Documentformaat");
      for (const [value, title] of [["html", "HTML"], ["pdf", "PDF"], ["docx", "Word"], ["xlsx", "Excel"],
        ["pptx", "PowerPoint"]]) {
        format.add(new Option(title, value));
      }
      form.append(format);
    }
    if (["video", "transcript", "workflow"].includes(name)) {
      file = element("input");
      file.type = "file";
      file.accept = name === "video" ? "image/png,image/jpeg" : "audio/*,video/*";
      file.required = name === "transcript";
      file.setAttribute("aria-label", name === "video" ? "Afbeelding toevoegen" : "Opname toevoegen");
      form.append(file);
    }
    form.append(actions);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      void encodeAttachment(file?.files[0]).then((upload) => submitTask(input.value, name, {
        upload, format: format?.value,
      })).catch(showError);
    });
    const result = element("div", undefined, "list");
    result.id = "result-" + name;
    const description = name === "images" && state.session?.desktop
      ? "Jesse haalt het beeldmodel bij het eerste gebruik zelf op (circa 1,6 GB). Daarna werkt het offline."
      : descriptions[name];
    section.append(element("h1", tool.label), element("p", description, "lede"), form, result);
    $("#tool-views").append(section);
  }
}

let trainingExamples = [];
let trainingRunning = false;
function updateTraining(info) {
  trainingRunning = info.running;
  $("#train-status").textContent = info.error || (info.cancelled ? "Training gestopt." : info.running ? (info.detail || "Training voorbereiden…") :
    info.available ? "Eigen adapter beschikbaar bij Chatmodel." : "");
  $("#train-stop").disabled = !info.running;
  $("#train-start").disabled = info.running || !trainingExamples.length;
}
function renderExamples() {
  $("#examples").replaceChildren(...trainingExamples.map((example) => {
    const row = element("li");
    row.append(element("strong", example.vraag), element("p", example.antwoord));
    const remove = element("button", "Verwijder voorbeeld");
    remove.onclick = () => {
      remove.disabled = true;
      void api("/api/training-examples", "POST", {operation:"remove", example}).then(rows => {
        trainingExamples = rows; renderExamples();
      }).catch(error => { remove.disabled = false; showError(error); });
    };
    row.append(remove);
    return row;
  }));
  $("#train-start").disabled = trainingRunning || !trainingExamples.length;
}

async function refreshModels() {
  const data = await api("/api/models");
  state.modelCount = data.models.length;
  if (data.desktop_setup) state.setup = data.desktop_setup;
  const choice = $("#chat-choice");
  choice.replaceChildren(new Option("Automatisch", "auto"), ...data.choices.map(model =>
    new Option(model.name + " · " + (model.downloaded ? "gedownload" : (model.size / 1e9).toFixed(1) + " GB te downloaden"), model.name)));
  if (data.training.available) choice.add(new Option("Qwen3.5-4B met eigen training", "trained"));
  choice.value = data.chat_choice;
  $("#use-cuda").checked = data.cuda;
  updateTraining(data.training);
  $("#use-vulkan").checked = data.vulkan === true;
  $("#graphics-status").textContent = data.desktop_setup?.state === "done" ?
    "Engine: " + data.desktop_setup.device + (data.desktop_setup.adapter ? " · eigen training" : "") : "";
  renderSetup();
  const target = $("#models");
  const h = data.hardware;
  const gb = (bytes) => bytes == null ? "onbekend" : (bytes / 1024 ** 3).toFixed(1) + " GiB";
  const system = element("div", undefined, "row");
  system.append(element("strong", h.os + " · " + h.cpu),
    element("p", h.threads + " threads · " + gb(h.ram_bytes) + " RAM · " + gb(h.free_bytes) + " vrije opslag", "muted"),
    element("p", h.gpus.length ? h.gpus.join(", ") : "Geen GPU gevonden", "muted"));
  for (const gpu of h.vram) system.append(element("p", gpu.name + " · " + gpu.vram_mib + " MiB VRAM", "muted"));
  const models = data.models.map((model) => {
    const row = element("div", undefined, "row");
    row.append(element("strong", model.name), element("p",
      model.source + (model.size ? " · " + gb(model.size) : "") + (model.vision ? " · beeldinvoer" : ""), "muted"));
    return row;
  });
  target.replaceChildren(system, ...(models.length ? models : [
    element("div", state.setup ? "Bekijk in Chat de status van het lokale Jesse-model."
      : "Start Ollama met een geïnstalleerd lokaal model.", "row"),
  ]), element("div", data.checkpoints.length
    ? "ComfyUI checkpoints · " + data.checkpoints.join(", ")
    : state.session?.desktop ? "Jesse beheert het beeldmodel onder Mediapakketten."
      : "Geen lokaal ComfyUI-checkpoint gevonden.", "row"));
}

function renderSetup() {
  const setup = state.setup;
  const busy = setup && ["starting", "installing"].includes(setup.state);
  const button = $("#setup-model");
  button.hidden = setup?.state !== "failed";
  button.disabled = Boolean(busy);
  $("#model-setup").hidden = !setup || setup.state === "done";
  $("#model-setup-detail").textContent = setup?.detail || "";
  $("#send").disabled = state.loading;
  const hint = $("#model-hint");
  if (busy || setup?.state === "failed") {
    hint.textContent = setup.detail;
  } else if (state.modelCount) {
    hint.textContent = "Modelselectie · " + state.modelCount + " lokaal beschikbaar";
  } else if (setup) {
    hint.textContent = setup.detail;
  } else {
    hint.textContent = "Geen model bereikbaar · bekijk Modellen";
  }
}

async function trackSetup() {
  do {
    state.setup = await api("/api/desktop-setup");
    renderSetup();
    if (!["starting", "installing"].includes(state.setup.state)) break;
    await wait(1000);
  } while (true);
  await refreshModels();
}

function scrollChat() {
  const target = $("#messages");
  target.scrollTop = target.scrollHeight;
}

function download(name, url, originalName) {
  const link = element("a", originalName || "Download " + name.split(".").pop().toUpperCase());
  link.href = url;
  link.download = originalName || "jesse-" + name;
  return link;
}

function artifact(name, originalName) {
  const wrap = element("div", undefined, "artifact");
  function fileUrl() {
    if (!artifactUrls.has(name)) {
      artifactUrls.set(name, api("/api/file/" + name).then(URL.createObjectURL).catch((error) => {
        artifactUrls.delete(name);
        throw error;
      }));
    }
    return artifactUrls.get(name);
  }
  // Large documents are fetched only on demand; rendering history must not download every PDF again.
  if (!/\.(png|jpg|wav|mp4)$/.test(name)) {
    const save = download(name, '#', originalName);
    save.addEventListener('click', async (event) => {
      event.preventDefault();
      try {
        const url = await fileUrl();
        download(name, url, originalName).click();
      } catch (error) { showError(error); }
    });
    wrap.append(save);
    if (name.endsWith('.pdf')) {
      const show = button('PDF bekijken', async () => {
        show.disabled = true;
        try {
          const preview = element('iframe', undefined, 'document-preview');
          preview.title = originalName || 'PDF bekijken';
          preview.src = await fileUrl();
          show.replaceWith(preview);
        } catch (error) { show.disabled = false; showError(error); }
      });
      wrap.append(show);
    }
    return wrap;
  }
  fileUrl().then((url) => {
    if (/\.(?:png|jpg)$/.test(name)) {
      const image = element("img");
      image.alt = name.includes("-input.") ? "Jouw foto" : "Afbeelding van Jesse";
      image.src = url;
      wrap.append(image);
    } else if (name.endsWith(".wav")) {
      const audio = element("audio");
      audio.controls = true;
      audio.src = url;
      wrap.append(audio);
    } else if (name.endsWith(".mp4")) {
      const video = element("video", undefined, "media-output");
      video.controls = true;
      video.src = url;
      wrap.append(video);
    }
    wrap.append(download(name, url, originalName));
  }).catch((error) => { wrap.textContent = error.message; });
  return wrap;
}

function formatAnswer(node, text) {
  const parts = text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g);
  node.replaceChildren(...parts.map((part, index) => {
    if (index % 2 === 0) return document.createTextNode(part);
    return part.startsWith("**") ? element("strong", part.slice(2, -2)) : element("code", part.slice(1, -1));
  }));
}

function message(row) {
  const block = element("article", undefined, "message " + row.role);
  const mark = element("div", row.role === "user" ? "•" : "✳", "message-mark");
  mark.setAttribute("aria-hidden", "true");
  const inner = element("div");
  inner.append(element("strong", row.role === "user" ? "Jij" : "Jesse"),
    element("p", row.text, "content"));
  if (row.role === "assistant") formatAnswer(inner.querySelector(".content"), row.text || "");
  if (row.artifact) inner.append(artifact(row.artifact, row.attachment_name));
  block.append(mark, inner);
  return block;
}

function renderTyping() {
  const watch = state.watch;
  const pending = state.sendingConversation === state.conversation || (watch && !watch.complete && !watch.text);
  const existing = $("#typing");
  if (!pending) {
    existing?.remove();
    return;
  }
  if (existing) return;
  const indicator = element("div", undefined, "typing");
  indicator.id = "typing";
  indicator.setAttribute("role", "status");
  indicator.setAttribute("aria-label", "Jesse leest of denkt na");
  for (let i = 0; i < 3; i++) {
    const dot = element("span");
    dot.setAttribute("aria-hidden", "true");
    indicator.append(dot);
  }
  $("#messages").append(indicator);
  scrollChat();
}

function renderMessages() {
  const messages = $("#messages");
  if (!state.history.length) {
    const empty = element("div", undefined, "empty");
    const emblem = element("img", undefined, "emblem");
    emblem.src = "/logo.png";
    emblem.alt = "";
    const suggestions = element("div", undefined, "suggestions");
    for (const [title, prompt] of [
      ["Schrijf een projectplan", "Maak een downloadbaar document met een projectplan voor mijn nieuwe website."],
      ["Maak een afbeelding", "Maak een cinematische afbeelding van een futuristische stad bij schemering."],
      ["Maak een voice-over", "Maak een voice-over met de tekst: Welkom bij Jesse AI."],
    ]) {
      suggestions.append(button(title, () => { $("#prompt").value = prompt; $("#prompt").focus(); }, ""));
    }
    empty.append(emblem, element("h1", "Waar wil je aan werken?"),
      element("p", "Geef Jesse een opdracht of voeg een bestand toe om samen te bekijken.", "lede"), suggestions);
    messages.replaceChildren(empty);
    renderTyping();
    return;
  }
  messages.replaceChildren(...state.history.map(message));
  if (state.watch?.text && !state.watch.complete) {
    const partial = message({role: "assistant", text: state.watch.text});
    partial.id = "partial";
    messages.append(partial);
  }
  renderTyping();
  scrollChat();
}

function renderSession() {
  const {conversations, tasks, notes} = state.session;
  $("#history").replaceChildren(...conversations.filter((item) => state.project === null ||
    item.project === state.project || item.id === state.conversation).map((item) => {
    const row = element("div", undefined, "history-row");
    row.append(button(item.title, () => switchChat(item.id),
      item.id === state.conversation ? "nav current" : "nav"));
    const remove = button("×", async () => {
      if (!confirm("Dit gesprek en de bijbehorende bestanden verwijderen?")) return;
      const messages = await api("/api/history?id=" + item.id);
      await api("/api/conversations/" + item.id, "DELETE");
      for (const {artifact: name} of messages) {
        if (name && artifactUrls.has(name)) {
          void artifactUrls.get(name).then(URL.revokeObjectURL).catch(() => {});
          artifactUrls.delete(name);
        }
      }
      if (item.id === state.conversation) await switchChat();
      await refreshSession();
    }, "icon-btn danger");
    remove.setAttribute("aria-label", "Gesprek verwijderen: " + item.title);
    row.append(remove);
    return row;
  }));
  $("#all-tasks").replaceChildren(...(tasks.length ? tasks.map(taskCard) : [element("div", "Nog geen taken.", "row")]));
  if (state.view === "files") renderFiles();
  $("#notes").replaceChildren(...notes.map((note) => {
    const row = element("div", undefined, "row");
    const actions = element("div", undefined, "button-row");
    actions.append(button("Bewerken", () => {
      state.notesEditing = note.id;
      $("#note").value = note.text;
      $("#note-cancel").hidden = false;
      $("#note").focus();
    }), button("Verwijderen", async () => {
      if (!confirm("Deze notitie uit het geheugen verwijderen?")) return;
      await api("/api/notes/" + note.id, "DELETE");
      if (state.notesEditing === note.id) clearNote();
      await refreshSession();
    }, "subtle danger"));
    row.append(element("p", note.text, "content"), actions);
    return row;
  }));
}

function renderFiles() {
  const files = state.session?.files || [];
  $("#files").replaceChildren(...(files.length ? files.map((task) => {
    const row = element("div", undefined, "row");
    const open = button("Tonen", () => open.replaceWith(artifact(task.artifact)));
    const actions = element("div", undefined, "button-row");
    actions.append(open);
    row.append(element("strong", task.prompt.slice(0, 100)), actions);
    return row;
  }) : [element("div", "Er zijn nog geen bestanden gemaakt.", "row")]));
}

function taskCard(task) {
  const row = element("article", undefined, "row");
  row.append(element("strong", task.prompt.slice(0, 120)),
    element("p", states[task.state] + (task.detail ? " · " + task.detail : ""), "muted"));
  const actions = element("div", undefined, "button-row");
  actions.append(button("Volgen", () => switchChat(task.conversation, task.id)));
  if (active.has(task.state)) actions.append(...controls(task));
  row.append(actions);
  return row;
}

function controls(task) {
  if (task.state === "stopping") return [];
  const paused = task.state === "paused";
  return [button(paused ? "Hervatten" : "Pauzeren", () => control(task.id, paused ? "resume" : "pause")),
    button("Stoppen", () => control(task.id, "stop"), "subtle danger")];
}

async function control(id, action) {
  await api("/api/control", "POST", {id, action});
  if (state.watch?.id === id) {
    const data = await api("/api/activity?id=" + id);
    renderLive(data.task);
  }
  await refreshSession();
}

function renderLive(task, steps = state.watch?.steps || [], stage = state.watch?.stage || 0) {
  const image = task?.tool === "images" && state.session?.desktop;
  if (image) {
    steps = [];
    stage = 0;
  }
  const progressText = state.watch?.id === task?.id && active.has(task?.state) ? state.watch.progress : "";
  const inline = $("#chat-tool-status");
  const inlineText = state.session?.desktop && active.has(task?.state)
    ? progressText || (task.tool ? labels[task.tool] + " · " + states[task.state] : "") : "";
  if (inline.textContent !== inlineText) inline.textContent = inlineText;
  inline.hidden = !inlineText;
  const signature = JSON.stringify([task?.id, task?.state, task?.detail, task?.model, task?.tool, steps, stage, progressText]);
  if (state.liveSignature === signature) return;
  state.liveSignature = signature;
  const live = $("#live");
  if (!task) {
    live.replaceChildren(element("p", "Er is geen opdracht actief."));
    return;
  }
  live.replaceChildren(element("strong", states[task.state]));
  if (task.detail) live.append(element("p", task.detail, "danger"));
  if (task.model && !image) live.append(element("p", "Model · " + task.model));
  if (task.tool) live.append(element("p", "Tool · " + labels[task.tool]));
  if (progressText) live.append(element("p", progressText, "media-progress"));
  if (!image && (stage || task.state === "done")) {
    const progress = element("progress");
    progress.max = 5;
    progress.value = task.state === "done" ? 5 : stage;
    progress.setAttribute("aria-label", "Uitvoeringsvoortgang");
    live.append(progress);
  }
  if (steps.length) {
    const list = element("ol", undefined, "steps");
    for (const step of steps.slice(-8)) list.append(element("li", step));
    live.append(list);
  }
  if (active.has(task.state)) {
    const actions = element("div", undefined, "button-row");
    actions.append(...controls(task));
    live.append(actions);
  }
}

async function refreshSession() {
  state.session = await api("/api/session");
  renderSession();
}

async function switchChat(id, taskId) {
  state.watch = null;
  hideCursor();
  showError();
  state.conversation = id || crypto.randomUUID().replaceAll("-", "");
  if (id) localStorage.setItem("jesse-conversation", id);
  else localStorage.removeItem("jesse-conversation");
  state.history = [];
  clearAttachment();
  showView("chat");
  const conversation = state.conversation;
  const history = await api("/api/history?id=" + conversation);
  if (state.conversation !== conversation) return;
  state.history = history;
  renderMessages();
  if (state.session) renderSession();
  const task = state.session?.tasks.find((item) => taskId ? item.id === taskId
    : (item.conversation === conversation && active.has(item.state)));
  if (task) void watch(task.id, !active.has(task.state));
  else renderLive();
}

function hideCursor() {
  const cursor = $("#ai-cursor");
  cursor.hidden = true;
  cursor.classList.remove("cursor-click");
  document.querySelectorAll(".ai-target").forEach((node) => node.classList.remove("ai-target"));
}

function cursorOn(target, click = false) {
  if (!target?.getClientRects().length) return;
  const cursor = $("#ai-cursor");
  document.querySelectorAll(".ai-target").forEach((node) => node.classList.remove("ai-target"));
  const rect = target.getBoundingClientRect();
  cursor.style.transform = "translate(" + (rect.left + Math.min(rect.width / 2, 100)) + "px,"
    + (rect.top + rect.height / 2) + "px)";
  cursor.hidden = false;
  cursor.classList.remove("cursor-click");
  if (click) requestAnimationFrame(() => {
    if (!cursor.hidden && target.classList.contains("ai-target")) cursor.classList.add("cursor-click");
  });
  target.classList.add("ai-target");
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function applyEvent(stream, event) {
  const {kind, value} = event;
  if (kind === "delta") {
    stream.text += value;
    renderTyping();
    let partial = $("#partial");
    if (!partial) {
      partial = message({role: "assistant", text: ""});
      partial.id = "partial";
      $("#messages").append(partial);
    }
    partial.querySelector(".content").textContent = stream.text;
    if (state.view === "chat") scrollChat();
    return;
  }
  if (kind === "progress") {
    stream.progress = value.text;
    return;
  }
  if (value.text) stream.steps.push(value.text);
  if (!value.view || state.session?.desktop || stream.replay || stream.yielded || !$("#follow").checked) return;
  if (kind === "navigate") {
    cursorOn(document.querySelector('[data-view="' + value.view + '"]'), true);
    await wait(300);
    if (state.watch === stream && !stream.yielded) showView(value.view, true);
  } else if (kind === "fill") {
    const field = $("#field-" + value.view);
    cursorOn(field);
    const step = Math.max(1, Math.ceil(value.input.length / 18));
    for (let end = step; end < value.input.length; end += step) {
      if (state.watch !== stream || stream.yielded) return;
      field.value = value.input.slice(0, end);
      await wait(24);
    }
    if (state.watch === stream && !stream.yielded) field.value = value.input;
  } else if (kind === "execute") {
    cursorOn($("#run-" + value.view), true);
    await wait(320);
  }
}

async function watch(id, replay = false) {
  const stream = {id, after: 0, text: "", steps: [], stage: 0, progress: "", complete: false, yielded: false, replay};
  state.watch = stream;
  renderTyping();
  try {
    while (state.watch === stream) {
      const {task, events} = await api("/api/activity?id=" + id + "&after=" + stream.after);
      if (state.watch !== stream) return;
      for (const event of events) {
        if (state.watch !== stream) return;
        if (event.value.stage) stream.stage = event.value.stage;
        if (event.value.text && event.kind !== "progress") renderLive(task, [...stream.steps, event.value.text]);
        if (!replay || event.kind !== "delta") await applyEvent(stream, event);
        stream.after = event.id;
      }
      if (state.watch !== stream) return;
      renderLive(task);
      if (!active.has(task.state) && events.length < 200) {
        stream.complete = true;
        hideCursor();
        if (!replay && task.detail && task.state !== "done") showError(new Error(task.detail));
        const history = await api("/api/history?id=" + task.conversation);
        if (state.watch !== stream) return;
        state.history = history;
        renderMessages();
        if (task.tool && task.artifact) $("#result-" + task.tool)?.replaceChildren(artifact(task.artifact));
        await refreshSession();
        return;
      }
      await wait(125);
    }
  } catch (error) {
    if (state.watch === stream) {
      stream.complete = true;
      renderTyping();
      showError(error);
    }
  }
}

async function submitTask(prompt, tool = null, options = {}) {
  if (state.loading) return;
  state.loading = true;
  $("#send").disabled = true;
  showError();
  const conversation = state.conversation;
  state.sendingConversation = conversation;
  renderTyping();
  try {
    const data = await api("/api/tasks", "POST", {
      conversation, prompt, tool, mode: $("#mode").value,
      attachment: tool ? options.upload : state.attachment,
      format: options.format,
      project: state.project,
    });
    if (state.conversation === conversation) {
      localStorage.setItem("jesse-conversation", conversation);
      state.history.push({role: "user", text: data.prompt, artifact: data.file || data.image,
        attachment_name: data.attachment_name});
      state.watch = null;
      renderMessages();
      if (!tool) {
        $("#prompt").value = "";
        clearAttachment();
      }
      void watch(data.id);
    }
    await refreshSession();
  } finally {
    state.sendingConversation = null;
    renderTyping();
    state.loading = false;
    renderSetup();
  }
}

function clearAttachment() {
  state.attachment = null;
  if (state.attachmentPreview) URL.revokeObjectURL(state.attachmentPreview);
  state.attachmentPreview = null;
  $("#prompt").required = true;
  $("#attachment").value = "";
  $("#attachment-name").hidden = true;
  $("#attachment-name").replaceChildren();
}

async function encodeAttachment(file) {
  if (!file) return null;
  const extensions = {txt: "text/plain", md: "text/markdown", csv: "text/csv", json: "application/json",
    html: "text/html", log: "text/plain", pdf: "application/pdf",
    docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg",
    wav: "audio/wav", m4a: "audio/mp4", mp3: "audio/mpeg", mp4: "video/mp4",
    ogg: "audio/ogg", flac: "audio/flac", webm: "video/webm"};
  const type = extensions[file.name.split(".").pop().toLowerCase()] || file.type;
  const media = /^(audio|video)\//.test(type);
  const document = /\.(pdf|docx|xlsx|pptx|txt|md|csv|json|html|log)$/i.test(file.name);
  if (!media && !document && !["image/png", "image/jpeg"].includes(type)) {
    throw new Error("Gebruik PDF, Word (DOCX), Excel (XLSX), PowerPoint (PPTX), tekst, een foto of audio/video.");
  }
  if (file.size > (media || document ? 20 : 6) * 1024 * 1024) {
    throw new Error(document ? "Documenten mogen maximaal 20 MB zijn." : "Dit bestand is te groot.");
  }
  const encoded = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("De bijlage kon niet worden gelezen."));
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.readAsDataURL(file);
  });
  return {type, name: file.name, data: encoded};
}

async function attach(file) {
  if (!file) {
    clearAttachment();
    return;
  }
  const upload = await encodeAttachment(file);
  if ($("#attachment").files[0] !== file) return;
  if (state.attachmentPreview) URL.revokeObjectURL(state.attachmentPreview);
  state.attachmentPreview = null;
  state.attachment = upload;
  const image = upload.type.startsWith("image/");
  $("#prompt").required = !(image || /\.(pdf|docx|xlsx|pptx|txt|md|csv|json|html|log)$/i.test(file.name));
  const line = $("#attachment-name");
  line.hidden = false;
  line.replaceChildren(document.createTextNode(file.name + " "), button("Verwijderen", clearAttachment));
  if (image) {
    const preview = element("img", undefined, "attachment-preview");
    preview.alt = "Voorbeeld van je foto";
    preview.src = state.attachmentPreview = URL.createObjectURL(file);
    line.prepend(preview);
  }
}

function clearNote() {
  state.notesEditing = null;
  $("#note").value = "";
  $("#note-cancel").hidden = true;
}

async function boot() {
  document.documentElement.dataset.theme = localStorage.getItem("jesse-theme") || "dark";
  setupWindowBar();
  const mode = localStorage.getItem("jesse-mode");
  const select = $("#mode");
  if (Array.from(select.options).some((option) => option.value === mode)) select.value = mode;
  $("#follow").checked = localStorage.getItem("jesse-follow") !== "off";
  const session = await api("/api/session");
  state.session = session;
  state.setup = session.desktop_setup;
  $("#desktop-pointer").checked = session.desktop_pointer !== false;
  if (session.desktop) {
    document.body.classList.add("desktop-chat");
    $("#workspace-menu").open = false;
    $("#rail-history").append($("#history").closest(".history"));
  }
  document.querySelectorAll("[data-desktop]").forEach((node) => { node.hidden = !session.desktop; });
  document.querySelectorAll("[data-plugins]").forEach((node) => { node.hidden = !session.plugins; });
  renderSetup();
  if (!session.desktop) makeToolViews(session.tools);
  renderSession();
  renderMessages();
  renderLive();
  const latest = session.tasks.find((task) => active.has(task.state));
  if (latest) await switchChat(latest.conversation, latest.id);
  else if (session.desktop) {
    const saved = localStorage.getItem("jesse-conversation");
    if (session.conversations.some((item) => item.id === saved)) await switchChat(saved);
  }
  window.jesseUIReady = true;
  if (state.setup) void trackSetup().catch(showError);
  else void refreshModels().catch(showError);
}

document.querySelectorAll(".nav[data-view]").forEach((node) => {
  node.addEventListener("click", () => showView(node.dataset.view));
});
$("#new-chat").addEventListener("click", () => void switchChat().catch(showError));
$("#chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  void submitTask($("#prompt").value).catch(showError);
});
$("#prompt").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    $("#chat-form").requestSubmit();
  }
});
$("#chat-form").addEventListener("dragover", (event) => event.preventDefault());
$("#chat-form").addEventListener("drop", (event) => {
  event.preventDefault();
  const file = event.dataTransfer.files[0];
  if (!file) return;
  const selection = new DataTransfer();
  selection.items.add(file);
  $("#attachment").files = selection.files;
  void attach(file).catch(showError);
});
$("#attachment").addEventListener("change", (event) => void attach(event.target.files[0]).catch(showError));
$("#emergency").addEventListener("click", () => void control(null, "stop").catch(showError));
$("#reload-models").addEventListener("click", () => void refreshModels().catch(showError));
$("#setup-model").addEventListener("click", () => {
  const setup = $("#setup-model");
  setup.disabled = true;
  void api("/api/desktop-setup", "POST", {}).then(trackSetup).catch((error) => {
    setup.disabled = false;
    showError(error);
  });
});
$("#mode").addEventListener("change", (event) => localStorage.setItem("jesse-mode", event.target.value));
$("#follow").addEventListener("change", (event) => {
  localStorage.setItem("jesse-follow", event.target.checked ? "on" : "off");
  if (!event.target.checked) hideCursor();
});
$("#theme").addEventListener("click", () => {
  const theme = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("jesse-theme", theme);
});
$("#note-cancel").addEventListener("click", clearNote);
$("#note-form").addEventListener("submit", (event) => {
  event.preventDefault();
  void api("/api/notes", "POST", {id: state.notesEditing, text: $("#note").value})
    .then(() => { clearNote(); return refreshSession(); }).catch(showError);
});
$("#export").addEventListener("click", () => {
  void Promise.all(state.session.conversations.map(async (row) => ({
    ...row, messages: await api("/api/history?id=" + row.id),
  }))).then((conversations) => {
    const content = JSON.stringify({notes: state.session.notes, conversations}, null, 2);
    const url = URL.createObjectURL(new Blob([content], {type: "application/json"}));
    download("geheugen.json", url).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }).catch(showError);
});
function yieldCursor() {
  if (state.watch && !$("#ai-cursor").hidden) {
    state.watch.yielded = true;
    hideCursor();
  }
}
document.addEventListener("pointerdown", yieldCursor);
document.addEventListener("keydown", yieldCursor);
void boot().catch(showError);
