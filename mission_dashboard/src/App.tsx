import { useEffect, useState, type ReactNode } from "react"
import DroneScene from "./components/DroneScene"
import HomePage from "./components/HomePage"
import { takeRoundGuesses } from "./components/DockingGuessForm"
import { guessMissPercent } from "./data/eridZones"
import { journeyMissions } from "./data/journeyMissions"
import Icon, { type IconName } from "./components/Icons"
import useHub, { batteryPercent, type MissionStatus } from "./hub"
import type { SpeedLevel } from "./types"

// The flight screen: Rocky in 3D with its attitude, battery, velocity and
// altitude, all from the telemetry hub while a mission flies, and the controls
// that ask mission_runner.py to start or stop the mission.

const LOW_BATTERY = 30 // [%]
const CRITICAL_BATTERY = 15 // [%]
const ALTITUDE_SCALE_CM = 80 // top of the ruler; the missions fly at 25-40 cm

const pad = (value: number) => String(Math.floor(value)).padStart(2, "0")
const formatMinutesSeconds = (seconds: number) => {
  const s = Math.max(0, seconds)
  return `${pad(s / 60)}:${pad(s % 60)}`
}
const signed = (value: number) => `${value >= 0 ? "+" : ""}${value.toFixed(1)}°`

// The missions fly at about 0.3 m/s.
function speedLevel(velocity: number): SpeedLevel {
  return velocity < 0.15 ? "low" : velocity < 0.35 ? "medium" : "high"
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
}: {
  children: ReactNode
  tone?: "neutral" | "success" | "warning" | "critical" | "accent"
}) {
  return <span className={`status-chip ${tone}`}>{children}</span>
}

function BatteryGauge({ value }: { value: number | null }) {
  const percent = value ?? 0
  const tone =
    percent < CRITICAL_BATTERY ? "critical" : percent < LOW_BATTERY ? "warning" : "success"
  const circumference = 2 * Math.PI * 42
  return (
    <div className={`battery-gauge ${tone}`}>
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
        <strong>{value === null ? "--" : `${value}%`}</strong>
        <span>POWER</span>
      </div>
    </div>
  )
}

/** Battery from the drone, and how long the current mission has been flying. */
function BatteryCard({ voltage, status }: { voltage: number | null; status: MissionStatus | null }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(timer)
  }, [])
  const percent = voltage === null ? null : batteryPercent(voltage)
  const flightSeconds = status?.startedAt ? ((status.endedAt ?? now) - status.startedAt) / 1000 : 0
  return (
    <GlassCard
      className={`battery-card ${percent !== null && percent < LOW_BATTERY ? "low" : ""}`}
      title="Battery"
    >
      <div className="battery-content">
        <BatteryGauge value={percent} />
        <div className="battery-details">
          <div>
            <span>VOLTAGE</span>
            <strong>{voltage === null ? "--" : `${voltage.toFixed(2)} V`}</strong>
          </div>
          <div>
            <span>FLIGHT TIME</span>
            <strong>{formatMinutesSeconds(flightSeconds)}</strong>
          </div>
        </div>
      </div>
    </GlassCard>
  )
}

function AttitudeArc({
  className,
  label,
  progress,
  value,
}: {
  className: string
  label: string
  progress: number
  value: string
}) {
  const fill = Math.max(3, Math.min(100, progress))
  return (
    <div className={`attitude ${className}`}>
      <svg aria-hidden="true" viewBox="0 0 200 100">
        <path d="M10 88C26 24 161 2 191 71" />
        <path
          className="arc-active"
          d="M10 88C26 24 161 2 191 71"
          pathLength="100"
          style={{ strokeDasharray: `${fill} ${100 - fill}` }}
        />
      </svg>
      <span>
        {label} <b>{value}</b>
      </span>
    </div>
  )
}

function useHistory(value: number, length = 40) {
  const [history, setHistory] = useState<number[]>([value])
  useEffect(() => {
    setHistory((current) => [...current.slice(-(length - 1)), value])
  }, [value, length])
  return history
}

function Sparkline({ values }: { values: number[] }) {
  const max = Math.max(...values, 0.5)
  const min = Math.min(...values, 0)
  const range = max - min || 1
  const points = values
    .map((value, index) => {
      const x = (index / Math.max(1, values.length - 1)) * 96
      const y = 26 - ((value - min) / range) * 22
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(" ")
  return (
    <svg aria-hidden="true" className="h-7 w-24" viewBox="0 0 96 28">
      <polyline
        fill="none"
        points={points}
        stroke="var(--secondary)"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="1.6"
      />
    </svg>
  )
}

/** Rocky in 3D, tilted like the real drone. */
function Hero({
  roll,
  pitch,
  yaw,
  speed,
  live,
  onHome,
}: {
  roll: number
  pitch: number
  yaw: number
  speed: number
  live: boolean
  onHome: () => void
}) {
  const level = speedLevel(speed)
  return (
    <main className={`hero speed-${level}`}>
      <div className="flight-stage-heading">
        <span>FLAMENGO · LIVE AIRFRAME</span>
        <strong>Rocky</strong>
      </div>
      <button
        aria-label="Back to mission select"
        className="flight-home"
        onClick={onHome}
        title="Mission select"
        type="button"
      >
        <Icon name="home" size={20} />
      </button>
      <div className="model-stage">
        <DroneScene paused={!live} pitch={pitch} roll={roll} speed={level} yaw={yaw} />
      </div>
      <AttitudeArc
        className="roll"
        label="ROLL"
        progress={(Math.abs(roll) / 45) * 100}
        value={live ? signed(roll) : "--"}
      />
      <AttitudeArc
        className="pitch"
        label="PITCH"
        progress={(Math.abs(pitch) / 30) * 100}
        value={live ? signed(pitch) : "--"}
      />
      <AttitudeArc
        className="yaw"
        label="YAW"
        progress={(((yaw % 360) + 360) % 360) / 3.6}
        value={live ? `${Math.round(yaw)}°` : "--"}
      />
      <div className="axis-gizmo" aria-label="Orientation axes">
        <i className="axis-x" />
        <i className="axis-y" />
        <i className="axis-z" />
        <span>X</span>
        <span>Y</span>
        <span>Z</span>
      </div>
    </main>
  )
}

function VelocityCard({ value, live }: { value: number; live: boolean }) {
  const history = useHistory(value, 52)
  const level = speedLevel(value)
  return (
    <GlassCard className={`velocity-card velocity-${level}`} title="Velocity">
      <div className="velocity-reading">
        <strong>{live ? value.toFixed(2) : "--"}</strong>
        <span>m/s</span>
      </div>
      <div className="velocity-trace">
        <Sparkline values={history} />
        <span>{level} speed</span>
      </div>
    </GlassCard>
  )
}

function AltitudeCard({ height, live }: { height: number | null; live: boolean }) {
  const cm = height === null || !live ? null : Math.max(0, height * 100)
  const ratio = Math.min(1, (cm ?? 0) / ALTITUDE_SCALE_CM)
  const markerBottom = 13 + ratio * 70
  const ticks = Array.from({ length: 9 }, (_, index) => (ALTITUDE_SCALE_CM / 8) * (8 - index))
  return (
    <GlassCard
      action={<StatusChip tone="accent">AGL</StatusChip>}
      className={`altitude-card ${cm === null ? "signal-lost" : ""}`}
      title="Altitude"
    >
      <div className="altitude-readout">
        <strong>{cm === null ? "--" : cm.toFixed(0)}</strong>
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

function DockButton({
  icon,
  label,
  active,
  critical,
  tone,
  onClick,
}: {
  icon: IconName
  label: string
  active?: boolean
  critical?: boolean
  tone?: "success" | "warning" | "accent"
  onClick: () => void
}) {
  return (
    <button
      className={`dock-button ${active ? "active" : ""} ${critical ? "critical" : ""} ${
        tone ? `tone-${tone}` : ""
      }`}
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

/** Start this mission, stop it (Rocky lands), or go on to the next one. */
function ControlDock({
  flying,
  onStart,
  onStop,
  onNextMission,
}: {
  flying: boolean
  onStart: () => void
  onStop: () => void
  onNextMission: () => void
}) {
  const [stopArmed, setStopArmed] = useState(false)

  return (
    <>
      <nav aria-label="Flight controls" className="control-dock glass-card">
        <DockButton active={flying} icon="play" label="Start" onClick={onStart} tone="success" />
        <DockButton
          active={stopArmed}
          critical
          icon="stop"
          label="Stop mission"
          onClick={() => setStopArmed(true)}
        />
        <span className="dock-divider" />
        <DockButton icon="arrowRight" label="Next mission" onClick={onNextMission} tone="accent" />
      </nav>
      {stopArmed && (
        <div
          aria-describedby="stop-description"
          aria-labelledby="stop-title"
          aria-modal="true"
          className="emergency-confirmation"
          role="alertdialog"
        >
          <div className="emergency-copy">
            <span>FINAL CHECK</span>
            <h2 id="stop-title">Land Rocky now?</h2>
            <p id="stop-description">
              The mission stops and Rocky lands where it is, the same as Ctrl+C on the mission.
            </p>
          </div>
          <button
            className="emergency-confirm"
            onClick={() => {
              onStop()
              setStopArmed(false)
            }}
            type="button"
          >
            <Icon name="stop" size={48} />
            Stop and land
          </button>
          <button className="emergency-cancel" onClick={() => setStopArmed(false)} type="button">
            Cancel — keep flying
          </button>
        </div>
      )}
    </>
  )
}

export default function App() {
  const [view, setView] = useState<"home" | "dashboard">("home")
  // The journey mission last started; -1 is the launch point.
  const [activeMissionIndex, setActiveMissionIndex] = useState(-1)
  // Back on the journey from Next mission: show the next mission's story first.
  const [advance, setAdvance] = useState(false)
  const [message, setMessage] = useState("")
  // Erid docking: whose guess the drone is flying (the closest of the round).
  const [docking, setDocking] = useState("")
  const hub = useHub()
  const { flight, status } = hub
  const flying = status?.state === "running" || status?.state === "stopping"

  // A new answer from the mission runner replaces any message about reaching it.
  useEffect(() => setMessage(""), [status])

  /** Ask the mission runner to fly a journey mission (Erid docking takes this round's guesses). */
  function startMission(index: number) {
    const mission = journeyMissions[index]
    if (!mission) return
    if (!hub.connected) {
      setMessage("Not started: the telemetry hub is not running (start.py).")
      return
    }
    let guesses
    setDocking("")
    if (mission.order === 5) {
      // Fly only the closest guess. Each is scored against its own zone, as on
      // the leaderboard, so guesses for different zones compare fairly.
      const scored = takeRoundGuesses().map((guess) => ({
        ...guess,
        miss: guessMissPercent(guess.turnDeg, guess.distanceIn, guess.zone),
      }))
      const best = scored.reduce<(typeof scored)[number] | undefined>(
        (a, b) => (a === undefined || b.miss < a.miss ? b : a),
        undefined,
      )
      if (best) {
        guesses = [{ turnDeg: best.turnDeg, distanceIn: best.distanceIn, name: best.name }]
        setDocking(
          `Flying ${best.name}'s guess, the closest of ${scored.length}: ` +
            `${best.turnDeg}° left, ${best.distanceIn} in (${best.miss.toFixed(1)}% off).`,
        )
      }
    }
    hub.start(mission.order, guesses)
    if (!status) setMessage("Sent, but no mission runner answered: is start.py running?")
  }

  function stopMission() {
    if (!hub.stop()) setMessage("Not sent: the telemetry hub is not running.")
    else if (!status) setMessage("No mission runner is running.")
  }

  if (view === "home") {
    return (
      <HomePage
        advance={advance}
        initialSelectedIndex={activeMissionIndex}
        onStart={(missionIndex) => {
          setActiveMissionIndex(missionIndex)
          setAdvance(false)
          startMission(missionIndex)
          setView("dashboard")
        }}
      />
    )
  }

  return (
    <div className="app-shell" data-theme="dark">
      <div aria-hidden="true" className="background-grid" />
      <Hero
        live={flight.live}
        onHome={() => {
          setAdvance(false)
          setView("home")
        }}
        pitch={flight.pitch}
        roll={flight.roll}
        speed={flight.speed}
        yaw={flight.yaw}
      />
      <aside aria-label="Primary flight telemetry" className="right-column">
        <BatteryCard status={status} voltage={flight.voltage} />
        <VelocityCard live={flight.live} value={flight.speed} />
        <AltitudeCard height={flight.height} live={flight.live} />
      </aside>
      <ControlDock
        flying={flying}
        onNextMission={() => {
          setAdvance(true)
          setView("home")
        }}
        onStart={() => startMission(activeMissionIndex)}
        onStop={stopMission}
      />
      {(message || docking) && (
        <p className="control-message" role="status">
          {message || docking}
        </p>
      )}
      <p aria-live="polite" className="sr-only">
        {status?.message ?? "No mission runner"}
      </p>
    </div>
  )
}
