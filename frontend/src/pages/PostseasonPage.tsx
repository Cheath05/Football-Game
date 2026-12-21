import { Skeleton, Stack, Text, Title } from '@mantine/core'
import { useSearch } from '@tanstack/react-router'

import { useCareer, usePostseason } from '../api/hooks'
import type { GameLine, TeamBrief } from '../api/types'
import Bracket from '../components/Bracket'
import GameCard from '../components/GameCard'
import QueryProblem from '../components/QueryProblem'
import TeamCrest from '../components/TeamCrest'
import { careerTeam } from '../lib/career'
import { briefColors } from '../lib/games'
import { usePageHeader } from '../lib/pageHeader'
import { bannerColors } from '../lib/teamColors'

// The season's postseason: the national champion once there is one, the conference title games, the
// College Football Playoff's bracket (12 teams in 2026, 24 from 2027), the bowls (the player's
// first), and the FCS playoff, folded away. Played games open their reports.
export default function PostseasonPage() {
  usePageHeader('Postseason')
  const { season } = useSearch({ from: '/postseason' })
  const post = usePostseason(season)
  const career = useCareer()
  const mine = career.data ? careerTeam(career.data.meta) : null
  if (post.error) return <QueryProblem error={post.error} onRetry={() => void post.refetch()} />
  const p = post.data
  if (!p) return <Skeleton h={480} radius="lg" />
  const involves = (g: GameLine) => g.home.key === mine || g.away.key === mine
  const bowls = [...p.bowls].sort((a, b) => Number(involves(b)) - Number(involves(a)))
  const titles = [...p.title_games].sort((a, b) => Number(involves(b)) - Number(involves(a))) // the player's first, like the bowls
  const nothing = !p.title_games.length && !p.cfp && !p.bowls.length && !p.fcs
  return (
    <Stack gap="lg">
      <Title order={2}>{p.season} postseason</Title>
      {p.champions.national && <ChampionBanner team={p.champions.national} season={p.season} />}
      {nothing && <Text c="dimmed">The postseason starts after the regular season: the title games, then the playoff and the bowls.</Text>}
      {titles.length > 0 && <Games title="Conference championships" games={titles} mine={mine} />}
      {p.cfp && (
        <section className="cc-stat-section" aria-labelledby="post-cfp">
          <h3 className="cc-stat-title" id="post-cfp">
            College Football Playoff <span className="cc-dim cc-count">{p.cfp.teams} teams</span>
          </h3>
          <Text size="sm" c="dimmed">
            Byes: {p.cfp.field.filter((f) => f.bye).map((f) => `${f.seed} ${f.team.school}`).join(', ') || 'none'}
          </Text>
          <Bracket rounds={p.cfp.rounds} mine={mine} label="Playoff bracket" />
        </section>
      )}
      {bowls.length > 0 && <Games title="Bowls" games={bowls} mine={mine} />}
      {p.celebration_bowl && <Games title="Celebration Bowl" games={[p.celebration_bowl]} mine={mine} />}
      {p.fcs && (
        <details className="cc-fold">
          <summary>FCS playoff {p.champions.fcs ? `· champion ${p.champions.fcs.school}` : `· ${p.fcs.field.length} teams`}</summary>
          <Bracket rounds={p.fcs.rounds} mine={mine} label="FCS playoff bracket" />
        </details>
      )}
      {p.champions.conferences.length > 0 && (
        <section className="cc-stat-section" aria-labelledby="post-confs">
          <h3 className="cc-stat-title" id="post-confs">
            Conference champions
          </h3>
          <ul className="cc-champs">
            {p.champions.conferences.map((c) => (
              <li key={c.conference}>
                <TeamCrest abbr={c.team.abbr} colors={briefColors(c.team)} size={26} />
                <span className="cc-champs-team">{c.team.school}</span>
                <span className="cc-dim">{c.name}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </Stack>
  )
}

function Games({ title, games, mine }: { title: string; games: GameLine[]; mine: string | null }) {
  return (
    <section className="cc-stat-section" aria-label={title}>
      <h3 className="cc-stat-title">
        {title} <span className="cc-dim cc-count">{games.length}</span>
      </h3>
      <div className="cc-game-grid">
        {games.map((game) => (
          <GameCard key={game.game_id} game={game} mine={mine} title={game.name ?? undefined} />
        ))}
      </div>
    </section>
  )
}

/** The national champion, in its colours. */
export function ChampionBanner({ team, season }: { team: TeamBrief; season: number }) {
  const colors = bannerColors(briefColors(team))
  return (
    <section className="cc-team-banner cc-champion" aria-label={`${season} national champion: ${team.school}`} style={{ background: colors.background, color: colors.ink, textShadow: colors.shadow, boxShadow: `inset 0 -6px 0 ${colors.stripe}` }}>
      <TeamCrest abbr={team.abbr} colors={briefColors(team)} size={72} />
      <div className="cc-team-banner-text">
        <div className="cc-team-banner-eyebrow" style={{ color: colors.dim }}>
          {season} national champion
        </div>
        <Title order={2} className="cc-team-banner-school">
          {team.school}
        </Title>
        <div className="cc-team-banner-nickname">{team.nickname}</div>
      </div>
    </section>
  )
}
