const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

test("overlapping agents are grouped and named without changing positions", () => {
  const source = fs.readFileSync(path.join(__dirname, "../simfleet-studio/web/app.js"), "utf8");
  const extract = (start, end) => source.slice(source.indexOf(start), source.indexOf(end));
  const elements = {};
  const markers = [];
  const point = [39.45, -0.4];
  const state = { config: {
    transports: [{ name: "truck1", position: point }, { name: "truck2", position: point }],
    customers: [
      { name: "<customer>", position: [39.3, -0.4], destination: point },
      { name: "other", position: point, destination: [39.5, -0.4] },
      { name: "no destination", position: [39.6, -0.4] },
    ],
  } };
  const context = {
    state, Map, Number, Array,
    $: (selector) => elements[selector] ||= {},
    agentRows: () => "",
    escapeHtml: (s) => String(s).replaceAll("<", "&lt;").replaceAll(">", "&gt;"),
    mapLayers: { agents: { clearLayers() {} } },
    L: { circleMarker(position, options) {
      const marker = { position, options };
      markers.push(marker);
      return {
        bindTooltip(text, tooltipOptions) { marker.tooltip = text; marker.tooltipOptions = tooltipOptions; return this; },
        bindPopup(text) { marker.popup = text; return this; },
        addTo() { return this; },
      };
    } },
  };
  vm.runInNewContext(
    extract("function renderAgents()", "function nominalSpeedLabel") +
    extract("function addAgentMarker(", "function formatPoint") +
    extract("function validPoint(", "function pointInBBox") +
    "renderAgents();", context,
  );
  assert.equal(markers.length, 2);
  assert.equal(markers[0].tooltip, "T: 2 | C: 1");
  assert.equal(markers[0].tooltipOptions.permanent, true);
  assert.match(markers[0].popup, /truck1, truck2/);
  assert.match(markers[0].popup, /Customer destinations: &lt;customer&gt;/);
  assert.deepEqual(Array.from(markers[1].position), [39.5, -0.4]);
  assert.match(markers[1].popup, /Customer destinations: other/);
  assert.deepEqual(state.config.transports[0].position, point);
});
