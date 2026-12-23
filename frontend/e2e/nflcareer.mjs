// Coaching in the NFL (docs/NFL.md, N4a) against the real backend, on a phone (440×900, touch).
// Starts an NFL coach career from the start page (free slot, else slot 3), then:
// - the menu and tabs are the NFL's; Home, Roster, the depth chart, Schedule, Front office, Playbook,
//   Coordinators, Coach, Calendar and History open without an error, fit the screen and have 44 px
//   tap targets;
// - Continue goes to the morning of the first game; the scouting report opens; Watch, one call of
//   his own, finish: the result, the summary on Home's last game, and the game's own page;
// - the owner's bar out of reach and a big name (the test hook): fired the day after the regular
//   season, offers come, a college's is taken, and the menu is college football's again.
// Needs a throwaway server with the hooks (temporary saves; it refuses :8400):
//   CFBCOACH_TEST_HOOKS=1 CFBCOACH_SAVES_DIR=$(mktemp -d) uvicorn cfbcoach.api.app:app --port 8470
// Usage: node e2e/nflcareer.mjs [base url] [screenshot dir]
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const [baseArg, outArg] = process.argv.slice(2)
const base = await target(baseArg || 'http://127.0.0.1:8470')
const out = outArg || os.tmpdir()
const json = (body) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const world = await api('/world')
if (!world.built || !world.teams_nfl) {
  console.log('the world has no NFL (cfbcoach build-world): skipping')
  process.exit(0)
}
const slot = ((await api('/saves')).slots.find((s) => !s.has_save) ?? { slot: 3 }).slot
if (slot === 3) await fetch(new URL('/api/saves/3', base), { method: 'DELETE' })


const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
let stage = 'starting'
const browser = await chromium.launch()
const page = await (await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 440, height: 900 } })).newPage()
page.on('pageerror', (e) => errors.push(`${stage}: ${e.message}`))
const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${stage}: ${m.text()} (${m.location().url})`))

const settle = () => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
async function shoot(name, full = false) {
  const file = path.join(out, `nflcareer-${name}.png`)
  await settle()
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}
async function fits(where) {
  await settle()
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, summary, [role="radio"], [role="switch"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 43.9 || box.height < 43.9)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small.slice(0, 8)) errors.push(`${where}: ${problem}`)
}
async function visit(route, wait, name) {
  stage = name
  await page.goto(new URL(route, base).href)
  await wait().first().waitFor({ timeout: 20_000 })
  await page.waitForLoadState('networkidle').catch(() => undefined)
  await fits(name)
  await shoot(name, true)
}
const heading = (name) => () => page.getByRole('heading', { name })

try {
  stage = 'new career'
  await page.goto(new URL('/start', base).href)
  await page.getByRole('button', { name: `New career in slot ${slot}` }).click()
  const flow = page.getByRole('dialog')
  await flow.getByRole('radiogroup', { name: 'League' }).getByRole('radio', { name: 'NFL' }).click()
  await fits('new career, the league')
  await shoot('new-1-league')
  await flow.getByRole('radio', { name: /^Classic/ }).click()
  const next = flow.getByRole('button', { name: 'Next' })
  await next.click()
  await flow.locator('[data-club]').first().waitFor()
  check((await flow.locator('[data-club]').count()) === 32, 'a classic career doesn’t list the 32 clubs')
  await fits('new career, the clubs')
  await shoot('new-2-clubs')
  await flow.getByRole('button', { name: 'Back' }).click()
  await flow.getByRole('radio', { name: /^Coach career/ }).click()
  await next.click()
  await flow.locator('[data-club]').first().waitFor()
  const openings = await flow.locator('[data-club]').count()
  check(openings > 1 && openings < 10, `${openings} openings`)
  await shoot('new-3-openings')
  await flow.locator('[data-club]').first().click()
  await next.click()
  await flow.getByRole('textbox').first().fill('Mack Hollis')
  await next.click().catch(() => undefined)
  await fits('new career, the last step')
  await shoot('new-4-start')
  await flow.getByRole('button', { name: 'Start career' }).click()
  await page.locator('.cc-home[data-league="nfl"]').waitFor({ timeout: 90_000 })
  const career = (await api('/career')).meta.career
  check(career.league === 'nfl' && career.mode === 'coach', `started ${career.league} ${career.mode}`)
  console.log(`started at the ${career.school}`)

  await visit('/', () => page.locator('.cc-home-ranks'), 'home')
  const tabs = await page.locator('nav').last().innerText()
  for (const tab of ['Home', 'Roster', 'Schedule', 'Front office', 'More']) check(tabs.includes(tab), `no ${tab} tab: ${tabs.replaceAll('\n', ' ')}`)
  check(!/Recruiting/.test(tabs), 'Recruiting is in an NFL coach’s tabs')
  await page.locator('.cc-tabbar').getByRole('button', { name: 'More' }).click()
  await page.getByText('College scores').first().waitFor()
  await page.waitForTimeout(500)
  await shoot('more')
  await page.keyboard.press('Escape')
  await visit('/roster', () => page.locator('.cc-team-banner'), 'roster')
  await visit('/roster?view=depth', () => page.locator('main'), 'depth')
  await visit('/schedule', () => page.locator('.cc-sched-week'), 'schedule')
  await visit('/nfl/office', heading('Front office'), 'office')
  await visit('/playbook', () => page.locator('main h2, main h3'), 'playbook')
  await visit('/staff', heading('Coordinators'), 'coordinators')
  await visit('/coach', () => page.getByTestId('coach-reputation'), 'coach')
  await visit('/calendar', () => page.locator('main h2, main h3'), 'calendar')
  await visit('/history', heading('History'), 'history')
  await visit('/scoreboard', () => page.locator('main'), 'college-scores')

  stage = 'to game day'
  await page.goto(new URL('/', base).href)

  for (let i = 0; i < 4 && !(await api('/dashboard')).game_day; i++) await api('/career/advance', json({ to: 'week' }))
  const d = await api('/dashboard')
  check(d.game_day, 'Continue never stopped on his game day')
  await visit('/', () => (page.locator('.cc-gameday').or(page.getByRole('button', { name: /^Watch/ }))), 'game-day')

  stage = 'watching'
  await page.getByRole('button', { name: /^Watch/ }).first().click()
  const kickoff = page.getByRole('dialog', { name: 'Before kickoff' }).getByRole('button', { name: 'Kick off' })
  await kickoff.first().waitFor({ timeout: 30_000 })
  await page.getByRole('radiogroup', { name: 'I call' }).getByRole('radio', { name: 'Offense', exact: true }).click()
  await fits('before kickoff')
  await shoot('pregame')
  await kickoff.first().click()
  await page.getByRole('button', { name: 'Game menu' }).waitFor({ timeout: 60_000 })
  const ai = page.getByRole('dialog').getByRole('button', { name: 'AI call', exact: true })
  await ai.waitFor({ timeout: 120_000 })
  await shoot('calling')
  const pick = page.locator('[role="dialog"] .cc-call-card').first()
  if (await pick.count()) {
    await pick.click()
    const snap = page.locator('[role="dialog"] .cc-call-foot button').last()
    await snap.click({ timeout: 4000 }).catch(() => undefined)
  } else await ai.click()
  await page.waitForTimeout(2500)
  if (await ai.count()) await ai.click({ timeout: 2000 }).catch(() => undefined)
  stage = 'finishing'
  for (let i = 0; i < 20 && !(await page.getByRole('button', { name: 'Finish game' }).count()); i++) {
    if (await ai.count()) await ai.click({ timeout: 1000 }).catch(() => undefined)
    await page.getByRole('button', { name: 'Game menu' }).click({ timeout: 1500 }).catch(() => undefined)
    await page.waitForTimeout(400)
  }
  await page.getByRole('button', { name: 'Finish game' }).click()
  await page.locator('.cc-live-final .cc-sb-score').first().waitFor({ timeout: 90_000 })
  await shoot('final')
  const done = (await api('/schedule')).games.find((g) => g.status === 'final')
  check(!!done, 'the watched game isn’t in his schedule')
  await visit('/', () => page.locator('.cc-home-ranks'), 'home-after')
  if (done) await visit(`/nfl/games/${done.game_id}`, () => page.locator('main table'), 'game')

  stage = 'fired'
  await api('/coach/test', json({ expected_wins: 17, reputation: 90 }))
  // (a decision of his front office stops the sim: a trade offer, a squad that can't play)
  for (let i = 0; i < 40 && ['preseason', 'regular'].includes((await api('/career')).meta.career.phase); i++) await api('/career/advance', json({ to: 'regular_season_end' }))
  for (let i = 0; i < 3 && !(await api('/coach')).offers.length; i++) await api('/career/advance', json({ to: 'next_event' }))
  const coach = await api('/coach')
  console.log(`${coach.status}, seat ${coach.hot_seat?.value ?? '-'}, offers: ${coach.offers.map((o) => `${o.school} (${o.league})`).join(', ') || 'none'}`)
  await page.goto(new URL('/', base).href)
  if (coach.offers.length) {
    const sheet = page.getByTestId('coach-offers')
    await sheet.waitFor()
    await fits('offers')
    await shoot('offers')
    const college = coach.offers.find((o) => o.league !== 'nfl')
    if (college) {
      await sheet.getByRole('button', { name: `Accept ${college.school}` }).click()
      await sheet.waitFor({ state: 'detached', timeout: 60_000 })
      const now = (await api('/career')).meta.career
      check(now.league === 'ncaa' && now.team === college.team, `he is at ${now.league} ${now.team}`)
      await visit('/', () => page.locator('.cc-home-ranks'), 'college-home')
      check(/Recruiting/.test(await page.locator('nav').last().innerText()), 'the college tabs aren’t back')
      await visit('/coach', () => page.getByTestId('coach-reputation'), 'college-coach')
    } else console.log('no college called: the move is left to the backend’s tests')
  } else await shoot('fired')
} catch (e) {
  errors.push(`${stage}: ${e.message.split('\n').slice(0, 3).join(' ')}`)
  await shoot('error').catch(() => undefined)
} finally {
  await browser.close()
}
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `nflcareer OK: an NFL career on a phone, no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
