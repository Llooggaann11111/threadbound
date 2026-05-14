const state = {
  world: null,
  hero: null,
  scene: null,
  log: [],
  profile: null,
  activePanel: "sheet",
};

const sites = {
  crossroads: { label: "Crossroads", danger: 1 },
  market: { label: "Market", danger: 1 },
  library: { label: "Library", danger: 2 },
  wildwood: { label: "Wildwood", danger: 3 },
  river: { label: "River", danger: 2 },
  ruins: { label: "Ruins", danger: 4 },
  spire: { label: "Spire", danger: 5 },
};

const sceneImages = {
  crossroads: "/static/assets/oga_fantasy_back2.png",
  market: "/static/assets/fantasy_gate.png",
  library: "/static/assets/oga_fantasy_back.png",
  wildwood: "/static/assets/forest_backgrounds/2.png",
  river: "/static/assets/forest_backgrounds/4.png",
  ruins: "/static/assets/forest_backgrounds/3.png",
  spire: "/static/assets/fantasy_spire.png",
};

const sceneFilters = {
  crossroads: "saturate(1.06) contrast(1.02)",
  market: "saturate(1.16) contrast(1.08)",
  library: "saturate(0.82) contrast(1.16) brightness(0.86)",
  wildwood: "saturate(1.08) contrast(1.08)",
  river: "saturate(0.94) brightness(0.92)",
  ruins: "saturate(0.84) contrast(1.12) brightness(0.86)",
  spire: "saturate(1.04) contrast(1.1)",
};

const abilityDefs = [
  { key: "courage", label: "Might", short: "MGT" },
  { key: "wit", label: "Lore", short: "LOR" },
  { key: "grace", label: "Finesse", short: "FIN" },
  { key: "focus", label: "Spirit", short: "SPI" },
];

async function api(path, body = null) {
  const options = body
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    : {};
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(`Request failed: ${response.status}`);
  return response.json();
}

function setState(payload) {
  state.world = payload.world;
  state.hero = payload.hero;
  state.scene = payload.scene;
  state.log = payload.log || payload.results || [];
  if (payload.hero?.profile && Object.keys(payload.hero.profile).length) {
    state.profile = payload.hero.profile;
  }
  render();
}

function render() {
  document.title = state.world?.name || "Threadbound";
  text("#app-title", state.world?.name || "Threadbound");
  text("#ai-label", state.world?.ai || "local");
  text("#tagline", state.world?.tagline || "A solo RPG about vows, memory, and roads that refuse to stay put.");
  renderOrigins();
  renderHero();
  renderScene();
  renderRouteMap();
  renderAdventurerSheet();
  renderCharacterPreview();
  renderLatest();
  renderLog();
  renderDrawerPanel();
}

function renderOrigins() {
  if (!state.world) return;
  fillOriginSelect(document.querySelector("#origin-select"));
  fillOriginSelect(document.querySelector("#custom-origin-select"));
}

function fillOriginSelect(select) {
  if (!state.world || !select || select.children.length) return;
  Object.entries(state.world.origins).forEach(([key, origin]) => {
    const option = document.createElement("option");
    option.value = key;
    option.textContent = `${origin.name} (+${origin.stat})`;
    select.append(option);
  });
}

function renderHero() {
  const hero = state.hero;
  if (!hero) return;

  text("#hero-name-display", hero.name);
  const profileTitle = hero.profile?.title ? ` | ${hero.profile.title}` : "";
  text("#hero-origin-display", `${hero.origin}${profileTitle} | courage ${hero.courage} | wit ${hero.wit} | grace ${hero.grace}`);
  text("#hp-label", `HP ${hero.hp} / ${hero.max_hp}`);
  text("#level-value", levelFor(hero));
  text("#guard-value", guardFor(hero));
  text("#gold-value", hero.gold);
  text("#omen-value", hero.omen);

  const fill = document.querySelector("#hp-fill");
  const percent = Math.max(0, Math.min(100, (hero.hp / hero.max_hp) * 100));
  fill.style.width = `${percent}%`;

  const portrait = document.querySelector("#hero-portrait");
  portrait.style.filter = hero.omen > 3 ? "saturate(0.82) contrast(1.2)" : "";
}

function renderScene() {
  if (!state.scene || !state.hero) return;

  text("#scene-title", state.scene.title);
  text("#scene-desc", state.scene.description);
  text("#scene-kicker", sceneKicker(state.scene));

  const sceneArt = document.querySelector("#scene-art");
  const image = sceneImages[state.hero.location] || sceneImages.crossroads;
  sceneArt.style.backgroundImage = `url("${image}")`;
  sceneArt.style.filter = sceneFilters[state.hero.location] || "";

  const exits = document.querySelector("#exits");
  exits.replaceChildren();
  state.scene.exits.forEach((exitName) => {
    const button = document.createElement("button");
    button.className = "exit";
    button.textContent = `Go ${sites[exitName]?.label || exitName}`;
    button.addEventListener("click", () => sendCommand(`go ${exitName}`));
    exits.append(button);
  });
  renderRollBanner();
}

function sceneKicker(scene) {
  const tags = scene.tags?.length ? scene.tags.join(" / ") : "unknown";
  return `Danger ${scene.danger} | ${tags}`;
}

function renderRouteMap() {
  const root = document.querySelector("#route-map");
  if (!root || !state.hero) return;
  const exits = new Set(state.scene?.exits || []);
  root.replaceChildren();
  Object.entries(sites).forEach(([key, site]) => {
    const button = document.createElement("button");
    const isHere = state.hero.location === key;
    const canTravel = exits.has(key);
    button.className = `route-node ${isHere ? "is-here" : ""}`;
    button.disabled = !isHere && !canTravel;
    button.innerHTML = `<span>${site.label}</span><small>${isHere ? "here" : canTravel ? "open" : "locked"}</small>`;
    button.addEventListener("click", () => {
      if (!isHere && canTravel) sendCommand(`go ${key}`);
    });
    root.append(button);
  });
}

function renderAdventurerSheet() {
  const hero = state.hero;
  if (!hero) return;

  text("#sheet-name", hero.name);
  text("#sheet-origin", hero.profile?.title ? `${hero.origin} | ${hero.profile.title}` : hero.origin);
  text("#sheet-level", `Level ${levelFor(hero)}`);
  text("#sheet-guard", `Guard ${guardFor(hero)}`);
  text("#sheet-passive", `Sense ${passiveSenseFor(hero)}`);

  const abilityGrid = document.querySelector("#ability-grid");
  if (abilityGrid) {
    abilityGrid.replaceChildren();
    abilityDefs.forEach((ability) => {
      const value = Number(hero[ability.key] || 0);
      const card = document.createElement("article");
      card.className = "ability-card";
      card.innerHTML = `<span>${ability.short}</span><strong>${10 + value * 2}</strong><em>${formatModifier(value)}</em><small>${ability.label}</small>`;
      abilityGrid.append(card);
    });
  }

  renderDiceTray();
  renderSheetList("#sheet-pack", hero.inventory || [], "Empty");
  const quests = Object.entries(hero.quests || {}).map(([key, value]) => `${titleCase(key.replaceAll("_", " "))}: ${value}`);
  renderSheetList("#sheet-quests", quests, "No active quests");
}

function renderDiceTray() {
  const tray = document.querySelector("#dice-tray");
  if (!tray) return;
  const latestRoll = [...state.log].reverse().find((entry) => entry.roll)?.roll;
  tray.replaceChildren();
  const label = document.createElement("p");
  label.className = "panel-kicker";
  label.textContent = "D20 Tray";
  tray.append(label);
  if (!latestRoll) {
    const empty = document.createElement("p");
    empty.textContent = "No roll yet. Try a risky action or Parley.";
    tray.append(empty);
    return;
  }

  const roll = document.createElement("div");
  roll.className = `dice-readout ${latestRoll.success ? "success" : "failure"}`;
  roll.innerHTML = `<strong>${latestRoll.die}</strong><span>${titleCase(latestRoll.stat)} ${formatModifier(latestRoll.modifier)} = ${latestRoll.total}</span><small>DC ${latestRoll.difficulty} | ${latestRoll.success ? "Success" : "Setback"}</small>`;
  tray.append(roll);
}

function renderRollBanner() {
  const banner = document.querySelector("#roll-banner");
  if (!banner) return;
  const latest = state.log.length ? state.log[state.log.length - 1] : null;
  if (!latest?.roll) {
    banner.hidden = true;
    banner.replaceChildren();
    return;
  }
  banner.hidden = false;
  banner.className = `roll-banner ${latest.roll.success ? "success" : "failure"}`;
  banner.textContent =
    `d20 ${latest.roll.die} + ${titleCase(latest.roll.stat)} ${formatModifier(latest.roll.modifier)} = ` +
    `${latest.roll.total} vs DC ${latest.roll.difficulty} | ${latest.roll.success ? "Success" : "Setback"}`;
}

function renderSheetList(selector, items, emptyText) {
  const list = document.querySelector(selector);
  if (!list) return;
  list.replaceChildren();
  (items.length ? items : [emptyText]).slice(0, 5).forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    list.append(li);
  });
}

function renderCharacterPreview() {
  const target = document.querySelector("#character-preview");
  const startButton = document.querySelector("#start-character");
  if (!target || !startButton) return;
  target.replaceChildren();
  startButton.disabled = !state.profile;
  if (!state.profile) {
    const p = document.createElement("p");
    p.textContent = "Generate a profile or build your own custom hero.";
    target.append(p);
    return;
  }

  const title = document.createElement("h3");
  title.textContent = `${state.profile.name}, ${state.profile.title}`;
  const origin = document.createElement("p");
  origin.textContent = `${state.profile.origin_name} | ${state.profile.pronouns} | focus: ${state.profile.stat_focus}`;
  const look = document.createElement("p");
  look.textContent = `Look: ${state.profile.signature_look}.`;
  const vow = document.createElement("p");
  vow.textContent = `Vow: ${state.profile.vow}`;
  const item = document.createElement("p");
  item.textContent = `Starts with: ${state.profile.starting_item}.`;
  const tags = document.createElement("div");
  tags.className = "profile-tags";
  (state.profile.quality_tags || []).slice(0, 6).forEach((tag) => {
    const chip = document.createElement("span");
    chip.textContent = tag;
    tags.append(chip);
  });
  target.append(title, origin, look, vow, item, tags);
}

function levelFor(hero) {
  return Math.max(1, Math.floor((Number(hero.turn || 1) - 1) / 4) + 1);
}

function guardFor(hero) {
  return 10 + Number(hero.grace || 0) + (hero.profile ? 1 : 0);
}

function passiveSenseFor(hero) {
  return 10 + Number(hero.wit || 0) + Number(hero.focus || 0);
}

function formatModifier(value) {
  const numeric = Number(value || 0);
  return numeric >= 0 ? `+${numeric}` : String(numeric);
}

function titleCase(value) {
  return String(value)
    .split(" ")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function renderLatest() {
  const target = document.querySelector("#scene-feed");
  const latest = state.log.length ? state.log[state.log.length - 1] : null;
  target.replaceChildren();
  target.classList.toggle("is-visible", Boolean(latest));
  if (!latest) return;

  const title = document.createElement("h3");
  title.textContent = latest.title;
  target.append(title);
  latest.body.slice(0, 3).forEach((line) => {
    const p = document.createElement("p");
    p.textContent = line;
    target.append(p);
  });
}

function renderLog() {
  const log = document.querySelector("#log");
  log.replaceChildren();
  state.log.slice(-8).reverse().forEach((result) => {
    const entry = document.createElement("article");
    entry.className = "entry";
    const title = document.createElement("h3");
    title.textContent = result.title;
    entry.append(title);
    result.body.slice(0, 2).forEach((line) => {
      const p = document.createElement("p");
      p.textContent = line;
      entry.append(p);
    });
    log.append(entry);
  });
}

async function sendCommand(command) {
  const input = document.querySelector("#command");
  const value = command || input.value.trim();
  if (!value) return;
  input.value = "";
  try {
    setState(await api("/api/command", { command: value }));
  } catch (error) {
    renderNotice("Connection", [error.message]);
  }
}

function renderNotice(titleText, body) {
  const target = document.querySelector("#scene-feed");
  target.replaceChildren();
  target.classList.add("is-visible");
  const title = document.createElement("h3");
  title.textContent = titleText;
  target.append(title);
  body.forEach((line) => {
    const p = document.createElement("p");
    p.textContent = line;
    target.append(p);
  });
}

function renderForgeReport(report) {
  const target = document.querySelector("#forge-report");
  const counts = report.finding_counts || {};
  const countText = Object.entries(counts)
    .map(([severity, count]) => `${severity}: ${count}`)
    .join(" | ") || "no findings";
  const fixes = report.fixes || [];
  const findings = report.findings || [];
  const list = document.createElement("ul");
  [...fixes.map((item) => `fix: ${item.path}`), ...findings.map((item) => `${item.severity}: ${item.path} ${item.message}`)]
    .slice(0, 8)
    .forEach((line) => {
      const li = document.createElement("li");
      li.textContent = line;
      list.append(li);
    });
  target.replaceChildren();
  const summary = document.createElement("div");
  summary.textContent = `Forge Bot ${report.source_version} | scanned ${report.scanned_files} files | ${countText}`;
  target.append(summary);
  if (list.children.length) target.append(list);
}

function renderOpenClawStatus(report) {
  const target = document.querySelector("#openclaw-report");
  const metadata = report.metadata || {};
  const summary = document.createElement("div");
  summary.textContent =
    `${metadata.name || "openclaw"} ${metadata.version || ""} | ` +
    `${metadata.license || "unknown license"} | ` +
    `${Math.round((report.size_bytes || 0) / 1024 / 1024)} MB | ` +
    `${report.file_count || 0} files`;

  const runtime = document.createElement("div");
  runtime.append("Node ");
  runtime.append(code(report.node_version || "missing"));
  runtime.append(" | pnpm ");
  runtime.append(code(report.pnpm_version || "missing"));
  runtime.append(" | dist ");
  runtime.append(code(report.has_dist ? "present" : "missing"));

  const notes = document.createElement("ul");
  (report.runtime_notes || []).forEach((note) => {
    const li = document.createElement("li");
    li.textContent = note;
    notes.append(li);
  });
  target.replaceChildren(summary, runtime, notes);
}

function renderOpenClawHelp(report) {
  const target = document.querySelector("#openclaw-report");
  const output = report.stdout || report.stderr || report.reason || "No output.";
  const pre = document.createElement("pre");
  pre.textContent = output.slice(0, 1800);
  target.replaceChildren(pre);
}

function text(selector, value) {
  const element = document.querySelector(selector);
  if (element) element.textContent = value;
}

function code(value) {
  const element = document.createElement("code");
  element.textContent = value;
  return element;
}

function openDrawer(panel = state.activePanel) {
  document.body.classList.add("drawer-open");
  document.querySelector("#drawer-toggle").setAttribute("aria-expanded", "true");
  setDrawerPanel(panel);
}

function closeDrawer() {
  document.body.classList.remove("drawer-open");
  document.querySelector("#drawer-toggle").setAttribute("aria-expanded", "false");
}

function setDrawerPanel(panel) {
  state.activePanel = panel;
  renderDrawerPanel();
}

function renderDrawerPanel() {
  document.querySelectorAll("[data-panel]").forEach((panel) => {
    panel.hidden = panel.dataset.panel !== state.activePanel;
  });
  document.querySelectorAll("[data-panel-tab]").forEach((tab) => {
    const isActive = tab.dataset.panelTab === state.activePanel;
    tab.classList.toggle("is-active", isActive);
    tab.setAttribute("aria-selected", String(isActive));
  });
}

document.querySelector("#command-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sendCommand();
});

document.querySelectorAll("[data-command]").forEach((button) => {
  button.addEventListener("click", () => sendCommand(button.dataset.command));
});

document.querySelector("#new-game").addEventListener("click", async () => {
  const name = document.querySelector("#hero-name").value.trim() || "Wanderer";
  const origin = document.querySelector("#origin-select").value || "1";
  try {
    state.profile = null;
    setState(await api("/api/new", { name, origin }));
  } catch (error) {
    renderNotice("Connection", [error.message]);
  }
});

document.querySelector("#random-character").addEventListener("click", async () => {
  const origin = document.querySelector("#custom-origin-select").value || document.querySelector("#origin-select").value || "1";
  try {
    const result = await api("/api/character/random", { origin, seed: Date.now() });
    state.profile = result.profile;
    document.querySelector("#custom-name").value = state.profile.name;
    renderCharacterPreview();
    openDrawer("character");
    renderNotice("Character Generated", [`${state.profile.name} is ready. Use Start Profile to begin.`]);
  } catch (error) {
    renderNotice("Character Lab", [error.message]);
  }
});

document.querySelector("#build-custom").addEventListener("click", async () => {
  const data = {
    name: document.querySelector("#custom-name").value.trim() || document.querySelector("#hero-name").value.trim(),
    origin_key: document.querySelector("#custom-origin-select").value || document.querySelector("#origin-select").value || "1",
    pronouns: document.querySelector("#custom-pronouns").value.trim(),
    stat_focus: document.querySelector("#custom-stat-select").value || "focus",
    vow: document.querySelector("#custom-vow").value.trim(),
    signature_look: document.querySelector("#custom-look").value.trim(),
  };
  try {
    const result = await api("/api/character/custom", data);
    state.profile = result.profile;
    renderCharacterPreview();
    openDrawer("character");
    renderNotice("Custom Profile Built", [`${state.profile.name} is ready. Use Start Profile to begin.`]);
  } catch (error) {
    renderNotice("Character Lab", [error.message]);
  }
});

document.querySelector("#start-character").addEventListener("click", async () => {
  if (!state.profile) return;
  try {
    setState(await api("/api/new", { profile: state.profile }));
    renderNotice("Run Started", [`${state.profile.name} has entered Threadbound.`]);
  } catch (error) {
    renderNotice("Character Lab", [error.message]);
  }
});

document.querySelector("#save-game").addEventListener("click", async () => {
  setState(await api("/api/save", {}));
});

document.querySelector("#load-game").addEventListener("click", async () => {
  setState(await api("/api/load", {}));
});

document.querySelector("#forge-inspect").addEventListener("click", async () => {
  renderForgeReport(await api("/api/forge/inspect", {}));
});

document.querySelector("#forge-diff").addEventListener("click", async () => {
  renderForgeReport(await api("/api/forge/diff", {}));
});

document.querySelector("#forge-fix").addEventListener("click", async () => {
  renderForgeReport(await api("/api/forge/fix", {}));
});

document.querySelector("#openclaw-status").addEventListener("click", async () => {
  renderOpenClawStatus(await api("/api/openclaw/status", {}));
});

document.querySelector("#openclaw-help").addEventListener("click", async () => {
  renderOpenClawHelp(await api("/api/openclaw/help", {}));
});

document.querySelector("#drawer-toggle").addEventListener("click", () => {
  if (document.body.classList.contains("drawer-open")) {
    closeDrawer();
  } else {
    openDrawer();
  }
});

document.querySelector("#drawer-close").addEventListener("click", closeDrawer);

document.querySelectorAll("[data-panel-tab]").forEach((tab) => {
  tab.addEventListener("click", () => setDrawerPanel(tab.dataset.panelTab));
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    closeDrawer();
  }
});

api("/api/state").then(setState).catch((error) => {
  renderNotice("Connection", [error.message]);
});
