/*
 * Crazyflie telemetry for Open MCT, discovered from the stream.
 *
 * The telemetry hub (telemetry_server.py) sends messages like
 *     {"utc": 1765000000000, "values": {"drone.battery.voltage": 4.1, "drone.attitude.roll": 2.5}}
 * Every name that arrives becomes a telemetry point in Open MCT, the first time
 * it is seen, grouped in a folder by the part before its last dot:
 * "drone.attitude.roll" is "Roll" in the folder "Attitude". Nothing has to be
 * listed in advance; DETAILS below only adds names, units and limits. "All
 * telemetry" is a stacked plot of every value, and new ones join it as they arrive.
 *
 * Limits: a value outside its warning or critical range turns yellow or red
 * in tables, is drawn against limit lines in plots, and is logged once as an
 * Open MCT notification (bell icon, top right) when it crosses into it, at most
 * once every 30 s per value and level so a value hovering at a limit does not
 * flood the log. Plots draw limit lines once "Limit lines" is ticked for the
 * series (Edit, then the series in the Inspector).
 */

// Optional extras for known values. Unlisted values still appear.
// warning / critical: [low, high]; null means no limit on that side.
const DETAILS = {
    "drone.battery.voltage": { unit: "V", warning: [3.7, null], critical: [3.5, null] },
    "drone.attitude.roll": { unit: "deg", warning: [-30, 30], critical: [-60, 60] },
    "drone.attitude.pitch": { unit: "deg", warning: [-30, 30], critical: [-60, 60] },
    "drone.attitude.yaw": { unit: "deg" }
};

function CrazyflieTelemetryPlugin(url = "ws://localhost:8765") {
    const NAMESPACE = "crazyflie";
    const ROOT = { namespace: NAMESPACE, key: "root" };
    const ALL_PLOT = { namespace: NAMESPACE, key: "all" }; // stacked plot of every value
    const HISTORY_MS = 15 * 60 * 1000; // plots get this much history when opened

    const points = new Map(); // key -> { name, unit, folder }
    const folders = new Map(); // folder name -> [point keys]
    const history = new Map(); // key -> [{ utc, value }]
    const listeners = new Map(); // key -> Set of callbacks
    const limitState = new Map(); // key -> "ok" | "warning" | "critical"
    const lastAlert = new Map(); // "key level" -> time of the last notification [ms]
    const watchers = new Map(); // object key -> [{ callback, context }] for "add"
    const ALERT_EVERY_MS = 30 * 1000;

    const words = (text) => text
        .replace(/([a-z])([A-Z])/g, "$1 $2")
        .replace(/[_-]+/g, " ")
        .replace(/^./, (c) => c.toUpperCase());
    const folderId = (folder) => ({ namespace: NAMESPACE, key: `folder:${folder}` });
    const pointId = (key) => ({ namespace: NAMESPACE, key });
    // What is inside each Crazyflie folder, and the stacked plot.
    function childrenOf(key) {
        if (key === "root") return [ALL_PLOT, ...[...folders.keys()].map(folderId)];
        if (key === "all") return [...points.keys()].map(pointId);
        if (key.startsWith("folder:")) {
            return (folders.get(key.slice("folder:".length)) ?? []).map(pointId);
        }
        return [];
    }

    function describe(key) {
        const parts = key.split(".");
        const details = DETAILS[key] ?? {};
        return {
            name: details.name ?? words(parts[parts.length - 1]),
            unit: details.unit ?? "",
            folder: words(parts.length > 1 ? parts[parts.length - 2] : "Values"),
            warning: details.warning,
            critical: details.critical
        };
    }

    function outside(value, range) {
        if (!range) return false;
        const [low, high] = range;
        return (low !== null && value < low) || (high !== null && value > high);
    }

    function levelOf(point, value) {
        if (outside(value, point.critical)) return "critical";
        if (outside(value, point.warning)) return "warning";
        return "ok";
    }

    // Resolves at the first message (or after 3 s without one). index.html
    // starts Open MCT then, so plots open with the values already known.
    let markReady;
    const ready = new Promise((resolve) => {
        markReady = resolve;
        setTimeout(resolve, 3000);
    });

    function install(openmct) {
        // Tell open folders and plots about a new child.
        function announce(parentKey, childId) {
            (watchers.get(parentKey) ?? []).forEach(({ callback, context }) =>
                callback.call(context, childId)
            );
        }

        // A new name: add its point, and its folder if that is new too.
        function addPoint(key) {
            const point = describe(key);
            points.set(key, point);
            if (!folders.has(point.folder)) {
                folders.set(point.folder, []);
                announce("root", folderId(point.folder));
            }
            folders.get(point.folder).push(key);
            announce(`folder:${point.folder}`, pointId(key));
            announce("all", pointId(key));
        }

        function flagLimits(key, value) {
            const point = points.get(key);
            const level = levelOf(point, value);
            const previous = limitState.get(key) ?? "ok";
            limitState.set(key, level);
            if (level === previous || level === "ok") return;
            const now = Date.now();
            if (now - (lastAlert.get(`${key} ${level}`) ?? 0) < ALERT_EVERY_MS) return;
            lastAlert.set(`${key} ${level}`, now);
            const message = `${point.folder} / ${point.name}: ${value.toFixed(2)} ${point.unit} (${level})`;
            if (level === "critical") openmct.notifications.error(message);
            else openmct.notifications.alert(message);
        }

        function receive(event) {
            let message;
            try {
                message = JSON.parse(event.data);
            } catch (error) {
                console.error("Invalid telemetry JSON:", error);
                return;
            }
            const timestamp = Number(message.utc);
            if (!message.values || typeof message.values !== "object" || !Number.isFinite(timestamp)) {
                return;
            }
            markReady();
            for (const [key, raw] of Object.entries(message.values)) {
                const value = Number(raw);
                if (!Number.isFinite(value)) continue;
                if (!points.has(key)) addPoint(key);

                const datum = { utc: timestamp, value };
                const recent = history.get(key) ?? [];
                recent.push(datum);
                while (recent.length && recent[0].utc < timestamp - HISTORY_MS) recent.shift();
                history.set(key, recent);

                flagLimits(key, value);
                listeners.get(key)?.forEach((callback) => callback(datum));
            }
        }

        // Reconnect every 2 s while the hub is not running.
        function connect() {
            const socket = new WebSocket(url);
            socket.onopen = () => console.log(`Connected to telemetry hub ${url}`);
            socket.onmessage = receive;
            socket.onclose = () => setTimeout(connect, 2000);
        }
        connect();

        openmct.types.addType("crazyflie.telemetry", {
            name: "Crazyflie Telemetry Point",
            description: "One value from the drone, live from telemetry_server.py.",
            cssClass: "icon-telemetry"
        });

        openmct.objects.addRoot(ROOT);
        // Read-only: nothing under Crazyflie can be edited or saved. Folders
        // and the plot get their contents from the composition provider
        // below, not a list Open MCT could edit. Views you build go in My Items.
        openmct.objects.addProvider(NAMESPACE, {
            get(identifier) {
                if (identifier.key === "root") {
                    return Promise.resolve({
                        identifier,
                        name: "Crazyflie",
                        type: "folder",
                        location: "ROOT"
                    });
                }
                if (identifier.key === "all") {
                    return Promise.resolve({
                        identifier,
                        name: "All telemetry",
                        type: "telemetry.plot.stacked",
                        location: `${NAMESPACE}:root`,
                        configuration: { series: [], yAxis: {}, xAxis: {} }
                    });
                }
                if (identifier.key.startsWith("folder:")) {
                    const folder = identifier.key.slice("folder:".length);
                    return Promise.resolve({
                        identifier,
                        name: folder,
                        type: "folder",
                        location: `${NAMESPACE}:root`
                    });
                }
                const point = points.get(identifier.key) ?? describe(identifier.key);
                return Promise.resolve({
                    identifier,
                    name: point.name,
                    type: "crazyflie.telemetry",
                    location: `${NAMESPACE}:folder:${point.folder}`,
                    telemetry: {
                        values: [
                            { key: "utc", source: "utc", name: "Timestamp", format: "utc", hints: { domain: 1 } },
                            { key: "value", name: point.name, units: point.unit, format: "float", hints: { range: 1 } }
                        ]
                    }
                });
            }
        });

        // Folder and plot contents come from the stream, and grow as new
        // values arrive.
        openmct.composition.addProvider({
            appliesTo: (domainObject) =>
                domainObject.identifier.namespace === NAMESPACE &&
                domainObject.type !== "crazyflie.telemetry",
            load: (domainObject) => Promise.resolve(childrenOf(domainObject.identifier.key)),
            on(domainObject, event, callback, context) {
                if (event !== "add") return;
                const key = domainObject.identifier.key;
                if (!watchers.has(key)) watchers.set(key, []);
                watchers.get(key).push({ callback, context });
            },
            off(domainObject, event, callback, context) {
                const list = watchers.get(domainObject.identifier.key) ?? [];
                const index = list.findIndex((w) => w.callback === callback && w.context === context);
                if (index >= 0) list.splice(index, 1);
            }
        });

        const isPoint = (domainObject) => domainObject.type === "crazyflie.telemetry";
        const limitColors = { warning: "yellow", critical: "red" };

        openmct.telemetry.addProvider({
            supportsRequest: isPoint,
            supportsSubscribe: isPoint,
            supportsLimits: isPoint,

            request(domainObject, options) {
                const recent = history.get(domainObject.identifier.key) ?? [];
                return Promise.resolve(
                    recent.filter((datum) => datum.utc >= options.start && datum.utc <= options.end)
                );
            },

            subscribe(domainObject, callback) {
                const key = domainObject.identifier.key;
                if (!listeners.has(key)) listeners.set(key, new Set());
                listeners.get(key).add(callback);
                return () => listeners.get(key)?.delete(callback);
            },

            // Colors a value in tables and value displays.
            getLimitEvaluator(domainObject) {
                const point = describe(domainObject.identifier.key);
                return {
                    evaluate(datum) {
                        const level = levelOf(point, datum.value);
                        if (level === "ok") return undefined;
                        const color = limitColors[level];
                        const range = point[level];
                        const low = range[0] !== null && datum.value < range[0];
                        return {
                            cssClass: `is-limit--${low ? "lwr" : "upr"} is-limit--${color}`,
                            name: `${level === "critical" ? "Critical" : "Warning"} ${low ? "low" : "high"}`
                        };
                    }
                };
            },

            // Limit lines in plots.
            getLimits(domainObject) {
                const point = describe(domainObject.identifier.key);
                const lines = {};
                for (const level of ["warning", "critical"]) {
                    if (!point[level]) continue;
                    const [low, high] = point[level];
                    const entry = {};
                    if (low !== null) entry.low = { color: limitColors[level], value: low };
                    if (high !== null) entry.high = { color: limitColors[level], value: high };
                    lines[level.toUpperCase()] = entry;
                }
                return { limits: () => Promise.resolve(lines) };
            }
        });
    }

    install.ready = ready;
    return install;
}
