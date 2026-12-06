const state = {
  config: null,
  options: null,
  projects: [],
  runs: [],
  projectId: null,
  activeRunId: null,
  selectedRunId: null,
  originBBox: [],
  destinationBBox: [],
  bboxMode: null,
  socket: null,
  locations: [],
  cityName: "",
  formBaseline: {},
  resultsRequest: 0,
  chartView: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const desktopClientId = crypto.randomUUID
  ? crypto.randomUUID()
  : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
let desktopHeartbeatTimer = null;

function sendDesktopHeartbeat() {
  fetch(`/api/desktop/heartbeat?client_id=${encodeURIComponent(desktopClientId)}`, {
    method: "POST",
    keepalive: true,
  }).catch(() => {});
}

function connectDesktopSession() {
  sendDesktopHeartbeat();
  clearInterval(desktopHeartbeatTimer);
  desktopHeartbeatTimer = setInterval(sendDesktopHeartbeat, 4000);
}

function disconnectDesktopSession() {
  clearInterval(desktopHeartbeatTimer);
  desktopHeartbeatTimer = null;
  navigator.sendBeacon(
    `/api/desktop/disconnect?client_id=${encodeURIComponent(desktopClientId)}`,
  );
}

const api = async (url, options = {}) => {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      message = body.detail || message;
      if (Array.isArray(body.errors)) {
        message += `: ${body.errors.map((item) => item.message).join(", ")}`;
      }
    } catch (_) {}
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
};

const map = L.map("map").setView([39.469707, -0.376335], 12);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap contributors",
}).addTo(map);

// Scale bar, live coordinates and area labels are visual extras: skip them when
// Leaflet is not fully available (for example, the stubbed map in browser tests).
if (L.control?.scale) L.control.scale({ imperial: false, position: "bottomleft" }).addTo(map);

function updateMapCoords() {
  const coords = document.querySelector("#map-coords");
  if (!coords || typeof map.getCenter !== "function") return;
  const center = map.getCenter();
  coords.textContent = `${center.lat.toFixed(4)}, ${center.lng.toFixed(4)} · Z${map.getZoom()}`;
}
map.on("moveend zoomend", updateMapCoords);
updateMapCoords();

const mapLayers = {
  origin: L.layerGroup().addTo(map),
  destination: L.layerGroup().addTo(map),
  agents: L.layerGroup().addTo(map),
};

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function toast(message) {
  const element = $("#toast");
  element.textContent = message;
  element.classList.add("visible");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => element.classList.remove("visible"), 2600);
}

function markDirty() {
  $("#save-state").textContent = isPredefinedProject() ? "Modified (not saved)" : state.projectId ? "Pending changes" : "Unsaved";
}

function isPredefinedProject() {
  return state.projects.some((project) => project.id === state.projectId && project.kind === "predefined");
}

// Keep the raw scenario in SimFleet units; only user edits are converted.
function simSecondsPerMinute() { return state.options.execution_seconds_per_sim_min; }
function timeScale() { return state.options.time_scale; }
function displayNumber(raw, divisor = 1) {
  return typeof raw === "number" && Number.isFinite(raw)
    ? (raw !== 0 && Math.abs(raw / divisor) < 0.01 ? String(Number((raw / divisor).toPrecision(2))) : String(Number((raw / divisor).toFixed(2)))) : "";
}
function rememberForm() {
  state.formBaseline = Object.fromEntries([
    "simulation-name", "max-time", "http-port", "zoom", "host", "route-host",
    "fleet-strategy", "epsilon-time", "epsilon-workload"
  ].map(id => [id, $("#" + id).value]));
  state.formBaseline.timeEnabled = $("#epsilon-time-enabled").checked;
}
function changed(id) { return $("#" + id).value !== state.formBaseline[id]; }
function convertedInput(id, multiplier, positive = false) {
  const text = $("#" + id).value.trim();
  if (!text) return null;
  const number = Number(text) * multiplier;
  if (!Number.isFinite(number) || number < 0 || (positive && number <= 0)) {
    throw new Error("Invalid numeric value: " + id);
  }
  const rounded = Math.round(number);
  if (!Number.isSafeInteger(rounded)) throw new Error("Numeric value too large: " + id);
  if (number > 0 && rounded === 0) throw new Error("Positive value rounds to zero seconds: " + id + ". Increase the value or explicitly enter 0 where allowed.");
  return rounded;
}
function syncConfigFromForm() {
  const config = state.config;
  ensureDefaultFleetManager();
  if (changed("simulation-name")) config.simulation_name = $("#simulation-name").value.trim();
  if (changed("max-time")) config.max_time = convertedInput("max-time", simSecondsPerMinute(), true);
  if (changed("http-port")) config.http_port = numericValue("#http-port");
  if (changed("zoom")) config.zoom = numericValue("#zoom");
  const hostChanged = changed("host"), routeChanged = changed("route-host");
  if (hostChanged) config.host = $("#host").value.trim();
  if (routeChanged) config.route_host = $("#route-host").value.trim();
  const strategyChanged = changed("fleet-strategy");
  const strategy = $("#fleet-strategy").value;
  const fleet = config.fleets.length === 1 ? config.fleets[0] : null;
  if (strategyChanged) {
    config.fleetmanager_strategy = strategy;
    // An explicit policy change also resolves any previous per-fleet override.
    if (fleet && typeof fleet === "object" && !Array.isArray(fleet)) delete fleet.strategy;
  }
  if (fleet && typeof fleet === "object" && !Array.isArray(fleet)) {
    if (strategy === state.options.epsilon_strategy) {
      const enabled = $("#epsilon-time-enabled").checked;
      const toggleChanged = enabled !== state.formBaseline.timeEnabled;
      const timeChanged = changed("epsilon-time");
      const workChanged = changed("epsilon-workload");
      if (strategyChanged || toggleChanged || timeChanged || workChanged) {
        const optional = fleet.optional && typeof fleet.optional === "object" && !Array.isArray(fleet.optional) ? {...fleet.optional} : {};
        if (!enabled) optional.epsilon_time_s = null;
        else if (strategyChanged || toggleChanged || timeChanged) {
          const value = convertedInput("epsilon-time", 60);
          if (value === null) delete optional.epsilon_time_s;
          else optional.epsilon_time_s = value;
        }
        if (strategyChanged || workChanged) {
          const value = convertedInput("epsilon-workload", 60);
          if (value === null) delete optional.epsilon_workload_s;
          else optional.epsilon_workload_s = value;
        }
        fleet.optional = optional;
      }
    } else if (strategyChanged && fleet.optional && typeof fleet.optional === "object" && !Array.isArray(fleet.optional)) {
      delete fleet.optional.epsilon_time_s;
      delete fleet.optional.epsilon_workload_s;
      if (!Object.keys(fleet.optional).length) delete fleet.optional;
    }
  }
  if (strategyChanged && strategy !== state.options.epsilon_strategy) {
    $("#epsilon-time-enabled").checked = true;
    $("#epsilon-time").value = "";
    $("#epsilon-workload").value = "";
  }
  if (routeChanged) applyTransportRules();
  if (hostChanged) updateFleetReferences();
  rememberForm();
}

function numericValue(selector) {
  const value = $(selector).value.trim();
  return value === "" ? null : Number(value);
}

function updateFleetReferences() {
  const fleet = state.config.fleets?.[0];
  if (!fleet || !fleet.name || !state.config.host) return;
  const jid = `${fleet.name}@${state.config.host}`;
  for (const transport of state.config.transports) {
    transport.optional = { ...(transport.optional || {}), fleet: jid };
  }
}

function ensureDefaultFleetManager() {
  // Do not replace an imported fleet, its credentials or its optional parameters.
  if (state.config.fleets && !Array.isArray(state.config.fleets) && typeof state.config.fleets === "object") {
    state.config.fleets = [state.config.fleets];
  }
  if (!Array.isArray(state.config.fleets)) state.config.fleets = [];
  state.config.transports = Array.isArray(state.config.transports) ? state.config.transports : [];
  state.config.customers = Array.isArray(state.config.customers) ? state.config.customers : [];
}

function updatePolicyControls() {
  const isS3 = $("#fleet-strategy").value === state.options.epsilon_strategy;
  $("#epsilon-controls").hidden = !isS3;
  $("#epsilon-time").disabled = !isS3 || !$("#epsilon-time-enabled").checked;
  $("#epsilon-workload").disabled = !isS3;
  $("#epsilon-time-enabled").disabled = !isS3;
}

function renderForm() {
  const config = state.config;
  ensureDefaultFleetManager();
  $("#simulation-name").value = config.simulation_name || "";
  $("#max-time").value = displayNumber(config.max_time, simSecondsPerMinute());
  $("#http-port").value = config.http_port ?? 9000;
  $("#zoom").value = config.zoom ?? 12;
  $("#host").value = config.host || "localhost";
  $("#route-host").value = config.route_host || "";
  const select = $("#fleet-strategy");
  for (const option of Array.from(select.options)) if (option.dataset.legacy) option.remove();
  const importedStrategy = config.fleetmanager_strategy || "";
  if (importedStrategy && !Object.values(state.options.fleetmanager_strategies).includes(importedStrategy)) {
    const option = document.createElement("option");
    option.value = importedStrategy;
    option.textContent = "Unsupported imported policy — select S1, S2 or S3";
    option.dataset.legacy = "true";
    select.append(option);
  }
  select.value = importedStrategy;
  const optional = config.fleets[0]?.optional;
  $("#epsilon-time-enabled").checked = optional?.epsilon_time_s !== null;
  $("#epsilon-time").value = displayNumber(optional?.epsilon_time_s, 60);
  $("#epsilon-workload").value = displayNumber(optional?.epsilon_workload_s, 60);
  updatePolicyControls();
  // Generator defaults are independent of the imported agents.
  $("#transport-type").value = "truck";
  populateTransportSpeeds();
  if (Array.isArray(config.coords) && config.coords.length >= 2) {
    map.setView(config.coords, config.zoom || 12);
  }
  $("#city-query").value = state.cityName;
  rememberForm();
  renderAgents();
}

function populateOptions() {
  const strategy = $("#fleet-strategy");
  strategy.innerHTML = `<option value="">Select a strategy</option>` + Object.entries(state.options.fleetmanager_strategies)
    .map(([label, value]) => `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`)
    .join("");
  $("#transport-type").innerHTML = Object.keys(state.options.transport_types)
    .map((type) => `<option value="${escapeHtml(type)}">${escapeHtml(capitalize(type))}</option>`)
    .join("");
  $("#transport-type").value = "truck";
  populateTransportSpeeds();
}

function populateTransportSpeeds() {
  const type = $("#transport-type").value || "truck";
  const definition = state.options.transport_types[type];
  $("#transport-speed").innerHTML = Object.entries(definition.speeds)
    .map(([label, value]) => `<option value="${value}">${escapeHtml(label)}</option>`)
    .join("");
  $("#transport-speed").value = String(definition.default_speed);
  updateTransportRoutingHint();
}

function isPublicRouteHost(routeHost) {
  const normalized = String(routeHost || "").trim().toLowerCase().replace(/\/+$/, "");
  if (!normalized) return true;
  return [
    "http://router.project-osrm.org",
    "https://router.project-osrm.org",
  ].includes(normalized);
}

function selectedTransportDefinition() {
  return state.options.transport_types[$("#transport-type").value || "truck"];
}

function effectiveOsrmProfile(type, routeHost) {
  if (isPublicRouteHost(routeHost)) return "driving";
  return state.options.transport_types[type]?.osrm_profile || "driving";
}

function inferTransportType(agent) {
  return {
    taxi: "taxi",
    bike: "bike",
    customer: "delivery",
  }[agent?.icon] || "truck";
}

function applyTransportRules() {
  const routeHost = state.config.route_host;
  for (const transport of state.config.transports) {
    const type = inferTransportType(transport);
    const definition = state.options.transport_types[type];
    delete transport.transport_type;
    transport.icon = definition.transport_icon;
    transport.osrm_profile = effectiveOsrmProfile(type, routeHost);
  }
  for (const customer of state.config.customers) {
    delete customer.transport_type;
  }
}

function updateTransportRoutingHint() {
  if (!state.options) return;
  const type = $("#transport-type").value || "truck";
  const preferred = state.options.transport_types[type].osrm_profile;
  const publicHost = isPublicRouteHost($("#route-host").value);
  const profile = publicHost ? "driving" : preferred;
  const forced = publicHost && preferred !== "driving";
  const hint = $("#transport-routing-hint");
  hint.textContent = `OSRM · ${profile}${forced ? " (forced)" : ""}`;
  hint.title = `OSRM profile: ${profile}.`;
  const note = $("#transport-routing-note");
  note.textContent = forced
    ? `The public OSRM service only supports driving, so the ${preferred} profile is replaced by driving.`
    : "";
  note.hidden = !forced;
}

function renderProjects() {
  const select = $("#project-select");
  select.innerHTML = `<option value="">New scenario</option>` + state.projects
    .map((project) => `<option value="${project.id}">${escapeHtml(project.name)}</option>`)
    .join("");
  select.value = state.projectId || "";
  const protectedProject = isPredefinedProject();
  $("#delete-project").disabled = !state.projectId || protectedProject;
  $("#save-project").disabled = protectedProject;
  $("#project-name").readOnly = protectedProject;
}

function renderAgents() {
  $("#transport-count").textContent = state.config.transports.length;
  $("#customer-count").textContent = state.config.customers.length;
  $("#transport-list").innerHTML = agentRows(state.config.transports, "transport");
  $("#customer-list").innerHTML = agentRows(state.config.customers, "customer");
  mapLayers.agents.clearLayers();
  const groups = new Map();
  for (const [type, agents, field] of [["T", state.config.transports, "position"], ["C", state.config.customers, "destination"]]) {
    for (const agent of agents) {
      if (!validPoint(agent[field])) continue;
      const point = agent[field].slice(0, 2).map(Number);
      const key = point.join(",");
      if (!groups.has(key)) groups.set(key, { point, T: [], C: [] });
      groups.get(key)[type].push(agent.name || "Unnamed");
    }
  }
  for (const group of groups.values()) addAgentMarker(group);
}

function nominalSpeedLabel(agent) {
  const speeds = state.options.transport_types[inferTransportType(agent)]?.speeds || {};
  const match = Object.entries(speeds).find(([, value]) => value === agent.speed);
  // Catalogue speeds have a small integer-rounding error; show the chosen nominal label.
  // Non-catalogue imported speeds retain their actual nominal equivalent.
  return match ? match[0] : displayNumber(agent.speed, timeScale()) + " km/h";
}

function agentRows(agents, type) {
  if (!agents.length) return `<p class="muted">No agents have been created yet.</p>`;
  return agents.map((agent, index) => `
    <div class="agent-row">
      <div>
        <strong>${escapeHtml(agent.name || `${type} ${index + 1}`)}</strong>
        <small>${[
          type === "transport" ? `${escapeHtml(capitalize(inferTransportType(agent)))} · speed ${escapeHtml(nominalSpeedLabel(agent))} · ${escapeHtml(agent.osrm_profile || "driving")}` : "",
          type === "customer" && typeof agent.delay === "number" ? `Delay ${escapeHtml(displayNumber(agent.delay, simSecondsPerMinute()))} sim min` : "",
          `${formatPoint(agent.position)}${agent.destination ? ` ${ROW_ARROW} ${formatPoint(agent.destination)}` : ""}`,
        ].filter(Boolean).join(" · ")}</small>
      </div>
      <button class="icon-button delete-agent" data-type="${type}" data-index="${index}" aria-label="Delete ${escapeHtml(agent.name || type)}"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
    </div>
  `).join("");
}

function addAgentMarker(group) {
  const counts = [["T", group.T], ["C", group.C]]
    .filter(([, agents]) => agents.length)
    .map(([type, agents]) => `${type}: ${agents.length}`).join(" | ");
  const names = [["Transports", group.T], ["Customer destinations", group.C]]
    .filter(([, agents]) => agents.length)
    .map(([type, agents]) => `${type}: ${agents.map(escapeHtml).join(", ")}`).join("<br>");
  L.circleMarker(group.point, {
    radius: group.T.length + group.C.length > 1 ? 9 : 6,
    color: "#fff",
    weight: 2,
    fillColor: group.T.length ? "#0f766e" : "#d97706",
    fillOpacity: 1,
  }).bindTooltip(counts, {
    permanent: group.T.length + group.C.length > 1,
    direction: "top",
    className: "agent-count",
  }).bindPopup(names).addTo(mapLayers.agents);
}

const ROW_ARROW = `<svg class="icon row-arrow" viewBox="0 0 24 24" role="img" aria-label="to"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`;

function capitalize(value) {
  const text = String(value || "");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function formatPoint(point) {
  return validPoint(point) ? `${Number(point[0]).toFixed(4)}, ${Number(point[1]).toFixed(4)}` : "no position";
}

function validPoint(point) {
  return Array.isArray(point) && point.length >= 2 && point.every((value) => Number.isFinite(Number(value)));
}

function pointInBBox(bbox, mode) {
  if (bbox.length !== 2) throw new Error("Define the corresponding area on the map first.");
  const latMin = Math.min(bbox[0][0], bbox[1][0]);
  const latMax = Math.max(bbox[0][0], bbox[1][0]);
  const lngMin = Math.min(bbox[0][1], bbox[1][1]);
  const lngMax = Math.max(bbox[0][1], bbox[1][1]);
  if (mode === "center") return [(latMin + latMax) / 2, (lngMin + lngMax) / 2];
  return [latMin + Math.random() * (latMax - latMin), lngMin + Math.random() * (lngMax - lngMin)];
}

function nextName(prefix, agents) {
  const existing = new Set(agents.map((agent) => agent.name));
  let index = 1;
  while (existing.has(`${prefix}${index}`)) index += 1;
  return `${prefix}${index}`;
}

function renderBBox(type) {
  const points = type === "origin" ? state.originBBox : state.destinationBBox;
  const layer = mapLayers[type];
  layer.clearLayers();
  if (!points.length) return;
  const color = type === "origin" ? "#0f766e" : "#d97706";
  if (points.length < 2) {
    points.forEach((point) => L.circleMarker(point, { radius: 5, color, weight: 2, fillOpacity: .3 }).addTo(layer));
    return;
  }
  L.rectangle([points[0], points[1]], {
    color,
    weight: 2,
    fillOpacity: .14,
  }).addTo(layer);
  if (!L.marker || !L.divIcon) return;
  const corner = [Math.max(points[0][0], points[1][0]), Math.min(points[0][1], points[1][1])];
  L.marker(corner, {
    interactive: false,
    keyboard: false,
    icon: L.divIcon({
      className: `bbox-label ${type}`,
      html: type === "origin" ? "Origin bbox" : "Destination bbox",
      iconSize: null,
      iconAnchor: [1, 22],
    }),
  }).addTo(layer);
}

function clearAreas() {
  state.originBBox = [];
  state.destinationBBox = [];
  mapLayers.origin.clearLayers();
  mapLayers.destination.clearLayers();
}

function bboxFromPoints(points) {
  const valid = points.filter(validPoint);
  if (!valid.length) return [];
  const latitudes = valid.map((point) => Number(point[0]));
  const longitudes = valid.map((point) => Number(point[1]));
  return [
    [Math.min(...latitudes), Math.min(...longitudes)],
    [Math.max(...latitudes), Math.max(...longitudes)],
  ];
}

function deriveAreasFromScenario() {
  state.originBBox = bboxFromPoints([
    ...state.config.transports.map((agent) => agent.position),
    ...state.config.customers.map((agent) => agent.position),
  ]);
  state.destinationBBox = bboxFromPoints(
    state.config.customers.map((agent) => agent.destination),
  );
  renderBBox("origin");
  renderBBox("destination");
  const allPoints = [
    ...state.config.transports.map((agent) => agent.position),
    ...state.config.customers.map((agent) => agent.destination),
  ].filter(validPoint);
  if (allPoints.length) map.fitBounds(allPoints, { padding: [35, 35], maxZoom: 15 });
}

map.on("click", ({ latlng }) => {
  if (!state.bboxMode) return;
  const key = state.bboxMode === "origin" ? "originBBox" : "destinationBBox";
  if (state[key].length >= 2) state[key] = [];
  state[key].push([latlng.lat, latlng.lng]);
  renderBBox(state.bboxMode);
  if (state[key].length === 2) {
    toast(`${state.bboxMode === "origin" ? "Origin" : "Destination"} area defined.`);
    state.bboxMode = null;
  }
});

function setBBoxMode(type) {
  state.bboxMode = type;
  state[type === "origin" ? "originBBox" : "destinationBBox"] = [];
  renderBBox(type);
  toast("Click two points on the map to draw the area.");
}

function addTransports() {
  syncConfigFromForm();
  requireArea(state.originBBox, "Define an origin area before creating transports.");
  const quantity = Math.max(1, Number($("#transport-quantity").value) || 1);
  const prefix = $("#transport-prefix").value.trim() || "transport";
  const placement = $("#transport-placement").value;
  const fleet = state.config.fleets[0];
  if (!fleet || state.config.fleets.length !== 1) throw new Error("Exactly one FleetManager is required.");
  const transportType = $("#transport-type").value;
  const definition = selectedTransportDefinition();
  const osrmProfile = effectiveOsrmProfile(
    transportType,
    state.config.route_host,
  );
  for (let index = 0; index < quantity; index += 1) {
    const name = nextName(prefix, state.config.transports);
    state.config.transports.push({
      class: state.options.transport_classes["Taxi / Truck"],
      position: pointInBBox(state.originBBox, placement),
      name,
      speed: Number($("#transport-speed").value),
      osrm_profile: osrmProfile,
      fleet_type: fleet.fleet_type || "logistic",
      icon: definition.transport_icon,
      password: fleet.password || undefined,
      optional: { fleet: `${fleet.name}@${state.config.host || "localhost"}`, educational_workload: true },
    });
  }
  renderAgents();
  markDirty();
}

function addCustomers() {
  syncConfigFromForm();
  requireArea(state.originBBox, "Define an origin area before creating customers.");
  requireArea(state.destinationBBox, "Define a destination area before creating customers.");
  const quantity = Math.max(1, Number($("#customer-quantity").value) || 1);
  const prefix = $("#customer-prefix").value.trim() || "customer";
  const placement = $("#customer-placement").value;
  const fleet = state.config.fleets[0];
  if (!fleet || state.config.fleets.length !== 1) throw new Error("Exactly one FleetManager is required.");
  const transportType = $("#transport-type").value;
  const definition = selectedTransportDefinition();
  const delay = convertedInput("customer-delay", simSecondsPerMinute());
  if (delay === null) throw new Error("Customer delay is required.");
  for (let index = 0; index < quantity; index += 1) {
    const customer = {
      class: state.options.customer_classes["Taxi Customer / Package"],
      position: pointInBBox(state.originBBox, placement),
      name: nextName(prefix, state.config.customers),
      fleet_type: fleet.fleet_type || "logistic",
      delay,
      icon: definition.customer_icon,
      password: fleet.password || undefined,
      destination: pointInBBox(state.destinationBBox, placement),
    };
    state.config.customers.push(customer);
  }
  renderAgents();
  markDirty();
}

function requireArea(area, message) {
  if (area.length !== 2) throw new Error(message);
}

async function saveProject() {
  if (isPredefinedProject()) throw new Error("The predefined scenario is protected. Create a new scenario to save changes.");
  syncConfigFromForm();
  const name = $("#project-name").value.trim();
  if (!name) throw new Error("Enter a scenario name before saving.");
  const payload = {
    name,
    config: state.config,
  };
  const project = state.projectId
    ? await api(`/api/projects/${state.projectId}`, { method: "PUT", body: JSON.stringify(payload) })
    : await api("/api/projects", { method: "POST", body: JSON.stringify(payload) });
  state.projectId = project.id;
  state.projects = await api("/api/projects");
  renderProjects();
  $("#save-state").textContent = "Saved";
  toast("Scenario saved.");
}

async function loadProject(projectId) {
  if (!projectId) {
    newProject();
    return;
  }
  const project = await api(`/api/projects/${projectId}`);
  state.projectId = project.id;
  state.config = clone(project.config);
  state.cityName = findCatalogCity(state.config.coords);
  $("#project-name").value = project.name;
  $("#save-state").textContent = "Saved";
  renderForm();
  clearAreas();
  deriveAreasFromScenario();
  renderProjects();
}

function newProject() {
  state.projectId = null;
  state.config = clone(state.bootstrapDefault);
  state.cityName = "";
  clearAreas();
  $("#project-name").value = "";
  $("#project-select").value = "";
  $("#save-state").textContent = "Unsaved";
  renderForm();
  renderProjects();
}

async function createScenario() {
  const nameInput = $("#new-scenario-name");
  const name = nameInput.value.trim();
  if (!name) {
    nameInput.setCustomValidity("Enter a scenario name.");
    nameInput.reportValidity();
    return;
  }
  const template = document.querySelector('input[name="scenario-template"]:checked').value;
  const config = clone(template === "predefined" ? state.bootstrapPredefined : state.bootstrapDefault);
  const submit = $('#new-scenario-form button[type="submit"]');
  submit.disabled = true;
  try {
    const project = await api("/api/projects", { method: "POST", body: JSON.stringify({ name, config }) });
    $("#new-scenario-dialog").close();
    state.projects = await api("/api/projects");
    await loadProject(project.id);
    toast("Scenario created.");
  } finally {
    submit.disabled = false;
  }
}

async function deleteCurrentProject() {
  if (!state.projectId) return;
  if (isPredefinedProject()) throw new Error("The predefined scenario is protected.");
  const projectId = state.projectId;
  const projectName = currentProjectName();
  const relatedRuns = state.runs.filter((run) => run.project_id === projectId);
  const runMessage = relatedRuns.length === 1
    ? "1 related run and all its results"
    : `${relatedRuns.length} related runs and all their results`;
  const accepted = window.confirm(
    `Delete scenario "${projectName}"? This will also permanently delete ${runMessage}.`,
  );
  if (!accepted) return;
  await api(`/api/projects/${projectId}`, { method: "DELETE" });
  if (relatedRuns.some((run) => run.id === state.selectedRunId)) clearSelectedRun();
  state.projects = await api("/api/projects");
  state.runs = await api("/api/runs");
  newProject();
  renderRunHistory();
  toast("Scenario and related results deleted.");
}

async function validateConfig() {
  syncConfigFromForm();
  const result = await api("/api/validate", {
    method: "POST",
    body: JSON.stringify({ config: state.config }),
  });
  const summary = $("#validation-summary");
  if (result.valid) {
    summary.className = "validation-summary valid";
    summary.textContent = "Valid configuration. The scenario is ready to run.";
  } else {
    summary.className = "validation-summary invalid";
    summary.innerHTML = result.errors.map((error) => `<strong>${escapeHtml(error.path)}</strong>: ${escapeHtml(error.message)}`).join("<br>");
  }
  return result.valid;
}

async function startRun() {
  if (!(await validateConfig())) return;
  $("#run-log").textContent = "";
  const run = await api("/api/runs", {
    method: "POST",
    body: JSON.stringify({
      project_id: state.projectId,
      project_name: currentProjectName(),
      scenario_name: state.config.simulation_name || "Untitled simulation",
      config: state.config,
    }),
  });
  state.activeRunId = run.id;
  state.selectedRunId = run.id;
  state.resultsRequest++;
  resetResults("Simulation is running. Results will be available after execution.");
  $("#results-title").textContent = run.project_name || "Unsaved scenario";
  $("#results-run-meta").textContent = `${run.scenario_name || "Untitled simulation"} · ${run.id} · Process: ${run.status}`;
  updateRunStatus(run);
  connectLogs(run.id);
  switchTab("run");
  await refreshRuns();
}

function currentProjectName() {
  return $("#project-name").value.trim() || "Unsaved scenario";
}

function connectLogs(runId) {
  if (state.socket) state.socket.close();
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${protocol}://${location.host}/api/runs/${runId}/logs`);
  state.socket = socket;
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.type === "logs") {
      const log = $("#run-log");
      log.textContent += `${message.lines.join("\n").replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, "")}\n`;
      log.scrollTop = log.scrollHeight;
    }
    if (message.type === "status") {
      updateRunStatus(message.run);
      if (["completed", "failed", "stopped"].includes(message.run.status)) {
        refreshRuns().catch(handleError);
        if (state.selectedRunId === runId) loadResults(runId).catch(handleError);
      }
    }
  };
}

function updateRunStatus(run) {
  const status = $("#run-status");
  const labels = {
    starting: "Starting",
    running: "Running",
    stopping: "Stopping",
    stopped: "Stopped",
    completed: "Completed",
    failed: "Failed",
  };
  status.textContent = labels[run.status] || run.status;
  status.className = `run-status ${run.status}`;
  const running = ["starting", "running", "stopping"].includes(run.status);
  $("#start-run").disabled = running;
  $("#stop-run").disabled = !running;
  const viewer = $("#viewer-link");
  if (running && state.config.http_port) {
    viewer.href = `http://localhost:${state.config.http_port}/app`;
    viewer.classList.remove("disabled");
  } else {
    viewer.classList.add("disabled");
  }
}

async function stopRun() {
  if (!state.activeRunId) return;
  const run = await api(`/api/runs/${state.activeRunId}/stop`, { method: "POST" });
  updateRunStatus(run);
}

async function refreshRuns() {
  state.runs = await api("/api/runs");
  renderRunHistory();
}

function renderRunHistory() {
  $("#run-history").innerHTML = state.runs.length ? state.runs.slice(0, 12).map((run) => `
    <div class="history-item ${state.selectedRunId === run.id ? "selected" : ""}" data-run-id="${run.id}">
      <strong>${escapeHtml(run.project_name || "Unsaved scenario")}</strong>
      <span>${escapeHtml(run.scenario_name || "Untitled simulation")}</span>
      <small><span class="run-state ${escapeHtml(run.status)}">${escapeHtml(capitalize(run.status))}</span> · ${formatDate(run.created_at)}</small>
      <small class="run-id">${escapeHtml(run.id)}</small>
      <input class="history-selector" type="radio" name="selected-run" value="${run.id}"
        ${state.selectedRunId === run.id ? "checked" : ""} aria-label="Select run ${run.id}">
    </div>
  `).join("") : `<p class="muted">There are no runs yet.</p>`;
  $("#delete-selected-run").disabled = !state.selectedRunId;
  $("#delete-all-runs").disabled = state.runs.length === 0;
}

// ST05: Results consumes only the validated ST03 presentation model.
const RESULT_STATS = ["mean", "median", "min", "max"];
const RESULT_STAT_LABELS = {mean: "Mean", median: "Median", min: "Min", max: "Max"};
const RESULT_COLORS = ["#0f766e", "#d97706", "#2867b2", "#8058a6", "#b74758", "#596b32", "#8a6a3c", "#635e9b"];
const RESULT_POLICY_NAMES = {S1: "Minimum Estimated Time", S2: "Minimum Workload", S3: "Epsilon Constraint"};
// Text labels need a darker tone than the line for small-text contrast on white.
const RESULT_LABEL_COLORS = {"#d97706": "#b45309"};
const resultLabelColor = color => RESULT_LABEL_COLORS[color] || color;
const CHART_NS = "http://www.w3.org/2000/svg";
const finiteResult = value => typeof value === "number" && Number.isFinite(value);

function resultNumber(value, digits = 2) {
  if (!finiteResult(value)) return "N/A";
  if (value === 0) return "0";
  if (value !== 0 && Math.abs(value) < 10 ** (-digits)) return value.toPrecision(2);
  return value.toLocaleString("en-GB", {maximumFractionDigits: digits});
}

function resultNode(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function resultNotice(text, kind = "neutral") {
  const box = $("#results-notice");
  box.className = `panel result-notice ${kind}`;
  box.textContent = text;
  box.hidden = !text;
}

function resetResults(message) {
  state.chartView = null;
  $("#educational-results").hidden = true;
  $("#download-results").disabled = true;
  $("#download-archive").disabled = true;
  for (const id of ["metrics-cards", "g01-controls", "g01-plot", "g02-controls", "g02-plot", "g02-legend", "tolerance-results"]) $("#" + id).replaceChildren();
  for (const id of ["results-context", "g01-note", "g02-note", "tolerance-note"]) $("#" + id).textContent = "";
  resultNotice(message);
}

function resultAgents(model) {
  const ids = model.transports.map(t => t.transport_id).sort();
  const locals = ids.map(id => id.split("@")[0]);
  return ids.map((id, i) => ({id, label: locals.filter(n => n === locals[i]).length === 1 ? locals[i] : id,
    color: RESULT_COLORS[i % RESULT_COLORS.length]}));
}

function resultCheck(parent, text, checked, onChange, color, title) {
  const label = resultNode("label", null, "chart-check");
  const input = resultNode("input");
  input.type = "checkbox";
  input.checked = checked;
  input.addEventListener("change", () => onChange(input.checked));
  label.append(input);
  if (color) {
    const dot = resultNode("span", null, "series-dot");
    dot.style.backgroundColor = color;
    dot.setAttribute("aria-hidden", "true");
    label.append(dot);
  }
  label.append(document.createTextNode(text));
  if (title) label.title = title;
  parent.append(label);
  return input;
}

function svgNode(parent, tag, attrs = {}, text = null) {
  const el = document.createElementNS(CHART_NS, tag);
  for (const [key, val] of Object.entries(attrs)) el.setAttribute(key, String(val));
  if (text !== null) el.textContent = text;
  parent.append(el);
  return el;
}

function chartScale(values) {
  const max = values.reduce((m, v) => finiteResult(v) && v >= 0 ? Math.max(m, v) : m, 0);
  if (!max) return {max: 1, ticks: [0, .25, .5, .75, 1]};
  const rough = max / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  if (!finiteResult(power) || !power) return {max, ticks: [0, max]};
  const step = [1, 2, 2.5, 5, 10].map(n => n * power).find(n => n >= rough) || rough;
  const count = Math.ceil(max / step);
  const top = count * step;
  if (!finiteResult(top) || !top) return {max, ticks: [0, max]};
  return {max: top, ticks: Array.from({length: count + 1}, (_, i) => i * step)};
}

function chartFrame(host, label, xLabel, yLabel, yScale, xTicks, xScale) {
  host.replaceChildren();
  const svg = svgNode(host, "svg", {viewBox: "0 0 680 320", role: "img", "aria-label": label, class: "result-svg"});
  const left = 74, right = 652, top = 22, bottom = 254;
  const y = value => bottom - value / yScale.max * (bottom - top);
  const x = value => left + value / xScale * (right - left);
  for (const tick of yScale.ticks) {
    svgNode(svg, "line", {x1: left, y1: y(tick), x2: right, y2: y(tick), class: "chart-gridline"});
    svgNode(svg, "text", {x: left - 9, y: y(tick) + 4, "text-anchor": "end", class: "chart-tick"}, resultNumber(tick));
  }
  for (const tick of xTicks) {
    svgNode(svg, "line", {x1: x(tick.value), y1: top, x2: x(tick.value), y2: bottom, class: "chart-gridline chart-gridline-x"});
    svgNode(svg, "text", {x: x(tick.value), y: bottom + 20, "text-anchor": "middle", class: "chart-tick"}, tick.label);
  }
  svgNode(svg, "path", {d: `M${left} ${top} V${bottom} H${right}`, class: "chart-axis"});
  svgNode(svg, "text", {x: (left + right) / 2, y: 304, "text-anchor": "middle", class: "chart-axis-label"}, xLabel);
  svgNode(svg, "text", {transform: `translate(17 ${(top + bottom) / 2}) rotate(-90)`, "text-anchor": "middle", class: "chart-axis-label"}, yLabel);
  return {svg, x, y};
}

function plotEmpty(host, text) {
  host.replaceChildren(resultNode("p", text, "chart-empty"));
}

function chartPoint(parent, x, y, color, description, attrs = {}) {
  const point = svgNode(parent, "circle", {cx: x, cy: y, r: 5, fill: color, stroke: "white", "stroke-width": 1.3,
    tabindex: 0, "aria-label": description, ...attrs});
  svgNode(point, "title", {}, description);
  return point;
}

function drawG01(view) {
  const host = $("#g01-plot"), note = $("#g01-note");
  const points = view.model.workload_evolution;
  const agents = view.agents.filter(a => view.visible.has(a.id));
  const scale = chartScale(points.flatMap(p => Object.values(p.workload_by_transport_min)));
  if (!points.length) { plotEmpty(host, "No workload observations available."); note.textContent = ""; return; }
  if (!agents.length) { plotEmpty(host, "Select at least one transport."); note.textContent = ""; return; }
  // Ordered observation slots preserve a distinct End even when the count repeats.
  const stride = Math.max(1, Math.ceil((points.length - 1) / 12));
  const ticks = points.map((p, i) => ({value:i, label:p.label})).filter((_, i) => i % stride === 0 || i === points.length - 1);
  if (points.length > 13 && points.at(-1).kind === "final" && ticks.at(-2)?.value === points.length - 2) ticks.splice(-2, 1);
  const {svg, x, y} = chartFrame(host, "G01, accumulated workload by completed service", "Completed services", "Workload (sim. min)", scale, ticks, Math.max(points.length - 1, 1));
  for (const agent of agents) {
    const group = svgNode(svg, "g", {"data-transport": agent.id, class: "workload-series"});
    let path = "", previous = false;
    points.forEach((p, i) => {
      const v = p.workload_by_transport_min[agent.id];
      if (!finiteResult(v)) { previous = false; return; }
      path += previous ? ` H${x(i)} V${y(v)}` : ` M${x(i)} ${y(v)}`;
      previous = true;
    });
    svgNode(group, "path", {d:path, stroke:agent.color, "stroke-width":2.5, fill:"none", "stroke-linejoin":"round"});
    points.forEach((p, i) => {
      const v = p.workload_by_transport_min[agent.id];
      if (!finiteResult(v)) return;
      chartPoint(group, x(i), y(v), agent.color, `${agent.id} · ${p.label} (${p.completed_count} completed) · ${resultNumber(v)} sim. min · at ${resultNumber(p.timestamp_sim_min)} equiv. sim. min`, {"data-value":v, "data-kind":p.kind, "data-index":i, r:3.8});
    });
  }
  note.textContent = points.at(-1).kind === "final"
    ? "End is a separate final observation, not an additional completed service. Missing values are not plotted."
    : "One observation per completed service, starting at zero. Missing values are not plotted.";
}

function drawG02(view) {
  const host = $("#g02-plot"), note = $("#g02-note"), legend = $("#g02-legend");
  legend.replaceChildren();
  const xs = RESULT_STATS.filter(k => view.xStats.has(k)), ys = RESULT_STATS.filter(k => view.yStats.has(k));
  const rows = new Map(view.model.transport_statistics.map(row => [row.transport_id, row]));
  const candidates = view.agents.map(agent => ({...agent, ...rows.get(agent.id)}));
  for (const agent of candidates) {
    const n = agent.estimated_pickup_time?.count ?? 0;
    const item = resultNode("span", null, "series-legend");
    const dot = resultNode("span", null, "series-dot"); dot.style.backgroundColor = agent.color;
    const hasAnchor = n > 0 && xs.length && ys.length && finiteResult(agent.estimated_pickup_time?.[`${xs[0]}_min`]) && finiteResult(agent.observed_workload?.[`${ys[0]}_min`]);
    const coordinates = hasAnchor ? ` · (${resultNumber(agent.estimated_pickup_time[`${xs[0]}_min`])}, ${resultNumber(agent.observed_workload[`${ys[0]}_min`])})` : "";
    item.append(dot, document.createTextNode(`${agent.label} · N=${n}${n ? coordinates : " (no observations)"}`));
    item.title = agent.id; legend.append(item);
  }
  if (!xs.length || !ys.length) { plotEmpty(host, "Select at least one statistic for each dimension."); note.textContent = ""; return; }
  const valid = candidates.filter(a => a.estimated_pickup_time?.count > 0 && a.observed_workload?.count > 0 &&
    finiteResult(a.estimated_pickup_time[`${xs[0]}_min`]) && finiteResult(a.observed_workload[`${ys[0]}_min`]));
  if (!valid.length) { plotEmpty(host, "No valid candidate observations available."); note.textContent = ""; return; }
  const xScale = chartScale(candidates.flatMap(a => RESULT_STATS.map(k => a.estimated_pickup_time?.[`${k}_min`])));
  const yScale = chartScale(candidates.flatMap(a => RESULT_STATS.map(k => a.observed_workload?.[`${k}_min`])));
  const {svg, x, y} = chartFrame(host, "G02, descriptive estimated pickup time versus observed workload", "Estimated pickup time (sim. min)", "Observed workload (sim. min)", yScale,
    xScale.ticks.map(v => ({value:v, label:resultNumber(v)})), xScale.max);
  const labels = [];
  for (const agent of valid) {
    const time = agent.estimated_pickup_time, work = agent.observed_workload;
    const xv = time[`${xs[0]}_min`], yv = work[`${ys[0]}_min`];
    const group = svgNode(svg, "g", {"data-transport":agent.id, class:"candidate-series"});
    const tx = xs.map(k => time[`${k}_min`]).filter(finiteResult), wy = ys.map(k => work[`${k}_min`]).filter(finiteResult);
    svgNode(group, "line", {x1:x(Math.min(...tx)), x2:x(Math.max(...tx)), y1:y(yv), y2:y(yv), stroke:agent.color, "stroke-width":1.6});
    svgNode(group, "line", {x1:x(xv), x2:x(xv), y1:y(Math.min(...wy)), y2:y(Math.max(...wy)), stroke:agent.color, "stroke-width":1.6});
    for (const stat of xs.slice(1)) {
      const v = time[`${stat}_min`]; if (!finiteResult(v)) continue;
      const mark = svgNode(group, "line", {x1:x(v), x2:x(v), y1:y(yv)-7, y2:y(yv)+7, stroke:agent.color, "stroke-width":2.4, class:"stat-mark", "data-axis":"time", "data-stat":stat, "data-value":v, tabindex:0, "aria-label":`${agent.id} · Time ${RESULT_STAT_LABELS[stat]}: ${resultNumber(v)} sim. min`});
      svgNode(mark,"title",{},mark.getAttribute("aria-label"));
    }
    for (const stat of ys.slice(1)) {
      const v = work[`${stat}_min`]; if (!finiteResult(v)) continue;
      const mark = svgNode(group, "line", {x1:x(xv)-7, x2:x(xv)+7, y1:y(v), y2:y(v), stroke:agent.color, "stroke-width":2.4, class:"stat-mark", "data-axis":"workload", "data-stat":stat, "data-value":v, tabindex:0, "aria-label":`${agent.id} · Workload ${RESULT_STAT_LABELS[stat]}: ${resultNumber(v)} sim. min`});
      svgNode(mark,"title",{},mark.getAttribute("aria-label"));
    }
    const description = `${agent.id} · Time ${RESULT_STAT_LABELS[xs[0]]}: ${resultNumber(xv)} sim. min · Workload ${RESULT_STAT_LABELS[ys[0]]}: ${resultNumber(yv)} sim. min · N=${time.count}`;
    chartPoint(group, x(xv), y(yv), agent.color, description, {"data-x":xv,"data-y":yv,"data-x-stat":xs[0],"data-y-stat":ys[0],r:6});
    // Short names next to points, without jitter or overlapping labels. The legend
    // always lists the identity, including coincident points and long names.
    if (agent.label.length <= 16) {
      const width = agent.label.length * 7 + 4;
      const px = x(xv), py = y(yv);
      const left = px + 9 + width > 652 ? px - 9 - width : px + 9;
      const top = py < 42 ? py + 9 : py - 20;
      const bounds = {left, right:left+width, top, bottom:top+14};
      if (!labels.some(b => bounds.left < b.right && bounds.right > b.left && bounds.top < b.bottom && bounds.bottom > b.top)) {
        labels.push(bounds);
        svgNode(group, "text", {x:left, y:top+11, fill:resultLabelColor(agent.color), class:"chart-point-label", "pointer-events":"none"}, agent.label);
      }
    }
  }
  note.textContent = `Point: ${RESULT_STAT_LABELS[xs[0]]} time / ${RESULT_STAT_LABELS[ys[0]]} workload. Other selected statistics are axis marks, not confidence intervals or individual decisions. Overlapping points may share a position.`;
}

function setupResultCharts(model) {
  const view = {model, agents: resultAgents(model), visible: new Set(model.transports.map(t => t.transport_id)), xStats: new Set(["mean"]), yStats: new Set(["mean"])};
  state.chartView = view;
  for (const agent of view.agents) resultCheck($("#g01-controls"), agent.label, true, checked => {
    checked ? view.visible.add(agent.id) : view.visible.delete(agent.id); drawG01(view);
  }, agent.color, agent.id);
  for (const [title, selection] of [["Estimated time", view.xStats], ["Observed workload", view.yStats]]) {
    const field = resultNode("fieldset", null, "stat-group"); field.append(resultNode("legend", title));
    for (const key of RESULT_STATS) resultCheck(field, RESULT_STAT_LABELS[key], selection.has(key), checked => {
      checked ? selection.add(key) : selection.delete(key); drawG02(view);
    });
    $("#g02-controls").append(field);
  }
  drawG01(view); drawG02(view);
}

function renderToleranceReferences(model) {
  const refs = model.tolerance_references;
  const table = resultNode("table", null, "reference-table");
  const head = table.createTHead().insertRow();
  for (const label of ["Statistic", "Δ Time (sim. min)", "Δ Workload (sim. min)"]) {
    const cell = resultNode("th", label); cell.scope = "col"; head.append(cell);
  }
  const body = table.createTBody();
  for (const key of [...RESULT_STATS, "count"]) {
    const row = body.insertRow(); row.insertCell().textContent = RESULT_STAT_LABELS[key] || "N";
    for (const dimension of [refs.additional_time, refs.workload_difference]) row.insertCell().textContent = resultNumber(dimension[key === "count" ? key : `${key}_min`]);
  }
  $("#tolerance-results").replaceChildren(table);
  $("#tolerance-note").textContent = refs.strict_tradeoff_count
    ? `${refs.strict_tradeoff_count} strict trade-off observations from ${refs.customers_with_multiple_candidates} customers with multiple candidates. First valid multi-candidate evaluation per customer. References guide later experiments; they are not the input parameters used in this run.`
    : "No contrastive observations available. Do not interpret N/A as a zero tolerance.";
}

async function loadResults(runId) {
  state.selectedRunId = runId;
  const request = ++state.resultsRequest;
  resetResults("Loading simulation results…");
  $("#results-title").textContent = "Run results";
  $("#results-run-meta").textContent = runId;
  try {
    const [run, result] = await Promise.all([api(`/api/runs/${runId}`), api(`/api/runs/${runId}/results`)]);
    if (request !== state.resultsRequest || state.selectedRunId !== runId) return;
    const outcome = result.results, model = outcome.model;
    $("#results-title").textContent = run.project_name || "Unsaved scenario";
    $("#results-run-meta").textContent = `${run.scenario_name || "Untitled simulation"} · ${run.id} · Process: ${outcome.process_status || run.status} · Statistics: ${outcome.state}`;
    const allowed = model && ["valid", "incomplete"].includes(outcome.state);
    $("#download-results").disabled = !(allowed && ["completed", "failed", "stopped"].includes(outcome.process_status));
    $("#download-archive").disabled = $("#download-results").disabled;
    const notes = [...(outcome.warnings || [])];
    if (outcome.missing_files?.length) notes.push(`Missing files: ${outcome.missing_files.join(", ")}`);
    if (!allowed) { resultNotice(notes.join(" ") || "No educational results available.", outcome.state === "invalid" || outcome.state === "inconsistent" ? "error" : "neutral"); return; }
    if (!outcome.comparison_ready) notes.push("Not ready for a direct comparison.");
    resultNotice(notes.join(" "), "warning");
    const c = model.context, k = model.kpis;
    const policy = `${c.policy} — ${RESULT_POLICY_NAMES[c.policy] || c.policy}`;
    const params = c.policy === "S3" ? ` · Time tolerance: ${c.time_constraint_enabled ? resultNumber(c.epsilon_time_min) + " sim. min" : "Disabled"} · Workload tolerance: ${resultNumber(c.epsilon_workload_min)} sim. min` : "";
    $("#results-context").textContent = `${policy}${params} · 1 simulated minute = 4.3 execution seconds`;
    const metrics = [
      ["Completed services", `${k.completed_customer_count ?? "N/A"} / ${k.configured_customer_count ?? "N/A"}`],
      ["Mean estimated pickup time", `${resultNumber(k.mean_estimated_pickup_time_min)}${finiteResult(k.mean_estimated_pickup_time_min) ? " min" : ""}`],
      ["Total workload", `${resultNumber(k.total_workload_min)}${finiteResult(k.total_workload_min) ? " min" : ""}`],
      ["Workload range", `${resultNumber(k.workload_range_min)}${finiteResult(k.workload_range_min) ? " min" : ""}`],
    ];
    for (const [label, value] of metrics) {
      const card = resultNode("article", null, "metric-card"); card.append(resultNode("span",label), resultNode("strong",value)); $("#metrics-cards").append(card);
    }
    setupResultCharts(model); renderToleranceReferences(model);
    $("#educational-results").hidden = false;
  } catch (error) {
    if (request !== state.resultsRequest || state.selectedRunId !== runId) return;
    resetResults("Could not load this run's results. " + (error.message || "Unknown error."));
    throw error;
  }
}

function exportProject() {
  syncConfigFromForm();
  const blob = new Blob([JSON.stringify(state.config, null, 2)], { type: "application/json" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `${state.config.simulation_name || "simfleet_scenario"}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
}

async function importProject(file) {
  const text = await file.text();
  const parsed = JSON.parse(text);
  if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") throw new Error("The JSON file must contain an object.");
  state.projectId = null;
  state.config = parsed;
  clearAreas();
  state.cityName = findCatalogCity(state.config.coords);
  $("#project-name").value = file.name.replace(/\.json$/i, "");
  renderForm();
  deriveAreasFromScenario();
  markDirty();
  renderProjects();
}

function populateLocationCatalog() {
  const country = $("#fallback-country");
  country.innerHTML = state.locations
    .map((item) => `<option value="${escapeHtml(item.code)}">${escapeHtml(item.name)}</option>`)
    .join("");
  populateFallbackCities();
}

function populateFallbackCities() {
  const country = state.locations.find((item) => item.code === $("#fallback-country").value);
  $("#fallback-city").innerHTML = (country?.cities || [])
    .map((city) => `<option value="${escapeHtml(city.name)}">${escapeHtml(city.name)}</option>`)
    .join("");
}

async function locateCity() {
  const query = $("#city-query").value.trim();
  if (!query) {
    toast("Enter a city name first.");
    return;
  }
  try {
    const result = await api(`/api/geocode?query=${encodeURIComponent(query)}`);
    if (!result.found) {
      populateLocationCatalog();
      $("#city-fallback-dialog").showModal();
      return;
    }
    applyLocation(result.location);
    toast(`Map centered on ${result.location.name}.`);
  } catch (_) {
    populateLocationCatalog();
    $("#city-fallback-dialog").showModal();
  }
}

function applyLocation(location) {
  const coords = location.coords.map(Number);
  const zoom = Number(location.zoom || 12);
  state.config.coords = coords;
  state.config.zoom = zoom;
  state.cityName = location.name;
  $("#city-query").value = location.name;
  $("#zoom").value = zoom;
  map.setView(coords, zoom);
  clearAreas();
  markDirty();
}

function applyFallbackCity() {
  const country = state.locations.find((item) => item.code === $("#fallback-country").value);
  const city = country?.cities.find((item) => item.name === $("#fallback-city").value);
  if (!city) throw new Error("Select a city.");
  applyLocation(city);
  $("#city-fallback-dialog").close();
  toast(`Map centered on ${city.name} using the local catalog.`);
}

function findCatalogCity(coords) {
  if (!validPoint(coords)) return "";
  for (const country of state.locations) {
    for (const city of country.cities) {
      if (
        Math.abs(Number(city.coords[0]) - Number(coords[0])) < 0.02
        && Math.abs(Number(city.coords[1]) - Number(coords[1])) < 0.02
      ) {
        return city.name;
      }
    }
  }
  return "";
}

function switchTab(name) {
  $$(".tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.tab === name));
  $$(".tab-content").forEach((tab) => tab.classList.toggle("active", tab.id === `tab-${name}`));
  if (name === "map") setTimeout(() => map.invalidateSize(), 50);
}

function escapeHtml(value) {
  const element = document.createElement("div");
  element.textContent = value ?? "";
  return element.innerHTML;
}

function formatDate(value) {
  if (!value) return "";
  return new Date(value).toLocaleString("en-GB");
}

function formatDuration(totalSeconds) {
  const seconds = Number(totalSeconds || 0);
  if (seconds < 60) {
    return `${seconds} second${seconds === 1 ? "" : "s"}`;
  }
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainingSeconds = seconds % 60;
  const parts = [];
  if (hours) parts.push(`${hours}h`);
  if (minutes || hours) parts.push(`${minutes}m`);
  parts.push(`${remainingSeconds}s`);
  return parts.join(" ");
}

function commandLabel(command) {
  if (!Array.isArray(command) || !command.length) return "";
  const executable = command[0].split(/[\\/]/).pop();
  return [executable, ...command.slice(1)].join(" ");
}

async function refreshSpadeStatus() {
  const status = await api("/api/spade/status");
  renderSpadeStatus(status);
}

function renderSpadeStatus(status) {
  const available = Boolean(status.available);
  const running = Boolean(status.running);
  const failed = Boolean(status.last_error);
  const stateClass = !available || (!running && failed) ? "failed" : running ? "running" : "idle";
  const label = !available ? "Unavailable" : running ? "Running" : failed ? "Error" : "Stopped";
  const icon = $("#spade-status-icon");

  $("#spade-status").className = `run-status ${stateClass}`;
  $("#spade-status").textContent = label;
  $("#spade-status-text").textContent = label;
  $("#spade-uptime").textContent = formatDuration(status.uptime_seconds);
  $("#start-spade").disabled = running || !available;
  $("#stop-spade").disabled = !running;
  icon.className = "spade-status-icon";
  icon.classList.toggle("running", running);
  icon.classList.toggle("unavailable", !available);

  if (!available || failed) {
    $("#spade-runner-note").textContent = status.last_error
      || "SPADE is not available in the Studio environment.";
  } else {
    $("#spade-runner-note").textContent = `Runner: ${commandLabel(status.command)}`;
  }
}

async function startSpadeServer() {
  $("#start-spade").disabled = true;
  const status = await api("/api/spade/start", { method: "POST" });
  renderSpadeStatus(status);
  toast("SPADE server started.");
}

async function stopSpadeServer() {
  $("#stop-spade").disabled = true;
  const status = await api("/api/spade/stop", { method: "POST" });
  renderSpadeStatus(status);
  toast("SPADE server stopped.");
}

async function selectRun(runId) {
  state.selectedRunId = runId;
  renderRunHistory();
  await loadResults(runId);
}

async function deleteSelectedRun() {
  if (!state.selectedRunId) return;
  const runId = state.selectedRunId;
  if (!window.confirm(`Delete run ${runId} and all its files?`)) return;
  await api(`/api/runs/${runId}`, { method: "DELETE" });
  clearSelectedRun();
  await refreshRuns();
  toast("Run deleted.");
}

async function deleteAllRuns() {
  if (!state.runs.length) return;
  if (!window.confirm("Delete the entire run history and all files produced by every run? This action cannot be undone.")) return;
  await api("/api/runs", { method: "DELETE" });
  clearSelectedRun();
  await refreshRuns();
  toast("Run history deleted.");
}

function clearSelectedRun() {
  state.selectedRunId = null;
  state.activeRunId = null;
  $("#results-title").textContent = "Run results";
  $("#results-run-meta").textContent = "Select a run to view its results.";
  state.resultsRequest++;
  resetResults("Select a run from Execution to view its results.");
}

function bindEvents() {
  $$(".tab").forEach((tab) => tab.addEventListener("click", () => switchTab(tab.dataset.tab)));
  $("#new-project").addEventListener("click", () => {
    $("#new-scenario-form").reset();
    $("#new-scenario-name").setCustomValidity("");
    $("#new-scenario-dialog").showModal();
    $("#new-scenario-name").focus();
  });
  $("#cancel-new-scenario").addEventListener("click", () => $("#new-scenario-dialog").close());
  $("#new-scenario-name").addEventListener("input", (event) => event.target.setCustomValidity(""));
  $("#new-scenario-form").addEventListener("submit", (event) => {
    event.preventDefault();
    createScenario().catch(handleError);
  });
  $("#save-project").addEventListener("click", () => saveProject().catch(handleError));
  $("#delete-project").addEventListener("click", () => deleteCurrentProject().catch(handleError));
  $("#project-select").addEventListener("change", (event) => loadProject(event.target.value).catch(handleError));
  $("#export-project").addEventListener("click", () => runSafely(exportProject));
  $("#import-file").addEventListener("change", (event) => {
    const file = event.target.files[0];
    if (file) importProject(file).catch(handleError);
    event.target.value = "";
  });
  $("#bbox-origin").addEventListener("click", () => setBBoxMode("origin"));
  $("#bbox-destination").addEventListener("click", () => setBBoxMode("destination"));
  $("#bbox-clear").addEventListener("click", () => {
    clearAreas();
  });
  $("#locate-city").addEventListener("click", () => locateCity().catch(handleError));
  $("#city-query").addEventListener("keydown", (event) => {
    if (event.key === "Enter") locateCity().catch(handleError);
  });
  $("#fallback-country").addEventListener("change", populateFallbackCities);
  $("#apply-fallback-city").addEventListener("click", (event) => {
    event.preventDefault();
    runSafely(applyFallbackCity);
  });
  $("#add-transports").addEventListener("click", () => runSafely(addTransports));
  $("#add-customers").addEventListener("click", () => runSafely(addCustomers));
  $("#fleet-strategy").addEventListener("change", updatePolicyControls);
  $("#epsilon-time-enabled").addEventListener("change", updatePolicyControls);
  $("#transport-type").addEventListener("change", () => {
    populateTransportSpeeds();
    markDirty();
  });
  $("#route-host").addEventListener("input", updateTransportRoutingHint);
  document.addEventListener("click", (event) => {
    const button = event.target.closest(".delete-agent");
    if (button) {
      const collection = button.dataset.type === "transport" ? "transports" : "customers";
      state.config[collection].splice(Number(button.dataset.index), 1);
      renderAgents();
      markDirty();
    }
    const history = event.target.closest(".history-item");
    if (history) {
      selectRun(history.dataset.runId).then(() => switchTab("results")).catch(handleError);
    }
  });
  $("#validate-config").addEventListener("click", () => validateConfig().catch(handleError));
  $("#start-spade").addEventListener("click", () => startSpadeServer().catch(handleError));
  $("#stop-spade").addEventListener("click", () => stopSpadeServer().catch(handleError));
  $("#start-run").addEventListener("click", () => startRun().catch(handleError));
  $("#stop-run").addEventListener("click", () => stopRun().catch(handleError));
  $("#delete-selected-run").addEventListener("click", () => deleteSelectedRun().catch(handleError));
  $("#delete-all-runs").addEventListener("click", () => deleteAllRuns().catch(handleError));
  $("#download-results").addEventListener("click", () => {
    if (state.selectedRunId) location.href = `/api/runs/${state.selectedRunId}/download`;
  });
  $("#download-archive").addEventListener("click", async () => {
    const runId = state.selectedRunId;
    if (!runId || $("#download-archive").disabled) return;
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/download/zip`);
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || "Could not download results archive.");
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url; link.download = `simfleet_results_${runId}.zip`;
      document.body.appendChild(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { handleError(error); }
  });
  $("#edit-json").addEventListener("click", () => runSafely(() => {
    syncConfigFromForm();
    $("#json-editor").value = JSON.stringify(state.config, null, 2);
    $("#json-error").textContent = "";
    $("#json-dialog").showModal();
  }));
  $("#apply-json").addEventListener("click", (event) => {
    event.preventDefault();
    try {
      const parsed = JSON.parse($("#json-editor").value);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") throw new Error("The JSON file must contain an object.");
      state.config = parsed;
      renderForm();
      markDirty();
      $("#json-dialog").close();
    } catch (error) {
      $("#json-error").textContent = error.message;
    }
  });
  $$("input, select").forEach((element) => {
    if (!["project-select", "import-file"].includes(element.id) && !element.closest("#new-scenario-dialog")) {
      element.addEventListener("change", markDirty);
    }
  });
}

function runSafely(callback) {
  try {
    callback();
  } catch (error) {
    toast(error.message || "Check the scenario configuration.");
  }
}

function handleError(error) {
  console.error(error);
  toast(error.message || "An unexpected error occurred.");
}

async function initialize() {
  const bootstrap = await api("/api/bootstrap");
  state.bootstrapDefault = bootstrap.default_config;
  state.bootstrapPredefined = bootstrap.predefined_config;
  state.config = clone(bootstrap.default_config);
  state.options = bootstrap.options;
  state.locations = bootstrap.locations;
  state.projects = bootstrap.projects;
  state.runs = bootstrap.runs;
  populateOptions();
  populateLocationCatalog();
  renderProjects();
  newProject();
  bindEvents();
  await refreshSpadeStatus();
  setInterval(() => refreshSpadeStatus().catch(() => {}), 1500);
  await refreshRuns();
}

window.addEventListener("pageshow", connectDesktopSession);
window.addEventListener("pagehide", disconnectDesktopSession);
connectDesktopSession();
initialize().catch(handleError);
