// The management pages (M6) against the real backend (--real; there is no stand-in). Uses the
// career the server has loaded, or starts a Classic one at FIU in slot 2. Then on a computer
// (1400×900) and on a phone (375×812, touch):
// - Playbook: pick another offense, move a slider (saved, with its tendency line), reset the
//   sliders to the playbook's and set one again;
// - the roster's depth chart: Auto-fill, then swap the first two quarterbacks by tapping (and on the
//   computer the first two running backs by dragging);
// - Home: change the practice focus (and its effects show);
// - Staff: the fourteen jobs and the budget; the free agents for a role (on the computer, fire the
//   quarterbacks coach and hire a free agent into the job);
// - the roster's fit and morale, and a player's season;
// - potential and class (the play-test): on every depth-chart row (as the API has them), the roster's
//   POT column and its sorting by potential, and the player page's Potential tile.
// Each change is checked against the API. On the phone nothing is wider than the screen and every
// tap target is at least 44 px. Saves screenshots.
// Usage: node e2e/management.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('management.mjs changes a career on the server: run it with --real')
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

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping management")
  process.exit(0)
}
if (!(await fetch(new URL('/api/career', base))).ok) {
  await api('/career/new', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ slot: 2, mode: 'classic', team: 'fiu', coach: 'Dale Pruitt' }) })
  console.log('started a Classic career at FIU in slot 2')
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
  const file = path.join(out, `cfbcoach-manage-${name}.png`)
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

/** Wait for the page's request to an API route to be answered, while ``act`` runs. */
async function answered(page, method, route, act) {
  const [response] = await Promise.all([page.waitForResponse((r) => r.request().method() === method && new URL(r.url()).pathname === `/api${route}`, { timeout: 30_000 }), act()])
  check(response.ok(), `${method} /api${route} answered ${response.status()}`)
  return response
}

async function playbook(page, size, phone) {
  const where = (step) => `${size}, playbook: ${step}`
  await page.goto(new URL('/playbook', base).href)
  const offense = page.getByRole('radiogroup', { name: 'Offensive playbook' })
  await offense.getByRole('radio').first().waitFor()
  const before = await api('/scheme')
  const other = offense.locator('[role="radio"][aria-checked="false"]').first()
  const name = (await other.locator('.cc-mode-title').textContent())?.trim()
  await answered(page, 'PUT', '/scheme', () => other.click())
  const after = await api('/scheme')
  check(after.offense !== before.offense, where(`picking ${name} left the offense at ${after.offense}`))
  check((await offense.locator('[role="radio"][aria-checked="true"] .cc-mode-title').textContent())?.trim() === name, where(`${name} isn't shown as chosen`))
  check((await offense.locator('.cc-book-fit-word').count()) === before.catalog.offense.length, where('a playbook without its fit'))

  const tempo = page.getByRole('slider', { name: 'Tempo' })
  await tempo.focus()
  await answered(page, 'PUT', '/scheme', () => tempo.press('ArrowRight'))
  const set = await api('/scheme')
  check(set.plan.tempo !== null, where('moving Tempo saved nothing'))
  const line = (await page.locator('.cc-plan[data-key="tempo"] .cc-plan-tendency').textContent())?.trim()
  check(!!line && line.length > 10, where(`Tempo's tendency is "${line}"`))
  check((await page.locator('.cc-plan').count()) === 9, where(`${await page.locator('.cc-plan').count()} sliders`))

  await answered(page, 'PUT', '/scheme', () => page.getByRole('button', { name: /^Reset to the playbooks/ }).click())
  const reset = await api('/scheme')
  check(Object.values(reset.plan).every((v) => v === null), where(`reset left ${JSON.stringify(reset.plan)}`))

  const runPass = page.getByRole('slider', { name: 'Run or pass' })
  await runPass.focus()
  await answered(page, 'PUT', '/scheme', () => runPass.press(phone ? 'ArrowRight' : 'ArrowLeft'))
  check((await api('/scheme')).plan.run_pass !== null, where('moving Run or pass saved nothing'))
  await page.locator('body').click({ position: { x: 2, y: 2 } }).catch(() => undefined)
  if (phone) await fits(page, 'playbook')
  await shoot(page, `${size}-playbook`, !phone)
  console.log(`${size}: offense ${before.offense} → ${after.offense}; tempo ${set.plan.tempo}; reset; run/pass ${(await api('/scheme')).plan.run_pass}`)
}

/** The ids of a position on the API's chart, in the user's order. */
const order = (chart, position) => [...chart.positions.find((p) => p.position === position).players].sort((a, b) => a.depth - b.depth).map((p) => p.id)

async function depth(page, size, phone) {
  const where = (step) => `${size}, depth chart: ${step}`
  await page.goto(new URL('/roster?view=depth', base).href)
  await page.locator('.cc-depth-pos').first().waitFor()
  await answered(page, 'POST', '/depth-chart/auto', () => page.getByRole('button', { name: 'Auto-fill' }).click())
  const auto = await api('/depth-chart')
  const qbs = page.locator('.cc-depth-pos', { has: page.getByRole('heading', { name: 'Quarterbacks' }) }).locator('.cc-depth-row')
  check((await qbs.count()) >= 2, where(`${await qbs.count()} quarterbacks on the chart`))
  const [a, b] = order(auto, 'QB')
  await qbs.nth(0).click()
  check((await qbs.nth(0).getAttribute('aria-pressed')) === 'true', where("the tapped quarterback isn't picked"))
  await answered(page, 'PUT', '/depth-chart', () => qbs.nth(1).click())
  const swapped = order(await api('/depth-chart'), 'QB')
  check(swapped[0] === b && swapped[1] === a, where(`tapping swapped [${a}, ${b}] into [${swapped.slice(0, 2)}]`))
  await page.locator('.cc-depth-row[aria-pressed="true"]').waitFor({ state: 'detached' }).catch(() => undefined)
  check((await qbs.nth(0).getAttribute('data-player')) === String(b), where("the swap isn't shown"))
  check((await page.locator('.cc-depth-pos').count()) === auto.positions.length, where('positions missing'))
  const slots = (await page.locator('.cc-depth-row[data-starter] .cc-depth-slot').allTextContents()).map((s) => s.trim())
  for (const slot of ['X', 'Z', 'SLOT', 'LT', 'RT', 'MIKE', 'WILL', 'SAM', 'CB1', 'CB2', 'NB', 'KR', 'PR']) check(slots.includes(slot), where(`no ${slot} slot`))
  if (!phone) {
    const rbs = page.locator('.cc-depth-pos', { has: page.getByRole('heading', { name: 'Running backs' }) }).locator('.cc-depth-row')
    const [c, d] = order(auto, 'RB')
    await answered(page, 'PUT', '/depth-chart', () => rbs.nth(0).dragTo(rbs.nth(1)))
    const dragged = order(await api('/depth-chart'), 'RB')
    check(dragged[0] === d && dragged[1] === c, where(`dragging swapped [${c}, ${d}] into [${dragged.slice(0, 2)}]`))
    // Bring a player from another position in at tight end: he plays out of position, and is flagged.
    const tes = page.locator('.cc-depth-pos', { has: page.getByRole('heading', { name: 'Tight ends' }) }).locator('.cc-depth-row')
    await tes.nth(1).click()
    await page.getByRole('button', { name: 'Bring someone in' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByRole('button', { name: 'Show other positions' }).click()
    const outsider = dialog.locator('.cc-depth-row', { hasText: 'Out of position' }).first()
    await answered(page, 'PUT', '/depth-chart', () => outsider.click())
    await page.getByRole('status').filter({ hasText: 'Out of position' }).waitFor()
    check((await tes.nth(1).locator('.cc-flag').count()) === 1, where('the player brought in at tight end is not flagged'))
    console.log(`${size}: ${(await page.getByRole('status').filter({ hasText: 'Out of position' }).textContent())?.replace('Out of position', '').trim()}`)
  }
  // Every row shows his class and POT (the staff's estimate for the user's own players).
  const rows = page.locator('.cc-depth-pos .cc-depth-list > li > .cc-depth-row')
  const n = await rows.count()
  check((await page.locator('.cc-depth-pos .cc-depth-pot').count()) === n, where(`${await page.locator('.cc-depth-pos .cc-depth-pot').count()} of ${n} rows show POT`))
  check((await page.locator('.cc-depth-pos .cc-depth-class').count()) === n, where('a row without his class'))
  const qb = (await api('/depth-chart')).positions.find((p) => p.position === 'QB').players[0]
  const shownPot = (await page.locator(`.cc-depth-row[data-player="${qb.id}"] .cc-depth-pot`).first().textContent())?.replace(/\s+/g, ' ').trim()
  check(shownPot === `POT ${qb.potential.value}`, where(`the first QB shows "${shownPot}", the API ${qb.potential.value}`))
  check((await page.locator(`.cc-depth-row[data-player="${qb.id}"] .cc-depth-class`).first().textContent())?.includes(`${qb.class_label} · ${qb.seasons_left} left`), where('the first QB\'s class'))
  if (phone) await fits(page, 'depth chart')
  await shoot(page, `${size}-depth`, !phone)
  console.log(`${size}: depth chart auto-filled; quarterbacks ${a} and ${b} swapped${phone ? '' : '; running backs swapped by dragging'}`)
}

async function practice(page, size, phone) {
  const where = (step) => `${size}, practice: ${step}`
  await page.goto(new URL('/', base).href)
  const select = page.getByLabel('This week’s focus')
  await select.waitFor()
  const focus = phone ? 'development' : 'game_prep'
  const was = (await api('/practice')).focus
  const want = was === focus ? 'conditioning' : focus
  await answered(page, 'PUT', '/practice', () => select.selectOption(want))
  check((await api('/practice')).focus === want, where(`the focus is ${(await api('/practice')).focus}, not ${want}`))
  const effects = await page.locator('.cc-practice-effects li').allTextContents()
  check(effects.length > 0, where('no effects shown'))
  await page.locator('.cc-practice').scrollIntoViewIfNeeded()
  if (phone) await fits(page, 'home')
  await shoot(page, `${size}-practice`)
  console.log(`${size}: practice ${was} → ${want} (${effects.join('; ')})`)
}

async function staff(page, size, phone) {
  const where = (step) => `${size}, staff: ${step}`
  await page.goto(new URL('/staff', base).href)
  const jobs = page.getByRole('list', { name: 'Your staff' }).locator('.cc-staff-row')
  await jobs.first().waitFor()
  check((await jobs.count()) === 14, where(`${await jobs.count()} jobs`))
  check(await page.getByRole('region', { name: 'Staff budget' }).isVisible(), where('no budget'))
  const roleSelect = page.getByLabel('Role')
  const role = (await roleSelect.inputValue()) === 'DC' ? 'OC' : 'DC' // another role than the one shown
  await answered(page, 'GET', '/staff/candidates', () => roleSelect.selectOption(role))
  const free = page.getByRole('list', { name: 'Free agents' }).locator('.cc-staff-row')
  await free.first().waitFor()
  check((await free.count()) > 0, where(`no free agents for ${role}`))
  if (!phone) {
    // Hire into an open job: one the carousel left open, or the quarterbacks coach's, after firing him.
    let fired = null
    let opening = (await api('/staff')).coaches.find((j) => !j.coach)?.role
    if (!opening) {
      fired = (await api('/staff')).coaches.find((j) => j.role === 'QB').coach
      await page.getByRole('button', { name: `Fire ${fired.first_name} ${fired.last_name}` }).click()
      const dialog = page.getByRole('dialog')
      await answered(page, 'POST', '/staff/fire', () => dialog.getByRole('button', { name: `Fire ${fired.last_name}` }).click())
      check((await api('/staff')).coaches.find((j) => j.role === 'QB').coach === null, where('the fired QB coach still has the job'))
      check((await roleSelect.inputValue()) === 'QB', where('the free agents shown are not the QB coaches'))
      opening = 'QB'
    } else if ((await roleSelect.inputValue()) !== opening) {
      await answered(page, 'GET', '/staff/candidates', () => roleSelect.selectOption(opening))
    }
    const hire = page.getByRole('list', { name: 'Free agents' }).locator('.cc-staff-row button:not([disabled])').first()
    await hire.waitFor({ timeout: 10_000 }).catch(() => undefined)
    if (await hire.count()) {
      const who = (await hire.getAttribute('aria-label'))?.replace(/^Hire /, '')
      const shown = await roleSelect.inputValue()
      await answered(page, 'POST', '/staff/hire', () => hire.click())
      const job = (await api('/staff')).coaches.find((j) => j.role === shown).coach
      check(!!job && `${job.first_name} ${job.last_name}` === who, where(`hired ${who}, the ${shown} job has ${job ? job.last_name : 'nobody'}`))
      console.log(`${size}: ${fired ? `fired ${fired.last_name}, ` : ''}hired ${who} (${shown})`)
    } else console.log(`${size}: no ${opening} free agent fits the budget`)
  }
  if (phone) await fits(page, 'staff')
  await shoot(page, `${size}-staff`, !phone)
  console.log(`${size}: ${await jobs.count()} jobs; ${await free.count()} free agents shown`)
}

async function roster(page, size, phone) {
  const where = (step) => `${size}, roster: ${step}`
  await page.goto(new URL('/roster', base).href)
  await page.locator('a.cc-roster-row').first().waitFor()
  if (phone) check((await page.locator('.cc-roster-sub', { hasText: 'morale' }).count()) > 0, where('no morale under the names'))
  else check(await page.locator('.cc-roster-cols', { hasText: 'Fit' }).isVisible(), where('no Fit column'))
  // Potential: a POT figure on every row, and sorting by it.
  const players = page.locator('a.cc-roster-row')
  check((await page.locator('a.cc-roster-row .cc-pot').count()) === (await players.count()), where('a row without POT'))
  await page.getByRole('radiogroup', { name: 'Sort roster' }).getByRole('radio', { name: 'Potential' }).click()
  await page.getByRole('group', { name: 'Sorted by potential' }).waitFor()
  const pots = (await page.locator('a.cc-roster-row .cc-pot').allTextContents()).map((t) => Number(t.trim()))
  check(pots.length > 50 && pots.every((v, i) => i === 0 || v <= pots[i - 1]), where(`not sorted by potential: ${pots.slice(0, 8).join(', ')}`))
  if (phone) await fits(page, 'roster')
  await shoot(page, `${size}-roster-potential`)
  await page.locator('a.cc-roster-row').first().click()
  await page.locator('.cc-career-state').waitFor()
  const tiles = (await page.locator('.cc-career-tile .cc-label').allTextContents()).map((t) => t.trim())
  check(tiles.includes('Morale') && tiles.includes('Scheme fit'), where(`the player's season shows ${tiles.join(', ')}`))
  check(tiles.includes('Potential (staff estimate)'), where('no Potential tile on his page'))
  if (phone) await fits(page, 'player')
  await shoot(page, `${size}-player`)
}

const runs = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of runs) {
  const { browser, page } = await open(size, options)
  try {
    for (const step of [playbook, depth, practice, staff, roster]) {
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

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `management OK on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
