// The career pages (M3), on a computer (1400×900) and on a phone (375×812, touch): a new career from
// the start page (Classic, the school from the FBS list, the coach's name, Start) to Home; Continue,
// whose summary opens, then "Sim to my next game" from its menu; the schedule and the game it opens
// (the whole report); the scoreboard and a game rebuilt from its box score (no plays, drives or
// scoring tabs); the rankings (AP, Coaches, CFP, another week); the standings (all, then one
// conference); the settings (the playoff's size, saved); the roster. On the phone, on every page:
// nothing wider than the 375 px screen, every tap target at least 44 px, and Continue in the header.
// Saves a screenshot of each page.
//
// Unless --real is given, the career's API is answered from e2e/fixtures/career (a made-up Georgia
// career: docs/SEASON.md's shapes), keeping its own state (no career, then one; each Continue), so
// this runs whatever state the season backend is in; the world's own routes (teams, conferences)
// come from the server. With --real, the server plays the season, in a slot of its temporary saves.
// Skipped, saying so, while the server's world isn't built.
// Usage: node e2e/career.mjs [base url] [screenshot dir] [--real]
// (defaults: the throwaway server on :8465, and the system's temporary folder)
import { readFile } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
const real = args.includes('--real')
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const fixture = async (name) => JSON.parse(await readFile(new URL(`./fixtures/${name}`, import.meta.url), 'utf8'))
const COACH = 'Jordan Avery'
const SCHOOL = { search: 'Georgia', option: 'Georgia Bulldogs', school: 'Georgia' }

const world = await (await fetch(new URL('/api/world', base))).json()
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the career pages")
  process.exit(0)
}
if (real) {
  // A real career needs the season backend: say so at once rather than time out on the page.
  const openings = await fetch(new URL('/api/career/openings', base))
  if (openings.status === 404 || openings.status === 405) {
    console.error(`ERRORS:\nthe server has no career API yet: GET /api/career/openings answered ${openings.status}`)
    process.exit(1)
  }
  const career = await fetch(new URL('/api/career', base))
  if (career.ok) {
    console.error('ERRORS:\nthe server already has a career loaded: --real starts a new one in slot 1 of an empty throwaway server')
    process.exit(1)
  }
}

const F = {}
for (const name of ['career-meta', 'openings', 'dashboard-0', 'dashboard-1', 'dashboard-2', 'advance-1', 'advance-2', 'schedule-0', 'schedule-2',
  'scoreboard-0', 'scoreboard-1', 'scoreboard-2', 'standings-0', 'standings-2', 'rankings-ap', 'rankings-coaches', 'rankings-cfp',
  'game-101', 'game-201', 'settings', 'practice', 'coach', 'awards-watch']) {
  F[name] = await fixture(`career/${name}.json`)
}
const playbooks = await fixture('playbooks.json')

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const sizes = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of sizes) {
  if (real && size === 'phone') break // one real career per server: its slot isn't empty any more
  const browser = await chromium.launch()
  try {
    await walk(size, await browser.newContext(options), phone)
  } catch (e) {
    errors.push(`${size}: ${e instanceof Error ? e.message : String(e)}`)
  }
  await browser.close()
}
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `career pages OK on ${real ? 'a computer (real season)' : 'a computer and a phone (the fixtures)'}, no browser errors`)
if (errors.length) process.exit(1)

/** The career's API from the fixtures, with its own state: no career until one is started, then each
 * Continue moves it on (preseason → Week 0 → Week 1 played). */
async function standIn(page, requests) {
  const state = { career: null, step: 0, settings: { ...F.settings }, practice: F.practice.focus }
  const json = (route, body, status = 200) => route.fulfill({ status, json: body })
  const careerMeta = () => ({ ...F['career-meta'], ...F[`dashboard-${state.step}`].career, coach: state.career.coach, settings: state.settings })
  await page.route(
    (url) => url.pathname.startsWith('/api/') && !/^\/api\/(health|game|world|conferences|players)(\/|$)|^\/api\/teams\/[^/]+$/.test(url.pathname),
    async (route) => {
      const request = route.request()
      const url = new URL(request.url())
      const p = url.pathname.replace(/^\/api/, '')
      const method = request.method()
      requests.push(`${method} ${p}${url.search}`)
      if (p === '/playbooks') return json(route, playbooks)
      if (p === '/saves' && method === 'GET') {
        return json(route, {
          slots: [1, 2, 3].map((slot) => (slot === 1 && state.career
            ? { slot, has_save: true, has_autosave: state.step > 0, saved_at: '2026-12-02T15:00:00+00:00', meta: { career: careerMeta() } }
            : { slot, has_save: false, has_autosave: false, saved_at: null, meta: {} })),
        })
      }
      if (p === '/career/new' && method === 'POST') {
        const body = request.postDataJSON()
        check(body.slot === 1 && body.mode === 'classic' && body.team === 'georgia' && body.coach === COACH && !body.opening,
          `POST /career/new asked for ${JSON.stringify(body)}`)
        state.career = { coach: body.coach }
        return json(route, { slot: 1, meta: { schema_version: 3, career: careerMeta() } })
      }
      if (p === '/career/starting') return json(route, null) // the start is instant here
      if (!state.career) return json(route, { detail: 'no career loaded' }, 409)
      if (p === '/career' && method === 'GET') return json(route, { slot: 1, meta: { schema_version: 3, career: careerMeta() } })
      if (p === '/career/openings') return json(route, F.openings)
      if (p === '/career/advance' && method === 'POST') {
        const { to } = request.postDataJSON()
        state.step = Math.min(2, state.step + 1)
        check(to === (state.step === 1 ? 'week' : 'user_game'), `advance ${state.step} asked to go to "${to}"`)
        return json(route, F[`advance-${state.step}`])
      }
      if (p === '/career/save' && method === 'POST') return json(route, { ok: true })
      if (p === '/dashboard') {
        const d = F[`dashboard-${state.step}`]
        return json(route, { ...d, career: { ...d.career, coach: state.career.coach, settings: state.settings } })
      }
      if (p === '/schedule') return json(route, F[state.step === 2 ? 'schedule-2' : 'schedule-0'])
      if (p === '/scoreboard') {
        const week = url.searchParams.has('week') ? Number(url.searchParams.get('week')) : state.step === 2 ? 1 : 0
        return json(route, week === 1 ? F['scoreboard-1'] : week === 0 ? F['scoreboard-0'] : { ...F['scoreboard-2'], week })
      }
      if (p === '/standings') return json(route, F[state.step === 2 ? 'standings-2' : 'standings-0'])
      // A team's recent moves (the team page): none in the stand-in.
      const moves = p.match(/^\/teams\/([^/]+)\/moves$/)
      if (moves) {
        const rows = F['rankings-ap'].rows
        return json(route, { team: (rows.find((r) => r.team.key === moves[1]) ?? rows[0]).team, moves: [] })
      }
      // Ranks before names: the AP poll's ranks by team (the fixture's, every step).
      if (p === '/ranks') {
        const ap = F['rankings-ap']
        return json(route, { season: ap.season, week: ap.week, label: `Week ${ap.week}`, ranks: Object.fromEntries(ap.rows.map((r) => [r.team.key, r.rank])) })
      }
      if (p === '/rankings') {
        const poll = url.searchParams.get('poll') ?? 'ap'
        const data = F[`rankings-${poll}`]
        const week = url.searchParams.has('week') ? Number(url.searchParams.get('week')) : data.week
        // The first week is the preseason poll: nobody had a rank before it.
        return json(route, week === data.week ? data : { ...data, week, rows: data.rows.map((r) => ({ ...r, previous: null })) })
      }
      const game = /^\/games\/(\d+)$/.exec(p)
      if (game) return F[`game-${game[1]}`] ? json(route, F[`game-${game[1]}`]) : json(route, { detail: `no game ${game[1]}` }, 404)
      const seasons = /^\/teams\/([^/]+)\/seasons$/.exec(p)
      if (seasons) return json(route, { team: F['schedule-0'].team, seasons: [] }) // nothing finished in the first season
      if (p === '/settings' && method === 'GET') return json(route, state.settings)
      if (p === '/settings' && method === 'PUT') {
        state.settings = { ...state.settings, ...request.postDataJSON() }
        return json(route, state.settings)
      }
      // M6: Home shows the week's practice focus.
      if (p === '/practice' && method === 'GET') return json(route, { ...F.practice, focus: state.practice })
      if (p === '/practice' && method === 'PUT') {
        state.practice = request.postDataJSON().focus
        return json(route, { ...F.practice, focus: state.practice })
      }
      // M9: Home's coach card (the hot seat) and its Heisman watch (empty before any games).
      if (p === '/coach' && method === 'GET') return json(route, { ...F.coach, name: state.career.coach })
      if (p === '/awards/watch') return json(route, F['awards-watch'])
      // The projected playoff under Rankings → CFP: none before the committee's first ranking.
      if (p === '/cfp-projection') return json(route, { season: 2026, selected: false, week: null, cfp: null, champions: [] })
      // The calendar: Continue's menu reads its "Sim to" days (none in the stand-in).
      if (p === '/calendar') {
        const meta = careerMeta()
        return json(route, { season: 2026, today: meta.game_date, phase: meta.phase, start: '2026-07-01', end: '2027-07-01', last_stop: '2027-02-03', game_day: null, games: [], dates: [], targets: [] })
      }
      return json(route, { detail: `the stand-in has no ${method} ${p}` }, 404)
    },
  )
}

async function walk(size, context, phone) {
  const page = await context.newPage()
  const where = (step) => `${size}, ${step}`
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  // With no career loaded, the page's request for one gets a 409, as intended.
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  const requests = []
  if (!real) await standIn(page, requests)

  // Let what's moving finish first: a sheet closing still has its buttons on screen, part way through.
  const settle = () => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
  const shots = []
  const shoot = async (name) => {
    await settle()
    const file = path.join(out, `cfbcoach-career-${size}-${name}.png`)
    // The phone's are of the screen only: in Chromium a full-page screenshot turns off (pointer: coarse).
    await page.screenshot({ path: file, fullPage: !phone })
    shots.push(file)
  }
  // On the phone: the page never scrolls sideways, everything tappable is at least 44 px, and
  // Continue is in the header.
  const at = async (step) => {
    if (!phone) return
    await settle()
    const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
    check(scroll <= inner, `${where(step)}: the page is ${scroll}px wide on a ${inner}px screen`)
    const small = await page.evaluate(() =>
      [...document.querySelectorAll('button, a[href], input, select, textarea, [role="button"], [role="tab"], [role="radio"], [role="switch"], [role="menuitem"]')]
        .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
        .map((el) => [el, el.getBoundingClientRect()])
        // 43.9: a 44 px target can measure 43.99 at a phone's 3x scale while a sheet slides in
        .filter(([, box]) => box.width < 43.9 || box.height < 43.9)
        .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" (${String(el.className).split(' ').find((c) => c.startsWith('cc-') || c.startsWith('mantine-')) ?? el.tagName.toLowerCase()}) is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
    )
    for (const problem of small) errors.push(`${where(step)}: ${problem}`)
  }
  const header = page.locator('.mantine-AppShell-header')
  // A page of the career's menu: the side menu on a computer; the tab bar, or More, on a phone.
  const go = async (label, url) => {
    if (!phone) await page.locator('.mantine-AppShell-navbar').getByText(label, { exact: true }).click()
    else {
      const tab = page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: label, exact: true })
      if (await tab.count()) await tab.click()
      else {
        await page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: 'More' }).click()
        await page.getByRole('dialog').getByRole('button', { name: label, exact: true }).click()
      }
    }
    await page.waitForURL(url)
  }

  // A new career from the start page: Classic, Georgia, the coach's name, Start.
  await page.goto(new URL('/', base).href)
  await page.getByRole('heading', { name: 'CFB Coach', level: 1 }).waitFor()
  await page.getByRole('button', { name: 'New career in slot 1' }).click()
  const flow = page.getByRole('dialog')
  await flow.getByText('Step 1 of 4').waitFor()
  await at('new career: mode')
  await shoot('new-mode')
  const next = flow.getByRole('button', { name: 'Next' })
  check(await next.isDisabled(), `${where('new career')}: Next works before a mode is picked`)
  await flow.getByRole('radio', { name: /^Classic/ }).click()
  await next.click()
  await flow.getByText('Step 2 of 4').waitFor()
  // The school: a dropdown you can type in, FBS only, strongest first; the school picked shows below.
  const schoolBox = flow.getByRole('combobox', { name: 'School' })
  await schoolBox.click()
  const schools = page.getByRole('option')
  await schools.first().waitFor()
  const offered = await page.locator('.cc-team-select-detail').allTextContents()
  check(offered.length > 100 && offered.length < 160, `${where('new career: school')}: ${offered.length} schools offered for a Classic career (FBS only)`)
  const ovr = offered.map((d) => Number(/OVR (\d+)/.exec(d)?.[1] ?? 0))
  check(ovr.every((v, i) => i === 0 || v <= ovr[i - 1]), `${where('new career: school')}: the schools aren't strongest first (${ovr.slice(0, 8).join(', ')}…)`)
  await schoolBox.fill(SCHOOL.search)
  await schools.filter({ has: page.locator('.cc-team-select-name', { hasText: new RegExp(`^${SCHOOL.school}$`) }) }).click()
  await flow.getByTestId('picked-school').filter({ hasText: SCHOOL.school }).waitFor()
  await at('new career: school')
  await shoot('new-school')
  await next.click()
  await flow.getByRole('textbox', { name: 'Your name' }).fill(COACH)
  await next.click()
  await flow.getByText('Step 4 of 4').waitFor()
  await flow.getByText(`Coach ${COACH}`).waitFor()
  const picked = flow.locator('.cc-new-school-name')
  await picked.waitFor()
  check((await picked.textContent())?.trim() === SCHOOL.school, `${where('new career: start')}: the summary names ${await picked.textContent()}, not ${SCHOOL.school}`)
  await at('new career: start')
  await shoot('new-start')
  await flow.getByRole('button', { name: 'Start career' }).click()

  // Home: the team, Continue, the games, the tables, the news.
  await page.waitForURL((url) => url.pathname === '/')
  const banner = page.locator('.cc-home-banner')
  await banner.waitFor({ timeout: 30_000 })
  check((await banner.textContent()).includes(SCHOOL.school), `${where('home')}: the header doesn't name ${SCHOOL.school}`)
  check(await header.getByRole('button', { name: 'Continue', exact: true }).isVisible(), `${where('home')}: no Continue in the header`)
  await page.locator('.cc-top25-row').first().waitFor()
  const top25 = await page.locator('.cc-top25-row').count()
  check(top25 === 10, `${where('home')}: ${top25} teams of the top 25 shown at first, not 10`)
  await page.getByRole('button', { name: /^Show all/ }).click()
  check((await page.locator('.cc-top25-row').count()) === 25, `${where('home')}: "Show all" doesn't show 25`)
  await at('home')
  await shoot('home')

  // Continue: the summary sheet; then "Sim to my next game" from its menu, and the result.
  const hero = page.locator('.cc-home-continue')
  await hero.getByRole('button', { name: /^Continue/ }).click()
  let sheet = page.getByRole('dialog')
  await sheet.getByRole('button', { name: 'Done' }).waitFor()
  check(await sheet.getByText(/the season starts next|open date/).isVisible(), `${where('continue')}: the first summary doesn't say no games were played`)
  await at('continue: summary')
  await shoot('summary-1')
  await sheet.getByRole('button', { name: 'Done' }).click()
  await sheet.waitFor({ state: 'hidden' })
  await hero.getByRole('button', { name: 'More ways to continue' }).click()
  const menu = page.getByRole('menu')
  await menu.getByRole('menuitem', { name: 'Sim to end of regular season' }).waitFor()
  await at('continue: menu')
  await menu.getByRole('menuitem', { name: 'Sim to my next game' }).click()
  sheet = page.getByRole('dialog')
  await sheet.locator('.cc-gc').first().waitFor()
  const played = await sheet.locator('.cc-gc').count()
  check(played >= 1, `${where('sim to my next game')}: the summary shows ${played} games of yours`)
  // The headlines: a closed section, its one line in its header; opened, the stories.
  const headlines = sheet.getByRole('button', { name: /^Headlines/ })
  check(await headlines.isVisible(), `${where('sim to my next game')}: no headlines section in the summary`)
  check((await headlines.getAttribute('aria-expanded')) === 'false', `${where('sim to my next game')}: the headlines are open to start with`)
  await headlines.click()
  await sheet.locator('.cc-headlines li').first().waitFor()
  check((await sheet.locator('.cc-headlines li').count()) >= 1, `${where('sim to my next game')}: no headlines in the summary`)
  await at('sim to my next game: summary')
  await shoot('summary-2')
  await sheet.getByRole('button', { name: 'Done' }).click()
  await sheet.waitFor({ state: 'hidden' })
  // Every page's data is fetched again: Home shows the game just played.
  await page.locator('section[aria-labelledby="home-last"] .cc-gc[data-link]').waitFor()
  if (real) {
    // Sim played his game alone: Continue plays the rest of its day, then stops on his next game day
    // (before any of its games) with the game-day card, unless a week without a game of his comes first.
    await hero.getByRole('button', { name: /^Continue/ }).click()
    sheet = page.getByRole('dialog')
    await sheet.getByRole('button', { name: 'Done' }).waitFor()
    await sheet.getByRole('button', { name: 'Done' }).click()
    await sheet.waitFor({ state: 'hidden' })
    const card = page.locator('.cc-gameday')
    const dash = await (await fetch(new URL('/api/dashboard', base))).json()
    check(dash.game_day === (await card.isVisible()), `${where('game day')}: the game-day card ${dash.game_day ? 'is missing' : 'shows off game day'}`)
    if (dash.game_day) {
      check(await card.getByRole('button', { name: 'Watch' }).isVisible() && await card.getByRole('button', { name: 'Sim' }).isVisible(), `${where('game day')}: no Watch and Sim`)
      check(dash.next_game.status === 'scheduled', `${where('game day')}: the game is already played`)
      await at('game day')
      await shoot('gameday')
    }
  }

  // Schedule: the season week by week; the game played opens its whole report.
  await go('Schedule', (url) => url.pathname === '/schedule')
  const rows = page.locator('.cc-schedule > li')
  await rows.first().waitFor()
  const schedule = real ? null : F['schedule-2']
  if (schedule) {
    const weeks = new Set(schedule.games.map((g) => g.week))
    const span = Math.max(...weeks) - Math.min(...weeks) + 1
    check((await rows.count()) === span, `${where('schedule')}: ${await rows.count()} rows for ${span} weeks`)
    check((await page.locator('.cc-sched-bye').count()) === span - weeks.size, `${where('schedule')}: the open dates aren't shown`)
  }
  const result = page.locator('a.cc-sched-row[data-final] .cc-sched-result').first()
  check(/^[WL] \d+–\d+/.test((await result.innerText()).trim()), `${where('schedule')}: a result reads "${(await result.innerText()).trim()}"`)
  await at('schedule')
  await shoot('schedule')
  await page.locator('a.cc-sched-row[data-final]').first().click()
  await page.waitForURL((url) => url.pathname.startsWith('/games/'))
  await page.locator('.cc-scoreboard').waitFor()
  const tabs = () => page.getByRole('radiogroup', { name: 'Game report' }).getByRole('radio').allInnerTexts()
  const full = await tabs()
  check(full.join(',') === 'Box,Players,Plays,Drives,Scoring', `${where('your game')}: the tabs are ${full.join(', ')}`)
  await page.getByRole('radiogroup', { name: 'Game report' }).getByRole('radio', { name: 'Plays' }).click()
  await page.waitForURL((url) => url.searchParams.get('tab') === 'plays')
  await page.locator('[data-play]').first().waitFor()
  await at('your game')
  await shoot('game')

  // Scoreboard: a week's games, the top 25 first; a game that isn't yours has the box score only.
  await go('Scoreboard', (url) => url.pathname === '/scoreboard')
  await page.locator('.cc-game-grid .cc-gc').first().waitFor()
  const sections = (await page.locator('.cc-board .cc-stat-title').allTextContents()).map((t) => t.trim())
  check(sections[0]?.startsWith('Top 25'), `${where('scoreboard')}: the first section is "${sections[0]}", not the top 25`)
  check(await page.getByRole('combobox', { name: 'Week' }).isVisible(), `${where('scoreboard')}: no week picker`)
  await at('scoreboard')
  await shoot('scoreboard')
  const other = page.locator('.cc-game-grid a.cc-gc:not([data-mine])').first()
  await other.click()
  await page.waitForURL((url) => url.pathname.startsWith('/games/'))
  await page.locator('.cc-scoreboard').waitFor()
  const rebuilt = await tabs()
  if (!real) check(rebuilt.join(',') === 'Box,Players', `${where('rebuilt game')}: the tabs are ${rebuilt.join(', ')}, not Box and Players`)
  check(rebuilt.includes('Box') && rebuilt.includes('Players'), `${where('rebuilt game')}: no Box or Players tab`)
  await at('rebuilt game')
  await shoot('game-rebuilt')

  // Rankings: AP, Coaches and CFP, another week.
  await go('Rankings', (url) => url.pathname === '/rankings')
  const pollRows = page.locator('.cc-poll-row')
  await pollRows.first().waitFor()
  check((await pollRows.count()) === 25, `${where('rankings')}: ${await pollRows.count()} teams in the AP poll`)
  check(await page.getByText('Others receiving votes').isVisible(), `${where('rankings')}: no others receiving votes`)
  await at('rankings')
  await shoot('rankings')
  const polls = page.getByRole('radiogroup', { name: 'Poll' })
  await polls.getByRole('radio', { name: 'Coaches' }).click()
  await page.waitForURL((url) => url.searchParams.get('poll') === 'coaches')
  await page.locator('ol[aria-label^="Coaches"]').waitFor()
  const weekPick = page.getByRole('combobox', { name: 'Week' })
  const options = await weekPick.locator('option').count()
  if (options > 1) {
    await weekPick.selectOption({ index: 0 })
    await page.waitForURL((url) => url.searchParams.has('week'))
    await page.locator('ol[aria-label$="week 0"], ol[aria-label*="week"]').first().waitFor()
  }
  await polls.getByRole('radio', { name: 'CFP' }).click()
  await page.waitForURL((url) => url.searchParams.get('poll') === 'cfp')
  await page.locator('.cc-poll, :text("committee hasn’t released")').first().waitFor()
  await at('rankings (CFP)')

  // Standings: every conference stacked, then one.
  await go('Standings', (url) => url.pathname === '/standings')
  const tables = page.locator('.cc-stat-section')
  await tables.first().waitFor()
  const all = await tables.count()
  check(all >= 2, `${where('standings')}: ${all} conferences stacked`)
  // The conference picker: All, then the user's own conference one tap away.
  await page.getByRole('radiogroup', { name: 'Conference' }).getByRole('radio').nth(1).click()
  await page.waitForURL((url) => url.searchParams.has('conference'))
  check((await tables.count()) === 1, `${where('standings')}: ${await tables.count()} tables for one conference`)
  if (!real) check((await page.locator('.cc-stat-table tr[data-mine]').count()) === 1, `${where('standings')}: the player's team isn't marked`)
  await at('standings')
  await shoot('standings')

  // Settings: the playoff's size, saved.
  await go('Settings', (url) => url.pathname === '/settings')
  const format = page.getByRole('radiogroup', { name: 'Playoff format' })
  await format.getByRole('radio', { name: '24 teams' }).click()
  await page.getByText('Saved.').waitFor()
  check((await format.getByRole('radio', { name: '24 teams' }).getAttribute('aria-checked')) === 'true', `${where('settings')}: 24 teams isn't picked`)
  if (!real) check(requests.includes('PUT /settings'), `${where('settings')}: the format wasn't saved`)
  await at('settings')
  await shoot('settings')

  // Roster: the career's team, from the world.
  await go('Roster', (url) => url.pathname === '/roster')
  await page.locator('.cc-team-banner').waitFor()
  check((await page.locator('.cc-team-banner').textContent()).includes(SCHOOL.school), `${where('roster')}: the roster isn't ${SCHOOL.school}'s`)
  await page.locator('a.cc-roster-row').first().waitFor()
  await at('roster')
  await shoot('roster')

  console.log(`${size}: ${shots.length} screenshots, ${requests.length} API calls answered by the stand-in; ${shots.join(' ')}`)
  await context.close()
}
