import { Skeleton } from "@mantine/core";
import { Link } from "@tanstack/react-router";

import { useCfpProjection } from "../api/hooks";
import type { CfpOut } from "../api/types";
import { useDevice } from "../lib/device";
import { briefColors } from "../lib/games";
import Bracket from "./Bracket";
import TeamCrest from "./TeamCrest";

const BIDS: Record<string, string> = {
  "power-four-champion": "Auto bid",
  "group-of-six": "Group of Six",
  "notre-dame": "Top-12 rule",
  "at-large": "At-large",
};

/** Under Rankings → CFP: the playoff as it would be seeded if the season ended today, from the
 * committee's latest ranking with each conference's current leader taking its automatic bid (the
 * backend's real seeding code). The bracket scrolls sideways in its own box. Once selection day has
 * chosen the real field, a link to the Postseason page instead. */
export default function CfpProjection({ mine }: { mine: string | null }) {
  const projection = useCfpProjection();
  const p = projection.data;
  if (!p) return projection.isLoading ? <Skeleton h={240} radius="lg" /> : null;
  if (p.selected) {
    return (
      <section
        className="cc-stat-section"
        aria-labelledby="cfp-projection-title"
      >
        <h3 className="cc-stat-title" id="cfp-projection-title">
          The playoff
        </h3>
        <p className="cc-stat-note">
          The field is set: the real bracket, with every result, is on the
          Postseason page.
        </p>
        <Link to="/postseason" className="cc-text-link">
          The {p.season} playoff bracket ›
        </Link>
      </section>
    );
  }
  if (!p.cfp) return null;
  return <Projected cfp={p.cfp} mine={mine} />;
}

function Projected({ cfp, mine }: { cfp: CfpOut; mine: string | null }) {
  const { phone } = useDevice();
  const byes = cfp.field.filter((e) => e.bye).length;
  return (
    <section
      className="cc-stat-section"
      aria-labelledby="cfp-projection-title"
      data-testid="cfp-projection"
    >
      <h3 className="cc-stat-title" id="cfp-projection-title">
        Projected playoff
      </h3>
      <p className="cc-stat-note">
        If the season ended today: {cfp.teams} teams from this ranking, each
        Power Four leader and the best Group of Six team in. Seeds 1-{byes} get
        byes.
      </p>
      <details className="cc-fold cc-proj-fold" open={!phone}>
        <summary>
          <span className="cc-proj-fold-title">The field by seed</span>
          <span className="cc-dim">
            {cfp.teams} teams · {byes} byes
          </span>
        </summary>
        <ol className="cc-proj-field" aria-label="Projected field">
          {cfp.field.map((e) => (
            <li
              key={e.team.key}
              className="cc-proj-entrant"
              data-mine={e.team.key === mine || undefined}
            >
              <span className="cc-proj-seed cc-num">{e.seed}</span>
              <TeamCrest
                abbr={e.team.abbr}
                colors={briefColors(e.team)}
                size={24}
              />
              <span className="cc-proj-team">
                <span className="cc-proj-school">{e.team.school}</span>
                <span className="cc-proj-bid">
                  {e.champion_of
                    ? `${e.champion_of} leader`
                    : (BIDS[e.bid] ?? e.bid)}
                  {e.rank !== null && ` · No. ${e.rank}`}
                </span>
              </span>
              {e.bye && <span className="cc-proj-bye">Bye</span>}
            </li>
          ))}
        </ol>
      </details>
      <Bracket
        rounds={cfp.rounds}
        mine={mine}
        label="Projected playoff bracket"
      />
    </section>
  );
}
