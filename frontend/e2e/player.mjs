// Player information against the real backend (--real; there is no stand-in). Starts a Classic
// career at the strongest FBS program in slot 3 (deleting what was there: a throwaway server's slot,
// target.mjs), sims a season and the rollover and the next season's first game through the API, then
// on a computer (1400×900) and on a phone (375×812, touch):
// - the roster: overalls with their change since the season began (▲/▼, as the API's
//   overall_start says), the draft watch's tags (May leave, Draft watch) as the API has them;
// - Previous and Next: sorted by overall, open the third player, step Next and Previous (the
//   address and "N of M" follow the sorted list), then Back returns to the roster, still sorted;
// - the depth chart: pick a player, open his page, and Next steps through the chart;
// - a player's Seasons (a passer, runner, receiver or kicker with last season and this one): on a computer a table per kind of stat with a line per season and the
//   career's; on a phone the key columns, with the rest folded under "Every stat";
// - (computer) a player who may leave: his draft tile, "Ask him to stay" with its chance, the
//   answer, and the API refusing a second ask.
// On the phone nothing is wider than the screen and every tap target is at least 44 px. Saves
// screenshots.
// Usage: node e2e/player.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('player.mjs starts and plays a career on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const call = async (method, route, body) => {
  const response = await fetch(new URL(`/api${route}`, base), body === undefined ? { method } : { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!response.ok) throw new Error(`${method} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const api = (route) => call('GET', route)

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the player checks")
  process.exit(0)
}
const strongest = (await api('/conferences')).conferences
  .filter((c) => c.level === 'FBS')
  .flatMap((c) => c.teams)
  .sort((a, b) => (b.rating?.overall ?? 0) - (a.rating?.overall ?? 0))[0]
await fetch(new URL('/api/saves/3', base), { method: 'DELETE' })
await call('POST', '/career/new', { slot: 3, mode: 'classic', team: strongest.key, coach: 'Dale Pruitt' })
const started = Date.now()
await call('POST', '/career/advance', { to: 'next_season' })
await call('POST', '/career/advance', { to: 'week' })
await call('POST', '/career/advance', { to: 'user_game' })
console.log(`a Classic career at ${strongest.school}: a season, the rollover and a game in ${((Date.now() - started) / 1000).toFixed(1)} s`)
const team = strongest.key

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  page.on('console', (m) => m.type() === 'error' && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
const shoot = async (page, name, full = false) => {
  await settle(page)
  const file = path.join(out, `cfbcoach-player-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .filter((el) => !el.closest('.cc-table-scroll')) // scrolls in its own box
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

const playerId = (page) => Number(new URL(page.url()).pathname.split('/').pop())

async function roster(page, size, phone) {
  const where = (step) => `${size}, roster: ${step}`
  const detail = await api(`/teams/${team}`)
  await page.goto(new URL('/roster', base).href)
  await page.locator('a.cc-roster-row').first().waitFor()
  const moved = detail.roster.filter((p) => p.overall_start !== null && p.overall_start !== p.overall)
  check(moved.length > 0, where('nobody changed over the offseason (overall_start)'))
  const ups = await page.locator('a.cc-roster-row .cc-ovr-change').count()
  check(ups === moved.length, where(`${ups} rows show a change, the API has ${moved.length}`))
  const sample = moved[0]
  const row = page.locator('a.cc-roster-row', { hasText: `${sample.first_name} ${sample.last_name}` }).first()
  const shown = (await row.locator('.cc-ovr-change').textContent())?.replace(/\s/g, '')
  const delta = sample.overall - sample.overall_start
  check(shown?.includes(`${delta > 0 ? '▲+' : '▼'}${delta}`), where(`${sample.last_name}: "${shown}" for ${sample.overall_start} → ${sample.overall}`))
  const tags = detail.roster.filter((p) => p.draft_watch)
  check(tags.some((p) => p.draft_watch === 'likely'), where(`nobody may leave for the draft at ${strongest.school}`))
  check((await page.locator('a.cc-roster-row .cc-draft-tag').count()) === tags.length, where(`${await page.locator('a.cc-roster-row .cc-draft-tag').count()} tags, the API has ${tags.length}`))
  check((await page.locator('.cc-draft-tag[data-status="likely"]', { hasText: 'May leave' }).count()) === tags.filter((p) => p.draft_watch === 'likely').length, where('May leave tags'))
  if (tags.some((p) => p.draft_watch === 'watch')) check((await page.locator('.cc-draft-tag', { hasText: 'Draft watch' }).count()) > 0, where('no Draft watch tag'))
  if (phone) await fits(page, 'roster')
  await shoot(page, `${size}-roster`)

  // Previous and Next through the roster sorted by overall; Back returns to it, still sorted.
  await page.getByRole('radiogroup', { name: 'Sort roster' }).getByRole('radio', { name: 'Overall' }).click()
  await page.getByRole('group', { name: 'Sorted by overall' }).waitFor()
  const rows = page.locator('a.cc-roster-row')
  const listed = await rows.evaluateAll((els) => els.map((el) => Number(el.getAttribute('href').split('/').pop())))
  await rows.nth(2).click()
  await page.locator('.cc-player-nav').waitFor()
  check(playerId(page) === listed[2], where(`opened ${playerId(page)}, not the third (${listed[2]})`))
  check((await page.locator('.cc-player-nav-at').textContent())?.startsWith(`3 of ${listed.length}`), where(`the nav says "${await page.locator('.cc-player-nav-at').textContent()}"`))
  if (phone) await fits(page, 'player nav')
  await page.getByTestId('player-next').click()
  await page.waitForURL((u) => u.pathname === `/players/${listed[3]}`)
  check((await page.locator('.cc-player-nav-at').textContent())?.startsWith(`4 of ${listed.length}`), where('Next didn’t step to the fourth'))
  await page.getByTestId('player-prev').click()
  await page.waitForURL((u) => u.pathname === `/players/${listed[2]}`)
  if (!phone) {
    await page.keyboard.press('ArrowRight')
    await page.waitForURL((u) => u.pathname === `/players/${listed[3]}`)
  }
  await shoot(page, `${size}-player-nav`)
  await page.getByRole('button', { name: 'Back' }).click()
  await page.waitForURL((u) => u.pathname === '/roster')
  await page.getByRole('group', { name: 'Sorted by overall' }).waitFor()
  check(new URL(page.url()).searchParams.get('sort') === 'overall', where(`Back came to ${page.url()}`))
  console.log(`${size}: ${moved.length} changed overalls, ${tags.length} on the draft watch; Previous/Next/Back through ${listed.length} sorted players`)
}

async function depth(page, size, phone) {
  const where = (step) => `${size}, depth chart: ${step}`
  await page.goto(new URL('/roster?view=depth', base).href)
  const first = page.locator('.cc-depth-pos').first().locator('.cc-depth-row').first()
  await first.waitFor()
  const id = Number(await first.getAttribute('data-player'))
  await first.click()
  await page.getByTestId('depth-open-player').click()
  await page.waitForURL((u) => u.pathname === `/players/${id}`)
  await page.locator('.cc-player-nav').waitFor()
  check((await page.locator('.cc-player-nav-from').textContent()) === 'Depth chart', where('the nav doesn’t name the depth chart'))
  check((await page.locator('.cc-player-nav-at').textContent())?.startsWith('1 of'), where(`the first on the chart is "${await page.locator('.cc-player-nav-at').textContent()}"`))
  await page.getByTestId('player-next').click()
  await page.waitForURL((u) => u.pathname !== `/players/${id}`)
  if (phone) await fits(page, 'player from the depth chart')
  console.log(`${size}: the depth chart opens a player, and Next steps along it`)
}

async function seasons(page, size, phone) {
  const where = (step) => `${size}, seasons: ${step}`
  const detail = await api(`/teams/${team}`)
  // A player with a stored season and this one's first game: a passer, runner, receiver or kicker.
  const KEYS = { QB: ['Passing', 'YDS TD INT'], RB: ['Rushing', 'YDS AVG TD'], WR: ['Receiving', 'REC YDS TD'], TE: ['Receiving', 'REC YDS TD'], K: ['Kicking', 'FG XP'] }
  let qb = null
  for (const p of detail.roster.filter((x) => KEYS[x.position]).sort((a, b) => Object.keys(KEYS).indexOf(a.position) - Object.keys(KEYS).indexOf(b.position))) {
    const full = await api(`/players/${p.id}`)
    if (full.seasons.length >= 2) {
      qb = full
      break
    }
  }
  check(qb !== null, where('nobody with two seasons (last season and this one so far)'))
  if (!qb) return
  const [table, keys] = KEYS[qb.position]
  await page.goto(new URL(`/players/${qb.id}`, base).href)
  await page.getByTestId('player-seasons').waitFor()
  const section = page.getByTestId('player-seasons')
  if (!phone) {
    const passing = section.locator('.cc-stat-section', { has: page.getByRole('heading', { name: table }) })
    check(await passing.isVisible(), where(`no ${table} table`))
    const lines = await passing.locator('tbody tr').count()
    check(lines === qb.seasons.length + 1, where(`${lines} lines for ${qb.seasons.length} seasons and the career`))
    check((await passing.locator('tbody tr').last().textContent())?.startsWith('Career'), where('no Career line'))
    check((await passing.locator('tbody tr').first().textContent())?.includes('(so far)'), where('this season isn’t first, "so far"'))
  } else {
    const key = section.locator('.cc-stat-section').first()
    const heads = (await key.locator('thead th').allTextContents()).map((t) => t.trim())
    check(heads.join(' ') === `Season G ${keys}`, where(`the key columns are ${heads.join(' ')} for a ${qb.position}`))
    const fold = section.locator('details.cc-seasons-fold')
    check(!(await fold.evaluate((d) => d.open)), where('Every stat is open'))
    await fits(page, 'seasons')
    await shoot(page, `${size}-seasons`) // a full-page shot comes last: it resizes the page for a moment
    await fold.locator('summary').click()
    check(await fold.locator('.cc-stat-section', { has: page.getByRole('heading', { name: table }) }).isVisible(), where(`Every stat has no ${table} table`))
    await fits(page, 'seasons, every stat')
  }
  await shoot(page, `${size}-seasons-open`, true)
  console.log(`${size}: ${qb.position} ${qb.first_name} ${qb.last_name}'s seasons (${qb.seasons.length}, ${qb.career_stats.games} games)`)
}

async function stay(page, size, phone) {
  const where = (step) => `${size}, ask him to stay: ${step}`
  const detail = await api(`/teams/${team}`)
  let leaving = null
  let before = null
  for (const p of detail.roster.filter((x) => x.draft_watch === 'likely')) {
    before = await api(`/players/${p.id}`)
    if (before.stay?.can_ask) {
      leaving = p
      break
    }
  }
  check(!!leaving, where('nobody left to ask'))
  if (!leaving) return
  await page.goto(new URL(`/players/${leaving.id}`, base).href)
  const tile = page.getByTestId('player-draft-watch')
  await tile.waitFor()
  check((await tile.locator('.cc-draft-tag').textContent()) === 'May leave', where('the tile isn’t May leave'))
  check((await tile.textContent())?.includes(`${Math.round(before.stay.chance * 100)}%`), where(`the tile doesn't show his ${before.stay.chance} chance`))
  if (phone) await fits(page, 'draft tile')
  await shoot(page, `${size}-stay-ask`)
  await Promise.all([page.waitForResponse((r) => r.request().method() === 'POST' && r.url().endsWith(`/players/${leaving.id}/stay`)), page.getByTestId('ask-to-stay').click()])
  await page.getByTestId('stay-answer').waitFor()
  const after = await api(`/players/${leaving.id}`)
  check(after.stay.asked !== null, where('the API has no answer'))
  check((await page.getByTestId('ask-to-stay').count()) === 0, where('Ask him to stay is still offered'))
  const again = await fetch(new URL(`/api/players/${leaving.id}/stay`, base), { method: 'POST' })
  check(again.status === 422, where(`a second ask answered ${again.status}`))
  await shoot(page, `${size}-stay-answer`)
  console.log(`${size}: asked ${leaving.first_name} ${leaving.last_name} to stay (${before.stay.chance}): he ${after.stay.asked === 'stays' ? 'stays' : 'still leaves'}`)
}

const runs = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false, [roster, depth, seasons, stay]],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true, [roster, depth, seasons, stay]],
]
for (const [size, options, phone, steps] of runs) {
  const { browser, page } = await open(size, options)
  try {
    for (const step of steps) {
      try {
        await step(page, size, phone)
      } catch (e) {
        errors.push(`${size}, ${step.name}: ${e.message.split('\n')[0]}`)
        await shoot(page, `${size}-${step.name}-failed`).catch(() => undefined)
      }
    }
  } finally {
    await browser.close()
  }
}

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `player information OK on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
