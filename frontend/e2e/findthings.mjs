// Finding things and getting back to them, against the real season backend (--real): a new Classic
// career (at the most prestigious program) in a free slot (else slot 3), a few weeks played through the API, then on a computer
// (1400×900) and a phone (375×812, touch):
// - the header's team search: "osu" offers Ohio State, Oklahoma State and Oregon State; "bama" puts
//   Alabama first; "San José" (an accent) finds San José State; a result opens the team's page;
// - ranks before names: "#N" on the scoreboard's top 25, the standings, the teams list, a ranked
//   team's page, a game's scoreboard, and the live viewer's scorebug and pre-game sheet;
// - Back that remembers: the standings' conference (a Power Four button, then "All conferences"
//   searched by abbreviation), the scoreboard's week and conference, the roster's sort, the
//   prospects' filters and the teams page's conference, each kept in the address and back after
//   Back from the page they opened;
// - on the phone, nothing wider than the screen and every tap target at least 44 px.
// Last, the user's game is opened live (pre-game sheet and scorebug); the server closes it two minutes
// after the browser leaves. Saves screenshots.
// Needs a throwaway server (its saves are temporary): it refuses :8400.
// Usage: node e2e/findthings.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('findthings.mjs plays a few real weeks on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const world = await (await fetch(new URL('/api/world', base))).json()
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping")
  process.exit(0)
}
// A free slot of the throwaway server, or (after the other checks have used them all) slot 3, as the
// later checks reuse it.
const free = (await (await fetch(new URL('/api/saves', base))).json()).slots.find((s) => !s.has_save) ?? { slot: 3 }

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
const api = async (route, body) => {
  const response = await fetch(new URL(`/api${route}`, base), body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined)
  if (!response.ok) throw new Error(`${route}: ${response.status} ${await response.text()}`)
  return response.json()
}

// --- The career: the base world's best program, a few weeks in -----------------------------------
const conferences = (await api('/conferences')).conferences
const best = conferences.flatMap((c) => c.teams).sort((a, b) => b.prestige - a.prestige)[0]
// A game left open live (an earlier run's) holds the career for two minutes after its viewer leaves.
for (let tries = 0; ; tries++) {
  try {
    await api('/career/new', { slot: free.slot, mode: 'classic', team: best.key, coach: 'Jordan Avery' })
    break
  } catch (e) {
    if (!String(e.message).includes('watched live') || tries >= 30) throw e
    await new Promise((resolve) => setTimeout(resolve, 5_000))
  }
}
for (let i = 0; i < 6; i++) await api('/career/advance', { to: 'week' }) // each stops on a game day
const ranks = (await api('/ranks')).ranks
const first = Object.entries(ranks).find(([, r]) => r === 1)?.[0]
check(Object.keys(ranks).length === 25 && first, `GET /api/ranks: ${JSON.stringify(ranks)}`)
const firstTeam = conferences.flatMap((c) => c.teams).find((t) => t.key === first)
const mineConf = conferences.find((c) => c.teams.some((t) => t.key === best.key))
console.log(`career at ${best.school} (${mineConf.short_name}); AP No. 1: ${firstTeam?.school}; my rank: ${ranks[best.key] ?? 'unranked'}`)

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
const shoot = async (page, name, full = false) => {
  await settle(page)
  const file = path.join(out, `cfbcoach-find-${name}.png`)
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
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

const params = (page) => Object.fromEntries(new URL(page.url()).searchParams)
const back = async (page) => {
  await page.goBack()
  await settle(page)
}

/** The header's search: what a few queries offer, then a result opened. */
async function search(page, size, phone) {
  const where = (step) => `${size}, search: ${step}`
  await page.goto(new URL('/', base).href)
  await page.locator('.cc-home-banner').waitFor({ timeout: 60_000 })
  if (phone) {
    const icon = page.getByRole('banner').getByRole('button', { name: 'Search teams' })
    const box = await icon.boundingBox()
    check(box && box.width >= 44 && box.height >= 44, `${where('the icon')}: ${JSON.stringify(box)}`)
    await fits(page, 'home with the search icon')
    await icon.click()
  } else {
    await page.keyboard.press('/') // the shortcut opens it on a computer
  }
  const dialog = page.getByRole('dialog', { name: 'Find a team' })
  const box = dialog.getByRole('textbox', { name: 'Search teams' })
  await box.waitFor()
  const found = async (query) => {
    await box.fill(query)
    const list = dialog.getByRole('list', { name: 'Teams found' })
    await list.waitFor({ timeout: 15_000 })
    return (await list.locator('.cc-team-row-school').allTextContents()).map((t) => t.replace(/^#\d+/, '').trim())
  }
  const osu = await found('osu')
  for (const school of ['Ohio State', 'Oklahoma State', 'Oregon State']) check(osu.includes(school), `${where('"osu"')}: no ${school} in ${osu.join(', ')}`)
  const bama = await found('bama')
  check(bama[0] === 'Alabama', `${where('"bama"')}: ${bama.join(', ')}`)
  const jose = await found('San José')
  check(jose[0] === 'San Jose State' || jose[0] === 'San José State', `${where('"San José"')}: ${jose.join(', ')}`)
  const fcs = await found('montana st')
  check(fcs.includes('Montana State'), `${where('an FCS school')}: ${fcs.join(', ')}`)
  if (phone) await fits(page, 'the search sheet')
  await shoot(page, `${size}-search`)
  await found('bama')
  await box.press('Enter')
  await page.waitForURL(/\/teams\/alabama/)
  await page.locator('.cc-team-banner').waitFor()
  await dialog.waitFor({ state: 'hidden', timeout: 5_000 }).catch(() => check(false, `${where('a result opened')}: the search is still open`))
}

/** "#N" before ranked teams' names. */
async function shownRanks(page, size, phone) {
  const where = (step) => `${size}, ranks: ${step}`
  await page.goto(new URL('/scoreboard', base).href)
  await page.locator('.cc-gc').first().waitFor({ timeout: 30_000 })
  const top = page.getByRole('region', { name: 'Top 25' })
  check((await top.locator('.cc-gc-rank').count()) > 0, `${where('scoreboard')}: no "#N" in the top 25`)
  const rankText = (await top.locator('.cc-gc-rank').first().textContent()) ?? ''
  check(/^#\d+$/.test(rankText.trim()), `${where('scoreboard')}: a rank reads "${rankText}"`)
  // A final game of a ranked team: its report's scoreboard has the rank too.
  const final = top.locator('a.cc-gc').first()
  if (await final.count()) {
    await final.click()
    await page.locator('.cc-scoreboard').waitFor({ timeout: 30_000 })
    const schools = (await page.locator('.cc-sb-school').allTextContents()).join(' | ')
    check(/#\d+ /.test(schools), `${where('a game page')}: no rank in "${schools}"`)
    if (phone) await fits(page, 'a game page')
    await shoot(page, `${size}-game`)
    await back(page)
  } else check(false, `${where('scoreboard')}: no final top-25 game to open`)

  await page.goto(new URL('/standings', base).href)
  await page.locator('.cc-tc-rank').first().waitFor({ timeout: 30_000 })
  await page.goto(new URL(`/teams/${first}`, base).href)
  await page.locator('.cc-team-banner').waitFor({ timeout: 30_000 })
  const banner = (await page.locator('.cc-team-banner-school').textContent()) ?? ''
  check(banner.startsWith('#1 '), `${where("the No. 1 team's page")}: "${banner}"`)
  await page.goto(new URL('/world', base).href)
  const row = page.locator('.cc-team-row').filter({ has: page.locator('.cc-team-row-school', { hasText: new RegExp(`^(#\\d+)?${firstTeam.school}$`) }) }).first()
  await row.waitFor({ timeout: 30_000 })
  check(((await row.locator('.cc-team-row-school').textContent()) ?? '').startsWith('#1'), `${where('the teams list')}: no #1 before ${firstTeam.school}`)
  await page.goto(new URL('/rankings', base).href)
  await page.locator('.cc-poll-row').first().waitFor()
  check((await page.locator('.cc-poll-row .cc-tc-rank').count()) === 0, `${where('rankings')}: the poll's rows repeat their rank before the name`)
}

/** The view kept in the address, and Back returning to it. */
async function remembers(page, size, phone) {
  const where = (step) => `${size}, back: ${step}`
  // Standings: a Power Four button, then a conference found by its abbreviation.
  await page.goto(new URL('/standings', base).href)
  const chips = page.getByRole('radiogroup', { name: 'Conference' })
  await chips.waitFor({ timeout: 30_000 })
  const labels = await chips.getByRole('radio').allTextContents()
  for (const label of ['All', mineConf.short_name, 'SEC', 'Big Ten', 'Big 12', 'ACC']) check(labels.includes(label), `${where('standings')}: no "${label}" button (${labels.join(', ')})`)
  await chips.getByRole('radio', { name: 'SEC' }).click()
  await page.waitForURL(/conference=sec/)
  check((await page.locator('.cc-stat-section, .cc-stat-table').filter({ hasText: 'SEC' }).count()) > 0, `${where('standings')}: the SEC table isn't shown`)
  const all = page.locator('.cc-conf-search input')
  await all.click()
  await all.fill('mwc')
  await page.getByRole('option', { name: /Mountain West/ }).click()
  await page.waitForURL(/conference=mountain-west/)
  if (phone) await fits(page, 'standings, Mountain West')
  await shoot(page, `${size}-standings`, !phone)
  await page.locator('a.cc-tc').first().click()
  await page.locator('.cc-team-banner').waitFor({ timeout: 30_000 })
  await back(page)
  check(params(page).conference === 'mountain-west', `${where('standings')}: ${page.url()}`)
  await page.locator('a.cc-tc').first().waitFor()
  check((await page.locator('.cc-conf-search input').inputValue()).includes('Mountain West'), `${where('standings')}: the picker lost Mountain West`)

  // Scoreboard: the week before, and the Big Ten.
  await page.goto(new URL('/scoreboard', base).href)
  await page.locator('.cc-gc').first().waitFor({ timeout: 30_000 })
  await page.getByRole('button', { name: 'The week before' }).click()
  await page.waitForURL(/week=/)
  const week = params(page).week
  await page.getByRole('radiogroup', { name: 'Conference' }).getByRole('radio', { name: 'Big Ten' }).click()
  await page.waitForURL(/conference=big-ten/)
  if (phone) await fits(page, 'scoreboard, Big Ten')
  await shoot(page, `${size}-scoreboard`, !phone)
  await page.locator('a.cc-gc').first().click()
  await page.locator('.cc-scoreboard').waitFor({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Back' }).first().click() // the page's own Back
  await page.locator('.cc-gc').first().waitFor()
  check(params(page).week === week && params(page).conference === 'big-ten', `${where('scoreboard')}: ${page.url()} (week ${week})`)

  // Roster: sorted by overall.
  await page.goto(new URL('/roster', base).href)
  await page.locator('a[href^="/players/"]').first().waitFor({ timeout: 30_000 })
  const sort = page.getByRole('radiogroup', { name: 'Sort roster' })
  if (await sort.count()) {
    await sort.getByRole('radio', { name: 'Overall' }).click()
    await page.waitForURL(/sort=overall/)
    await page.locator('a[href^="/players/"]').first().click()
    await page.waitForURL(/\/players\//)
    await back(page)
    check((await page.getByRole('radiogroup', { name: 'Sort roster' }).getByRole('radio', { name: 'Overall' }).getAttribute('aria-checked')) === 'true', `${where('roster')}: not sorted by overall after Back (${page.url()})`)
  } else check(false, `${where('roster')}: no sort`)

  // Recruiting: the prospects, quarterbacks.
  await page.goto(new URL('/recruiting?tab=prospects', base).href)
  const position = page.getByRole('combobox', { name: 'Position' })
  await position.waitFor({ timeout: 30_000 })
  await position.selectOption('QB')
  await page.waitForURL(/position=QB/)
  const prospect = page.getByRole('list', { name: 'Prospects' }).locator('a[href^="/recruiting/"]').first()
  await prospect.waitFor({ timeout: 30_000 })
  await prospect.click()
  await page.waitForURL(/\/recruiting\/\d+/)
  await back(page)
  check((await page.getByRole('combobox', { name: 'Position' }).inputValue()) === 'QB' && params(page).tab === 'prospects', `${where('prospects')}: ${page.url()}`)

  // The teams page: the Big 12's teams.
  await page.goto(new URL('/world', base).href)
  await page.getByRole('radiogroup', { name: 'Conference' }).getByRole('radio', { name: 'Big 12' }).click()
  await page.waitForURL(/conference=big-12/)
  check((await page.locator('.cc-conf').count()) === 1, `${where('teams')}: ${await page.locator('.cc-conf').count()} conferences shown for the Big 12`)
  if (phone) await fits(page, 'teams, Big 12')
  await page.locator('.cc-team-row').first().click()
  await page.locator('.cc-team-banner').waitFor({ timeout: 30_000 })
  await back(page)
  check(params(page).conference === 'big-12' && (await page.locator('.cc-conf').count()) === 1, `${where('teams')}: ${page.url()}`)
}

/** The user's game, live: the pre-game sheet's matchup and the scorebug have the ranks. */
async function live(page, size) {
  const where = (step) => `${size}, live: ${step}`
  const dash = await api('/dashboard')
  if (!dash.game_day || !dash.next_game) return check(false, `${where('game day')}: Continue didn't stop on a game day`)
  await page.goto(new URL('/', base).href)
  await page.getByRole('region', { name: /Game day/ }).getByRole('button', { name: 'Watch' }).click()
  await page.waitForURL(/\/live\//, { timeout: 60_000 })
  const matchup = page.locator('.cc-pregame-matchup')
  await matchup.waitFor({ timeout: 60_000 })
  const text = (await matchup.textContent()) ?? ''
  const side = (s) => dash.next_game[s]
  for (const s of ['home', 'away']) {
    const want = `${ranks[side(s).key] ? `#${ranks[side(s).key]} ` : ''}${side(s).school}`
    check(text.includes(want), `${where('pre-game')}: "${text}" lacks "${want}"`)
  }
  await shoot(page, `${size}-pregame`)
  await page.getByRole('button', { name: 'Kick off' }).click()
  const bug = page.locator('.cc-bug, .cc-fv-bug').first() // the field view's own bug, or the detailed view's
  await bug.waitFor({ timeout: 60_000 })
  const label = (await bug.getAttribute('aria-label')) ?? ''
  const mine = ranks[best.key]
  check(!mine || label.includes(`#${mine} `), `${where('scorebug')}: "${label}" lacks #${mine}`)
  await shoot(page, `${size}-scorebug`)
}

const desk = await open('desktop', { viewport: { width: 1400, height: 900 } })
try {
  await search(desk.page, 'desktop', false)
  await shownRanks(desk.page, 'desktop', false)
  await remembers(desk.page, 'desktop', false)
} catch (e) {
  errors.push(`desktop: ${e.message}`)
  await shoot(desk.page, 'desktop-failed').catch(() => undefined)
} finally {
  await desk.browser.close()
}

const phone = await open('phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } })
try {
  await search(phone.page, 'phone', true)
  await shownRanks(phone.page, 'phone', true)
  await remembers(phone.page, 'phone', true)
  await live(phone.page, 'phone')
} catch (e) {
  errors.push(`phone: ${e.message}`)
  await shoot(phone.page, 'phone-failed').catch(() => undefined)
} finally {
  await phone.browser.close()
}

console.log(`screenshots:\n${shots.join('\n')}`)
if (errors.length) {
  console.error(`ERRORS:\n${errors.join('\n')}`)
  process.exit(1)
}
console.log('find-things checks passed')
