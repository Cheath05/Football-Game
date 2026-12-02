// Adapted from footsim frontend/e2e/smoke.mjs @124b08b
// The start page on a computer (1400×900): the game's name, the three career slots, the world and
// the roadmap M0–M9, with no browser errors. Saves a full-page screenshot. Then, once the world is
// built, its pages (browse.mjs): the teams, a team and its roster, a player, an FCS team.
// Usage: node e2e/smoke.mjs [base url] [screenshot dir]
// (defaults: the throwaway server on :8465, and the system's temporary folder)
import os from 'node:os'
import path from 'node:path'

import { chromium } from 'playwright'

import { browseWorld } from './browse.mjs'
import { target } from './target.mjs'

const base = await target(process.argv[2])
const out = process.argv[3] || os.tmpdir()
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1400, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
// With no career loaded, the page's request for one gets a 409, as intended.
const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(m.text()))
const check = (ok, problem) => ok || errors.push(problem)

try {
  await page.goto(new URL('/', base).href)
  await page.getByRole('heading', { name: 'CFB Coach', level: 1 }).waitFor()
  const title = await page.title()
  check(title === 'CFB Coach', `the page's title is "${title}"`)
  check(await page.evaluate(() => document.compatMode === 'CSS1Compat'), 'the page renders in quirks mode')

  // The three career slots.
  const careers = page.getByRole('region', { name: 'Your careers' })
  await careers.getByRole('article').first().waitFor()
  const slots = await careers.getByRole('article').allInnerTexts()
  check(slots.length === 3, `${slots.length} career slots, not 3`)
  console.log(`slots: ${slots.map((s) => s.replace(/\s+/g, ' ')).join(' | ')}`)

  // The world careers start from.
  const world = page.getByRole('region', { name: 'The world' })
  await world.getByText(/season$/i).first().waitFor()
  console.log(`world: ${(await world.innerText()).replace(/\s+/g, ' ')}`)

  // The roadmap: M0 to M9, each with its status.
  const roadmap = page.getByRole('region', { name: 'Roadmap' })
  await roadmap.getByRole('listitem').first().waitFor()
  const milestones = await roadmap.getByRole('listitem').count()
  check(milestones === 10, `${milestones} milestones on the roadmap, not 10`)
  for (let n = 0; n <= 9; n++) {
    check(await roadmap.getByText(`M${n}`, { exact: true }).isVisible(), `M${n} isn't on the roadmap`)
  }
  const statuses = await roadmap.getByText(/^(Done|Building now|Planned)$/).count()
  check(statuses === milestones, `${statuses} status badges for ${milestones} milestones`)

  // The version tag at the foot of the page: "v0.12 · abc1234", or what the server can say.
  await page
    .getByRole('contentinfo')
    .getByText(/^v\d+\.\d+ · [0-9a-f]+$|^[0-9a-f]{7,}$|^version unknown$/)
    .waitFor({ timeout: 5000 })

  const shot = path.join(out, 'cfbcoach-smoke-desktop.png')
  await page.screenshot({ path: shot, fullPage: true })
  console.log(`screenshot: ${shot}`)

  // The world's pages, when there is a world.
  const shots = await browseWorld({ page, base, out, prefix: 'cfbcoach-desktop', check })
  if (shots.length) console.log(`screenshots: ${shots.join(' ')}`)
} catch (e) {
  errors.push(e instanceof Error ? e.message : String(e))
}
await browser.close()
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : 'start page (and the world, if built) OK, no browser errors')
if (errors.length) process.exit(1)
