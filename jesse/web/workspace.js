"use strict";

const windowsWorkspace = (() => {
  const pages = [];
  let browsing = false;
  let windowsTarget;
  let resourceTimer;
  let appTimer;
  let installingApps = false;

  function view(name) {
    if (name === "projects") projects();
    if (name === "apps") void apps().catch(showError);
    else clearTimeout(appTimer);
    if (name === "models") {
      void resources().catch(showError);
      if (state.session?.desktop) void api("/api/training-examples").then(rows => {
        trainingExamples = rows; renderExamples();
      }).catch(showError);
    }
    else clearTimeout(resourceTimer);
    if (name === "automations") void automations().catch(showError);
    if (name === "vault") void vault().catch(showError);
    if (name === "plugins") void plugins().catch(showError);
  }

  async function apps() {
    const rows = await api("/api/apps");
    $("#apps-list").replaceChildren(...rows.map((app) => {
      const card = element("article", undefined, "row");
      const actions = element("div", undefined, "button-row");
      const launch = (action) => api("/api/apps", "POST", {id: app.id, action});
      if (app.address || app.installed || app.web) {
        const label = app.address ? "Server openen" : app.installed ? "App openen" : "Webapp openen";
        actions.append(button(label, () => launch("open"), "primary"));
      }
      if (app.desktop && !app.installed) {
        const install = button("Installeren", () => installApp(app.id));
        install.dataset.appInstall = "";
        actions.append(install);
      }
      actions.append(button(app.desktop ? "Downloadpagina" : "Handleiding", () => launch("guide")),
        button("Broncode", () => launch("source")));
      card.append(element("strong", app.name), element("p", app.description, "muted"), actions);
      const status = element("p", undefined, "muted");
      status.dataset.appInstallDetail = app.id;
      card.append(status);
      if (app.configurable) {
        const details = element("details");
        details.open = !app.address && !app.installed && !app.web && !app.desktop;
        const form = element("form");
        const address = element("input");
        address.type = "url";
        address.maxLength = 2048;
        address.value = app.address;
        address.placeholder = "https://voorbeeld.nl";
        address.setAttribute("aria-label", "Eigen serveradres voor " + app.name);
        const save = element("button", "Adres opslaan", "subtle");
        save.type = "submit";
        form.append(address, save);
        form.addEventListener("submit", (event) => {
          event.preventDefault();
          void api("/api/apps", "POST", {id: app.id, action: "configure", address: address.value.trim()})
            .then(apps).catch(showError);
        });
        details.append(element("summary", "Eigen server"), form);
        card.append(details);
      }
      return card;
    }));
    await showAppInstallStatus();
  }

  async function installApp(id) {
    showError();
    await api("/api/apps", "POST", {id, action: "install"});
    installingApps = true;
    await showAppInstallStatus();
  }

  async function showAppInstallStatus() {
    clearTimeout(appTimer);
    const info = await api("/api/app-installs");
    if (state.view !== "apps") return;
    const finished = installingApps && !info.running;
    installingApps = info.running;
    if (finished) {
      await apps();
      return;
    }
    $("#apps-install-all").disabled = info.running;
    for (const control of document.querySelectorAll("[data-app-install]")) control.disabled = info.running;
    for (const row of document.querySelectorAll("[data-app-install-detail]")) {
      row.textContent = info.jobs[row.dataset.appInstallDetail]?.detail || "";
    }
    const results = Object.values(info.jobs);
    $("#apps-install-status").textContent = info.running ? "Bezig met installeren. Laat Jesse open."
      : results.some((job) => job.state === "failed") ? "Bekijk de status per app."
      : results.length ? "Installaties afgerond." : "";
    if (info.running) appTimer = setTimeout(() => void showAppInstallStatus().catch(showError), 1200);
  }

  function projectSet(id) {
    state.project = id;
    renderSession();
    projects();
  }

  function projects() {
    const {projects: items, conversations} = state.session;
    const rows = items.map((item) => {
      const row = element("div", undefined, "row");
      const actions = element("div", undefined, "button-row");
      actions.append(button("Nieuw gesprek in project", async () => {
        projectSet(item.id);
        await switchChat();
      }), button("Huidig gesprek toevoegen", async () => {
        await api("/api/project-chats", "POST", {conversation: state.conversation, project: item.id});
        await refreshSession();
        projectSet(item.id);
      }), button("Verwijderen", async () => {
        if (!confirm("Dit project verwijderen? Gesprekken blijven beschikbaar.")) return;
        await api("/api/projects/" + item.id, "DELETE");
        await refreshSession();
        projectSet(null);
      }, "subtle danger"));
      row.append(element("strong", item.name), actions);
      for (const chat of conversations.filter((c) => c.project === item.id)) {
        row.append(button(chat.title, () => { projectSet(item.id); return switchChat(chat.id); }, "nav"));
      }
      return row;
    });
    $("#projects").replaceChildren(button("Alle gesprekken tonen", () => projectSet(null)), ...rows);
  }

  async function resources() {
    clearTimeout(resourceTimer);
    if (state.view !== "models") return;
    if (trainingRunning) await refreshModels();
    const rows = await api("/api/resources");
    $("#resources").replaceChildren(...rows.map((pack) => {
      const row = element("div", undefined, "row");
      const summaries = {ready: "Geïnstalleerd", available: "Beschikbaar", missing: "Engine ontbreekt",
        downloading: "Bezig", failed: "Download mislukt"};
      row.append(element("strong", pack.label), element("p", summaries[pack.state] + (
        pack.size ? " · " + Math.round(pack.size / 1000000) + " MB" : ""
      ), "muted"));
      if (pack.detail) row.append(element("p", pack.detail, "content"));
      if (pack.state !== "ready" && pack.state !== "missing") {
        const pending = pack.state === "downloading";
        row.append(button(pending ? "Download pauzeren" : "Downloaden", async () => {
          await api("/api/resources", "POST", {id: pack.id, action: pending ? "cancel" : "start"});
          await resources();
        }));
      }
      return row;
    }));
    if (state.view === "models") resourceTimer = setTimeout(() => void resources().catch(showError), 1600);
  }

  async function read(url) {
    if (browsing) return;
    browsing = true;
    showError();
    $("#browser-page").replaceChildren(element("p", "Webpagina ophalen…", "muted"));
    try {
      const result = await api("/api/browser", "POST", {url});
      pages.push(result);
      displayPage(result);
    } finally {
      browsing = false;
      if (!pages.length) $("#browser-page").replaceChildren();
    }
  }

  function displayPage(page) {
    $("#browser-address").value = page.url;
    $("#browser-back").disabled = pages.length < 2;
    $("#browser-summary").disabled = !page.text;
    const list = element("div", undefined, "panel");
    list.append(element("strong", page.title), element("article", page.text, "browse-copy content"));
    const controls = element("div", undefined, "button-row");
    for (const link of page.links.slice(0, 35)) controls.append(button(link.label, () => read(link.url)));
    $("#browser-page").replaceChildren(list, controls);
  }

  async function automations() {
    const data = await api("/api/workspace");
    $("#keep-background").checked = data.background;
    $("#schedule-list").replaceChildren(...data.schedules.map((job) => {
      const row = element("div", undefined, "row");
      row.append(element("strong", job.name), element("p", job.enabled ?
        new Date(job.due * 1000).toLocaleString() : "Afgerond", "muted"));
      row.append(button("Verwijderen", async () => {
        await api("/api/schedules/" + job.id, "DELETE");
        await automations();
      }, "subtle danger"));
      return row;
    }));
    $("#backup-list").replaceChildren(...data.backups.map((backup) => {
      const row = element("div", undefined, "row");
      row.append(element("p", new Date(backup.created * 1000).toLocaleString() + " · " +
        Math.ceil(backup.size / 1024) + " kB", "muted"));
      row.append(button("Download ZIP", async () => {
        const blob = await api("/api/backups/" + backup.name);
        const url = URL.createObjectURL(blob);
        download(backup.name, url).click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }));
      return row;
    }));
  }

  async function vault() {
    const accounts = await api("/api/accounts");
    $("#vault-list").replaceChildren(...accounts.map((account) => {
      const row = element("div", undefined, "row");
      const actions = element("div", undefined, "button-row");
      const action = (name) => api("/api/account-action", "POST", {id: account.id, action: name});
      actions.append(button("Openen in Chrome", () => action("open")));
      if (account.can_fill) actions.append(button("Invullen in Jesse-venster", () => action("fill")));
      actions.append(button(account.can_fill ? "Invulrecht intrekken" : "Invullen toestaan", async () => {
        await api("/api/account-permission", "POST", {id: account.id, enabled: !account.can_fill});
        await vault();
      }));
      actions.append(button("Gebruikersnaam kopiëren", () => action("username")),
        button("Wachtwoord kopiëren", async () => {
          await action("password");
          const notice = element("p", "Wachtwoord gekopieerd. Jesse wist het klembord na 30 seconden.", "muted");
          row.append(notice);
          setTimeout(() => notice.remove(), 4000);
        }), button("Verwijderen", async () => {
          if (!confirm("Dit account uit de kluis verwijderen?")) return;
          await api("/api/accounts/" + account.id, "DELETE");
          await vault();
        }, "subtle danger"));
      row.append(element("strong", account.name), element("p", account.url + " · " + account.username, "muted"), actions);
      return row;
    }));
  }

  async function plugins() {
    const entries = await api("/api/plugins");
    $("#plugins-list").replaceChildren(...entries.map((plugin) => {
      const row = element("div", undefined, "panel stack");
      const input = element("textarea");
      input.rows = 3;
      input.maxLength = 8000;
      input.setAttribute("aria-label", "Invoer voor " + plugin.name);
      const output = element("pre", undefined, "content");
      const actions = element("div", undefined, "button-row");
      actions.append(button("Uitvoeren", async () => {
        const result = await api("/api/plugin-run", "POST", {id: plugin.id, text: input.value});
        output.textContent = result.text || "De plugin is afgerond.";
      }), button("Verwijderen", async () => {
        if (!confirm("Deze lokale plugin verwijderen?")) return;
        await api("/api/plugins/" + plugin.id, "DELETE");
        await plugins();
      }, "subtle danger"));
      row.append(element("strong", plugin.name), input, actions, output);
      return row;
    }));
  }

  async function windowsList() {
    const result = await api("/api/computer", "POST", {action: "windows"});
    $("#windows-controls").replaceChildren();
    $("#windows-list").replaceChildren(...result.windows.map((window) => button(window.title, () => inspect(window.id))));
  }

  async function inspect(id) {
    windowsTarget = id;
    const info = await api("/api/computer", "POST", {action: "inspect", window: id});
    const title = element("h2", info.title);
    const contents = info.controls.map((control) => {
      const row = element("div", undefined, "row");
      const actions = element("div", undefined, "button-row");
      async function run(action, text) {
        await api("/api/computer", "POST", {action, window: id, element: control.id, label: control.label,
          highlight: $("#windows-highlight").checked, cursor: $("#windows-cursor").checked, text});
        if (windowsTarget === id) await inspect(id);
      }
      if (control.click) actions.append(button("Klik", () => run("click")));
      if (control.write) {
        const text = element("input");
        text.maxLength = 4000;
        text.setAttribute("aria-label", "Tekst voor " + control.label);
        actions.append(text, button("Invullen", () => run("write", text.value)));
      }
      row.append(element("strong", control.label), actions);
      return row;
    });
    $("#windows-controls").replaceChildren(title, ...contents);
  }

  function form(selector, run) {
    $(selector).addEventListener("submit", (event) => {
      event.preventDefault();
      showError();
      void run(event.currentTarget).catch(showError);
    });
  }

  form("#project-form", async (formNode) => {
    await api("/api/projects", "POST", {name: $("#project-name").value});
    formNode.reset();
    await refreshSession();
    projects();
  });
  form("#browser-form", () => read($("#browser-address").value));
  $("#browser-interactive").addEventListener("click", () => {
    void api("/api/browser-open", "POST", {url: $("#browser-address").value}).catch(showError);
  });
  $("#browser-back").addEventListener("click", () => {
    if (pages.length < 2) return;
    pages.pop();
    displayPage(pages.at(-1));
  });
  $("#browser-summary").addEventListener("click", () => {
    const page = pages.at(-1);
    if (!page) return;
    const contents = new TextEncoder().encode(page.title + "\n" + page.url + "\n\n" + page.text.slice(0, 3600));
    const file = new File([contents], "webpagina.txt", {type: "text/plain"});
    showView("chat");
    void attach(file).then(() => {
      $("#prompt").value = "Vat deze webpagina samen en vermeld de bron.";
      $("#prompt").focus();
    }).catch(showError);
  });
  form("#schedule-form", async (formNode) => {
    const due = Math.floor(new Date($("#schedule-time").value).getTime() / 1000);
    await api("/api/schedules", "POST", {name: $("#schedule-name").value, prompt: $("#schedule-prompt").value,
      due, period: Number($("#schedule-repeat").value)});
    formNode.reset();
    await automations();
  });
  $("#desktop-pointer").addEventListener("change", async (event) => {
    const box = event.target;
    const enabled = box.checked;
    box.disabled = true;
    try {
      await api("/api/desktop-pointer", "POST", {enabled});
      box.checked = enabled;
    } catch (error) {
      box.checked = !enabled;
      showError(error);
    } finally {
      box.disabled = false;
    }
  });
  $("#keep-background").addEventListener("change", (event) => {
    void api("/api/background", "POST", {enabled: event.target.checked}).catch((error) => {
      event.target.checked = !event.target.checked;
      showError(error);
    });
  });
  $("#use-vulkan").addEventListener("change", (event) => {
    const control = event.target;
    void api("/api/graphics", "POST", {enabled: control.checked}).then(resources).catch((error) => {
      control.checked = !control.checked;
      showError(error);
    });
  });
  $("#use-cuda").addEventListener("change", (event) => {
    const control = event.target;
    void api("/api/cuda", "POST", {enabled: control.checked}).then(resources).catch(error => {
      control.checked = !control.checked;
      showError(error);
    });
  });
  $("#chat-choice").onchange = async (event) => {
    try {
      await api("/api/chat-model", "POST", {name: event.target.value});
      $("#choice-status").textContent = "Opgeslagen. Klik op Opnieuw starten om dit model te laden.";
    } catch (error) { showError(error); await refreshModels(); }
  };
  form("#example-form", async (node) => {
    const example = {vraag: $("#train-question").value.trim(), antwoord: $("#train-answer").value.trim()};
    trainingExamples = await api("/api/training-examples", "POST", {operation:"save", example});
    node.reset();
    renderExamples();
  });
  $("#train-start").onclick = () => {
    $("#train-start").disabled = true;
    void api("/api/train", "POST", {}).then(refreshModels).catch(error => {
      showError(error); renderExamples();
    });
  };
  $("#train-stop").onclick = () => void api("/api/train-stop", "POST", {}).then(refreshModels).catch(showError);
  form("#playwright-form", async (node) => {
    const button = node.querySelector("button");
    if (button.disabled) return;
    button.disabled = true;
    const status = $("#chrome-result");
    status.textContent = "Chrome voorbereiden… Bij het eerste gebruik downloadt Jesse Playwright (43 MB).";
    try {
      const result = await api("/api/search-chrome", "POST", {site: $("#search-site").value, query: $("#chrome-query").value});
      status.textContent = result.message;
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  });
  form("#semantic-form", async () => {
    const list = $("#semantic-results");
    list.replaceChildren(element("p", "Geheugen lokaal doorzoeken…", "muted"));
    try {
      const rows = await api("/api/note-search", "POST", {query: $("#semantic-query").value});
      list.replaceChildren(...(rows.length ? rows.map((row) => element("p", (row.source ? row.source + " · " : "") + row.text, "row content"))
        : [element("p", "Geen resultaten beschikbaar.", "muted")]));
    } catch (error) {
      list.replaceChildren();
      throw error;
    }
  });
  form("#plugin-form", async (formNode) => {
    const file = $("#plugin-file").files[0];
    if (!file || file.size > 2 * 1024 * 1024) throw new Error("Kies een WASM-bestand van maximaal 2 MB.");
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(new Error("Het pluginbestand kon niet worden gelezen."));
      reader.readAsDataURL(file);
    });
    await api("/api/plugins", "POST", {name: $("#plugin-name").value, data});
    formNode.reset();
    await plugins();
  });
  $("#backup-create").addEventListener("click", () => {
    void api("/api/backup", "POST", {}).then(automations).catch(showError);
  });
  form("#vault-form", async (formNode) => {
    const pending = api("/api/accounts", "POST", {name: $("#vault-name").value, url: $("#vault-url").value,
      username: $("#vault-user").value, password: $("#vault-password").value,
      can_fill: $("#vault-fill").checked});
    $("#vault-password").value = "";
    await pending;
    formNode.reset();
    await vault();
  });
  $("#windows-refresh").addEventListener("click", () => void windowsList().catch(showError));
  $("#apps-install-all").addEventListener("click", () => void installApp("all").catch(showError));
  return {view};
})();
