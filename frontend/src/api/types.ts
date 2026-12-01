// What the game server's API sends (the M0 contract). Dates are ISO 8601 strings.

/** GET /api/health: which build the server runs, and where it keeps its saves. */
export interface Health {
  ok: boolean
  version: string // MAJOR.MINOR ("0.12"), or "unknown"
  commit: string // short hash, or "unknown"
  default_saves: boolean // true when saves go in the repo's saves/ folder (the user's own careers)
  world_built: boolean
  in_use: boolean
}

export type MilestoneStatus = 'done' | 'current' | 'planned'

/** One step of the build plan, as the start page's roadmap shows it. */
export interface Milestone {
  id: string // "M0" … "M9"
  title: string
  summary: string
  status: MilestoneStatus
}

/** GET /api/game: the game itself (data/config/game.yaml). */
export interface GameInfo {
  name: string
  first_season: number
  career_start: string // a date: "2026-07-01"
  ratings_source: string
  roadmap: Milestone[]
}

/** GET /api/world: the base world every new career copies. */
export interface WorldInfo {
  built: boolean
  file: string // "base-2026.sqlite"
  season: number
}

/** What a save says about its career. Careers arrive in M3; until then it may hold anything. */
export type SaveMeta = Record<string, unknown>

export interface SaveSlot {
  slot: number // 1–3
  has_save: boolean
  has_autosave: boolean
  saved_at: string | null // an instant
  meta: SaveMeta
}

/** GET /api/saves */
export interface SaveSlots {
  slots: SaveSlot[]
}

/** GET /api/career: the career being played (a 409 when there is none). */
export interface Career {
  slot: number
  meta: SaveMeta
}

/** What the server answers when it has done what was asked. */
export interface Ok {
  ok: true
}
