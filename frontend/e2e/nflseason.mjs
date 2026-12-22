// The NFL season (docs/NFL.md, N2b) against the real backend, on a computer (1400×900) and a phone
// (440×900, touch). Starts a Classic career (a free slot, else slot 3) and sims into October, then:
// - NFL → Scores: the week's games and its byes, the week picker, a final game's box score (team
//   stats and player lines, no playbooks);
// - Standings: the AFC's four divisions (W-L-T, PCT), the NFC, and the power rankings, kept in the
//   address; the college Standings and Scoreboard pages' College / NFL switch;
// - Playoffs: the picture as it stands (seven seeds a conference);
// - an NFL team's page: its season (record, place), its division, its schedule;
// - Home: the folded Around the NFL card opens; Leaders: the NFL switch shows the NFL's leaders.
// Then the season is simmed past the Super Bowl (Continue through the offseason) and the playoffs
// page shows the bracket (13 games), the champion and the Super Bowl MVP; Awards shows the MVP and
// the All-Pro teams; Home's news has its NFL section.
// On the phone nothing is wider than the screen and every tap target is at least 44 px.
// Needs a throwaway server (temporary saves; it refuses :8400): run one on :8471 with
//   CFBCOACH_SAVES_DIR=$(mktemp -d) uvicorn cfbcoach.api.app:app --port 8471
// Usage: node e2e/nflseason.mjs [base url] [screenshot dir]
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const [baseArg, outArg] = process.argv.slice(2).filter((a) => !a.startsWith('--'))
const base = await target(baseArg || 'http://127.0.0.1:8471')
const out = outArg || os.tmpdir()
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const post = (route, body) => api(route, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

const world = await api('/world')
if (!world.built || !world.teams_nfl) {
  console.log('the world has no NFL (cfbcoach build-world): skipping')
  process.exit(0)
}
const free = (await api('/saves')).slots.find((s) => !s.has_save) ?? { slot: 3 }
await post('/career/new', { slot: free.slot, mode: 'classic', team: 'ohio-state', coach: 'Riley Shaw' })
let started = Date.now()
while ((await api('/career')).meta.career.game_date < '2026-10-06') await post('/career/advance', { to: 'week' })
console.log(`simmed into October in ${((Date.now() - started) / 1000).toFixed(1)} s`)

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
let stage = 'starting'

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  page.on('console', (m) => m.type() === 'error' && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)

async function shoot(page, name, full = false) {
  const file = path.join(out, `nflseason-${name}.png`)
  await settle(page)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('main button, main a[href], main input, main select, main summary, main [role="button"], main [role="radio"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

async function midSeason(page, size, phone) {
  const at = phone ? (where) => fits(page, where) : async () => {}

  stage = 'scores'
  await page.goto(new URL('/nfl', base).href)
  await page.getByRole('heading', { name: 'NFL scores' }).waitFor()
  await page.locator('.cc-gc').first().waitFor()
  const finals = page.locator('a.cc-gc[href^="/nfl/games/"]')
  check((await finals.count()) > 0, `${size}: the NFL scoreboard has no final games`)
  await at('NFL scores')
  await shoot(page, `${size}-scores`, !phone)
  await finals.first().click()
  await page.waitForURL((url) => url.pathname.startsWith('/nfl/games/'))
  await page.locator('.cc-sb-team').first().waitFor()
  check(!(await page.getByText('Playbooks').isVisible().catch(() => false)), `${size}: an NFL box score shows playbooks`)
  await at('an NFL box score')
  await shoot(page, `${size}-game`)

  stage = 'standings'
  await page.goto(new URL('/nfl/standings', base).href)
  await page.getByRole('heading', { name: 'NFL standings' }).waitFor()
  await page.getByRole('heading', { name: 'AFC East' }).waitFor()
  for (const d of ['AFC East', 'AFC North', 'AFC South', 'AFC West']) {
    check(await page.getByRole('heading', { name: d }).isVisible(), `${size}: no ${d} table`)
  }
  check((await page.locator('th', { hasText: 'W-L-T' }).count()) === 4, `${size}: the division tables have no W-L-T column`)
  await at('NFL standings')
  await shoot(page, `${size}-standings`, !phone)
  await page.getByRole('button', { name: 'NFC' }).click()
  await page.waitForURL((url) => url.searchParams.get('conference') === 'nfc')
  await page.getByRole('heading', { name: 'NFC West' }).waitFor()
  await page.getByRole('button', { name: 'Power rankings' }).click()
  await page.waitForURL((url) => url.searchParams.get('view') === 'power')
  await page.getByRole('heading', { name: 'Power rankings' }).waitFor()
  check((await page.locator('.cc-stat-table tbody tr').count()) === 32, `${size}: the power rankings don't list 32 teams`)
  await at('power rankings')

  stage = 'league switch'
  await page.goto(new URL('/standings', base).href)
  await page.getByRole('group', { name: 'League' }).getByRole('link', { name: 'NFL' }).click()
  await page.waitForURL((url) => url.pathname === '/nfl/standings')
  await page.goto(new URL('/scoreboard', base).href)
  await page.getByRole('group', { name: 'League' }).getByRole('link', { name: 'NFL' }).click()
  await page.waitForURL((url) => url.pathname === '/nfl')

  stage = 'playoffs'
  await page.goto(new URL('/nfl/playoffs', base).href)
  await page.getByRole('heading', { name: 'NFL playoffs' }).waitFor()
  await page.getByRole('region', { name: /AFC picture/ }).waitFor()
  check((await page.locator('.cc-nfl-seeds').first().locator('li').count()) === 7, `${size}: the AFC picture hasn't 7 seeds`)
  await at('NFL playoffs (picture)')
  await shoot(page, `${size}-picture`, !phone)

  stage = 'a team'
  await page.goto(new URL('/teams/kansas-city-chiefs', base).href)
  await page.getByRole('heading', { name: /^2026 season: \d+-\d+/ }).waitFor()
  check(await page.getByText(/in the AFC West/).first().isVisible(), `${size}: the Chiefs' place isn't shown`)
  check((await page.locator('section[aria-label="Schedule"] .cc-gc').count()) === 17, `${size}: the Chiefs' schedule hasn't 17 games`)
  await at('an NFL team')
  await shoot(page, `${size}-team`, !phone)

  stage = 'home'
  await page.goto(new URL('/', base).href)
  const around = page.locator('details.cc-nfl-around')
  await around.waitFor()
  check(!(await around.evaluate((el) => el.open)), `${size}: Around the NFL isn't folded`)
  await around.locator('summary').click()
  await around.locator('.cc-gc').first().waitFor()
  await at('Home (Around the NFL)')
  await shoot(page, `${size}-home`)

  stage = 'leaders'
  await page.goto(new URL('/leaders?league=nfl', base).href)
  await page.getByText(/the NFL’s regular season/).waitFor()
  check((await page.locator('.cc-honours-list li').count()) > 0, `${size}: no NFL leaders`)
  await at('NFL leaders')
  console.log(`${size}: NFL scores, box score, standings, power, picture, team, Home, leaders: ok`)
}

async function seasonOver(page, size, phone) {
  const at = phone ? (where) => fits(page, where) : async () => {}
  stage = 'bracket'
  await page.goto(new URL('/nfl/playoffs?season=2026', base).href)
  await page.getByText(/Super Bowl LXI champions/).waitFor()
  check((await page.locator('a.cc-gc[href^="/nfl/games/"]').count()) === 13, `${size}: the bracket hasn't 13 games`)
  check(await page.getByText(/Super Bowl MVP:/).isVisible(), `${size}: no Super Bowl MVP`)
  await at('NFL playoffs (bracket)')
  await shoot(page, `${size}-bracket`, !phone)
  stage = 'awards'
  await page.goto(new URL('/nfl/awards?season=2026', base).href)
  await page.getByText('Most Valuable Player').waitFor()
  check(await page.getByRole('heading', { name: 'All-Pro first team' }).isVisible(), `${size}: no All-Pro first team`)
  await at('NFL awards')
  await shoot(page, `${size}-awards`, !phone)
  stage = 'news'
  await page.goto(new URL('/', base).href)
  await page.locator('[data-section="nfl"]').waitFor()
  console.log(`${size}: the bracket, the champion, the awards, the NFL news: ok`)
}

async function both(walk) {
  const desk = await open('desktop', { viewport: { width: 1400, height: 900 } })
  try {
    await walk(desk.page, 'desktop', false)
  } catch (e) {
    errors.push(`desktop (${stage}): ${e.message}`)
    await shoot(desk.page, 'desktop-failed').catch(() => undefined)
  } finally {
    await desk.browser.close()
  }
  const phone = await open('phone', { ...devices['iPhone 13'], viewport: { width: 440, height: 900 } })
  try {
    await walk(phone.page, 'phone', true)
  } catch (e) {
    errors.push(`phone (${stage}): ${e.message}`)
    await shoot(phone.page, 'phone-failed').catch(() => undefined)
  } finally {
    await phone.browser.close()
  }
}

await both(midSeason)

started = Date.now()
await post('/career/advance', { to: 'season_end' })
for (let i = 0; i < 12 && !(await api('/nfl/playoffs?season=2026')).champion; i++) await post('/career/advance', { to: 'week' })
console.log(`simmed past the Super Bowl in ${((Date.now() - started) / 1000).toFixed(1)} s`)
check((await api('/nfl/playoffs?season=2026')).champion, 'no Super Bowl champion after the offseason’s Continue')
await both(seasonOver)

console.log(`screenshots:\n${shots.join('\n')}`)
if (errors.length) {
  console.error(`ERRORS:\n${errors.join('\n')}`)
  process.exit(1)
}
console.log('NFL season checks passed')
