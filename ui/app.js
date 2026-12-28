const loginView = document.querySelector("#login-view");
const dashboardView = document.querySelector("#dashboard-view");
const loginForm = document.querySelector("#login-form");
const loginPassword = document.querySelector("#login-password");
const loginButton = document.querySelector("#login-button");
const loginNotice = document.querySelector("#login-notice");
const logoutButton = document.querySelector("#logout-button");
const statusNode = document.querySelector("#notice");
const profileList = document.querySelector("#profiles");
const clientList = document.querySelector("#clients");
const form = document.querySelector("#add-profile-form");
const submitButton = form.querySelector('button[type="submit"]');
const apForm = document.querySelector("#ap-settings-form");
const apSubmitButton = document.querySelector("#apply-ap-button");
const modeSelect = document.querySelector("#mode-select");
const scanPanel = document.querySelector("#scan-panel");
const scanResults = document.querySelector("#scan-results");
const scanSearch = document.querySelector("#scan-search");
const nfcScanButton = document.querySelector("#nfc-scan-button");
const nfcResult = document.querySelector("#nfc-result");
const nfcReaderStatus = document.querySelector("#nfc-reader-status");
const nfcReadButton = document.querySelector("#nfc-read-button");
const nfcWriteForm = document.querySelector("#nfc-write-form");
const nfcWriteText = document.querySelector("#nfc-write-text");
const nfcWritePrefix = document.querySelector("#nfc-write-prefix");
const nfcWriteConfirm = document.querySelector("#nfc-write-confirm");
const nfcWriteButton = document.querySelector("#nfc-write-button");
const nfcEmulateForm = document.querySelector("#nfc-emulate-form");
const nfcEmulateName = document.querySelector("#nfc-emulate-name");
const nfcEmulateText = document.querySelector("#nfc-emulate-text");
const nfcEmulateState = document.querySelector("#nfc-emulate-state");
const nfcEmulateStartButton = document.querySelector("#nfc-emulate-start-button");
const nfcEmulateStopButton = document.querySelector("#nfc-emulate-stop-button");
let scannedNetworks = [];
let authenticated = false;
let busy = false;
let apNameEdited = false;

// The backend counts payload limits in UTF-8 bytes (server.py NFC_MAX_PAYLOAD);
// a naive maxlength would over-count multibyte characters client-side.
function utf8ByteLength(text) {
  return new TextEncoder().encode(text).length;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    cache: "no-store",
    credentials: "same-origin",
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  });
  const text = await response.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = { message: text }; }
  }
  if (!response.ok) {
    const error = new Error(data?.error || data?.message || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return data;
}

function showLogin(message = "") {
  authenticated = false;
  dashboardView.hidden = true;
  loginView.hidden = false;
  logoutButton.hidden = true;
  loginPassword.value = "";
  loginNotice.textContent = message;
  loginNotice.className = `notice ${message ? "error" : ""}`;
  loginNotice.hidden = !message;
}

function showDashboard({ signedIn = false } = {}) {
  authenticated = true;
  loginView.hidden = true;
  dashboardView.hidden = false;
  logoutButton.hidden = false;
  loginNotice.hidden = true;
  if (signedIn) {
    window.scrollTo(0, 0);
    document.querySelector("#dashboard-title").focus({ preventScroll: true });
    showNotice("Signed in. Network controls are ready.", "success");
  }
}

function showNotice(message, kind = "success") {
  statusNode.textContent = message;
  statusNode.className = `notice ${kind}`;
  statusNode.hidden = false;
  window.clearTimeout(showNotice.timer);
  showNotice.timer = window.setTimeout(() => { statusNode.hidden = true; }, 5500);
}

function setPill(node, text, state) {
  node.textContent = text;
  node.className = `state-pill ${state}`;
}

function renderStatus(data) {
  const ap = data?.ap || {};
  const uplink = data?.uplink || {};
  const apName = ap.ssid || "Not broadcasting";
  document.querySelector("#ap-ssid").textContent = apName;
  document.querySelector("#ap-current-name").textContent = apName;
  if (!apNameEdited && ap.ssid) document.querySelector("#ap-new-ssid").value = ap.ssid;
  document.querySelector("#ap-ip").textContent = ap.ip || "—";
  const clients = Array.isArray(ap.clients) ? ap.clients : [];
  document.querySelector("#client-count").textContent = String(clients.length);
  setPill(document.querySelector("#ap-state"), ap.ssid ? "Online" : "Offline", ap.ssid ? "good" : "bad");

  document.querySelector("#uplink-ssid").textContent = uplink.connected ? (uplink.ssid || "Connected") : "No uplink";
  document.querySelector("#uplink-signal").textContent = Number.isFinite(Number(uplink.signal)) ? `${Math.round(Number(uplink.signal))}%` : "—";
  const internetOkay = uplink.internet === true;
  setPill(document.querySelector("#internet-state"), uplink.connected ? (internetOkay ? "Online" : "No internet") : "Offline", uplink.connected && internetOkay ? "good" : "pending");
  const signalLevel = Number.isFinite(Number(uplink.signal)) ? Math.min(4, Math.max(1, Math.ceil(Number(uplink.signal) / 25))) : 0;
  const bars = document.querySelector("#uplink-bars");
  if (signalLevel > 0) bars.dataset.level = String(signalLevel); else delete bars.dataset.level;
  modeSelect.value = data?.mode === "manual" ? "manual" : "auto";
  document.querySelector("#mode-label").textContent = modeSelect.value === "auto" ? "Automatic" : "Manual";

  document.querySelector("#bar-ap").textContent = ap.ssid ? "Up" : "Down";
  document.querySelector("#bar-ap-led").className = `led ${ap.ssid ? "good" : "bad"}`;
  document.querySelector("#bar-uplink").textContent = uplink.connected ? (uplink.ssid || "Up") : "Down";
  document.querySelector("#bar-up-led").className = `led ${uplink.connected ? (internetOkay ? "good" : "pending") : "bad"}`;

  renderClients(clients);
  const desktop = data?.desktop || {};
  const desktopOkay = desktop.available === true;
  const desktopButton = document.querySelector("#open-desktop-button");
  desktopButton.setAttribute("aria-disabled", desktopOkay ? "false" : "true");
  desktopButton.title = desktopOkay ? "Open the Pi desktop in a new tab" : "Desktop starting or unavailable";
  const desktopPill = document.querySelector("#desktop-state");
  if (desktopPill) {
    if (desktop.available === true) setPill(desktopPill, "Streaming", "good");
    else if (desktop.running === true) setPill(desktopPill, "Starting", "pending");
    else setPill(desktopPill, "Idle", "bad");
  }
  document.querySelector("#last-updated").textContent = `Updated ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
}

function startClock() {
  const clock = document.querySelector("#menubar-clock");
  const tick = () => {
    clock.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  };
  tick();
  window.setInterval(tick, 30000);
}

startClock();

function renderClients(clients) {
  clientList.replaceChildren();
  if (!clients.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "No devices connected to the private AP.";
    clientList.append(empty);
    return;
  }
  for (const client of clients) {
    const row = document.createElement("div");
    row.className = "client-row";
    for (const [value, strong] of [[client.name || "Unnamed Wi-Fi device", true], [client.ip || "No IP", false], [client.mac || "Unknown MAC", false]]) {
      const cell = document.createElement(strong ? "strong" : "span");
      cell.textContent = value;
      row.append(cell);
    }
    clientList.append(row);
  }
}

function makeProfile(profile) {
  const card = document.createElement("article");
  card.className = "profile-card";

  const icon = document.createElement("div");
  icon.className = "profile-icon";
  icon.setAttribute("aria-hidden", "true");
  icon.textContent = "⌁";
  card.append(icon);

  const main = document.createElement("div");
  main.className = "profile-main";
  const name = document.createElement("div");
  name.className = "profile-name";
  name.textContent = profile.ssid || "Unnamed network";
  if (profile.active) {
    const tag = document.createElement("span");
    tag.className = "active-tag";
    tag.textContent = "Uplink";
    name.append(tag);
  }
  const meta = document.createElement("div");
  meta.className = "profile-meta";
  meta.textContent = `Priority ${Number(profile.priority) || 0} · ${profile.autoconnect ? "Automatic" : "Manual"}`;
  const settings = document.createElement("div");
  settings.className = "profile-settings";
  const priorityLabel = document.createElement("label");
  priorityLabel.className = "inline-field priority-edit";
  priorityLabel.textContent = "Priority";
  const priorityInput = document.createElement("input");
  priorityInput.type = "number";
  priorityInput.min = "-999";
  priorityInput.max = "999";
  priorityInput.value = String(Number(profile.priority) || 0);
  priorityInput.setAttribute("aria-label", `Priority for ${profile.ssid}`);
  priorityLabel.append(priorityInput);
  const autoLabel = document.createElement("label");
  autoLabel.className = "inline-check";
  const autoInput = document.createElement("input");
  autoInput.type = "checkbox";
  autoInput.checked = Boolean(profile.autoconnect);
  autoInput.setAttribute("aria-label", `Use ${profile.ssid} automatically`);
  const autoText = document.createElement("span");
  autoText.textContent = "Auto";
  autoLabel.append(autoInput, autoText);
  const saveSettings = document.createElement("button");
  saveSettings.type = "button";
  saveSettings.className = "small-button settings-save";
  saveSettings.textContent = "Save";
  saveSettings.addEventListener("click", () => runAction(saveSettings, () => api(`/api/profiles/${encodeURIComponent(profile.id)}`, {
    method: "PATCH",
    body: JSON.stringify({ priority: Number(priorityInput.value) || 0, autoconnect: autoInput.checked }),
  }), "Profile settings saved. No connection switch was requested."));
  settings.append(priorityLabel, autoLabel, saveSettings);
  main.append(name, meta, settings);
  card.append(main);

  const actions = document.createElement("div");
  actions.className = "profile-actions";
  const connect = document.createElement("button");
  connect.type = "button";
  connect.className = "small-button";
  connect.textContent = profile.active ? "Connected" : "Connect";
  connect.disabled = Boolean(profile.active);
  connect.addEventListener("click", () => {
    const message = modeSelect.value === "auto"
      ? "Connection requested. Automatic mode may choose another saved network by priority and signal."
      : "Connection requested. Manual mode will keep this choice.";
    runAction(connect, () => api(`/api/profiles/${encodeURIComponent(profile.id)}/connect`, { method: "POST" }), message);
  });

  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "small-button danger";
  remove.textContent = "Remove";
  remove.addEventListener("click", async () => {
    if (!window.confirm(`Remove the saved profile “${profile.ssid}”?`)) return;
    await runAction(remove, () => api(`/api/profiles/${encodeURIComponent(profile.id)}`, { method: "DELETE" }), "Saved network removed.");
  });
  actions.append(connect, remove);
  card.append(actions);
  return card;
}

function renderProfiles(profiles) {
  profileList.replaceChildren();
  document.querySelector("#profile-count").textContent = String(profiles.length);
  if (!profiles.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Add an authorized network to use it as an uplink.";
    profileList.append(empty);
    return;
  }
  for (const profile of [...profiles].sort((a, b) => Number(b.priority) - Number(a.priority))) {
    profileList.append(makeProfile(profile));
  }
}

function renderScanResults() {
  const search = scanSearch.value.trim().toLocaleLowerCase();
  const visible = scannedNetworks.filter((network) => String(network.ssid || "").toLocaleLowerCase().includes(search));
  scanResults.replaceChildren();
  if (!visible.length) {
    const empty = document.createElement("div");
    empty.className = "scan-empty";
    empty.textContent = scannedNetworks.length ? "No matching networks." : "No visible networks found. You can type a hidden SSID below.";
    scanResults.append(empty);
    return;
  }
  for (const network of visible) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "scan-result";
    item.setAttribute("role", "option");
    const name = document.createElement("span");
    name.className = "scan-result-name";
    name.textContent = network.ssid;
    const meta = document.createElement("span");
    meta.className = "scan-result-meta";
    const signal = Number.isFinite(Number(network.signal)) ? `${Math.round(Number(network.signal))}%` : "Signal unknown";
    const security = String(network.security || "Open");
    const enterprise = /enterprise|802.?1x|eap/i.test(security);
    meta.textContent = enterprise ? `${signal} · Enterprise soon` : `${signal} · ${security}`;
    item.disabled = enterprise;
    if (!enterprise) {
      item.addEventListener("click", () => {
        document.querySelector("#ssid").value = network.ssid;
        document.querySelector("#password").focus();
        showNotice(`Selected ${network.ssid}. Add credentials only if you are authorized to use it.`, "success");
      });
    }
    item.append(name, meta);
    scanResults.append(item);
  }
}

async function scanNearbyNetworks() {
  const scanButton = document.querySelector("#scan-button");
  scanPanel.hidden = false;
  scanButton.disabled = true;
  scanButton.textContent = "Scanning…";
  scanResults.replaceChildren();
  const loading = document.createElement("div");
  loading.className = "scan-empty";
  loading.textContent = "Looking for visible networks…";
  scanResults.append(loading);
  try {
    const result = await api("/api/scan");
    scannedNetworks = Array.isArray(result) ? result : (Array.isArray(result?.networks) ? result.networks : []);
    renderScanResults();
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    scannedNetworks = [];
    const message = document.createElement("div");
    message.className = "scan-empty";
    message.textContent = `Scan failed: ${error.message}`;
    scanResults.replaceChildren(message);
  } finally {
    scanButton.disabled = false;
    scanButton.textContent = "Scan nearby";
  }
}

async function scanNfcTag() {
  nfcScanButton.disabled = true;
  nfcScanButton.textContent = "Scanning…";
  nfcResult.className = "nfc-result pending";
  nfcResult.textContent = "Checking the PN532 reader…";
  try {
    const result = await api("/api/nfc/scan", { method: "POST" });
    const reader = result?.reader || {};
    if (!reader.connected) {
      renderNfcReader(reader);
      nfcResult.className = "nfc-result error";
      nfcResult.textContent = "PN532 reader not detected. Check its SPI connection and power.";
      return;
    }
    renderNfcReader(reader);
    if (!result.tag) {
      nfcResult.className = "nfc-result success";
      nfcResult.textContent = `Reader ready (${reader.chip || "PN532"}). No tag detected. Hold an owned NFC tag close to the antenna and scan again.`;
      return;
    }
    const technology = String(result.tag.technology || "NFC tag").slice(0, 80);
    const uid = String(result.tag.uid || "Unavailable").slice(0, 80);
    nfcResult.className = "nfc-result success";
    nfcResult.replaceChildren();
    const readerLine = document.createElement("span");
    readerLine.textContent = `Reader ready (${reader.chip || "PN532"})`;
    const technologyLine = document.createElement("strong");
    technologyLine.textContent = `Tag type: ${technology}`;
    const uidLine = document.createElement("code");
    uidLine.textContent = `UID: ${uid}`;
    nfcResult.append(readerLine, technologyLine, uidLine);
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    nfcResult.className = "nfc-result error";
    nfcResult.textContent = `NFC scan failed: ${error.message}`;
  } finally {
    nfcScanButton.disabled = false;
    nfcScanButton.textContent = "Scan for tag";
  }
}

function renderNfcReader(reader) {
  if (reader?.connected) {
    nfcReaderStatus.textContent = `PN532 reader detected (${reader.chip || "PN532"}).`;
  } else if (reader) {
    nfcReaderStatus.textContent = "PN532 reader not detected. Check its SPI connection and power.";
  } else {
    nfcReaderStatus.textContent = "Reader health unknown.";
  }
}

function renderNfcPayload(hex) {
  // Prefer readable text when the payload decodes cleanly as UTF-8; otherwise
  // fall back to a truncated hex dump.
  let label = "Payload";
  let shown = "";
  let asHex = false;
  try {
    const bytes = Uint8Array.from(hex, (char) => parseInt(char, 16));
    const decoded = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    if (decoded.trim()) { label = "Text"; shown = decoded; }
  } catch {
    asHex = true;
  }
  if (asHex) shown = hex.length > 200 ? `${hex.slice(0, 200)}… (${hex.length / 2} bytes)` : hex;
  return { label, shown };
}

function appendNdefRecords(node, ndef) {
  const records = ndef?.records || [];
  if (!records.length) return;
  const header = document.createElement("span");
  header.textContent = `${records.length} NDEF record${records.length > 1 ? "s" : ""}${ndef.capacity_bytes ? ` · ${ndef.capacity_bytes}-byte file` : ""}`;
  node.append(header);
  records.forEach((record, index) => {
    const type = document.createElement("strong");
    type.textContent = `${index + 1}. ${record.type || "00"} (TNF ${record.tnf})`;
    const { label, shown } = renderNfcPayload(record.payload_hex || "");
    const body = document.createElement("code");
    body.textContent = `${label}: ${shown}`;
    node.append(type, body);
  });
}

async function readNfcTag() {
  nfcReadButton.disabled = true;
  nfcReadButton.textContent = "Reading…";
  nfcResult.className = "nfc-result pending";
  nfcResult.textContent = "Reading the tag's NDEF records…";
  try {
    const result = await api("/api/nfc/read", { method: "POST" });
    nfcResult.className = "nfc-result success";
    nfcResult.replaceChildren();
    const target = document.createElement("span");
    target.textContent = "Tag read complete.";
    nfcResult.append(target);
    if (result?.ndef?.records?.length) {
      appendNdefRecords(nfcResult, result.ndef);
    } else {
      const note = document.createElement("span");
      note.textContent = "No NDEF records found — the tag may hold raw data, or be a Type 4 tag (only Type 2 tags decode here).";
      nfcResult.append(note);
    }
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    nfcResult.className = "nfc-result error";
    nfcResult.textContent = `Tag read failed: ${error.message}`;
  } finally {
    nfcReadButton.disabled = false;
    nfcReadButton.textContent = "Read tag";
  }
}

async function writeNfcTag(event) {
  event.preventDefault();
  const text = nfcWriteText.value.trim();
  const prefix = nfcWritePrefix.value.trim();
  if (!text) { showNotice("Enter the text record to write.", "error"); return; }
  const textBytes = utf8ByteLength(text);
  if (textBytes > 2048) {
    showNotice(`Text is ${textBytes} UTF-8 bytes; the limit is 2048. Remove ${textBytes - 2048} bytes.`, "error");
    return;
  }
  if (!nfcWriteConfirm.checked) { showNotice("Confirm that the tag is yours before writing.", "error"); return; }
  nfcWriteButton.disabled = true;
  nfcWriteButton.querySelector("span").textContent = "Writing…";
  nfcResult.className = "nfc-result pending";
  nfcResult.textContent = "Writing the text record to the tag…";
  try {
    const body = { text, confirm: true };
    if (prefix) body.uid_prefix = prefix;
    const result = await api("/api/nfc/write", { method: "POST", body: JSON.stringify(body) });
    nfcResult.className = "nfc-result success";
    nfcResult.replaceChildren();
    const line = document.createElement("span");
    line.textContent = `Wrote ${result?.bytes_written ?? textBytes} bytes to tag ${result?.tag?.uid || "unknown UID"}.`;
    nfcResult.append(line);
    nfcWriteText.value = "";
    nfcWriteConfirm.checked = false;
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    nfcResult.className = "nfc-result error";
    nfcResult.textContent = `Tag write failed: ${error.message}`;
  } finally {
    nfcWriteButton.disabled = false;
    nfcWriteButton.querySelector("span").textContent = "Write tag";
  }
}

function renderNfcEmulation(state) {
  if (state?.running) {
    nfcEmulateState.className = "nfc-result success";
    nfcEmulateState.textContent = `Emulating "${state.name || "unnamed"}" as a Type 4 tag (PID ${state.pid}). Tap a phone to decode it.`;
    nfcEmulateStopButton.hidden = false;
    nfcEmulateStartButton.disabled = true;
  } else {
    nfcEmulateState.className = "nfc-result";
    nfcEmulateState.textContent = "Emulation is stopped.";
    nfcEmulateStopButton.hidden = true;
    nfcEmulateStartButton.disabled = false;
  }
}

async function refreshNfcEmulation() {
  if (!authenticated) return;
  try {
    renderNfcEmulation(await api("/api/nfc/emulate"));
  } catch {
    // Leave the last known state; a failed poll is not worth an error notice.
  }
}

async function startNfcEmulation(event) {
  event.preventDefault();
  const name = nfcEmulateName.value.trim();
  const text = nfcEmulateText.value.trim();
  if (!name) { showNotice("Give the emulated tag a name.", "error"); return; }
  if (!text) { showNotice("Enter the text record to emulate.", "error"); return; }
  const textBytes = utf8ByteLength(text);
  if (textBytes > 2048) {
    showNotice(`Text is ${textBytes} UTF-8 bytes; the limit is 2048. Remove ${textBytes - 2048} bytes.`, "error");
    return;
  }
  nfcEmulateStartButton.disabled = true;
  nfcEmulateStartButton.querySelector("span").textContent = "Starting…";
  nfcEmulateState.className = "nfc-result pending";
  nfcEmulateState.textContent = "Starting the emulation…";
  try {
    const state = await api("/api/nfc/emulate/start", {
      method: "POST",
      body: JSON.stringify({ name, text }),
    });
    renderNfcEmulation(state);
    nfcEmulateText.value = "";
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    nfcEmulateState.className = "nfc-result error";
    nfcEmulateState.textContent = `Could not start emulation: ${error.message}`;
    nfcEmulateStartButton.disabled = false;
    nfcEmulateStartButton.querySelector("span").textContent = "Start emulation";
  }
}

async function stopNfcEmulation() {
  nfcEmulateStopButton.disabled = true;
  nfcEmulateStopButton.textContent = "Stopping…";
  try {
    renderNfcEmulation(await api("/api/nfc/emulate/stop", { method: "POST" }));
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    showNotice(`Could not stop emulation: ${error.message}`, "error");
  } finally {
    nfcEmulateStopButton.disabled = false;
    nfcEmulateStopButton.textContent = "Stop emulation";
  }
}

async function refresh() {
  if (!authenticated) return;
  try {
    const [status, profiles] = await Promise.all([api("/api/status"), api("/api/profiles")]);
    renderStatus(status);
    renderProfiles(Array.isArray(profiles) ? profiles : []);
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    showNotice(`Could not reach the local controller: ${error.message}`, "error");
    document.querySelector("#last-updated").textContent = "Status unavailable";
  }
}

async function runAction(button, action, successMessage) {
  if (busy) return;
  busy = true;
  button.disabled = true;
  try {
    await action();
    showNotice(successMessage, "success");
    await refresh();
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    showNotice(error.message, "error");
  } finally {
    busy = false;
    button.disabled = false;
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loginButton.disabled = true;
  loginNotice.hidden = true;
  try {
    await api("/api/login", { method: "POST", body: JSON.stringify({ password: loginPassword.value }) });
    showDashboard({ signedIn: true });
    await refresh();
  } catch (error) {
    loginNotice.textContent = error.status === 401 ? "That control password did not match." : `Sign-in failed: ${error.message}`;
    loginNotice.className = "notice error";
    loginNotice.hidden = false;
  } finally {
    loginPassword.value = "";
    loginButton.disabled = false;
  }
});

logoutButton.addEventListener("click", async () => {
  logoutButton.disabled = true;
  try { await api("/api/logout", { method: "POST" }); } catch { /* Clear the local view even if the session already expired. */ }
  showLogin("You are signed out.");
  logoutButton.disabled = false;
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const ssidInput = document.querySelector("#ssid");
  const passwordInput = document.querySelector("#password");
  const payload = {
    ssid: ssidInput.value.trim(),
    password: passwordInput.value,
    priority: Number(document.querySelector("#priority").value) || 0,
    autoconnect: document.querySelector("#autoconnect").checked,
  };
  if (!payload.ssid) {
    ssidInput.focus();
    showNotice("Enter the network name first.", "error");
    return;
  }
  busy = true;
  submitButton.disabled = true;
  try {
    await api("/api/profiles", { method: "POST", body: JSON.stringify(payload) });
    form.reset();
    document.querySelector("#priority").value = "0";
    showNotice(payload.autoconnect ? "Profile saved. Use Connect to switch now; automatic mode may select it when choosing an uplink." : "Profile saved for manual use. Use Connect to switch now.", "success");
    await refresh();
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    showNotice(error.message, "error");
  } finally {
    passwordInput.value = "";
    busy = false;
    submitButton.disabled = false;
  }
});

apForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const ssid = document.querySelector("#ap-new-ssid").value.trim();
  const passwordInput = document.querySelector("#ap-new-password");
  const password = passwordInput.value;
  if (!ssid) {
    document.querySelector("#ap-new-ssid").focus();
    showNotice("Enter the new access point name.", "error");
    return;
  }
  if (!window.confirm("Applying access point settings will disconnect all devices. Continue?")) return;
  busy = true;
  apSubmitButton.disabled = true;
  showNotice("Applying access point settings. This device will disconnect; reconnect to the SSID shown in the form and reopen http://10.42.0.1:8080.", "pending");
  try {
    await api("/api/ap", { method: "POST", body: JSON.stringify({ ssid, password, confirm_disconnect: true }) });
    passwordInput.value = "";
    showNotice(`AP settings applied. Reconnect to ${ssid}, then open http://10.42.0.1:8080.`, "success");
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    showNotice(`The AP may have restarted. If this device disconnected, reconnect to ${ssid} and open http://10.42.0.1:8080. Details: ${error.message}`, "error");
  } finally {
    passwordInput.value = "";
    busy = false;
    apSubmitButton.disabled = false;
  }
});

document.querySelector("#ap-new-ssid").addEventListener("input", () => { apNameEdited = true; });

modeSelect.addEventListener("change", async () => {
  const nextMode = modeSelect.value;
  modeSelect.disabled = true;
  try {
    await api("/api/mode", { method: "POST", body: JSON.stringify({ mode: nextMode }) });
    document.querySelector("#mode-label").textContent = nextMode === "auto" ? "Automatic" : "Manual";
    showNotice(`Uplink mode set to ${nextMode}.`, "success");
  } catch (error) {
    if (error.status === 401) return showLogin("Your session expired. Sign in again.");
    showNotice(error.message, "error");
    await refresh();
  } finally {
    modeSelect.disabled = false;
  }
});

document.querySelector("#refresh-button").addEventListener("click", refresh);
document.querySelector("#scan-button").addEventListener("click", scanNearbyNetworks);
nfcScanButton.addEventListener("click", scanNfcTag);
nfcReadButton.addEventListener("click", readNfcTag);
nfcWriteForm.addEventListener("submit", writeNfcTag);
nfcEmulateForm.addEventListener("submit", startNfcEmulation);
nfcEmulateStopButton.addEventListener("click", stopNfcEmulation);
scanSearch.addEventListener("input", renderScanResults);
document.querySelector("#open-desktop-button").addEventListener("click", async (event) => {
  const pill = document.querySelector("#desktop-state");
  if (event.currentTarget.getAttribute("aria-disabled") === "true") {
    // wayvnc is stopped: nudge the backend to start it, then open the page.
    // The page request also calls desktop_start() server-side, so this is a
    // best-effort head start with visible feedback rather than a gate.
    event.preventDefault();
    if (pill) setPill(pill, "Starting", "pending");
    showNotice("Starting the Pi desktop stream…", "pending");
    try {
      await api("/api/desktop/start", { method: "POST", body: "{}" });
    } catch { /* Fall through: the page load retries the start. */ }
    window.open("desktop/", "_blank", "noopener");
  }
});

async function bootstrap() {
  try {
    const status = await api("/api/status");
    showDashboard();
    renderStatus(status);
    await refresh();
    // Refresh the NFC reader health and any surviving emulation state.
    try { renderNfcReader(await api("/api/nfc/reader")); } catch { /* Ignore. */ }
    await refreshNfcEmulation();
  } catch (error) {
    showLogin(error.status === 401 ? "" : `Controller unavailable: ${error.message}`);
  }
}

bootstrap();
window.setInterval(refreshNfcEmulation, 15000);
window.setInterval(refresh, 15000);
