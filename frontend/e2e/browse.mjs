// The world's pages (M1), as smoke.mjs and phone.mjs walk them once the start page has passed:
// from the start page's "Browse teams" to the teams (FBS and FCS, a search), a team and its roster
// (a unit filter), a player and his ratings, back to his team, and an FCS team. Skipped, saying
// so, while the server's world isn't built.
//
// browseWorld({ page, base, out, prefix, check, at }) runs the walk. `check(ok, problem)` records a
// problem; `at(where)` runs the caller's own checks on each page (the phone's: nothing wider than
// the screen, every tap target at least 44 px). Screenshots go to `out`, named `${prefix}-….png`.
import path from 'node:path'

export async function browseWorld({ page, base, out, prefix, check, at = async () => {} }) {
  const world = await (await fetch(new URL('/api/world', base))).json()
  if (!world.built) {
    console.log("the world isn't built (cfbcoach build-world): skipping the teams, team and player pages")
    return []
  }
  const shots = []
  const shoot = async (name, fullPage = false) => {
    const file = path.join(out, `${prefix}-${name}.png`)
    await page.screenshot({ path: file, fullPage })
    shots.push(file)
  }
  const teamRows = page.locator('a.cc-team-row')
  const pathname = () => new URL(page.url()).pathname

  // The start page's way in.
  await page.getByRole('region', { name: 'The world' }).getByRole('button', { name: 'Browse teams' }).click()
  await page.waitForURL((url) => url.pathname === '/world')
  await teamRows.first().waitFor()
  check(await page.getByRole('heading', { name: 'Teams', level: 1 }).isVisible(), "the teams page's bar doesn't say Teams")

  // FBS: every FBS team, the Power Four first.
  const fbs = await teamRows.count()
  check(fbs === world.teams_fbs, `${fbs} FBS teams listed, the world has ${world.teams_fbs}`)
  const firstConference = page.locator('section.cc-conf').first()
  check((await firstConference.locator('.cc-label').first().innerText()).toLowerCase() === 'power four', 'the first conference listed isn’t a Power Four one')
  console.log(`teams: ${fbs} FBS, first conference ${(await firstConference.getByRole('heading').innerText()).trim()}`)
  await at('teams (FBS)')
  await shoot('teams')
  if (prefix.includes('desktop')) await shoot('teams-full', true)

  // FCS, remembered in the address; then back to FBS.
  await page.getByRole('radio', { name: 'FCS' }).click()
  await page.waitForURL((url) => url.searchParams.get('level') === 'fcs')
  await page.waitForFunction((n) => document.querySelectorAll('a.cc-team-row').length === n, world.teams_fcs)
  check((await teamRows.count()) === world.teams_fcs, `the FCS list doesn't have the world's ${world.teams_fcs} FCS teams`)
  const fcsTeam = (await teamRows.first().getAttribute('href')) ?? ''
  await at('teams (FCS)')
  await page.getByRole('radio', { name: 'FBS' }).click()
  await page.waitForFunction((n) => document.querySelectorAll('a.cc-team-row').length === n, world.teams_fbs)

  // The search narrows the list to the matching teams.
  const firstSchool = (await teamRows.first().locator('.cc-team-row-school').innerText()).trim()
  const search = page.getByRole('textbox', { name: 'Search teams' })
  await search.fill(firstSchool)
  await page.waitForURL((url) => url.searchParams.get('q') === firstSchool)
  const found = await teamRows.count()
  check(found >= 1 && found < fbs, `searching "${firstSchool}" left ${found} of ${fbs} teams`)
  check(await teamRows.first().locator('.cc-team-row-school').innerText().then((s) => s.includes(firstSchool)), `searching "${firstSchool}" didn't find it first`)
  await at('teams (search)')
  await page.getByRole('button', { name: 'Clear the search' }).click()
  await page.waitForFunction((n) => document.querySelectorAll('a.cc-team-row').length === n, world.teams_fbs)

  // A team: banner, ratings, the roster by position; the Defense chip keeps the defense only.
  await teamRows.first().click()
  await page.waitForURL((url) => url.pathname.startsWith('/teams/'))
  const roster = page.locator('a.cc-roster-row')
  await roster.first().waitFor()
  const teamPath = pathname()
  const tiles = await page.getByRole('list', { name: 'Team ratings' }).getByRole('listitem').count()
  check(tiles === 4, `${tiles} rating tiles on an FBS team's page, not 4 (OVR OFF DEF ST)`)
  const players = await roster.count()
  check(players >= 1, `${teamPath}: an empty roster`)
  const groups = await page.locator('.cc-roster-group').allInnerTexts()
  console.log(`team ${teamPath}: ${players} players in ${groups.length} position groups`)
  await at('team')
  await shoot('team')
  await shoot('team-full', true)
  await page.getByRole('radio', { name: /^Defense/ }).click()
  await page.waitForURL((url) => url.searchParams.get('unit') === 'defense')
  const defense = (await page.locator('.cc-roster-group').allInnerTexts()).map((g) => g.split('\n')[0].trim().toUpperCase())
  const notDefense = defense.filter((g) => !/EDGE|DEFENSIVE|LINEBACKER|CORNER|SAFET/.test(g))
  check(defense.length > 0 && notDefense.length === 0, `the Defense filter shows ${defense.join(', ')}`)
  await page.getByRole('radio', { name: /^All/ }).click()
  await page.waitForFunction((n) => document.querySelectorAll('a.cc-roster-row').length === n, players)

  // A player: his overall and every rating group, then his team's link back.
  await roster.first().click()
  await page.waitForURL((url) => url.pathname.startsWith('/players/'))
  const ovr = page.locator('.cc-ovr-box')
  await ovr.waitFor()
  const overall = Number((await ovr.locator('.cc-ovr-value').innerText()).trim())
  check(overall >= 0 && overall <= 99, `the player's overall reads "${overall}"`)
  const ratingGroups = await page.locator('.cc-attr-card').count()
  check(ratingGroups === 8 || ratingGroups === 0, `${ratingGroups} rating groups, not 8`)
  const name = (await page.getByRole('heading', { level: 2 }).first().innerText()).replace(/\s+/g, ' ').trim()
  console.log(`player ${pathname()}: ${name}, ${overall} overall, ${ratingGroups} rating groups`)
  await at('player')
  await shoot('player')
  await shoot('player-full', true)
  await page.locator('a.cc-team-link').click()
  await page.waitForURL((url) => url.pathname === teamPath)
  await roster.first().waitFor()

  // The bar's Back goes back through what was visited: the player, then his team.
  await page.getByRole('button', { name: 'Back' }).click()
  await page.waitForURL((url) => url.pathname.startsWith('/players/'))
  await page.getByRole('button', { name: 'Back' }).click()
  await page.waitForURL((url) => url.pathname === teamPath)

  // An FCS team: a rating, no stored roster.
  await page.goto(new URL(fcsTeam, base).href)
  await page.getByText('No stored roster').waitFor()
  const fcsTiles = await page.getByRole('list', { name: 'Team ratings' }).getByRole('listitem').count()
  check(fcsTiles === 1, `${fcsTiles} rating tiles on an FCS team's page, not 1`)
  check((await roster.count()) === 0, "an FCS team's page lists a roster")
  await at('FCS team')
  await shoot('fcs-team')

  // The bar's Home goes to the start page.
  await page.getByRole('button', { name: 'Home' }).first().click()
  await page.getByRole('heading', { name: 'CFB Coach', level: 1 }).waitFor()
  return shots
}
