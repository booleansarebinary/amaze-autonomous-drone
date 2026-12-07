export type JourneyMissionId = "astrophage" | "meet-ryland" | "adrian" | "zigzag" | "erid"

export type JourneyWaypointState = "completed" | "current" | "upcoming"

export type JourneyMission = {
  id: JourneyMissionId
  order: number
  code: string
  title: string
  description: string
  progress: number
  camera: "orbit" | "flyby" | "close" | "chase" | "planetOrbit"
  panelSide: "left" | "right"
}

export const LAUNCH_PROGRESS = 0.018

// The first letters of the titles spell AMAZE, in flight order.
export const journeyMissions: JourneyMission[] = [
  {
    id: "astrophage",
    order: 1,
    code: "01",
    title: "Astrophage Collection",
    description:
      "Weave around the obstacles to collect every astrophage sample, then fly home.",
    progress: 0.205,
    camera: "close",
    panelSide: "right",
  },
  {
    id: "meet-ryland",
    order: 2,
    code: "02",
    title: "Meet Ryland",
    description:
      "Find Ryland and mirror his every move. Cover the ship with a hand and it sinks gently to land.",
    progress: 0.39,
    camera: "flyby",
    panelSide: "left",
  },
  {
    id: "adrian",
    order: 3,
    code: "03",
    title: "Adrian Orbit",
    description:
      "Fly out to Adrian, find it, and hold a steady orbit around it before heading back.",
    progress: 0.575,
    camera: "orbit",
    panelSide: "right",
  },
  {
    id: "zigzag",
    order: 4,
    code: "04",
    title: "Zigzag Galaxy Run",
    description:
      "Zigzag through the galaxy maze along its walls, over or around the obstacles, and back to the start.",
    progress: 0.765,
    camera: "chase",
    panelSide: "left",
  },
  {
    id: "erid",
    order: 5,
    code: "05",
    title: "Erid Docking",
    description:
      "Guess the turn and the distance to Erid's docking zone, then watch the ship fly your guess and land.",
    progress: 0.965,
    camera: "planetOrbit",
    panelSide: "right",
  },
]
