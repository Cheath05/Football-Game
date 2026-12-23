import type { DefenseIntent, DefensePicture, OffenseIntent } from './liveDiagrams'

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

/** GET /api/game: the game itself (data/config/game.yaml). */
export interface GameInfo {
  name: string
  first_season: number
  career_start: string // a date: "2026-07-01"
  ratings_source: string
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

export type Level = 'FBS' | 'FCS' | 'NFL'
export type Tier = 'P4' | 'G6' | 'IND' | 'FCS' | 'NFL'
/** Which league: college football, or the NFL (docs/NFL.md). */
export type League = 'ncaa' | 'nfl'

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
  prestige?: number // 1–100, when the server sends it (a new career's school list shows it)
  aliases?: string[] // what fans call it ("osu", "bama"): the team search finds it by these too
  division?: string | null // an NFL team's ("AFC East")
}

export interface Conference {
  key: string
  name: string // "Big Ten Conference"
  short_name: string // "Big Ten"
  level: Level
  tier: Tier
  teams: TeamSummary[] // strongest first
  aliases?: string[] // "b1g", "mwc": the conference pickers find it by these too
}

/** GET /api/conferences: this season's conferences, Power Four first, then the Group of Six, the
 * FBS independents and FCS; with ?league=nfl the AFC and NFC, their teams by division. */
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
  seasons_left?: number // of eligibility, counting this one (5-in-5)
  redshirted: boolean // had a redshirt year before the 5-in-5 rule
  overall: number
  height_in: number
  weight_lb: number
  home_town: string | null
  home_state: string | null
  source: 'ea' | 'generated' | string
  // In a career (M6; null in the base world):
  morale?: number | null // 0-100
  injury?: string | null
  injury_weeks?: number // games still to miss
  season_ending?: boolean
  scheme_fit?: number | null // 0-100 in his team's playbook
  potential?: Potential | null // the staff's view, in a career
  overall_start?: number | null // his overall as the season began (a career's)
  draft_watch?: DraftWatchStatus | null // the user's own players who may leave early
  // A pro's (absent for college players); class_label is "Pro":
  age?: number | null // on July 1 of the season (in a career, on its date)
  years_pro?: number | null // NFL seasons before this one (0: a rookie)
  college?: string | null // where he played in college
  contract?: { average: number; end: number; hit: number; kind: string } | null // dollars (docs/NFL.md, N3)
  slot?: 'active' | 'practice' | 'reserve' // the active roster, the practice squad, injured reserve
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
  league?: League // ncaa, or nfl
  division?: string | null // an NFL team's ("AFC East")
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
  // In a career (M6; null in the base world):
  morale?: number | null
  injury?: string | null
  injury_weeks?: number
  season_ending?: boolean
  scheme_fit?: SchemeFitBrief | null
  potential?: Potential | null // the staff's view, in a career
  overall_start?: number | null // his overall as the season began (a career's)
  seasons?: PlayerSeason[] // oldest first: a line per season and school
  career_stats?: PlayerCareerStats | null // every season's totals; null: no stats yet
  nfl_seasons?: PlayerSeason[] // a pro's NFL regular seasons, oldest first
  nfl_career?: PlayerCareerStats | null
  nfl_honours?: string[] // newest first
  draft_watch?: DraftWatch | null // the user's own players who may leave early for the draft
  stay?: StayPitch | null // asking him to stay: the user's likely leavers
  // A pro's (absent or null for college players):
  league?: League
  free_agent?: boolean // an NFL free agent (no team)
  birth_date?: string | null // "1995-09-17"
  age?: number | null
  years_pro?: number | null
  college?: string | null // as EA names it
  college_team?: { key: string; school: string; abbr: string; colors: [string, string] } | null // that school, when it is one of the world's teams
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

// Exhibition games (M2): any two teams, played on the spot. The report is the engine's GameReport
// JSON (docs/ENGINE.md, version 1), exactly as the engine makes it.

/** POST /api/exhibition. A playbook left out is the team's own; with no seed the server picks one. */
export interface ExhibitionRequest {
  home: string // a team's key
  away: string
  neutral?: boolean
  seed?: number
  home_offense?: string // playbook keys (GET /api/playbooks)
  home_defense?: string
  away_offense?: string
  away_defense?: string
}

export interface Playbook {
  key: string
  name: string
  summary: string
}

/** GET /api/playbooks */
export interface PlaybookCatalog {
  offense: Playbook[]
  defense: Playbook[]
}

export type Side = 'home' | 'away'

export interface GameReport {
  version: 1
  key: string // "exh-2026-michigan@ohio-state"
  seed: number
  season: number
  neutral: boolean
  home: TeamLine
  away: TeamLine
  overtimes: number // 0 when it ended in regulation
  winner: Side | null // no ties in college football; null: a tied NFL game
  watchable?: boolean // it can be watched again
  watch_note?: string | null // an NFL game that can't be: why
  league?: 'nfl' // an NFL game (GET /api/nfl/games/{id}): no playbooks, no plays
  team_stats: Record<Side, TeamStats>
  players: Record<Side, PlayerLines>
  scoring: ScoringPlay[]
  drives: Drive[]
  plays: Play[]
  injuries: Injury[]
}

export interface TeamLine {
  key: string
  school: string
  nickname: string
  abbr: string
  color_primary: string
  color_secondary: string
  level: Level
  score: number
  periods: number[] // Q1..Q4, then one entry per overtime
  offense: string // playbook keys
  defense: string
  rank?: number | null // a career's game: its AP rank going into the game's week
}

export interface TeamStats {
  first_downs: number
  first_downs_rush: number
  first_downs_pass: number
  first_downs_penalty: number
  plays: number
  total_yards: number
  yards_per_play: number
  rush_att: number
  rush_yds: number
  rush_td: number
  pass_comp: number
  pass_att: number
  pass_yds: number
  pass_td: number
  pass_int: number
  sacked: number
  sacked_yds: number
  third_conv: number
  third_att: number
  fourth_conv: number
  fourth_att: number
  red_zone_att: number
  red_zone_td: number
  penalties: number
  penalty_yds: number
  fumbles: number
  fumbles_lost: number
  turnovers: number
  punts: number
  punt_yds: number
  kick_returns: number
  kick_return_yds: number
  punt_returns: number
  punt_return_yds: number
  fg_made: number
  fg_att: number
  xp_made: number
  xp_att: number
  two_made: number
  two_att: number
  possession_seconds: number
}

/** A player in a game's report. FCS players have negative ids: they're generated for the game and
 * have no page. */
export interface PlayerRef {
  id: number
  name: string
  pos: string
  jersey: number | null
}

export type PassingLine = PlayerRef & { comp: number; att: number; yds: number; td: number; int: number; sacked: number; long: number; rating: number }
export type RushingLine = PlayerRef & { car: number; yds: number; td: number; long: number; fum_lost: number }
export type ReceivingLine = PlayerRef & { rec: number; tgt: number; yds: number; td: number; long: number }
export type DefenseLine = PlayerRef & { tkl: number; solo: number; ast: number; tfl: number; sacks: number; int: number; pd: number; ff: number; fr: number; td: number }
export type KickingLine = PlayerRef & { fgm: number; fga: number; long: number; xpm: number; xpa: number; pts: number }
export type PuntingLine = PlayerRef & { punts: number; yds: number; long: number; in20: number; tb: number }
export type ReturnLine = PlayerRef & { kr: number; kr_yds: number; pr: number; pr_yds: number; long: number; td: number }

export interface PlayerLines {
  passing: PassingLine[]
  rushing: RushingLine[]
  receiving: ReceivingLine[]
  defense: DefenseLine[]
  kicking: KickingLine[]
  punting: PuntingLine[]
  returns: ReturnLine[]
}

export interface ScoringPlay {
  period: number // 1-4, then 5 = OT1, 6 = OT2, ...
  clock: string | null // "4:12"; null in overtime
  team: Side
  kind: 'TD' | 'FG' | 'SAFETY' | 'DEF_2PT'
  text: string // "Jalen Smith 12 yd pass to Kyle Doe (Mike Lee kick)"
  home: number // the score after it, try included
  away: number
}

export type DriveResult = 'TD' | 'FG' | 'MISSED_FG' | 'PUNT' | 'DOWNS' | 'INT' | 'FUMBLE' | 'SAFETY' | 'HALF' | 'GAME' | 'BLOCKED_KICK'

export interface Drive {
  n: number
  team: Side
  period: number
  start_clock: string | null
  start: string // "OSU 25"
  plays: number
  yards: number
  seconds: number
  result: DriveResult
  points: number
}

export type PlayKind =
  | 'run'
  | 'pass'
  | 'sack'
  | 'scramble'
  | 'kneel'
  | 'spike'
  | 'punt'
  | 'kickoff'
  | 'onside'
  | 'fg'
  | 'xp'
  | 'two_point'
  | 'penalty'
  | 'timeout'
  | 'period_end'

export interface PlayCall {
  formation: string
  play: string
  front: string
  coverage: string
  blitz: string
}

export interface Play {
  n: number
  drive: number | null
  period: number
  clock: string | null
  offense: Side
  down: number | null // null on kicks and tries
  distance: number | null
  ball_on: string // "MICH 34"
  yardline: number // 0-100 from the offense's own goal line
  kind: PlayKind
  text: string // "Jalen Smith pass complete to Kyle Doe for 12 yds to the MICH 46 (Tyler Brown)"
  yards: number
  home: number // the score after the play
  away: number
  tags: string[] // td, turnover, first_down, big, sack, fg, punt, penalty, fourth_down, two_point, safety, blocked, missed, injury
  call: PlayCall | null
  ids: number[] // player ids involved, main actor first
}

export interface Injury {
  player: PlayerRef
  team: Side
  period: number
  clock: string | null
  kind: string
  weeks: number // weeks out; 0 = back next game
}

// Careers and seasons (M3): docs/SEASON.md. Every route needs a loaded career (else a 409).

export type CareerMode = 'classic' | 'coach'
export type CareerPhase = 'preseason' | 'regular' | 'postseason' | 'offseason'
export type CfpFormat = 'auto' | '12' | '24'

/** The career's state: the save's `career` meta row. */
export interface CareerMeta {
  mode: CareerMode
  league?: League // where he coaches (a save from before the NFL careers says nothing: college)
  team: string // team key: "ohio-state"
  school: string
  abbr: string
  coach: string // "Pat Smith"
  season: number // 2026
  game_date: string // ISO date: the career's today
  phase: CareerPhase
  week: number | null // the next week to be played (0-based like the calendar); null outside the season
  record: string // the user's team: "7-2 (4-2)"
  seed: number
  settings: CareerSettings
}

/** GET and PUT /api/settings */
export interface CareerSettings {
  cfp_format: CfpFormat
}

/** POST /api/career/new. Classic names the team; a coach career names one of the openings. */
export interface NewCareerRequest {
  slot: number // 1-3
  mode: CareerMode
  league?: League // 'nfl': head coach and general manager of a club
  assistant?: boolean // in the NFL: the assistant GM runs the front office
  team: string | null
  coach: string
  opening?: string
}

/** GET /api/career/nfl-clubs: the clubs an NFL career can start with. */
export interface StartClub {
  team: TeamBrief
  division: string
  rank: number // its roster's place in the league by rating
  cap_room: number | null // US dollars
  last_season: string | null // "14-3"
  expected_wins: number // the owner's
  opening: boolean // one of coach mode's jobs
}
export interface StartClubsOut {
  season: number
  last_season: number
  divisions: { name: string; clubs: StartClub[] }[]
}

export interface TeamBrief {
  key: string
  school: string
  abbr: string
  nickname: string
  color_primary: string
  color_secondary: string
  level: Level
  conference: string
  overall: number | null
  prestige: number
}

/** GET /api/career/openings: coach mode's jobs, about five low-prestige FBS programs. */
export interface Openings {
  openings: TeamBrief[]
}

/** A team with its AP rank (null: unranked) and record ("7-2"). */
export interface RankedTeam extends TeamBrief {
  rank: number | null
  record: string
}

export type GameTeam = RankedTeam & { score: number | null }

/** A game in a list: a schedule, a scoreboard, the dashboard. */
export interface GameLine {
  league?: League // whose game: the two leagues' ids overlap
  game_id: number
  season: number
  week: number
  date: string // ISO date
  kind: string // regular (M5: title, bowl, cfp, fcs_playoff)
  name: string | null // a rivalry's or a bowl's name
  neutral: boolean
  conference_game: boolean
  division_game?: boolean // an NFL game's
  status: 'scheduled' | 'final'
  home: GameTeam
  away: GameTeam
  overtimes: number
}

export type AdvanceTo = 'week' | 'next_event' | 'user_game' | 'regular_season_end' | 'postseason_end' | 'season_end' | 'next_season'

/** POST /api/career/advance: what was played, the user's results, and what happened. */
export interface AdvanceOut {
  date: string
  phase: string
  week: number | null
  weeks_played: number[]
  user_games: GameLine[]
  headlines: string[] // newest last
  game_day?: GameLine | null // stopped on the user's game day: his game, still to play
  season_over?: number | null // a season that ended on the way: GET /api/season-summary
}

export interface NewsItem {
  date: string
  kind: string
  section: NewsSection // Home's section: your team, your conference, recruiting, the rest
  headline: string
  body: string
  favorite?: boolean // NFL news about the user's favourite team
}

export interface StandingsRow {
  team: RankedTeam
  conf_w: number
  conf_l: number
  w: number
  l: number
  t?: number // ties (the NFL's)
  pf: number
  pa: number
  streak: string // "W3"
  division?: string | null // Sun Belt and SWAC: rows run division by division (M5)
}

export interface StandingsTable {
  conference: string // key
  name: string
  ordered_by?: 'conference' | 'overall' // overall before the conference's first game
  rows: StandingsRow[]
}

/** GET /api/standings */
export interface StandingsOut {
  season: number
  tables: StandingsTable[]
}

/** GET /api/dashboard */
export interface DashboardOut {
  career: CareerMeta
  team: RankedTeam & { conference_record: string; ranks: { ap: number | null; coaches: number | null; cfp: number | null } }
  next_game: GameLine | null
  last_game: GameLine | null
  top25: RankedTeam[] // the latest AP poll, all 25
  standings: StandingsTable // the user's conference
  news: NewsItem[] // newest first, up to 8 a section
  game_day?: boolean // Continue stopped on the user's game day, his game still to play: Watch or Sim
}

/** GET /api/schedule: a team's season. Bye weeks have no line. */
export interface ScheduleOut {
  team: RankedTeam
  season: number
  games: GameLine[]
}

export interface ScoreboardWeek {
  week: number
  label: string // "Week 5"
  date: string
  played: boolean
}

/** GET /api/scoreboard: a week's games, FBS first, top-25 matchups first. */
export interface ScoreboardOut {
  season: number
  week: number
  weeks: ScoreboardWeek[]
  games: GameLine[]
}

export type PollKind = 'ap' | 'coaches' | 'cfp'

export interface RankingRow {
  rank: number
  team: RankedTeam
  points: number | null
  first_place: number | null
  previous: number | null // last week's rank; null: unranked then
}

/** GET /api/rankings */
export interface RankingsOut {
  season: number
  week: number
  poll: PollKind
  weeks: number[] // the weeks this poll has
  week_labels?: Record<string, string> // "Preseason", "Week 5", "Final" (M5)
  rows: RankingRow[]
  others: { team: TeamBrief; points: number }[] // others receiving votes
}

// Watching a game live (M4): docs/LIVE.md. A WebSocket at /api/live/{live_id}/ws, JSON messages.

/** POST /api/live: the user's next career game, an exhibition (coaching a side, or just watching), or
 * a stored game again. */
export type LiveStartRequest =
  | { game_id: number; league?: 'nfl' } // an NFL game's id: one of the coming game day's
  | { exhibition: ExhibitionRequest; user_side: Side | null }
  | { replay: number; league?: 'nfl' }

export interface LiveStartOut {
  live_id: string
}

export type LiveMode = 'full' | 'highlights' | 'scores'
export type Caller = 'ai' | 'user'
export type LiveNeed = 'offense' | 'defense' | 'fourth' | 'try' | 'kickoff'

/** A team as the live game names it: ENGINE.md's TeamLine without the score and periods. */
export type LiveTeam = Omit<TeamLine, 'score' | 'periods'>

/** Where the game stands. */
export interface LiveState {
  period: number
  clock: string | null // null in overtime
  home: number
  away: number
  offense: Side
  down: number | null
  distance: number | null
  ball_on: string
  yardline: number // 0-100 from the offense's own goal line
  timeouts: { home: number; away: number }
  snap: number
  seconds?: number | null // the game clock in seconds (null in overtime)
  play_clock?: number | null // the play clock for the coming down: 40, or 25 when the clock waits for the snap
  clock_mode?: 'running' | 'ready' | 'stopped' | null // how the game clock starts before it
  next_used?: number | null // when the AI offense would snap (seconds of the play clock)
  stop_at?: number | null // where a running clock stops before that: the two-minute warning (seconds)
  phase?: 'kickoff' | 'down' | 'try' | 'end' // what the coming snap is
  overtime?: LiveOvertime | null // the NFL's overtime (null: any other time)
}

/** The NFL's overtime: who has had the ball, what that means now ("Next score wins"), and the
 * timeouts a team gets in it. */
export interface LiveOvertime {
  had: Record<Side, boolean>
  note: string
  timeouts: number
}

export interface LivePlayer {
  name: string
  pos: string
  jersey: number | null
  side: Side
}

/** An offensive call: keys, with names for the sheet. */
export interface OffenseCall {
  play: string
  formation: string
  play_name: string
  formation_name: string
  tag: 'RUN' | 'RPO' | 'PASS' | 'PA' | 'SCREEN' | 'SHOT'
}

/** A defensive call: keys, with names for the sheet. */
export interface DefenseCall {
  front: string
  coverage: string
  blitz: string
  front_name: string
  coverage_name: string
  blitz_name: string
  picture?: DefensePicture // drawn against the coming formation (docs/LIVE.md, "Play diagrams")
}

export interface NamedKey {
  key: string
  name: string
}

/** A play of the team's playbook, as the call sheet lists it (LIVE.md, Clarifications). */
export interface PlaybookEntry {
  key: string
  name: string
  formation: string
  formation_name: string
  tags: string[] // RUN, PASS, RPO, PA, SCREEN, SHOT
}

/** `decision`: the engine's Game.next_decision() and what the user owes for the coming snap: the
 * suggestions, and when the user calls, the whole playbook and the defense's menus. */
export interface LiveDecision {
  snap: number
  kind: 'play' | 'fourth' | 'try' | 'kickoff' | 'none'
  team: Side // the offense for the coming snap
  period: number
  clock: string | null
  down?: number | null
  distance?: number | null
  yardline?: number
  ball_on?: string
  suggested?: { choice: string } // fourth, try, kickoff
  options?: string[] // fourth: go, punt, fg; try: kick, two; kickoff: deep, onside
  offense?: { suggested: OffenseCall; top: OffenseCall[]; playbook?: PlaybookEntry[]; intents?: Partial<Record<OffenseIntent, OffenseCall>> }
  defense?: {
    suggested: DefenseCall
    top: DefenseCall[]
    options?: { fronts: NamedKey[]; coverages: NamedKey[]; blitzes: NamedKey[] }
    intents?: Partial<Record<DefenseIntent, DefenseCall>>
  }
  need: LiveNeed[]
  play_clock?: LiveClock | null // the play clock before this snap (docs/LIVE.md, "Clocks")
}

/** The play clock before a down: its length, whether the game clock runs with it, the earliest the
 * offense can snap and when the AI would (seconds of the play clock). */
export interface LiveClock {
  play_clock: number
  mode: 'running' | 'ready' | 'stopped'
  ready_delay: number
  min_used: number
  used: number
  seconds: number
}

/** The choreographer's picture of a snap (LIVE.md, Anim): 10 Hz frames in the snap's offense frame. */
export interface Anim {
  hz: 10
  ids: number[] // 22 player ids, offense first
  roles: string[]
  pre: number[] // x0, y0 … x21, y21 at the snap
  frames: number[][] // [t, bx, by, bh, carrier, x0, y0, … x21, y21]
  events: AnimEventData[]
  down?: [number, number, number][] // [who, from, to]: on the ground
  blocks?: [number, number, number, number][] // [blocker, defender, from, to]: locked up
  kick?: KickFlight // kicks only
}

/** A moment of a snap (LIVE.md, Choreography). Hits (`tackle`, `broken_tackle`, `sack`, `big_hit`,
 * `qb_hit`) carry `on` (the man hit), `dir` (the hitter's heading, field x, y) and `force` (0-1). */
export interface AnimEventData {
  t: number
  kind: string
  text?: string
  who?: number // the player it's about (0-21)
  on?: number
  dir?: [number, number]
  force?: number
}

/** A kick's flight and the kicker's moves (LIVE.md, Choreography): snap seconds, and where the ball
 * is at contact and when it comes down. */
export interface KickFlight {
  kind: 'kickoff' | 'onside' | 'punt' | 'fg' | 'xp'
  snap?: number
  caught?: number
  hold?: number
  drop?: number
  plant: number
  contact: number
  land: number
  blocked?: number
  from: [number, number, number]
  to: [number, number, number]
  apex: [number, number]
  gravity: number
}

/** A game's report as the live game ends it: with the user's logged commands, for watching again. */
export type LiveReport = GameReport & { commands?: unknown[] }

export interface LiveCallers {
  offense: Caller
  defense: Caller
}

export type LiveServerMessage =
  | {
      type: 'init'
      live_id: string
      key: string
      league?: 'ncaa' | 'nfl'
      home: LiveTeam
      away: LiveTeam
      user_side: Side | null
      callers: LiveCallers
      ask: { fourth: boolean; try: boolean }
      mode: LiveMode
      roster: Record<string, LivePlayer>
      state: LiveState
      gameplan?: Record<PlanKey, number> | null // the user's plan as it stands (null: just watching)
    }
  | ({ type: 'state' } & LiveState)
  | ({ type: 'decision' } & LiveDecision)
  | { type: 'play'; snap: number; play: Play; anim: Anim | null; highlight: boolean; state: LiveState; tempo?: 'huddle' | 'no_huddle'; used?: number | null }
  | ({ type: 'drive' } & Drive)
  | { type: 'end'; report: LiveReport; game_id: number | null }
  | { type: 'error'; message: string }
  | { type: 'done' } // the end of the answer to a `next`
  | ({ type: 'gameplan' } & Record<PlanKey, number>) // the user's plan now, after a `gameplan`

export type LiveClientMessage =
  | { type: 'next' }
  | { type: 'call'; offense?: { play: string; formation: string }; defense?: { front: string; coverage: string; blitz: string }; elapsed?: number; delay?: boolean }
  | { type: 'choice'; kind: 'fourth' | 'try' | 'kickoff'; choice: string }
  | { type: 'timeout'; side: Side; elapsed?: number }
  | ({ type: 'caller' } & LiveCallers)
  | { type: 'ask'; fourth: boolean; try: boolean }
  | { type: 'mode'; mode: LiveMode }
  | { type: 'finish' }
  | ({ type: 'gameplan' } & Partial<GamePlan>) // from the next snap; null: the playbook's own

// The postseason, history and the rollover (M5): docs/SEASON.md, "M5".

export interface BracketTeam extends TeamBrief {
  seed: number | null
}

export interface BracketGame {
  key: string // "quarterfinals-2"
  round: string
  date: string
  name: string // the round's name, or the bowl's ("Vrbo Fiesta Bowl")
  site: string | null // null on campus (the better seed hosts)
  teams: (BracketTeam | null)[] // two: the better slot first; null while unknown
  winner: string | null // the winner's key
  game: GameLine | null // once both teams are known
}

export interface BracketRound {
  key: string
  name: string
  games: BracketGame[]
}

export interface CfpOut {
  format: string // "twelve-team" | "twenty-four-team"
  teams: number
  field: { seed: number; team: RankedTeam; bid: string; bye: boolean; rank: number | null; champion_of?: string | null }[]
  rounds: BracketRound[]
  champion: string | null
}

export interface FcsOut {
  field: { slot: number; seed: number | null; team: TeamBrief; bid: 'automatic' | 'at-large' }[]
  rounds: BracketRound[]
  champion: string | null
}

/** GET /api/postseason */
export interface PostseasonOut {
  season: number
  title_games: GameLine[]
  cfp: CfpOut | null // from selection day
  bowls: GameLine[] // by date; the Celebration Bowl is apart
  fcs: FcsOut | null // from the FCS selection
  celebration_bowl: GameLine | null
  champions: {
    national: TeamBrief | null
    fcs: TeamBrief | null
    conferences: { conference: string; name: string; team: TeamBrief }[]
  }
}

/** A team's finished season. */
export interface TeamSeason {
  season: number
  conference: string | null // its short name that season
  conference_name?: string | null // its full name
  title_game?: TitleGame | null // its conference title game, once played
  w: number
  l: number
  conf_w: number
  conf_l: number
  ap_rank: number | null
  cfp_rank: number | null
  conference_champion: boolean
  bowl: string | null
  bowl_result: 'W' | 'L' | null
  cfp_seed: number | null
  cfp_result: string | null // "champion" or the round it went out in
}

/** GET /api/history */
export interface HistoryOut {
  champions: { season: number; national: TeamBrief | null; fcs: TeamBrief | null; conferences?: ConferenceChampion[] }[] // newest first
  team: TeamBrief // the user's
  seasons: TeamSeason[] // the user's finished seasons, newest first
  summary?: ProgramSummary // the user's program over them
}

/** GET /api/teams/{key}/seasons */
export interface TeamSeasonsOut {
  team: RankedTeam
  seasons: TeamSeason[] // finished seasons, newest first
}

// --- Management (M6): docs/SEASON.md "M6" -----------------------------------------------------

/** A player's fit in his team's playbook (GET /api/players/{id}). */
export interface SchemeFitBrief {
  playbook: string // his team's, on his side of the ball
  fit: number | null // 0-100; null: the playbook doesn't lean on his position
  best: string | null // the playbook he'd fit best
  best_fit: number | null
}

export interface DepthPlayer {
  id: number
  first_name: string
  last_name: string
  position: string // his own
  jersey: number | null
  overall: number
  depth: number // where the user listed him, 1 = first
  slot: string | null // the starting slot he plays ("X", "MIKE"); null: a backup, or hurt
  out_of_position: boolean
  injury: string | null
  injury_weeks: number
  season_ending: boolean
  class_year?: number // year in the program, 1 = first season
  class_label?: string // Fr, So, Jr, Sr or 5th
  seasons_left?: number // of eligibility, counting this one (5-in-5)
  years_pro?: number | null // a pro's NFL seasons before this one
  potential?: Potential | null // the staff's estimate
  overall_start?: number | null // his overall as the season began
}

export interface DepthPosition {
  position: string // an engine position, or KR / PR
  slots: string[] // its starters' slots, in order
  size: number // how many the chart holds
  players: DepthPlayer[] // as they will play: the healthy in order, then the injured
}

/** GET/PUT /api/depth-chart, POST /api/depth-chart/auto */
export interface DepthChartOut {
  stored: boolean
  positions: DepthPosition[]
  flags: { position: string; player: number; plays: string }[] // PUT only: out of position (plays: his own position)
}

export const PLAN_KEYS = ['run_pass', 'tempo', 'deep_shots', 'fourth_down', 'two_point', 'blitz_rate', 'shell', 'man_zone', 'press'] as const
export type PlanKey = (typeof PLAN_KEYS)[number]
/** The game plan's sliders, 0-100; null: the playbook's default. */
export type GamePlan = Record<PlanKey, number | null>

export interface PlaybookBrief {
  key: string
  name: string
  summary: string
}

/** GET/PUT /api/scheme */
export interface SchemeOut {
  offense: string
  defense: string
  plan: GamePlan
  defaults?: Partial<GamePlan> // the playbooks' own slider values, when the server gives them
  fit: { offense: Record<string, number>; defense: Record<string, number> } // roster fit (z-score sums)
  coordinators: { offense: { name: string; prefers: string | null } | null; defense: { name: string; prefers: string | null } | null }
  catalog: { offense: PlaybookBrief[]; defense: PlaybookBrief[] }
}

export interface SchemeIn {
  offense?: string
  defense?: string
  plan?: Partial<GamePlan> // only the sliders sent change; null resets one
}

export interface Coach {
  id: number
  first_name: string
  last_name: string
  role: string // HC OC DC STC QB RB WR TE OL DL LB DB RC SC
  role_name: string
  is_user: boolean
  team: string | null
  play_calling: number
  development: number
  recruiting: number
  discipline: number
  skill: 'play_calling' | 'development' | 'recruiting' | 'discipline' | string // the rating his role is about
  offense: string | null // favourite playbooks
  defense: string | null
  age: number
  salary: number // US cents a year
  contract_years: number
}

/** GET /api/staff, POST /api/staff/hire, POST /api/staff/fire */
export interface StaffOut {
  budget: number // cents a year, for the assistants
  payroll: number
  room: number
  coaches: { role: string; role_name: string; coach: Coach | null }[] // null: an opening
}

/** GET /api/staff/candidates?role= */
export interface CandidatesOut {
  role: string
  candidates: Coach[] // free agents, best first
}

export interface PracticeOption {
  key: string
  name: string
  oc: number // play-calling points for the game
  dc: number
  st: number
  development: number // young players' development, × normal
  injury: number // practice-injury risk, × normal
  recovery: number // how long injuries last, × normal
}

/** GET/PUT /api/practice */
export interface PracticeOut {
  focus: string
  options: PracticeOption[]
}

// --- Recruiting (M7): docs/SEASON.md "M7". Every route is under /api/recruiting. ----------------

export type RecruitStatus = 'open' | 'committed' | 'signed' | 'enrolled' | 'gone'

export interface ProspectBrief {
  id: number
  key: string
  name: string
  position: string
  stars: number // 0: unrated
  rating: number | null // 247-style composite (0.8-1.0)
  national_rank: number
  position_rank: number
  state_rank: number
  home_town: string
  home_state: string
  height_in: number
  weight_lb: number
  status: RecruitStatus
  team: TeamBrief | null // committed or signed to
  matters: string[] // what matters most to him, in order (factor keys)
}

/** What the user's staff has made of a prospect: ranges that narrow as he is scouted. */
export interface Scouted {
  knowledge: number // 0-1
  overall: [number, number]
  potential: [number, number]
  dev_trait: string | null // once well scouted
}

/** The user's contact with a prospect this week. */
export interface RecruitPlan {
  calls: number
  texts: number
  coach_visit: boolean
}

export interface SchoolInterest {
  team: TeamBrief
  interest: number
  offered: boolean
}

export type RecruitingPeriod = 'open' | 'early-signing' | 'early-signed' | 'closed'

/** GET /api/recruiting */
export interface RecruitingOut {
  class_year: number
  date: string
  next_step: string | null
  early_signing: { start: string; end: string }
  signing_day: string
  period: RecruitingPeriod
  auto: boolean
  hours: { budget: number; planned: number }
  contact: { call_hours: number; text_hours: number; visit_hours: number; max_calls: number; max_texts: number }
  scouting: { left: number; cost: number }
  rules: RecruitingRules
  offers: { open: number; max: number }
  board: { count: number; max: number }
  class: { commits: number; signed: number; cap: number; rank: number | null; points: number }
  needs: Record<string, number> // high-school places still wanted, by position (the roster plan's)
  portal_needs: Record<string, number> // starting places the roster plan fills from the portal
  home_games: { game_id: number; date: string; opponent: TeamBrief }[] // for official visits
}

/** The numbers the recruiting help quotes (recruiting.yaml). */
export interface RecruitingRules {
  hours_base: number // a week, before the staff
  staff: number // the staff's multiplier on hours and effect
  call_points: number
  text_points: number
  visit_points: number
  visits_per_recruit: number
  decay: number // interest lost a week without contact
  offer_boost: number
  offer_weekly: number
  official_boost: number
  official_min_interest: number
  unofficial_boost: number
  unofficial_per_week: number
  big_margin: number
  results: { big_win: number; win: number; loss: number; big_loss: number }
  commit_min: number
  margin: number
  flip_margin: number
  interest_weight: number
  appeal_weight: number
  scouting_contact: number
}

export interface BoardRow {
  prospect: ProspectBrief
  interest: number
  standing: number // 1: the school he's keenest on
  chance: Chance | null
  offered: boolean
  knowledge: number
  scouted: Scouted
  appeal: number
  plan: RecruitPlan
  coach_visits_left: number
  last_points: number
  visit: { kind: string; date: string; status: string } | null
  top_schools: SchoolInterest[]
}

/** GET /api/recruiting/board, and what the board's changes answer. */
export interface BoardOut {
  class_year: number
  rows: BoardRow[]
}

export interface ProspectRow extends ProspectBrief {
  interest: number | null
  on_board: boolean
  offered: boolean
  scouted: Scouted
  chance: Chance | null // null once his recruitment is over
}

/** GET /api/recruiting/prospects */
export interface ProspectsOut {
  class_year: number
  total: number
  rows: ProspectRow[]
}

export interface ProspectFilters {
  position?: string
  stars?: number
  state?: string
  min_interest?: number
  status?: RecruitStatus
  sort?: 'rank' | 'interest'
  realistic?: boolean // his chances a good fit or a reach
}

/** GET /api/recruiting/prospects/{id}, and what an offer or visit answers. */
export interface ProspectOut extends ProspectBrief {
  class_year: number
  scouted: Scouted
  interest: number | null
  on_board: boolean
  offered: boolean // an open offer from the user
  plan: RecruitPlan | null
  appeal: number | null
  factors: Record<string, number> | null // the ten factors (0-1), for the user's program
  fit: number | null // scheme fit, 0-100
  top_schools: SchoolInterest[]
  offers: { team: TeamBrief; status: string; made_on: string }[]
  visits: { team: TeamBrief; kind: string; date: string; status: string }[]
  timeline: { date: string; kind: string; team: TeamBrief | null }[]
  chance: Chance | null // this class only, while he's open or committed
}

/** GET /api/recruiting/class */
export interface ClassOut {
  class_year: number
  team: TeamBrief
  rank: number | null
  points: number
  stars: Record<string, number>
  positions: Record<string, number>
  recruits: ProspectBrief[]
}

/** GET /api/recruiting/rankings */
export interface ClassRankingsOut {
  class_year: number
  rows: { rank: number; team: TeamBrief; commits: number; signed: number; five: number; four: number; three: number; average: number | null; points: number }[]
}

/** GET/PUT /api/recruiting/assistant */
export interface AssistantOut {
  auto: boolean
  suggestions: { prospect: ProspectBrief; need: number; appeal: number; fit: number | null; reasons: string[] }[]
}

// --- The transfer portal and money (M8): docs/SEASON.md "M8". Money is in US cents. ------------

export type PortalState = 'before' | 'open' | 'deciding' | 'closed'
export type PayRole = 'starter' | 'rotation'

export interface PortalWindow {
  season: number
  opens: string
  closes: string
  state: PortalState
  entrants: number
  undecided: number
  rounds: string[] // dates: AI bids and players decide
}

export interface Entrant {
  id: number
  first_name: string
  last_name: string
  position: string
  overall: number
  seasons_left: number
  home_state: string | null
  from: string // team keys
  to: string | null
  reason: string
  status: 'open' | 'committed' | 'signed' | 'unsigned'
  decides: string
  offers: number
  worth: number
  my_offer: { revenue_share: number; nil: number; role: string | null; status: string } | null
}

/** GET /api/portal */
export interface PortalOut {
  window: PortalWindow
  entrants: Entrant[]
}

export interface AtRiskPlayer {
  id: number
  first_name: string
  last_name: string
  position: string
  overall: number
  chance: number
  reason: string
  worth: number
  revenue_share: number
  retention: { revenue_share: number; nil: number; role: string | null } | null
}

/** GET /api/portal/at-risk */
export interface AtRiskOut {
  window: PortalWindow
  players: AtRiskPlayer[]
}

export interface PortalOfferIn {
  player_id: number
  revenue_share: number // next season's
  nil: number // from the collective
  role?: PayRole | null
}

/** GET /api/portal/offers, and what an offer answers. */
export interface PortalOffersOut {
  offers: {
    player_id: number
    first_name: string
    last_name: string
    position: string
    overall: number
    kind: 'transfer' | 'retention'
    revenue_share: number
    nil: number
    role: string | null
    date: string
    status: string
  }[]
  next_season_cap: number
  nil_available: number
}

export interface SharePlayer {
  id: number
  first_name: string
  last_name: string
  position: string
  overall: number
  worth: number
  revenue_share: number
  nil: number
  role: string | null
  source: string | null
  underpaid: boolean
}

/** GET/PUT /api/revenue-share, POST /api/revenue-share/auto */
export interface RevenueShareOut {
  season: number
  cap: number
  total: number
  room: number
  editable: boolean // preseason only
  players: SharePlayer[]
}

export interface Facility {
  kind: string
  name: string
  level: number // 1-10
  upgrading_to: number | null
  ready: string | null
  upgrade_cost: number | null
  months: number
  upkeep: number // a year, at this level
  helps: string[] // what it does for the program, in the game's numbers
  next_level: string[] // what the next level adds
}

/** The numbers the Finances page's explanations quote (money.yaml). */
export interface FinanceRules {
  cap: number
  facilities_weight_top: number // facilities' share of a recruit's choice when they matter most to him
  facilities_weight: number // ...and when they don't
  underpaid: number
  morale_per_week: number
  stars: number
  portal_underpaid: number
  retention_money: number
  retention_role: number
  operations: number
  upkeep_per_level: number
  deficit_cover: number
  cfp_per_round: number
  bowl: number
  ai_upgrade_reserve: number
  nil_regression: number
}

/** GET /api/finances, POST /api/finances/facilities/{kind}/upgrade */
export interface FinancesOut {
  season: number
  budget: number
  expected_wins: number
  goal: string
  nil_collective: number
  nil_spent: number
  revenue: number
  costs: number
  net: number
  budget_left: number
  reserves: number
  by_kind: { kind: string; amount: number }[]
  facilities: Facility[]
  rules: FinanceRules
}

/** GET /api/finances/ledger */
export interface LedgerOut {
  season: number
  entries: { date: string; kind: string; amount: number; note: string | null }[]
  total: number
}

// --- Honours (M9 part 1): docs/SEASON.md "M9" ----------------------------------------------------

export interface HonourPlayer {
  id: number
  name: string
  position: string
}

export interface CoachRef {
  id: number
  name: string
  role: string
  is_user: boolean
}

export interface AwardEntry {
  rank: number
  player: HonourPlayer | null
  coach: CoachRef | null
  team: TeamBrief | null
  line: string | null // "4,368 pass yds, 32 TD, 9 INT"
  points: number | null // the Heisman vote
  first_place: number | null
  finalist: boolean
}

export interface AllTeam {
  team_no: number
  players: { slot: string; player: HonourPlayer; team: TeamBrief | null; line: string | null }[]
}

/** GET /api/awards?season=&conference= */
export interface AwardsOut {
  season: number
  seasons: number[] // seasons with awards, newest first
  heisman: AwardEntry[] // the vote's top ten
  awards: { key: string; name: string; about: string; winner: AwardEntry | null; finalists: AwardEntry[] }[]
  all_america: AllTeam[]
  conferences: { conference: string; name: string; offense: AwardEntry | null; defense: AwardEntry | null }[]
  all_conference: { conference: string; name: string; teams: AllTeam[] }
}

/** GET /api/awards/watch */
export interface WatchOut {
  season: number
  final: boolean // the vote is in: its top ten
  starts_after?: number // the watch shows once this many weeks are played
  awards_day?: string // when the season's national awards and All-Americans are given (ISO)
  heisman_day?: string // when the Heisman is presented: the watch closes with the vote
  weeks_played?: number
  // reason: his season, then his team's rank and record ("3,104 pass yds, 27 TD · #3 Oregon, 8-1")
  players: { rank: number; player: HonourPlayer | null; team: TeamBrief | null; line: string | null; reason?: string | null; games: number | null }[]
}

export interface DraftPick {
  overall: number
  round: number
  round_pick: number
  player: HonourPlayer
  team: TeamBrief | null // his college
  position: string
  grade: number
  declared: boolean // an underclassman
  nfl_team?: TeamBrief | null // the club that took him (none in drafts from before the NFL shared them)
}

/** GET /api/draft?year=&team= */
export interface DraftOut {
  year: number | null
  years: number[]
  rounds: { round: number; picks: DraftPick[] }[]
  team: TeamBrief
  mine: DraftPick[]
  history: { year: number; count: number; first_round: number; picks: DraftPick[] }[]
  upcoming: {
    year: number
    entrants: number
    declared: number
    top: { rank: number; player: HonourPlayer; team: TeamBrief | null; grade: number; declared: boolean }[]
  } | null
}

export type RecordKind = 'game' | 'season' | 'career'

export interface RecordEntry {
  rank: number
  value: number
  player: HonourPlayer
  team: TeamBrief | null
  season: number
  game_id: number | null
  date: string | null
}

/** GET /api/records?scope=&team= */
export interface RecordsOut {
  scope: 'fbs' | 'program'
  team: TeamBrief | null
  since: number
  kinds: { kind: RecordKind; label: string; stats: { stat: string; label: string; entries: RecordEntry[] }[] }[]
}

export interface Inductee {
  year: number
  kind: 'player' | 'coach'
  id: number | null
  name: string
  position: string | null
  team: TeamBrief | null
  summary: string
  score: number
}

/** GET /api/hall-of-fame */
export interface HallOut {
  players: Inductee[]
  coaches: Inductee[]
  bar: number
  your_coach: { name: string; score: number; bar: number; summary: string; inducted: boolean } | null
}

/** An entry of the update log (data/changelog.yaml). */
export interface ChangelogEntry {
  version: string // MAJOR.MINOR ("1.12"), the version the change shipped in
  date: string // ISO date of the update
  title: string
  changes: string[] // plain-language bullets
}

/** GET /api/changelog: the update log, newest first, and the build the server runs. */
export interface Changelog {
  version: string // the version this server runs ("unknown" without git)
  commit: string // short hash, or "unknown"
  commit_date: string // ISO 8601, or "unknown"
  branch: string
  dirty: boolean // tracked files changed since the commit
  entries: ChangelogEntry[] // newest first
}

// --- Potential, conference titles, the projected playoff (play-test) ------------------------------

/** The user's view of a player's potential (projected peak overall): for his own players the
 * staff's estimate (``value``, ``low``-``high`` its ±) and development trait; for everyone else's a
 * scouted range (``value`` its middle). */
export interface Potential {
  value: number
  low: number
  high: number
  trait: 'normal' | 'impact' | 'star' | 'elite' | null // his own players only
  own: boolean
  tier?: string | null // roster_tools.yaml's potential tier ("elite"), in a career
}

export interface ConferenceChampion {
  conference: string // its key
  name: string
  team: TeamBrief
}

export interface TitleGame {
  game_id: number
  name: string | null // "SEC Championship"
  opponent: TeamBrief
  result: 'W' | 'L'
  score: string // the team's first: "31-24"
}

export interface ProgramSummary {
  seasons: number
  wins: number
  losses: number
  conference_titles: number
  title_games: number
  bowl_wins: number
  playoffs: number
  national_titles: number
}

/** GET /api/cfp-projection: the playoff if the season ended today. */
export interface CfpProjectionOut {
  season: number
  selected: boolean // the real field is chosen: the Postseason page has it
  week: number | null // the committee ranking it comes from
  cfp: CfpOut | null // null before the committee's first ranking
  champions: ConferenceChampion[] // the FBS conferences' leaders today
}

/** GET /api/season-summary: a season in brief, the pop-up when it ends. */
export interface SeasonSummaryOut {
  season: number
  league?: League // the NFL's: the conference is his division, the nation the league
  over: boolean
  team: RankedTeam
  lines: string[] // the user's season in two or three lines
  conference: { name: string; summary: string; champion: TeamBrief | null; place: number | null; top: StandingsRow[]; news: { date: string; kind: string; headline: string }[] }
  national: { summary: string; champion: TeamBrief | null; cfp: { seed: number; team: RankedTeam }[] | null; final: GameLine | null; top10: RankedTeam[] }
  champions: { summary: string; teams: { conference: string; team: TeamBrief }[] }
}

// --- The roster plan and the portal assistant (docs/SEASON.md, "M8") ---

export interface PlanReturner {
  id: number
  first_name: string
  last_name: string
  overall: number
  potential: number
  class_label: string // next season's
  seasons_left: number // of eligibility, from next season
  draft: number // chance he declares for the NFL Draft (1: he has)
  portal: number // chance he enters the portal (1: he has)
  leave: number
  reason: string | null
  counted: boolean // the plan counts on him
  starter: boolean // a starter next season
}

export interface PlanPosition {
  position: string
  ideal: number
  starters: number
  level: number | null // the FBS starters' average overall
  returning: PlanReturner[]
  transfers: { id: number; first_name: string; last_name: string; overall: number; starter: boolean }[]
  commits: { id: number; name: string; stars: number; signed: boolean }[]
  counted: number
  projected: number
  need: number
  from_portal: number
  from_high_school: number
}

export interface RosterPlanOut {
  season: number
  next_season: number
  positions: PlanPosition[]
  need: number
  from_portal: number
  from_high_school: number
  leaving: number
}

export interface AssistantPlayer {
  id: number
  first_name: string
  last_name: string
  position: string
  overall: number
  seasons_left: number
  chance: number
  reason: string
}

export interface KeepAdvice extends AssistantPlayer {
  revenue_share: number
  nil: number
  role: string | null
  worth: number
  offered: boolean
}

export interface TargetAdvice {
  id: number
  first_name: string
  last_name: string
  position: string
  overall: number
  worth: number
  decides: string
  revenue_share: number
  nil: number
  role: string
  reason: string
  offered: boolean
}

export interface PortalAssistantOut {
  auto: boolean // on, it acts: retention offers as the window opens, offers at each round
  window: PortalWindow['state']
  retention_budget: number
  retention_used: number
  keep: KeepAdvice[]
  let_go: AssistantPlayer[]
  targets: TargetAdvice[]
  needs: Record<string, { portal: number; high_school: number }>
}

/** GET /api/ranks: the AP top 25 as it stands, for "#12" before a ranked team's name. Before a
 * season's first poll, last season's final one. */
export interface RanksOut {
  season: number
  week: number | null // null: no poll yet
  label: string | null // "Week 5", "Preseason", "Final", "2026 final"
  ranks: Record<string, number> // team key -> rank
}

/** POST /api/career/advance {to: 'date', date}: to the morning of a day after today (by the
 * calendar's last_stop): everything before it played as Continue would; the user's game that day waits. */
export interface AdvanceToDate {
  to: 'date'
  date: string
}

/** GET /api/calendar: the season a day at a time: the user's games and the key dates. */
export type KeyDateKind = 'season' | 'poll' | 'recruiting' | 'postseason' | 'cfp' | 'bowls' | 'awards' | 'portal' | 'draft'
export interface KeyDate {
  key: string
  label: string
  kind: KeyDateKind
  start: string
  end: string // the same as start for a single day
}
export interface SimTarget {
  key: string // 'next-game', 'signing-day', 'super-bowl'…
  label: string
  date: string
}
export interface CalendarOut {
  season: number
  today: string
  phase: CareerPhase
  start: string // July 1
  end: string // the next season's July 1 (the rollover)
  last_stop: string | null // the latest day a date advance reaches (National Signing Day, or the Super Bowl)
  game_day: number | null // the user's game waiting today
  games: GameLine[] // the user's; the opponent's rank going into the game
  dates: KeyDate[]
  targets: SimTarget[] // Continue's "Sim to" days still ahead, soonest first
}

/** GET /api/career/starting: how far the career being started has got (null: none is). */
export interface StartProgress {
  stage: string // "Hiring the coaching staffs"
  done: number // stages finished
  total: number
}

// --- Player information: seasons, the change since the season began, the draft watch ------------

/** A stat group's totals: field -> total ("long" the longest play). Groups: passing, rushing,
 * receiving, defense, kicking, punting, returns. */
export type StatTotals = Record<string, Record<string, number>>

export interface PlayerSeason {
  season: number
  team: { key: string; school: string; abbr: string; colors: [string, string] } | null
  games: number // with a stat line
  current: boolean // the season still being played
  stats: StatTotals
}

export interface PlayerCareerStats {
  seasons: number
  games: number
  stats: StatTotals
}

/** likely: "May leave" (would declare if the season ended today); watch: next in line; staying:
 * agreed to stay this season; declared: the draft class is set and he declared. */
export type DraftWatchStatus = 'likely' | 'watch' | 'staying' | 'declared'

export interface DraftWatch {
  status: DraftWatchStatus
  chance: number // of declaring, 0-1
}

export interface StayPitch {
  can_ask: boolean
  chance: number // that he agrees, 0-1
  asked: 'stays' | 'leaving' | null // once asked this season
  reason: string | null // why he can't be asked
}

/** POST /api/players/{id}/stay */
export interface StayOut {
  stays: boolean
  chance: number
  message: string
}

// --- Recruiting chances and news sections (docs/SEASON.md) ------------------------------------------

export type ChanceLabel = 'good' | 'reach' | 'long_shot' | 'out_of_reach'

/** The user's chances with a prospect (recruiting/chances.py). */
export interface Chance {
  label: ChanceLabel
  expects: number // the prestige a prospect of his rank hopes for
  prestige: number // the user's program's
  miles: number // from his home state to the campus
  standing: number | null // where the user stands with him; null: not recruiting him
}

export type NewsSection = 'team' | 'conference' | 'recruiting' | 'national' | 'nfl'

// --- The roster's tools: comparing two people, thin positions next season (api/roster_tools.py) ---

/** A person in the compare view: p<id> a player, r<id> a recruit (his ratings stay hidden). */
export interface CompareSide {
  ref: string
  kind: 'player' | 'recruit'
  id: number
  name: string
  position: string
  position_label: string
  where: string // "Your roster", "Transfer portal · from Texas", "Recruit · class of 2027"
  team: TeamBrief | null // his school, or the one a recruit committed to
  class_label: string // Fr…5th, or HS
  seasons_left: number | null // a player's, counting this season
  class_year: number | null // a recruit's class
  height_in: number
  weight_lb: number
  overall: [number, number] // a player's twice, or a recruit's scouted range
  knowledge: number | null // a recruit's scouting, 0-1
  potential: (Potential & { tier: string }) | null
  stars: number | null
  national_rank: number | null
  fit: number | null // 0-100 in the user's playbooks
  attributes: Record<string, number> | null // null: a recruit's are hidden
  stats: { season: number; games: number; current: boolean; stats: StatTotals } | null
}

/** GET /api/compare?a=p1&b=r2 */
export interface CompareOut {
  a: CompareSide
  b: CompareSide | null
  attributes: { key: string; abbr: string; label: string }[] // the key ratings, side by side
}

export interface CompareCandidate {
  ref: string
  kind: 'player' | 'recruit'
  name: string
  position: string
  where: string
  class_label: string
  overall: [number, number]
  stars: number | null
}

/** GET /api/compare/candidates */
export interface CompareCandidatesOut {
  rows: CompareCandidate[]
}

export interface ThinPosition {
  position: string
  label: string
  starters: number // the depth chart's starting slots
  backups: number
  needed: number
  returning: number // counted on
  leaving: number // likely to leave (draft, portal)
  transfers: number
  commits: number
  projected: number
  short: number
  no_starter: boolean // nobody coming is good enough to start
}

/** GET /api/roster/thin: positions short of starters and backups next season. */
export interface ThinOut {
  season: number
  next_season: number
  portal_open: boolean
  positions: ThinPosition[]
}

/** GET /api/potential-tiers */
export interface PotentialTiersOut {
  tiers: { key: string; label: string; min: number }[]
}
