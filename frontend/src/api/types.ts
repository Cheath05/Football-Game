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

/** GET /api/world: the base world every new career copies. What it holds is null until it is
 * built (or while it can't be read). */
export interface WorldInfo {
  built: boolean
  file: string // "base-2026.sqlite"
  season: number
  source: string | null // where its ratings came from, in the build's own words ("ea")
  iteration: string | null // which of the source's rosters ("1-base": EA's launch ratings)
  teams_fbs: number | null
  teams_fcs: number | null
  players: number | null // on the teams' rosters
  built_at: string | null // an instant
}

// The world as the pages browse it (M1): the loaded career's, or with none the base world.

/** A team's ratings, 0–99: the best lineup's average overall, by unit, and mixed. */
export interface TeamRating {
  overall: number
  offense: number
  defense: number
  special: number
}

export type Level = 'FBS' | 'FCS'
export type Tier = 'P4' | 'G6' | 'IND' | 'FCS'

/** A team in a conference's list. FBS teams have a rating from their roster (null while it is
 * empty); FCS teams have no stored roster, just a strength rating on the same scale. */
export interface TeamSummary {
  key: string // "ohio-state"
  school: string // "Ohio State"
  short_name: string // "Ohio St."
  nickname: string // "Buckeyes"
  abbr: string // "OSU"
  colors: [string, string] // primary, secondary ("#bb0000")
  rating: TeamRating | null
  fcs_rating: number | null
  players: number
}

export interface Conference {
  key: string
  name: string // "Big Ten Conference"
  short_name: string // "Big Ten"
  level: Level
  tier: Tier
  teams: TeamSummary[] // strongest first
}

/** GET /api/conferences: this season's conferences, Power Four first, then the Group of Six, the
 * FBS independents and FCS. */
export interface Conferences {
  season: number
  conferences: Conference[]
}

/** A player as a roster lists him. */
export interface RosterPlayer {
  id: number
  first_name: string
  last_name: string
  position: string // ours (lib/positions.ts)
  ea_position: string | null // EA's own, side-specific ("LT")
  jersey: number | null
  class_year: number // year in the program, 1 = first season
  class_label: string // Fr, So, Jr, Sr or 5th
  redshirted: boolean // had a redshirt year before the 5-in-5 rule
  overall: number
  height_in: number
  weight_lb: number
  home_town: string | null
  home_state: string | null
  source: 'ea' | 'generated' | string
}

/** GET /api/teams/{key} */
export interface TeamDetail {
  key: string
  school: string
  short_name: string
  nickname: string
  abbr: string
  level: Level
  conference: { key: string; short_name: string; name: string } | null
  city: string
  state: string
  stadium: string | null
  capacity: number | null
  colors: [string, string]
  prestige: number // 1–100
  rating: TeamRating | null
  fcs_rating: number | null
  roster: RosterPlayer[] // by position, then best first; empty for FCS teams
  position_counts: Record<string, number> // every position, in order
}

export interface Attribute {
  key: string // "throw_power"
  abbr: string // "THP"
  label: string // "Throw power"
  value: number // 0–99
}

export interface AttributeGroup {
  group: string // "passing"
  label: string // "Passing"
  items: Attribute[]
}

/** GET /api/players/{id}. His potential and development trait stay hidden (scouting, later). */
export interface PlayerDetail {
  id: number
  first_name: string
  last_name: string
  position: string
  position_label: string // "Quarterback"
  ea_position: string | null
  jersey: number | null
  team: { key: string; school: string; abbr: string; colors: [string, string] } | null
  class_year: number
  class_label: string
  redshirted: boolean
  enrolled_season: number
  last_season: number // his last season of eligibility
  seasons_left: number // counting this one
  height_in: number
  weight_lb: number
  home_town: string | null
  home_state: string | null
  overall: number
  source: 'ea' | 'generated' | string
  attributes: AttributeGroup[] // empty when he has no ratings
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
