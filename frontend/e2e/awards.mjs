// The honours pages (M9) against the real backend (--real; there is no stand-in). Uses the career
// the server has loaded if a season of it has finished; otherwise starts a Classic career at FIU
// in slot 3 and sims a whole season and the rollover (the draft) through the API.
// Then on a computer (1400×900) and a phone (375×812, touch):
// - History: the four honours links;
// - Awards: the Heisman winner and vote (as the API has them), every national award's winner, the
//   All-America teams (first and second), a conference's players of the year;
// - NFL Draft: the year, round 1's 32 picks and the last round's, the school's picks and history;
// - Records: the FBS's lists, single-game and career, and the program's;
// - Hall of Fame: the user's coach's case.
// - History (the play-test): the program's totals with its conference titles, the season's
//   conference champion, and the seasons table's title-game column.
// Then, on the computer, the next season's first week is played and Home shows the Heisman watch;
// and once the committee's first ranking is out, Rankings → CFP shows the projected playoff (field and
// bracket, as the API has them) on both.
// On the phone nothing is wider than the screen and every tap target is at least 44 px.
// Usage: node e2e/awards.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('awards.mjs sims a season on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const post = (route, body) => api(route, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the honours")
  process.exit(0)
}
if (!(await fetch(new URL('/api/career', base))).ok) {
  await post('/career/new', { slot: 3, mode: 'classic', team: 'fiu', coach: 'Dale Pruitt' })
  console.log('started a Classic career at FIU in slot 3')
}
if ((await api('/awards')).seasons.length === 0) {
  const started = Date.now()
  await post('/career/advance', { to: 'next_season' })
  console.log(`a season and the rollover simmed in ${((Date.now() - started) / 1000).toFixed(1)} s`)
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []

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
  const file = path.join(out, `cfbcoach-honours-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** Click it in the middle of the screen, clear of the phone's tab bar. */
async function tap(locator) {
  await locator.evaluate((el) => el.scrollIntoView({ block: 'center' }))
  await locator.click()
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

const awards = await api('/awards')
const draft = await api('/draft')
const fbs = await api('/records?scope=fbs')

async function history(page, size, phone) {
  await page.goto(new URL('/history', base).href)
  const links = page.getByRole('navigation', { name: 'Honours' }).getByRole('link')
  await links.first().waitFor()
  check((await links.count()) === 4, `${size}, history: ${await links.count()} honours links`)
  const h = await api('/history')
  const tiles = page.getByRole('list', { name: 'Your program' }).getByRole('listitem')
  check((await tiles.count()) === 6, `${size}, history: ${await tiles.count()} program tiles`)
  const titles = (await tiles.filter({ hasText: 'Conference titles' }).locator('.cc-program-value').textContent())?.trim()
  check(titles === String(h.summary.conference_titles), `${size}, history: ${titles} conference titles shown, the API has ${h.summary.conference_titles}`)
  check((await page.locator('.cc-conf-champ').count()) === h.seasons.filter((x) => x.conference_champion).length, `${size}, history: trophies don't match the titles`)
  check(await page.getByRole('columnheader', { name: 'TITLE GAME' }).first().isVisible(), `${size}, history: no title-game column`)
  check((await page.locator('.cc-history-season summary .cc-history-champ').count()) >= 3 * h.champions.length, `${size}, history: a season without its conference champion`)
  if (phone) await fits(page, 'history')
  await shoot(page, `${size}-history`, !phone)
  console.log(`${size}: history ${h.summary.seasons} season(s), ${h.summary.conference_titles} conference title(s)`)
  await page.getByRole('link', { name: /^Awards/ }).click()
  await page.waitForURL('**/awards')
}

async function awardsPage(page, size, phone) {
  const where = (step) => `${size}, awards: ${step}`
  await page.goto(new URL('/awards', base).href)
  await page.getByRole('heading', { name: `${awards.season} awards` }).waitFor()
  const winner = awards.heisman[0].player.name
  check((await page.locator('.cc-heisman-name').textContent())?.trim() === winner, where(`the Heisman winner isn't ${winner}`))
  const vote = page.getByRole('list', { name: 'The Heisman vote' }).locator('li')
  check((await vote.count()) === awards.heisman.length, where(`${await vote.count()} in the vote, the API has ${awards.heisman.length}`))
  const cards = page.locator('.cc-award')
  check((await cards.count()) === awards.awards.length - 1, where(`${await cards.count()} award cards`))
  check((await page.locator('.cc-award .cc-honour').count()) >= awards.awards.length - 1, where('an award without a winner'))
  const aa = page.getByRole('list', { name: /^All-America teams: first team/ }).locator('li')
  check((await aa.count()) >= 25, where(`${await aa.count()} on the All-America first team`))
  await tap(page.getByRole('radiogroup', { name: 'All-America teams: which team' }).getByRole('radio', { name: '2nd team' }))
  await page.getByRole('list', { name: /^All-America teams: second team/ }).waitFor()
  check((await page.getByRole('list', { name: /players of the year$/ }).locator('li').count()) === 2, where('no conference players of the year'))
  if (phone) await fits(page, 'awards')
  await shoot(page, `${size}-awards`, !phone)
  console.log(`${size}: the ${awards.season} Heisman went to ${winner} (${awards.heisman[0].line}); ${await cards.count()} more awards`)
}

async function draftPage(page, size, phone) {
  const where = (step) => `${size}, draft: ${step}`
  await page.goto(new URL('/draft', base).href)
  await page.getByRole('heading', { name: `${draft.year} NFL Draft` }).waitFor()
  check((await page.getByRole('list', { name: 'Round 1' }).locator('li').count()) === 32, where('round 1 is not 32 picks'))
  const last = draft.rounds.at(-1)
  await tap(page.getByRole('radiogroup', { name: 'Round' }).getByRole('radio', { name: `Rd ${last.round}` }))
  const lastList = page.getByRole('list', { name: `Round ${last.round}` }).locator('li')
  await lastList.first().waitFor()
  check((await lastList.count()) === last.picks.length, where(`round ${last.round}: ${await lastList.count()} of ${last.picks.length} picks`))
  check(draft.rounds.reduce((n, r) => n + r.picks.length, 0) === 257, where('the API has not 257 picks'))
  check(await page.getByRole('heading', { name: `${draft.team.school}’s draft history` }).isVisible(), where('no draft history'))
  if (phone) await fits(page, 'draft')
  await shoot(page, `${size}-draft`)
  console.log(`${size}: the ${draft.year} draft opened with ${draft.rounds[0].picks[0].player.name}; ${draft.mine.length} from ${draft.team.school}`)
}

async function recordsPage(page, size, phone) {
  const where = (step) => `${size}, records: ${step}`
  await page.goto(new URL('/records?scope=fbs', base).href)
  await page.locator('.cc-record').first().waitFor()
  const game = fbs.kinds.find((k) => k.kind === 'game')
  check((await page.locator('.cc-record').count()) === game.stats.length, where(`${await page.locator('.cc-record').count()} categories`))
  const top = game.stats.find((s) => s.stat === 'pass_yds').entries[0]
  const shown = await page.locator('.cc-record[data-stat="pass_yds"] .cc-honour').first().getAttribute('aria-label')
  check(!!top && shown?.includes(top.player.name), where(`the passing-yards record shows "${shown}"`))
  await tap(page.getByRole('radiogroup', { name: 'Kind of record' }).getByRole('radio', { name: 'Career' }))
  await page.waitForURL('**kind=career**')
  await tap(page.getByRole('radiogroup', { name: 'Whose records' }).getByRole('radio').first())
  await page.waitForURL((u) => !u.search.includes('scope=fbs'))
  await page.locator('.cc-record').first().waitFor()
  if (phone) await fits(page, 'records')
  await shoot(page, `${size}-records`)
}

async function hallPage(page, size, phone) {
  await page.goto(new URL('/hall-of-fame', base).href)
  await page.getByRole('heading', { name: 'Hall of Fame', level: 2 }).waitFor()
  check(await page.locator('.cc-hall-case').isVisible(), `${size}, hall: no case for the user's coach`)
  if (phone) await fits(page, 'hall of fame')
  await shoot(page, `${size}-hall`)
  const hall = await api('/hall-of-fame')
  console.log(`${size}: Hall of Fame ${hall.players.length} players, ${hall.coaches.length} coaches; your coach ${hall.your_coach?.score} of ${hall.bar}`)
}

async function watch(page) {
  // The next season's first game week, then its games: Home shows the Heisman watch.
  for (let i = 0; i < 5 && (await api('/awards/watch')).players.length === 0; i++) await post('/career/advance', { to: 'week' })
  await page.goto(new URL('/', base).href)
  const list = page.getByRole('list', { name: 'Heisman watch' }).locator('li')
  await list.first().waitFor({ timeout: 30_000 })
  check((await list.count()) === 5, `desktop, home: ${await list.count()} on the Heisman watch`)
  await page.locator('#home-heisman').scrollIntoViewIfNeeded()
  await shoot(page, 'desktop-home-watch')
}

async function projection(page, size, phone) {
  const p = await api('/cfp-projection')
  await page.goto(new URL('/rankings?poll=cfp', base).href)
  const section = page.getByTestId('cfp-projection')
  await section.waitFor()
  // The field folds away on a phone (open on a computer): open it.
  const fold = page.locator('.cc-proj-fold')
  check((await fold.evaluate((el) => el.open)) === !phone, `${size}, projection: the field is ${phone ? 'open' : 'folded'}`)
  if (phone) await tap(fold.locator('summary'))
  const field = page.getByRole('list', { name: 'Projected field' }).locator('li')
  check((await field.count()) === p.cfp.teams, `${size}, projection: ${await field.count()} in the field, the API has ${p.cfp.teams}`)
  const first = (await field.first().locator('.cc-proj-school').textContent())?.trim()
  check(first === p.cfp.field[0].team.school, `${size}, projection: the 1 seed is ${first}`)
  check((await page.locator('.cc-proj-bye').count()) === p.cfp.field.filter((e) => e.bye).length, `${size}, projection: byes`)
  const games = page.getByRole('region', { name: 'Projected playoff bracket' }).locator('.cc-bracket-game')
  check((await games.count()) === p.cfp.rounds.reduce((n, r) => n + r.games.length, 0), `${size}, projection: ${await games.count()} bracket games`)
  if (phone) await fits(page, 'projection')
  await section.scrollIntoViewIfNeeded()
  await shoot(page, `${size}-cfp-projection`, !phone)
  console.log(`${size}: projected ${p.cfp.teams}-team playoff (${p.cfp.format}) from week ${p.week}, ${p.cfp.field[0].team.school} the 1 seed`)
}

const runs = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of runs) {
  const { browser, page } = await open(size, options)
  try {
    for (const step of [history, awardsPage, draftPage, recordsPage, hallPage]) {
      try {
        await step(page, size, phone)
      } catch (e) {
        errors.push(`${size}, ${step.name}: ${e.message.split('\n')[0]}`)
        await shoot(page, `${size}-${step.name}-failed`).catch(() => undefined)
      }
    }
    if (!phone) {
      try {
        await watch(page)
      } catch (e) {
        errors.push(`desktop, watch: ${e.message.split('\n')[0]}`)
      }
    }
  } finally {
    await browser.close()
  }
}

// The committee's first ranking of the season: then the projected playoff, on both.
try {
  for (let i = 0; i < 20 && !(await api('/cfp-projection')).cfp; i++) {
    if ((await api('/cfp-projection')).selected) break
    await post('/career/advance', { to: 'week' })
  }
  if ((await api('/cfp-projection')).cfp) {
    for (const [size, options, phone] of runs) {
      const { browser, page } = await open(size, options)
      try {
        await projection(page, size, phone)
      } catch (e) {
        errors.push(`${size}, projection: ${e.message.split('\n')[0]}`)
        await shoot(page, `${size}-projection-failed`).catch(() => undefined)
      } finally {
        await browser.close()
      }
    }
  } else errors.push('no committee ranking after 20 weeks: no projected playoff to check')
} catch (e) {
  errors.push(`projection: ${e.message.split('\n')[0]}`)
}

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `honours OK on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
