// Management extras against the real backend (--real; there is no stand-in): saved game plans,
// recruiting chances, the news in sections, the program's alumni and favourites, and a team's recent
// moves. Starts a Classic career at Boston College in slot 3 (the recruiting assistant on, so the
// program signs a class) and plays it through the rollover, unless the server has one loaded that
// already has. Then on a computer (1400×900) and on a phone (375×812, touch):
// - Playbook: save the plan under a name with the depth chart, change the sliders, load it back
//   (the API's scheme returns), and delete a plan with its two-step button;
// - Recruiting: every prospect shows his chances; "Realistic for you" keeps the good fits and reaches
//   and goes in the address; the prospect page explains his chances;
// - Home: the news under its section headers (a long section folded on the phone);
// - Alumni: everyone who has played for the program; star one (a favourite's card, the ★ filter);
// - the team page's recent moves, newest first, with the signed class's stars.
// Each change is checked against the API. On the phone nothing is wider than the screen and every
// tap target is at least 44 px. Saves screenshots.
// Usage: node e2e/manage.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('manage.mjs plays a career on the server: run it with --real')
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
const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping manage")
  process.exit(0)
}
let career = (await fetch(new URL('/api/career', base))).ok ? await api('/career') : null
if (!career) {
  await api('/career/new', json('POST', { slot: 3, mode: 'classic', team: 'boston-college', coach: 'Dale Pruitt' }))
  career = await api('/career')
  console.log('started a Classic career at Boston College in slot 3')
}
const first = (await api('/dashboard')).career
if (first.season === world.season) {
  await api('/recruiting/assistant', json('PUT', { auto: true }))
  console.log('playing the season through the rollover (the recruiting assistant on)…')
  await api('/career/advance', json('POST', { to: 'next_season' }))
  // Into the new season's first games, so the news and the alumni have this season too.
  for (let i = 0; i < 4; i++) await api('/career/advance', json('POST', { to: 'week' }))
}
const meta = (await api('/dashboard')).career
const TEAM = meta.team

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
  const file = path.join(out, `cfbcoach-qol-${name}.png`)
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

async function answered(page, method, route, act) {
  const match = typeof route === 'string' ? (p) => p === `/api${route}` : (p) => route.test(p)
  const [response] = await Promise.all([page.waitForResponse((r) => r.request().method() === method && match(new URL(r.url()).pathname), { timeout: 30_000 }), act()])
  check(response.ok(), `${method} ${new URL(response.url()).pathname} answered ${response.status()}`)
  return response
}

async function plans(page, size, phone) {
  const where = (step) => `${size}, saved plans: ${step}`
  const name = `E2E ${size}`
  await page.goto(new URL('/playbook', base).href)
  await page.getByRole('radiogroup', { name: 'Offensive playbook' }).getByRole('radio').first().waitFor()
  await api('/scheme', json('PUT', { plan: { tempo: 77, blitz_rate: 33 } }))
  const saved = await api('/scheme')
  await page.reload()
  await page.getByRole('button', { name: /^Saved plans/ }).click()
  await page.getByRole('button', { name: 'Save this plan…' }).click()
  await page.getByLabel('Name').fill(name)
  await page.getByRole('switch', { name: /Save the depth chart too/ }).click()
  await page.waitForTimeout(400) // the window's transition
  if (phone) await fits(page, 'save a plan')
  await shoot(page, `${size}-plans-save`)
  await answered(page, 'POST', '/scheme/plans', () => page.getByRole('dialog').getByRole('button', { name: 'Save', exact: true }).click())
  const list = await api('/scheme/plans')
  const mine = list.find((p) => p.name === name)
  check(mine && mine.with_depth && mine.sliders >= 2, where(`saved ${JSON.stringify(mine)}`))
  await api('/scheme', json('PUT', { plan: { tempo: 5, blitz_rate: null, run_pass: 95 } }))
  await page.reload()
  await page.getByRole('button', { name: /^Saved plans/ }).click()
  await page.getByRole('list', { name: 'Saved game plans' }).waitFor()
  await page.waitForTimeout(400)
  if (phone) await fits(page, 'the saved plans')
  await shoot(page, `${size}-plans-list`)
  await answered(page, 'POST', /^\/api\/scheme\/plans\/\d+\/load$/, () => page.getByRole('button', { name: `Load ${name}` }).click())
  const back = await api('/scheme')
  check(back.offense === saved.offense && back.defense === saved.defense && back.plan.tempo === 77 && back.plan.blitz_rate === 33 && back.plan.run_pass === saved.plan.run_pass, where(`loading gave ${JSON.stringify(back.plan)}`))
  await page.getByRole('status').filter({ hasText: `Loaded “${name}”` }).waitFor()
  // A throwaway plan, deleted with the two-step button.
  await api('/scheme/plans', json('POST', { name: `Delete me ${size}` }))
  await page.reload()
  await page.getByRole('button', { name: /^Saved plans/ }).click()
  await page.getByRole('button', { name: `Delete Delete me ${size}`, exact: true }).click()
  await answered(page, 'DELETE', /^\/api\/scheme\/plans\/\d+$/, () => page.getByRole('button', { name: `Delete Delete me ${size} for good` }).click())
  check(!(await api('/scheme/plans')).some((p) => p.name === `Delete me ${size}`), where('the plan is still saved'))
  await page.keyboard.press('Escape')
  console.log(`${size}: saved "${name}" (with the depth chart), loaded it back, deleted a plan`)
}

const LABELS = ['Good fit', 'Reach', 'Long shot', 'Out of reach']

async function chances(page, size, phone) {
  const where = (step) => `${size}, recruiting chances: ${step}`
  await page.goto(new URL('/recruiting?tab=prospects', base).href)
  const list = page.getByRole('list', { name: 'Prospects' })
  await list.locator('li').first().waitFor()
  const badges = (await list.locator('.cc-chance').allTextContents()).map((t) => t.trim())
  check(badges.length > 10 && badges.every((b) => LABELS.includes(b)), where(`badges ${badges.slice(0, 6).join(', ')}`))
  const everyone = (await api('/recruiting/prospects?limit=1')).total
  await answered(page, 'GET', '/recruiting/prospects', () => page.getByRole('switch', { name: /Realistic for you/ }).click())
  await page.waitForURL(/realistic=true/)
  const real = (await api('/recruiting/prospects?limit=1&realistic=true')).total
  check(real > 0 && real < everyone, where(`realistic ${real} of ${everyone}`))
  await list.locator('li').first().waitFor()
  const shown = (await list.locator('.cc-chance').allTextContents()).map((t) => t.trim())
  check(shown.length > 0 && shown.every((b) => b === 'Good fit' || b === 'Reach'), where(`realistic shows ${[...new Set(shown)].join(', ')}`))
  if (phone) await fits(page, 'prospects')
  await shoot(page, `${size}-prospects-realistic`)
  await list.locator('a.cc-rec-name').first().click()
  await page.locator('.cc-chance-line').waitFor()
  check(/hopes for about \d+/.test((await page.locator('.cc-chance-line').textContent()) ?? ''), where('the prospect page explains nothing'))
  if (phone) await fits(page, 'prospect')
  await shoot(page, `${size}-prospect-chance`)
  console.log(`${size}: ${badges.length} prospects with chances; realistic ${real} of ${everyone}`)
}

async function news(page, size, phone) {
  const where = (step) => `${size}, news: ${step}`
  await page.goto(new URL('/', base).href)
  await page.locator('.cc-news-sections').waitFor()
  const items = (await api('/dashboard')).news
  const titles = (await page.locator('.cc-news-section-title').allTextContents()).map((t) => t.trim())
  const order = ['Your team', 'Your conference', 'Recruiting', 'College football']
  check(titles.length >= 2 && titles.every((t, i) => order.includes(t) && (i === 0 || order.indexOf(t) > order.indexOf(titles[i - 1]))), where(`sections ${titles.join(', ')}`))
  const team = items.filter((n) => n.section === 'team')
  const shown = await page.locator('.cc-news-section[data-section="team"] .cc-news-item').count()
  check(shown === (phone ? Math.min(3, team.length) : team.length), where(`${shown} of ${team.length} team items shown`))
  if (phone && team.length > 3) {
    await page.locator('.cc-news-section[data-section="team"]').getByRole('button', { name: /^Show \d+ more$/ }).click()
    check((await page.locator('.cc-news-section[data-section="team"] .cc-news-item').count()) === team.length, where('Show more left some out'))
  }
  await page.locator('.cc-news-sections').scrollIntoViewIfNeeded()
  if (phone) await fits(page, 'home')
  await shoot(page, `${size}-news`)
  console.log(`${size}: news in ${titles.join(' / ')}`)
}

async function alumni(page, size, phone) {
  const where = (step) => `${size}, alumni: ${step}`
  await page.goto(new URL('/history', base).href)
  await page.getByRole('link', { name: /^Alumni/ }).click()
  const list = page.getByRole('list', { name: 'Alumni' })
  await list.locator('li').first().waitFor()
  const data = await api('/alumni')
  check((await list.locator('li').count()) === data.alumni.length, where(`${await list.locator('li').count()} rows for ${data.alumni.length} alumni`))
  check(data.alumni.some((a) => a.now.status !== 'roster'), where('nobody has left the program'))
  const pick = data.alumni.find((a) => !a.favourite)
  await answered(page, 'PUT', `/alumni/${pick.player.id}/favourite`, () => list.getByRole('button', { name: `Star ${pick.player.name}`, exact: true }).click())
  await page.locator('[aria-labelledby="alumni-favourites"]').getByRole('article', { name: pick.player.name }).waitFor()
  await page.getByRole('radiogroup', { name: 'Show' }).getByRole('radio', { name: /★/ }).click()
  check((await list.locator('li').count()) === 1, where(`the ★ filter shows ${await list.locator('li').count()}`))
  await page.getByRole('radiogroup', { name: 'Show' }).getByRole('radio', { name: /^All/ }).click()
  await page.getByLabel('Sort').selectOption('games')
  const games = await list.locator('li .cc-staff-sub').first().textContent()
  check(!!games && /\d+ games?/.test(games), where(`sorted by games: ${games}`))
  if (phone) await fits(page, 'alumni')
  await shoot(page, `${size}-alumni`, !phone)
  await api(`/alumni/${pick.player.id}/favourite`, json('PUT', { on: false }))
  console.log(`${size}: ${data.alumni.length} alumni, ${data.alumni.filter((a) => a.great).length} greats; starred ${pick.player.name}`)
}

async function moves(page, size, phone) {
  const where = (step) => `${size}, recent moves: ${step}`
  await page.goto(new URL(`/teams/${TEAM}`, base).href)
  const list = page.getByRole('list', { name: 'Recent moves' })
  await list.waitFor()
  const data = await api(`/teams/${TEAM}/moves`)
  check(data.moves.length > 0, where('none'))
  const shown = await list.locator('li').count()
  check(shown === Math.min(8, data.moves.length), where(`${shown} shown of ${data.moves.length}`))
  if (data.moves.length > 8) {
    await page.getByRole('button', { name: /^Show all/ }).click()
    check((await list.locator('li').count()) === data.moves.length, where('Show all left some out'))
  }
  const kinds = [...new Set(data.moves.map((m) => m.kind))]
  check(kinds.includes('signed'), where(`no signed recruits among ${kinds.join(', ')}`))
  check((await list.locator('.cc-rec-stars').count()) > 0, where('no stars shown'))
  await list.scrollIntoViewIfNeeded()
  if (phone) await fits(page, 'team page')
  await shoot(page, `${size}-moves`)
  console.log(`${size}: ${data.moves.length} recent moves (${kinds.join(', ')})`)
}

const runs = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of runs) {
  const { browser, page } = await open(size, options)
  try {
    for (const step of [plans, chances, news, alumni, moves]) {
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

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `manage OK on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
