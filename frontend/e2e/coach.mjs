// The coach career (M9) against the real backend (--real; there is no stand-in). The server must run
// with CFBCOACH_TEST_HOOKS=1 (`just test-server` does), for POST /api/coach/test.
// Starts a coach career at one of the openings in slot 3, then:
// - the hook sets the athletic director's expectations out of reach (30 wins) and the coach's
//   reputation high (95), so the season gets him fired and other schools still want him;
// - Home shows the hot seat, the Coach page his reputation and contract (computer, 1400×900);
// - the season is played to its end: Continue stops at the coaching carousel, where he is fired
//   (checked against the API: out of work, the season in his history as "fired", the buyout in
//   his old school's ledger);
// - the offers sheet comes up; one offer is declined if there are two or more, then one accepted:
//   the career moves to that school (the API's career and coach, Home's header, the Coach page);
// - on a phone (375×812, touch) the Coach page fits the screen with 44 px tap targets.
// Saves screenshots.
// Usage: node e2e/coach.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('coach.mjs starts and plays a career on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const json = (body) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping coach")
  process.exit(0)
}
const openings = (await api('/career/openings')).openings
const first = openings[0]
await fetch(new URL('/api/saves/3', base), { method: 'DELETE' }) // a throwaway server's slot (target.mjs)
await api('/career/new', json({ slot: 3, mode: 'coach', team: null, coach: 'Mack Hollis', opening: first.key }))
console.log(`started a coach career at ${first.school} in slot 3`)
const hook = await fetch(new URL('/api/coach/test', base), json({ expected_wins: 30, reputation: 95 }))
if (hook.status === 404) {
  console.error('coach.mjs needs the test hooks: start the server with CFBCOACH_TEST_HOOKS=1 (`just test-server`)')
  process.exit(1)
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
  const file = path.join(out, `cfbcoach-coach-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"], [role="switch"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

async function answered(page, method, route, act) {
  const match = (r) => r.request().method() === method && new URL(r.url()).pathname.startsWith(`/api${route}`)
  const [response] = await Promise.all([page.waitForResponse(match, { timeout: 60_000 }), act()])
  check(response.ok(), `${method} /api${route} answered ${response.status()}: ${await response.text().catch(() => '')}`)
  return response
}

async function computer() {
  const { browser, page } = await open('desktop', { viewport: { width: 1400, height: 900 } })
  try {
    // Before the season: the hot seat on Home, the Coach page.
    await page.goto(new URL('/', base).href)
    await page.getByTestId('home-coach').waitFor()
    const before = await api('/coach')
    check(before.status === 'employed' && before.team === first.key, `the coach isn't at ${first.key}: ${before.status} ${before.team}`)
    check(before.hot_seat && before.hot_seat.expected_wins === 30, `the hook's 30 expected wins aren't in the hot seat: ${JSON.stringify(before.hot_seat)}`)
    check((await page.getByTestId('hot-seat-label').textContent()) === before.hot_seat.label, 'Home shows another hot seat label')
    await shoot(page, 'desktop-home')
    await page.goto(new URL('/coach', base).href)
    await page.getByTestId('coach-reputation').waitFor()
    check((await page.getByTestId('coach-reputation').textContent()) === '95', 'the Coach page shows another reputation')
    check((await page.getByTestId('coach-school').textContent()) === first.school, 'the Coach page shows another school')
    await shoot(page, 'desktop-coach')

    // The season, to its end: Continue stops at the carousel, where he is fired.
    await page.goto(new URL('/', base).href)
    await page.getByTestId('home-coach').waitFor()
    const played = await api('/career/advance', json({ to: 'season_end' }))
    console.log(`played to ${played.date} (${played.phase})`)
    const fired = await api('/coach')
    check(fired.status === 'unemployed', `not fired after the season: ${fired.status}, hot seat ${JSON.stringify(fired.hot_seat)}`)
    check(fired.history[0]?.outcome === 'fired', `the season isn't in his history as fired: ${JSON.stringify(fired.history[0])}`)
    // The school paid his buyout (its ledger: the career still reads his old school while he is out
    // of work). The firing's news item can fall out of the dashboard's last 10 when the carousel
    // hires many coaches after it, so the money is the check.
    const ledger = await api('/finances/ledger')
    const buyout = ledger.entries.filter((e) => e.kind === 'buyout')
    check(buyout.length === 1 && buyout[0].amount < 0, `no buyout in ${first.school}'s ledger: ${JSON.stringify(buyout)}`)
    console.log(`fired: ${fired.history[0]?.note}; reputation ${fired.reputation}; ${fired.offers.length} offers`)

    await page.reload()
    if (fired.offers.length === 0) {
      check(false, 'no school offered a job after the firing (reputation 95 should bring offers)')
      await page.getByTestId('coach-fired').waitFor()
      await shoot(page, 'desktop-fired')
      return
    }
    const sheet = page.getByTestId('coach-offers')
    await sheet.waitFor()
    await shoot(page, 'desktop-offers')
    if (fired.offers.length >= 2) {
      const no = fired.offers[0]
      await answered(page, 'POST', `/coach/offers/${no.team}/decline`, () => sheet.getByRole('button', { name: `Decline ${no.school}` }).click())
      const after = await api('/coach')
      check(!after.offers.some((o) => o.team === no.team), `${no.school}'s offer is still open after declining`)
      console.log(`declined ${no.school}`)
    }
    const yes = fired.offers.at(-1)
    await answered(page, 'POST', `/coach/offers/${yes.team}/accept`, () => sheet.getByRole('button', { name: `Accept ${yes.school}` }).click())
    await sheet.waitFor({ state: 'detached' })
    const hired = await api('/coach')
    const career = await api('/career')
    check(hired.status === 'employed' && hired.team === yes.team, `not at ${yes.team} after accepting: ${hired.status} ${hired.team}`)
    check(career.meta.career.team === yes.team, `the career's team is ${career.meta.career.team}, not ${yes.team}`)
    console.log(`accepted ${yes.school}: ${hired.contract?.years} years`)
    await page.goto(new URL('/coach', base).href)
    await page.getByTestId('coach-school').waitFor()
    check((await page.getByTestId('coach-school').textContent()) === yes.school, `the Coach page doesn't show ${yes.school}`)
    check((await page.getByRole('region', { name: 'Seasons coached' }).getByText('Fired').count()) === 1, 'the Coach page has no fired season')
    await shoot(page, 'desktop-hired', true)
  } finally {
    await browser.close()
  }
}

async function phone() {
  const { browser, page } = await open('phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } })
  try {
    await page.goto(new URL('/coach', base).href)
    await page.getByTestId('coach-reputation').waitFor()
    await fits(page, 'coach')
    await shoot(page, 'phone-coach', true)
    await page.goto(new URL('/', base).href)
    await page.getByTestId('home-coach').waitFor()
    await fits(page, 'home')
    await shoot(page, 'phone-home')
  } finally {
    await browser.close()
  }
}

for (const step of [computer, phone]) {
  try {
    await step()
  } catch (e) {
    errors.push(`${step.name}: ${e.message.split('\n')[0]}`)
  }
}

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `coach OK: fired, an offer taken, on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
