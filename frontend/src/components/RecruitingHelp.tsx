import type { RecruitingOut } from '../api/types'
import Explain from './Explain'

// The Recruiting page's help on contacts, visits and commitments, in plain words with the game's
// own numbers (recruiting.yaml, served with the page as `rules` and `contact`). Every claim is
// what the code does (recruiting/cycle.py, interest.py).

const num = (x: number) => (Number.isInteger(x) ? String(x) : x.toFixed(1).replace(/\.0$/, ''))

export default function RecruitingHelp({ r }: { r: RecruitingOut }) {
  const { rules: k, contact: c } = r
  const rows = [
    { name: 'Call', hours: c.call_hours, points: k.call_points, limit: `${c.max_calls} a week` },
    { name: 'Text', hours: c.text_hours, points: k.text_points, limit: `${c.max_texts} a week` },
    { name: 'In-home visit', hours: c.visit_hours, points: k.visit_points, limit: `${k.visits_per_recruit} a cycle` },
  ]
  const fullWeek = c.max_calls * c.call_hours + c.max_texts * c.text_hours
  return (
    <Explain title="How this works: contacts, visits and commitments">
      <p>
        <b>Your hours.</b> {r.hours.budget} hours a week: {num(k.hours_base)} × your staff ({k.staff.toFixed(2)}×, from the recruiting coordinator and head coach). A better staff also makes
        every contact count for more. The plan you set stands from week to week, apart from in-home visits, which are one week at a time.
      </p>
      <table aria-label="Contacts">
        <thead>
          <tr>
            <th>Contact</th>
            <th>Hours</th>
            <th>Points</th>
            <th>Limit</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((x) => (
            <tr key={x.name}>
              <td>{x.name}</td>
              <td>{num(x.hours)}</td>
              <td>{num(x.points)}</td>
              <td>{x.limit}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Calls and texts give {num(k.call_points / c.call_hours)} points an hour, in-home visits {num(k.visit_points / c.visit_hours)}: use visits to go beyond the most calls and texts (
        {num(fullWeek)} hours a prospect) for the few you most want. Calls also teach you about him: {Math.round(k.scouting_contact * 100)}% scouting knowledge a week.
      </p>
      <p>
        <b>Interest.</b> Points turn into interest, more when the things he wants favour your program and the better your staff, and more slowly as it climbs toward 100. A week without
        contact costs {num(k.decay)} interest. An offer adds {num(k.offer_boost)} × (½ + how well you fit him) at once and {num(k.offer_weekly)} a week while it stands.
      </p>
      <p>
        <b>Visits.</b> An official visit is on a home game’s weekend and needs {num(k.official_min_interest)} interest. Once the game is played he gains {num(k.official_boost)} × (½ + fit) ×
        the result: a big win (by {k.big_margin}+) ×{k.results.big_win}, a win ×{k.results.win}, a loss ×{k.results.loss}, a big loss ×{k.results.big_loss}. Host your best targets at games
        you expect to win comfortably. An unofficial visit is smaller ({num(k.unofficial_boost)} × (½ + fit)), comes at the next week’s step, and you can host {k.unofficial_per_week} a week.
      </p>
      <p>
        <b>Commitment.</b> He commits only to a program that has offered him. As the cycle goes on he gets ready to decide; then he scores each offer {Math.round(k.interest_weight * 100)}% on
        his interest and {Math.round(k.appeal_weight * 100)}% on how well the program fits what he wants, and commits to the best if it scores at least {num(k.commit_min)} and {num(k.margin)}{' '}
        more than the next. If he waits long enough he takes his best offer anyway. Until he signs, a much better offer ({num(k.flip_margin)}+ ahead) can flip him, and a commitment that sours
        can fall apart.
      </p>
      <p>
        <b>A good weekly routine</b>
      </p>
      <ol>
        <li>Keep 25 to 40 prospects on the board at positions you need, in your range (the assistant’s suggestions are a good start).</li>
        <li>Offer the ones you want early: an offer adds interest every week and he can’t commit without one.</li>
        <li>Tap Contact top targets: the most calls and texts go to offered prospects where you lead or are close, a text keeps your commits warm.</li>
        <li>In-home visits for the two or three you most want who are close to deciding.</li>
        <li>Official visits at your most winnable home games; unofficial ones for the next tier.</li>
        <li>Drop prospects where you’re far behind: those hours do more elsewhere.</li>
      </ol>
    </Explain>
  )
}
