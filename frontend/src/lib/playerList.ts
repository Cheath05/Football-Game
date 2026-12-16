// Adapted from footsim frontend/src/lib/playerList.ts @124b08b
// The players of the list a player was opened from (a roster as sorted and filtered, the depth
// chart), in the order it was shown, so the player page can step to the previous and next one.
// Kept for the browser tab's session.
const KEY = 'cfbcoach.playerList'

export interface PlayerList {
  ids: number[]
  names: Record<number, string> // for the arrows' labels
  label: string // where it came from: "Roster", "Depth chart", "Georgia"
}

export function rememberPlayerList(list: PlayerList) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(list))
  } catch {
    // a private window: the player page falls back to his team's roster
  }
}

export function recallPlayerList(): PlayerList | null {
  try {
    const raw = sessionStorage.getItem(KEY)
    const parsed: unknown = raw ? JSON.parse(raw) : null
    if (!parsed || typeof parsed !== 'object') return null
    const { ids, names, label } = parsed as Partial<PlayerList>
    if (!Array.isArray(ids)) return null
    return {
      ids: ids.filter((x): x is number => typeof x === 'number'),
      names: names && typeof names === 'object' ? names : {},
      label: typeof label === 'string' ? label : '',
    }
  } catch {
    return null
  }
}

/** A list of players as shown, ready to remember: their ids in order (each once) and names. */
export function playerList(players: readonly { id: number; first_name: string; last_name: string }[], label: string): PlayerList {
  const ids: number[] = []
  const names: Record<number, string> = {}
  for (const p of players) {
    if (names[p.id] !== undefined) continue
    ids.push(p.id)
    names[p.id] = `${p.first_name} ${p.last_name}`
  }
  return { ids, names, label }
}
