// Adapted from footsim frontend/e2e/target.mjs @124b08b
// The server an e2e script drives: its first argument, or the throwaway test server on :8465.
//
// Browser checks must never touch the user's own careers. So before any browser starts, the
// server must confirm (GET /api/health) that it doesn't keep its saves in the default folder
// (the repo's saves/, where the user's careers live). A server that can't say, such as an older
// build or one that isn't running, is refused too, and so is port 8400 (the user's game) without
// even asking. That also covers the Vite dev and preview servers on :5400, which pass /api through
// to :8400 and so report its default saves.
// CFBCOACH_E2E_ALLOW_REAL_SAVES=1 overrides all of it: never set it for the user's game.
export async function target(arg) {
  const base = arg || 'http://127.0.0.1:8465' // an empty argument counts as none
  if (process.env.CFBCOACH_E2E_ALLOW_REAL_SAVES === '1') return base
  if (new URL(base).port === '8400') refuse(base, "port 8400 is the user's game")
  let health = null
  try {
    const response = await fetch(new URL('/api/health', base))
    health = response.ok ? await response.json() : null
  } catch {
    health = null
  }
  if (health?.default_saves !== false) {
    refuse(base, health?.default_saves === true
      ? "it keeps its saves in the default folder, with the user's own careers"
      : "it can't say where it keeps its saves (is it running, and up to date?)")
  }
  return base
}

// A slot to start a career in: the first empty one, else slot 3 once its career is deleted. Only a
// throwaway server's career is ever deleted: with the override above, full slots are an error.
export async function freeSlot(base) {
  const { slots } = await (await fetch(new URL('/api/saves', base))).json()
  const empty = slots.find((s) => !s.has_save)
  if (empty) return empty.slot
  if (process.env.CFBCOACH_E2E_ALLOW_REAL_SAVES === '1') throw new Error('every save slot has a career')
  const response = await fetch(new URL('/api/saves/3', base), { method: 'DELETE' })
  if (!response.ok) throw new Error(`could not free slot 3: ${response.status}`)
  return 3
}

function refuse(base, why) {
  console.error(
    `Refusing to run against ${base}: ${why}. Use a throwaway server on :8465 with a temporary ` +
      'CFBCOACH_SAVES_DIR (`just test-server`).',
  )
  process.exit(2)
}
