import { Accordion, Loader, Text } from '@mantine/core'
import { Link } from '@tanstack/react-router'

import { useSeasonSummary } from '../api/hooks'
import type { SeasonSummaryOut } from '../api/types'
import { placeName } from '../lib/nfl'
import GameCard from './GameCard'
import StandingsTable from './StandingsTable'
import TeamCell from './TeamCell'

/** The season in brief, when Continue ends it: the player's season in two or three lines, then
 * short sections, closed until opened, each with its one line: his conference, the nation, and the
 * conference champions. */
export default function SeasonSummary({ season, team }: { season: number; team: string | null }) {
  const summary = useSeasonSummary(season)
  const s = summary.data
  if (summary.isPending) return <Loader size="sm" aria-label="Loading the season" />
  if (!s) return null
  const nfl = s.league === 'nfl'
  return (
    <>
      <div className="cc-season-lines" aria-label={`Your ${s.season} season`}>
        {s.lines.map((line, i) => (
          <Text key={i} size={i === 0 ? 'md' : 'sm'} fw={i === 0 ? 700 : 500}>
            {line}
          </Text>
        ))}
      </div>
      <Accordion multiple variant="separated" className="cc-summary-accordion">
        <Accordion.Item value="conference">
          <SectionHead title={nfl ? 'Your division' : 'Your conference'} line={s.conference.summary} />
          <Accordion.Panel>
            <ConferencePanel s={s} team={team} />
          </Accordion.Panel>
        </Accordion.Item>
        <Accordion.Item value="national">
          <SectionHead title={nfl ? 'The NFL' : 'National'} line={s.national.summary} />
          <Accordion.Panel>
            <NationalPanel s={s} team={team} />
          </Accordion.Panel>
        </Accordion.Item>
        <Accordion.Item value="champions">
          <SectionHead title={nfl ? 'Division winners' : 'Conference champions'} line={s.champions.summary} />
          <Accordion.Panel>
            <ul className="cc-summary-champions">
              {s.champions.teams.map((c) => (
                <li key={c.conference}>
                  <span className="cc-summary-conf">{c.conference}</span>
                  <TeamCell team={c.team} />
                </li>
              ))}
            </ul>
          </Accordion.Panel>
        </Accordion.Item>
      </Accordion>
      <Link to={nfl ? '/nfl/playoffs' : '/postseason'} className="cc-text-link">
        {nfl ? 'The playoffs' : 'The whole postseason'} ›
      </Link>
    </>
  )
}

/** A section's header: its name and its one line. */
export function SectionHead({ title, line }: { title: string; line: string }) {
  return (
    <Accordion.Control>
      <span className="cc-summary-head">
        <span className="cc-summary-head-title">{title}</span>
        <span className="cc-summary-head-line">{line}</span>
      </span>
    </Accordion.Control>
  )
}

function ConferencePanel({ s, team }: { s: SeasonSummaryOut; team: string | null }) {
  const c = s.conference
  return (
    <div className="cc-summary-panel">
      {c.champion && (
        <Text size="sm">
          Champion: <strong>{placeName(c.champion)}</strong>
        </Text>
      )}
      <StandingsTable table={{ conference: c.name, name: s.league === 'nfl' ? 'Final standings' : 'Final standings: the top 3', ordered_by: 'conference', rows: c.top }} mine={team} />
      {c.news.length > 0 && (
        <ul className="cc-headlines" aria-label={`${c.name} news`}>
          {c.news.map((n, i) => (
            <li key={i}>{n.headline}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function NationalPanel({ s, team }: { s: SeasonSummaryOut; team: string | null }) {
  const n = s.national
  return (
    <div className="cc-summary-panel">
      {n.final && <GameCard game={n.final} mine={team} title={n.final.name ?? 'National championship'} />}
      {n.cfp && (
        <Text size="sm">
          <strong>The playoff:</strong> {n.cfp.map((e) => `${e.seed} ${e.team.school}`).join(', ')}
        </Text>
      )}
      {n.top10.length > 0 && (
        <ol className="cc-top25" aria-label={s.league === 'nfl' ? 'The top of the power rankings' : 'Final AP top 10'}>
          {n.top10.map((t, i) => (
            <li key={t.key} className="cc-top25-row" data-mine={t.key === team || undefined}>
              <span className="cc-top25-rank">{t.rank ?? i + 1}</span>
              <TeamCell team={t} rank={null} />
              <Text component="span" size="sm" c="dimmed" className="cc-top25-record">
                {t.record}
              </Text>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
