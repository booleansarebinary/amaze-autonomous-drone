import { useEffect, useRef, useState } from "react"

/**
 * The telemetry hub (telemetry_server.py) is the dashboard's only connection.
 * Telemetry, Erid Docking guesses and mission commands all go through it; the
 * dashboard never talks to the drone. mission_runner.py runs the missions.
 */
export const HUB_URL = (import.meta.env.VITE_HUB_URL as string | undefined) ?? "ws://localhost:8765"

/** Values the missions send (missions/common/telemetry.py); null until one arrives. */
export type Flight = {
  voltage: number | null
  roll: number
  pitch: number
  yaw: number
  height: number | null // [m]
  speed: number // [m/s], worked out from the position
  live: boolean // a frame arrived in the last 2 s
}

/** What mission_runner.py reports. */
export type MissionStatus = {
  mission: string | null
  state: "idle" | "running" | "stopping" | "done" | "stopped" | "failed"
  message: string
  startedAt?: number // [ms since 1970]
  endedAt?: number
}

export type Guess = { turnDeg: number; distanceIn: number; name?: string }

const LIVE_MS = 2000
const LOG_LINES = 5
const noFlight: Flight = {
  voltage: null,
  roll: 0,
  pitch: 0,
  yaw: 0,
  height: null,
  speed: 0,
  live: false,
}
type Position = { x: number; y: number; z: number; at: number }
const finite = (value: unknown) => (typeof value === "number" && Number.isFinite(value) ? value : undefined)

/** Battery charge [%] from one cell's voltage, 3.0 V empty to 4.2 V full. */
export const batteryPercent = (voltage: number) =>
  Math.round(Math.min(100, Math.max(0, ((voltage - 3.0) / 1.2) * 100)))

/** One connection to the hub for telemetry and mission control; reconnects every 2 s. */
export default function useHub() {
  const socket = useRef<WebSocket | null>(null)
  const lastFrame = useRef(0)
  const lastPosition = useRef<Position | null>(null)
  const [connected, setConnected] = useState(false)
  const [flight, setFlight] = useState<Flight>(noFlight)
  const [status, setStatus] = useState<MissionStatus | null>(null) // null: no runner answered
  const [log, setLog] = useState<string[]>([])

  useEffect(() => {
    let active = true
    let retry = 0
    const connect = () => {
      const ws = new WebSocket(HUB_URL)
      socket.current = ws
      ws.onopen = () => {
        setConnected(true)
        ws.send(JSON.stringify({ command: "missionStatus" })) // a runner answers
      }
      ws.onmessage = (event) => {
        let data
        try {
          data = JSON.parse(event.data)
        } catch {
          return
        }
        if (data.missionStatus) setStatus(data.missionStatus)
        if (typeof data.missionLog === "string")
          setLog((lines) => [...lines.slice(1 - LOG_LINES), data.missionLog])
        const values = data.values
        if (values && typeof values === "object") {
          const now = Date.now()
          lastFrame.current = now
          const x = finite(values["drone.position.x"])
          const y = finite(values["drone.position.y"])
          const z = finite(values["drone.position.z"])
          let speed: number | undefined
          if (x !== undefined && y !== undefined && z !== undefined) {
            const last = lastPosition.current
            if (last && now - last.at > 0 && now - last.at < 1000)
              speed = Math.hypot(x - last.x, y - last.y, z - last.z) / ((now - last.at) / 1000)
            lastPosition.current = { x, y, z, at: now }
          }
          setFlight((current) => ({
            voltage: finite(values["drone.battery.voltage"]) ?? current.voltage,
            roll: finite(values["drone.attitude.roll"]) ?? current.roll,
            pitch: finite(values["drone.attitude.pitch"]) ?? current.pitch,
            yaw: finite(values["drone.attitude.yaw"]) ?? current.yaw,
            height: z ?? current.height,
            // Smoothed, as positions arrive ten times a second
            speed: speed === undefined ? current.speed : current.speed * 0.7 + speed * 0.3,
            live: true,
          }))
        }
      }
      ws.onclose = () => {
        if (!active) return
        setConnected(false)
        setStatus(null)
        retry = window.setTimeout(connect, 2000)
      }
    }
    connect()
    // Telemetry goes quiet when a mission ends or the drone is off.
    const watchdog = window.setInterval(() => {
      if (Date.now() - lastFrame.current > LIVE_MS)
        setFlight((current) => (current.live ? { ...current, speed: 0, live: false } : current))
    }, 500)
    return () => {
      active = false
      window.clearTimeout(retry)
      window.clearInterval(watchdog)
      socket.current?.close()
    }
  }, [])

  function send(message: object) {
    if (socket.current?.readyState !== WebSocket.OPEN) return false
    socket.current.send(JSON.stringify(message))
    return true
  }

  return {
    connected,
    flight,
    status,
    log,
    /** mission: its number, 1 to 5 */
    start(mission: number, guesses?: Guess[]) {
      setLog([])
      return send({ command: "startMission", mission, guesses })
    },
    stop: () => send({ command: "stopMission" }),
    /** One-off message, for example an Erid Docking guess for the leaderboard. */
    send,
  }
}
