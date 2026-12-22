// The NFL in the world (docs/NFL.md, N1), on the base world (no career), on a computer (1400×900) and a
// phone (440×900, touch):
// - Teams' league switch: FBS / FCS / NFL, kept in the address (?level=nfl); the NFL's 32 teams in eight
//   division cards (AFC East … NFC West), with the AFC / NFC picker;
// - an NFL team's page: its division in the banner, a roster with Age, Exp and College in place of Class
//   and Hometown, and its season (N2b: record, place, schedule) where a college team has its seasons;
// - a pro's page: his age and experience, his college (a link to the school's page when it is one of
//   the world's teams, which opens), and a note that his NFL stats by season come later;
// - the header's search finds NFL teams by name and nickname ("niners", "chiefs"), and still puts a
//   college team first on a tie ("miami");
// - on the phone, nothing wider than the screen and every tap target at least 44 px.
// The header's search is a career's, so a Classic career is started (in a free slot, else slot 3) first.
// Skipped, saying so, when the server's world has no NFL. Needs a throwaway server (its saves are
// temporary): it refuses :8400.
// Usage: node e2e/nflworld.mjs [base url] [screenshot dir]
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const [baseArg, outArg] = process.argv.slice(2).filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const world = await (await fetch(new URL('/api/world', base))).json()
if (!world.built || !world.teams_nfl) {
  console.log("the world has no NFL (cfbcoach build-world): skipping")
  process.exit(0)
}
const nfl = await (await fetch(new URL('/api/conferences?league=nfl', base))).json()
const nflTeams = nfl.conferences.flatMap((c) => c.teams)

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const text = (locator) => locator.evaluate((el) => el.textContent ?? '') // as written, not as styled (upper case)

// A career, for the header's search.
const free = (await (await fetch(new URL('/api/saves', base))).json()).slots.find((s) => !s.has_save) ?? { slot: 3 }
const started = await fetch(new URL('/api/career/new', base), {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ slot: free.slot, mode: 'classic', team: 'ohio-state', coach: 'Jordan Avery' }),
})
if (!started.ok) {
  console.error(`couldn't start a career: ${started.status} ${await started.text()}`)
  process.exit(1)
}
const shots = []
const LATER = 'A pro’s NFL stats by season arrive in a later update.'
let stage = 'starting' // where a walk is, for its errors

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)

async function shoot(page, name, full = false) {
  const file = path.join(out, `nflworld-${name}.png`)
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
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

async function walk(page, size, phone) {
  const at = phone ? (where) => fits(page, where) : async () => {}
  const rows = page.locator('a.cc-team-row')

  // Teams: the league switch, kept in the address.
  stage = 'teams'
  await page.goto(new URL('/world', base).href)
  await rows.first().waitFor()
  await page.getByRole('radio', { name: 'NFL' }).click()
  await page.waitForURL((url) => url.searchParams.get('level') === 'nfl')
  await page.waitForFunction((n) => document.querySelectorAll('a.cc-team-row').length === n, nflTeams.length)
  check((await rows.count()) === 32, `${size}: ${await rows.count()} NFL teams listed`)
  const titles = (await page.locator('section.cc-conf .cc-conf-title').evaluateAll((els) => els.map((el) => el.textContent ?? ''))).map((t) => t.trim())
  check(JSON.stringify(titles) === JSON.stringify(['AFC East', 'AFC North', 'AFC South', 'AFC West', 'NFC East', 'NFC North', 'NFC South', 'NFC West']), `${size}: the division cards are ${JSON.stringify(titles)}`)
  check(await page.getByText(/32 NFL teams/).isVisible(), `${size}: the teams page doesn't count the NFL's teams`)
  await at('teams (NFL)')
  await shoot(page, `${size}-teams`, !phone)
  await page.reload()
  await page.waitForFunction(() => document.querySelectorAll('a.cc-team-row').length === 32)
  check(await page.getByRole('radio', { name: 'NFL' }).isChecked(), `${size}: the NFL wasn't remembered after a reload`)
  // The page's own search, by an alias.
  stage = 'the teams search'
  await page.getByRole('main').getByRole('textbox', { name: 'Search teams' }).fill('niners')
  await page.waitForFunction(() => document.querySelectorAll('a.cc-team-row').length === 1)
  check((await rows.first().getAttribute('href')) === '/teams/san-francisco-49ers', `${size}: the teams page's search for "niners" found ${await rows.first().getAttribute('href')}`)
  await page.getByRole('main').getByRole('textbox', { name: 'Search teams' }).fill('')
  await page.waitForFunction(() => document.querySelectorAll('a.cc-team-row').length === 32)

  // An NFL team: its division, and a pro's roster.
  stage = 'the Chiefs'
  await page.locator('a.cc-team-row[href="/teams/kansas-city-chiefs"]').click()
  await page.waitForURL((url) => url.pathname === '/teams/kansas-city-chiefs')
  await page.locator('a.cc-roster-row').first().waitFor()
  check((await text(page.locator('.cc-team-banner-eyebrow'))).includes('AFC West · NFL'), `${size}: the Chiefs' banner doesn't say AFC West · NFL`)
  await page.getByRole('heading', { name: /^2026 season: / }).waitFor()
  check(await page.getByRole('region', { name: 'Schedule' }).isVisible(), `${size}: the Chiefs' page has no NFL schedule`)
  const head = (await text(page.locator('.cc-roster-cols'))).toUpperCase()
  if (!phone) {
    check(head.includes('AGE') && head.includes('EXP') && head.includes('COLLEGE') && !head.includes('CLASS') && !head.includes('HOMETOWN'), `${size}: the roster's columns are ${head.replace(/\s+/g, ' ')}`)
  } else {
    const sub = await page.locator('a.cc-roster-row .cc-roster-sub').first().innerText()
    check(/Age \d+/.test(sub) && /(season|Rookie)/.test(sub), `${size}: a pro's line on the roster says "${sub}"`)
  }
  check((await page.getByRole('combobox', { name: 'Class' }).count()) === 0, `${size}: an NFL roster offers a Class filter`)
  await at('an NFL team')
  await shoot(page, `${size}-team`)

  // A pro whose college is one of the world's teams: his page, then his college's.
  stage = 'a pro'
  const roster = (await (await fetch(new URL('/api/teams/kansas-city-chiefs', base))).json()).roster
  let linked = null
  for (const p of roster) {
    const detail = await (await fetch(new URL(`/api/players/${p.id}`, base))).json()
    if (detail.college_team) {
      linked = detail
      break
    }
  }
  check(linked, `${size}: none of the Chiefs' players went to one of the world's colleges`)
  if (linked) {
    await page.locator(`a.cc-roster-row[href="/players/${linked.id}"]`).click()
    await page.waitForURL((url) => url.pathname === `/players/${linked.id}`)
    await page.locator('.cc-player-head').waitFor()
    const headText = await text(page.locator('.cc-player-head'))
    check(new RegExp(`Age ${linked.age}`).test(headText), `${size}: his page doesn't give his age (${linked.age})`)
    check(/EXPERIENCE/i.test(headText) && /Madden NFL 27/.test(headText), `${size}: his page doesn't give his experience and Madden ratings`)
    check(await page.getByText(LATER).isVisible(), `${size}: a pro's page doesn't say the season comes later`)
    await at('a pro')
    await shoot(page, `${size}-player`)
    await page.getByTestId('player-college').click()
    await page.waitForURL((url) => url.pathname === `/teams/${linked.college_team.key}`)
    await page.locator('.cc-team-banner').waitFor()
    check((await text(page.locator('.cc-team-banner-eyebrow'))).match(/FBS|FCS/), `${size}: his college's page isn't a college team's`)
  }

  // The header's search: NFL teams by name and nickname; a college team first on a tie.
  stage = 'the header search'
  const find = async (query) => {
    await page.getByRole('button', { name: 'Search teams' }).click()
    const box = page.getByRole('dialog').getByRole('textbox', { name: 'Search teams' })
    await box.fill(query)
    const list = page.getByRole('list', { name: 'Teams found' })
    await list.waitFor()
    await settle(page)
    const found = await list.locator('a').evaluateAll((links) => links.map((a) => new URL(a.href).pathname.replace('/teams/', '')))
    return found
  }
  const niners = await find('niners')
  check(niners[0] === 'san-francisco-49ers', `${size}: "niners" found ${JSON.stringify(niners)}`)
  await at('the search (niners)')
  await shoot(page, `${size}-search`)
  await page.keyboard.press('Escape')
  const chiefs = await find('chiefs')
  check(chiefs[0] === 'kansas-city-chiefs', `${size}: "chiefs" found ${JSON.stringify(chiefs)}`)
  await page.keyboard.press('Escape')
  const miami = await find('miami')
  check(miami[0] === 'miami' && miami.includes('miami-dolphins'), `${size}: "miami" found ${JSON.stringify(miami)}`)
  await page.getByRole('dialog').locator('a[href="/teams/miami-dolphins"]').click()
  await page.waitForURL((url) => url.pathname === '/teams/miami-dolphins')
  await page.locator('a.cc-roster-row').first().waitFor()
  console.log(`${size}: NFL teams, the Chiefs, ${linked ? `${linked.first_name} ${linked.last_name} (${linked.college_team.school})` : 'no linked pro'}, the search: ok`)
}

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

console.log(`screenshots:\n${shots.join('\n')}`)
if (errors.length) {
  console.error(`ERRORS:\n${errors.join('\n')}`)
  process.exit(1)
}
console.log('NFL world checks passed')
