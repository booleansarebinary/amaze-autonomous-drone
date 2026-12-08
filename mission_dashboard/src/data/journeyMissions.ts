export type JourneyMissionId = "orbit-tau-ceti" | "rendezvous" | "astrophage" | "trench-run" | "classroom"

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

export const journeyStories = [
  "Erid is endangered by Astrophage, a sun-consuming microorganism, and it's up to Rocky to explore the galaxy to find a solution to this problem! We need to start these missions as soon as possible, and failure is not an option. Let’s begin by collecting some astrophage so we can research and learn more about this mysterious species!",
  "I absolutely love exploring new things! That’s what makes space so fun. Wait a minute… I see something moving in the distance. Is that another ship? Let’s go check it out!",
  "That was so cool to communicate with someone else even though we don't speak the same language! I’m so glad to have met someone new who loves space just as much as me! Oh my goodness, is that another solar system I see with a line of astrophage? Wait… the light coming from that star has not diminished even though there should be astrophage consuming the light, just like how they are eating our Sun. Let’s go check out that planet!",
  "Wow! We found the solution to our Astrophage problem right here on this planet, Adrian! We discovered a new species, Taumoeba, that eats the Astrophage, so now we can return home and save our planets! Wait! That rock almost hit me! There are so many more things heading towards us!",
  "Thank goodness we avoided all those obstacles! This is it, the final mission. This mission is going to be extremely difficult. If we don’t finish this mission, then I’ll never, ever be able to go back to my home. Now, we’ve finished all the past missions, but are we sure we can do this one?",
  "We made it safely home with the Taumoeba! Thank you for helping me get home and explore space!",
] as const

export const journeyMissions: JourneyMission[] = [
  {
    id: "astrophage",
    order: 1,
    code: "01",
    title: "Astrophage Collection",
    description:
      "Enter the drifting astrophage bloom and draw a viable sample stream into containment.",
    progress: 0.205,
    camera: "close",
    panelSide: "right",
  },
  {
    id: "rendezvous",
    order: 2,
    code: "02",
    title: "Meeting of Rocky and Ryland",
    description:
      "Match velocity with the Hail Mary, align both ships, and complete the navigation handoff.",
    progress: 0.39,
    camera: "flyby",
    panelSide: "left",
  },
  {
    id: "orbit-tau-ceti",
    order: 3,
    code: "03",
    title: "Adrian Orbit",
    description:
      "Reach Adrian and establish a stable observation orbit around the star.",
    progress: 0.575,
    camera: "orbit",
    panelSide: "right",
  },
  {
    id: "trench-run",
    order: 4,
    code: "04",
    title: "Zigzag Galaxy Run",
    description:
      "Thread the comet corridor at speed, banking through the only stable line home.",
    progress: 0.765,
    camera: "chase",
    panelSide: "left",
  },
  {
    id: "classroom",
    order: 5,
    code: "05",
    title: "Erid docking",
    description:
      "Return to Erid, establish a stable observation orbit, and complete the final handoff.",
    progress: 0.965,
    camera: "planetOrbit",
    panelSide: "right",
  },
]
