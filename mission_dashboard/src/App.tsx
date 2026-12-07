import { useEffect, useState, type ReactNode } from "react"
import DroneScene from "./components/DroneScene"
import HomePage from "./components/HomePage"
import { takeRoundGuesses } from "./components/DockingGuessForm"
import { journeyMissions } from "./data/journeyMissions"
import Icon, { type IconName } from "./components/Icons"
import useHub, { batteryPercent, type Flight, type MissionStatus } from "./hub"

// The flight screen: what the drone sends while a mission flies (battery,
// attitude, height), the mission's status and log from mission_runner.py, and
// the controls. Everything goes through the telemetry hub.

const LOW_VOLTS = 3.7 // same warning level as missions/common/preflight.py

const pad = (value: number) => String(Math.floor(value)).padStart(2, "0")
const formatClock = (seconds: number) => `${pad(seconds / 60)}:${pad(seconds % 60)}`
const signed = (value: number) => `${value >= 0 ? "+" : ""}${value.toFixed(1)}°`

const stateLabels: Record<MissionStatus["state"], string> = {
  idle: "READY",
  running: "IN FLIGHT",
  stopping: "LANDING",
  done: "COMPLETE",
  stopped: "STOPPED",
  failed: "FAILED",
}
const stateTones: Record<MissionStatus["state"], "accent" | "success" | "warning" | "critical"> = {
  idle: "accent",
  running: "success",
  stopping: "warning",
  done: "success",
  stopped: "warning",
  failed: "critical",
}

function GlassCard({
  children,
  className = "",
  title,
  action,
}: {
  children: ReactNode
  className?: string
  title?: string
  action?: ReactNode
}) {
  return (
    <section className={`glass-card ${className}`}>
      {title && (
        <div className="card-heading">
          <h2>{title}</h2>
          {action}
        </div>
      )}
      {children}
    </section>
  )
}

function StatusChip({
  children,
  tone = "neutral",
  dot,
}: {
  children: ReactNode
  tone?: "neutral" | "success" | "warning" | "critical" | "accent"
  dot?: boolean
}) {
  return (
    <span className={`status-chip ${tone}`}>
      {dot && <span className="status-dot" />}
      {children}
    </span>
  )
}

function TopBar({
  title,
  code,
  live,
  runnerReady,
  onHome,
}: {
  title: string
  code: string
  live: boolean
  runnerReady: boolean
  onHome: () => void
}) {
  const [clock, setClock] = useState("")
  useEffect(() => {
    const format = new Intl.DateTimeFormat("en-US", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    })
    const update = () => setClock(format.format(new Date()))
    update()
    const timer = window.setInterval(update, 1000)
    return () => window.clearInterval(timer)
  }, [])

  return (
    <header className="topbar glass-card">
      <div className="identity">
        <button
          aria-label="Back to mission select"
          className="drone-mark border-0"
          onClick={onHome}
          title="Mission select"
          type="button"
        >
          <Icon name="drone" size={20} />
        </button>
        <div>
          <strong>{title}</strong>
          <span>{code}</span>
        </div>
      </div>
      <div className="top-statuses">
        <StatusChip dot tone={live ? "success" : "critical"}>
          {live ? "Telemetry live" : "No telemetry"}
        </StatusChip>
        <StatusChip dot tone={runnerReady ? "success" : "critical"}>
          {runnerReady ? "Runner ready" : "No mission runner"}
        </StatusChip>
      </div>
      <div className="top-actions">
        <time>{clock}</time>
      </div>
    </header>
  )
}

function BatteryCard({ voltage }: { voltage: number | null }) {
  const percent = voltage === null ? 0 : batteryPercent(voltage)
  const low = voltage !== null && voltage < LOW_VOLTS
  const circumference = 2 * Math.PI * 42
  return (
    <GlassCard
      action={low ? <StatusChip tone="warning">LOW</StatusChip> : undefined}
      className={`battery-card ${low ? "low" : ""}`}
      title="Battery"
    >
      <div className="battery-content">
        <div className={`battery-gauge ${low ? "warning" : "success"}`}>
          <svg aria-hidden="true" viewBox="0 0 100 100">
            <circle className="gauge-track" cx="50" cy="50" r="42" />
            <circle
              className="gauge-value"
              cx="50"
              cy="50"
              r="42"
              strokeDasharray={circumference}
              strokeDashoffset={circumference * (1 - percent / 100)}
            />
          </svg>
          <div>
            <strong>{voltage === null ? "--" : `${percent}%`}</strong>
            <span>CHARGE</span>
          </div>
        </div>
        <div className="battery-details">
          <div>
            <span>VOLTAGE</span>
            <strong>{voltage === null ? "--" : `${voltage.toFixed(2)} V`}</strong>
          </div>
          <div>
            <span>{low ? "CHARGE OR SWAP" : "WARNS BELOW"}</span>
            <strong>{LOW_VOLTS.toFixed(1)} V</strong>
          </div>
        </div>
      </div>
    </GlassCard>
  )
}

function MissionCard({ status, description }: { status: MissionStatus | null; description?: string }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(timer)
  }, [])
  const state = status?.state ?? "idle"
  const seconds = status?.startedAt ? ((status.endedAt ?? now) - status.startedAt) / 1000 : 0
  return (
    <GlassCard
      action={<StatusChip tone={stateTones[state]}>{stateLabels[state]}</StatusChip>}
      className="mission-card"
      title="Mission"
    >
      <div className="flight-time">
        <span>FLIGHT TIME</span>
        <strong>{formatClock(Math.max(0, seconds))}</strong>
      </div>
      <p className="mission-status">{status ? status.message : "Start mission_runner.py"}</p>
      {description && <p className="mission-description">{description}</p>}
    </GlassCard>
  )
}

function AttitudeArc({ className, label, value }: { className: string; label: string; value: string }) {
  return (
    <div className={`attitude ${className}`}>
      <svg aria-hidden="true" viewBox="0 0 200 100">
        <path d="M10 88C26 24 161 2 191 71" />
        <path className="arc-active" d="M10 88C26 24 161 2 191 71" pathLength="100" />
      </svg>
      <span>
        {label} <b>{value}</b>
      </span>
    </div>
  )
}

/** The drone in 3D, tilted like the real one. */
function Hero({ flight }: { flight: Flight }) {
  const { roll, pitch, yaw, live } = flight
  return (
    <main className="hero speed-low">
      <div className="hero-glow" />
      <div className="model-stage">
        <DroneScene paused={!live} pitch={pitch} roll={roll} speed="low" yaw={yaw} />
      </div>
      <AttitudeArc className="roll" label="ROLL" value={live ? signed(roll) : "--"} />
      <AttitudeArc className="pitch" label="PITCH" value={live ? signed(pitch) : "--"} />
      <AttitudeArc className="yaw" label="YAW" value={live ? `${Math.round(yaw)}°` : "--"} />
    </main>
  )
}

const HEIGHT_SCALE_CM = 80 // top of the ruler; the missions fly at 25-40 cm

function HeightCard({ height, live }: { height: number | null; live: boolean }) {
  const cm = height === null ? null : Math.max(0, height * 100)
  const ratio = Math.min(1, (cm ?? 0) / HEIGHT_SCALE_CM)
  const markerBottom = 13 + ratio * 70
  const ticks = Array.from({ length: 9 }, (_, index) => (HEIGHT_SCALE_CM / 8) * (8 - index))
  return (
    <GlassCard className={`altitude-card ${live ? "" : "signal-lost"}`} title="Height">
      <div className="altitude-readout">
        <strong>{cm === null || !live ? "--" : cm.toFixed(0)}</strong>
        <span>cm</span>
      </div>
      <div className="altitude-scene">
        <div className="cloud cloud-one" />
        <div className="cloud cloud-two" />
        <div className="ruler">
          {ticks.map((tick) => (
            <span key={tick}>
              <i />
              <b>{tick}</b>
            </span>
          ))}
        </div>
        <div className="altitude-trail" style={{ height: `${Math.max(8, markerBottom - 10)}%` }} />
        <div className="altitude-drone" style={{ bottom: `${markerBottom}%` }}>
          <i className="rotor left" />
          <i className="rotor right" />
          <span />
        </div>
        <div className="ground-line">
          <i />
          <i />
          <i />
        </div>
      </div>
    </GlassCard>
  )
}

function LogCard({ log }: { log: string[] }) {
  return (
    <GlassCard className="log-card" title="Mission log">
      {log.length ? (
        <ol className="mission-log">
          {log.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ol>
      ) : (
        <p className="mission-log-empty">The mission's messages appear here.</p>
      )}
    </GlassCard>
  )
}

function DockButton({
  icon,
  label,
  active,
  critical,
  onClick,
}: {
  icon: IconName
  label: string
  active?: boolean
  critical?: boolean
  onClick: () => void
}) {
  return (
    <button
      className={`dock-button ${active ? "active" : ""} ${critical ? "critical" : ""}`}
      onClick={onClick}
      type="button"
    >
      <span>
        <Icon name={icon} size={19} />
      </span>
      <b>{label}</b>
    </button>
  )
}

function ControlDock({
  flying,
  onStop,
  onNextMission,
}: {
  flying: boolean
  onStop: () => void
  onNextMission: () => void
}) {
  const [stopArmed, setStopArmed] = useState(false)

  useEffect(() => {
    if (!stopArmed) return
    const timeout = window.setTimeout(() => setStopArmed(false), 3000)
    return () => window.clearTimeout(timeout)
  }, [stopArmed])

  // Two clicks, so a stray click cannot end a mission.
  function stop() {
    if (stopArmed) {
      onStop()
      setStopArmed(false)
    } else {
      setStopArmed(true)
    }
  }

  return (
    <nav aria-label="Mission controls" className="control-dock glass-card">
      <DockButton
        active={stopArmed}
        critical
        icon="stop"
        label={stopArmed ? "Confirm: land now" : "Stop mission"}
        onClick={stop}
      />
      <span className="dock-divider" />
      <DockButton active={!flying} icon="arrowRight" label="Next mission" onClick={onNextMission} />
    </nav>
  )
}

export default function App() {
  const [view, setView] = useState<"home" | "dashboard">("home")
  // The journey mission last started; -1 is the launch point.
  const [missionIndex, setMissionIndex] = useState(-1)
  const [message, setMessage] = useState("")
  const hub = useHub()
  const status = hub.status
  const flying = status?.state === "running" || status?.state === "stopping"
  const mission = journeyMissions[missionIndex]

  // A new answer from the mission runner replaces any message about reaching it.
  useEffect(() => setMessage(""), [status])

  /** Ask the mission runner to fly a journey mission (Erid Docking takes this round's guesses). */
  function startMission(missionId: string) {
    if (!hub.connected) {
      setMessage("Not started: the telemetry hub is not running (telemetry_server.py).")
      return
    }
    const guesses =
      missionId === "erid"
        ? takeRoundGuesses().map(({ turnDeg, distanceIn }) => ({ turnDeg, distanceIn }))
        : undefined
    hub.start(missionId, guesses)
    if (!status) setMessage("Sent, but no mission runner answered: start mission_runner.py.")
  }

  function stopMission() {
    if (!hub.stop()) setMessage("Not sent: the telemetry hub is not running.")
    else if (!status) setMessage("No mission runner is running.")
  }

  if (view === "home") {
    return (
      <HomePage
        startIndex={missionIndex}
        onStart={(index) => {
          setMissionIndex(index)
          if (journeyMissions[index]) startMission(journeyMissions[index].id)
          setView("dashboard")
        }}
      />
    )
  }

  const stateClass = status?.state ?? "idle"
  return (
    <div className="app-shell" data-theme="dark">
      <div aria-hidden="true" className="background-grid" />
      <div className="dashboard-content">
        <TopBar
          code={mission ? `MISSION ${mission.code}` : "AMAZE"}
          live={hub.flight.live}
          onHome={() => setView("home")}
          runnerReady={status !== null}
          title={mission?.title ?? "Launch point"}
        />
        <div className="dashboard-layout">
          <aside aria-label="Battery and mission" className="left-column">
            <BatteryCard voltage={hub.flight.voltage} />
            <MissionCard description={mission?.description} status={status} />
          </aside>
          <Hero flight={hub.flight} />
          <aside aria-label="Height and log" className="right-column">
            <HeightCard height={hub.flight.height} live={hub.flight.live} />
            <LogCard log={hub.log} />
          </aside>
        </div>
      </div>
      <div className="dashboard-footer">
        {message && (
          <p className="control-message" role="status">
            {message}
          </p>
        )}
        <ControlDock
          flying={flying}
          onNextMission={() => {
            // Back to the journey with the next mission selected (after the last, the launch point).
            setMissionIndex((index) => (index + 1 < journeyMissions.length ? index + 1 : -1))
            setView("home")
          }}
          onStop={stopMission}
        />
        <div className={`flight-state state-${stateClass}`} aria-hidden="true">
          {status?.message ?? "No mission runner"}
        </div>
      </div>
      <p aria-live="polite" className="sr-only">
        {status?.message ?? "No mission runner"}
      </p>
    </div>
  )
}
