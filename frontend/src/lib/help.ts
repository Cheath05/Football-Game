// Adapted from footsim frontend/src/lib/help.ts @124b08b (its shape and search; the guide is CFB Coach's own)
// The How to play tab under the version tag (components/WhatsNew.tsx): what the game lets you do,
// topic by topic, in plain words for someone who isn't a football expert. It is written from what
// the pages do, so when a change adds or alters something a player can do, update the topic here
// and add an entry to data/changelog.yaml.
//
// A topic's blocks are shown in order: a string is a paragraph, an array of strings a bullet list.

export type HelpBlock = string | string[]

export interface HelpTopic {
  id: string
  title: string
  /** What the topic covers, in a line. It is searched along with the title and the text. */
  summary: string
  blocks: HelpBlock[]
}

export const HELP_TOPICS: HelpTopic[] = [
  {
    id: 'start',
    title: 'Starting a career',
    summary: 'Classic or Coach career, picking a school, saving and loading.',
    blocks: [
      'You are the head coach of a college football program. The start page has three career slots. On an empty one, press New career, choose the kind of career, pick a school, type your name and press Start. Every career begins on July 1, 2026, before the first game.',
      [
        'Classic: take over any of the 138 FBS schools, from the giants down. Your job is safe unless you switch on Allow firing in Settings.',
        'Coach career: start at one of a few small programs with a low reputation and work your way up. Win and other schools offer you their jobs; lose and you can be fired.',
      ],
      'The game saves itself (an autosave) every time you press Continue. Save, in the bar at the top (on a phone, in Continue’s menu), keeps a copy of your own. On the start page, Load opens your own save and Autosave the game’s; Delete removes a career for good (it asks first). Save / Load in the menu takes you back there.',
      'College or NFL: at the top of the first step you choose where to start. An NFL career makes you head coach and general manager of one of the 32 clubs; see Coaching in the NFL.',
      'Browse teams, on the start page, lets you look at every school and player before you start.',
      'Picking a school: type its name (or a nickname or abbreviation) in the school box, or scroll the list, strongest first; OVR is the team’s rating and PRS its prestige. Setting up a career takes a few seconds, and a progress bar shows each stage.',
    ],
  },
  {
    id: 'week',
    title: 'The weekly loop: Continue and Home',
    summary: 'Moving time forward, Sim to, Watch or Sim, the dashboard.',
    blocks: [
      'Time moves a week at a time. Continue, at the top of every page and big on Home, plays on: every game in the country, the polls, recruiting and the news. On the day of your own game it stops before kickoff, so you can choose Watch or Sim on Home (pressing Continue again sims your game with the rest of the day). In a week without your game it plays to the end of the week. Nothing happens until you press it, so take your time.',
      [
        'The arrow beside Continue sims further: to your next game, to the end of the regular season, or to the end of the season. In the postseason and the offseason, Sim to next event stops at whichever comes first: the next game day, or the next key date (once selection day, the awards, the Heisman and the portal’s opening have happened; on the morning of the early signing period and National Signing Day). In the postseason it can also sim to the end of the postseason.',
        'After the season the button becomes Next season: the offseason runs (the draft, players leaving, recruits arriving, the portal) and a new season starts.',
        'Continue stops by itself when something needs you, such as a job offer or being let go.',
        'When a season ends, a short summary pops up: your record and finish in two or three lines, then three sections you can open if you want more: your conference (its champion, the top of the table and its news), the national picture (the playoff and the final top 10) and every conference champion.',
      ],
      'Home is your dashboard: your next game, with Watch (see it live and coach it) or Sim (play it instantly); your last result; your ranking and conference standings; the AP Top 25; the news; the week’s practice focus; the Heisman watch; and your hot seat.',
      'Schedule, Scoreboard, Standings and Rankings (the AP poll, the Coaches poll and, late in the season, the playoff committee’s) show the rest of the country. The voters keep a ranked team that hasn’t played since the last poll in its place (only a team with a win over a good one can pass it), and as the season goes on they weigh records and results more and reputation less. Standings always run from the best record to the worst: by overall record until conference play starts, then by conference record, with the conference’s tiebreakers splitting teams that are level (the sorted column is highlighted). Open any game for its box score; your own games keep every drive and play too.',
      'Continue’s menu also sims to the morning of the key days ahead: your next game day, the early signing period, selection day, the portal’s opening and National Signing Day.',
      'The Calendar (in the menu; under More on a phone) shows the season a month at a time: your games (home or away, the opponent’s rank, the result) and the key dates, each with a coloured stripe (see the legend). Tap a day to open it. On a coming day, Sim to plays everything before it as Continue would and stops that morning: if you play that day, your game waits for you to Watch or Sim. A sim stops early if you’re fired or offered a job. You can sim as far as the Super Bowl (National Signing Day in a season without the NFL); the NFL Draft and the next season come with Next season.',
      'News on Home comes in sections: Your team, Your conference, Recruiting and College football, newest first.',
      'The This week card on Home lists what needs you before your next game: an empty or injured starting spot on the depth chart, no game plan checked for the coming opponent, unused recruiting hours or scouting points, room for official visitors, and signing deadlines with offers still out. Tap an item to fix it, or Keep my plan if your game plan is fine. When it says All set, just press Continue.',
      'Every game of yours comes with a scouting report (on Home, the game-day card and the sheet before kickoff): your coordinators’ tips at the top and, a tap away, the opponent’s record, latest results, best players and tendencies (how often they pass, blitz, play man or keep two safeties deep). Tendencies come from their playbook until they have played two games, then from what they have actually done.',
      'After each of your games, its summary shows the player of the game, the key stats, how your ranking moved (once the week’s poll is out) and who got hurt and for how long. It is in Continue’s summary and on the game’s page.',
      'Undo: before every Continue the game keeps a copy of your career. Undo this sim (under Continue’s summary) or Undo last sim (in Settings) takes you back to just before you pressed it; everything since is lost. It can’t be used while a game is being watched, and loading one of your own saves clears it.',
      'Quick results, in Settings (off unless you switch it on), makes weeks faster: games between two conferences you don’t follow are worked out from a final score, with box scores made from it (no play-by-play and no injuries). Your games, your conference, conferences you follow, the playoff and FCS games are always played in full, and leaders and awards still count every game.',
    ],
  },
  {
    id: 'finding',
    title: 'Finding your way around',
    summary: 'Searching for a team, ranks before names, Back, conference buttons, past seasons, the NFL’s teams.',
    blocks: [
      'Search for any team from the top of the screen (the magnifier on a phone, or press / on a computer). Type a school, its abbreviation or a nickname (bama, osu, roll tide) and pick a result, or press Enter for the first one.',
      '#12 before a team is its AP Top 25 rank. On a game it is the rank the team had going into that week; before a season’s first poll, last season’s final poll is shown.',
      'Pages remember their tab, filters, sort, week and season, so Back returns you to the same view. Schedule, Scoreboard, Standings and Rankings have a Season menu for past seasons.',
      'Standings, the Scoreboard and the teams list have buttons for your conference and the Power Four; type in All conferences to find any other by name or abbreviation (mwc, b1g).',
      'The NFL is in the world too: on Teams, switch FBS / FCS / NFL to see its 32 teams by division, and the search finds them by name or nickname (chiefs, niners, bucs). An NFL roster shows each player’s age, experience (R for a rookie) and college; his page links that college when it is one of the game’s schools. Its season is under NFL in the menu (see The NFL season).',
    ],
  },
  {
    id: 'roster',
    title: 'Your roster and the depth chart',
    summary: 'Ratings, morale, injuries, who starts.',
    blocks: [
      'Roster shows your team: its ratings and every player by position. Each player has an overall rating (OVR, out of 99) made from his individual ratings. Open a player for all of them, his years of eligibility, his morale, any injury and how well he fits your scheme.',
      'Switch Roster to Depth chart to choose who plays. Each position lists its players in order; the first ones start. Each player shows his class (Fr, So, Jr, Sr or 5th) with the seasons he has left, and his potential (POT): your staff’s estimate of the overall he could grow into, with his development trait (Impact, Star or Elite) when he has a special one. The gap between overall and potential is his room to grow.',
      [
        'Tap a player, then another at the same position, to swap them. On a computer you can also drag one onto the other.',
        'Show other positions lets you bring in someone who normally plays elsewhere; he is marked Out of position.',
        'Auto-fill puts the chart back to your coaches’ own order.',
        'Injured players sit at the bottom and don’t play until they are healthy.',
      ],
      'Morale goes up when you win and when a player starts, and down when you lose or when one of a position’s best players sits on the bench. Chemistry is how many of last season’s starters came back.',
      'A player can play five seasons at most, and the roster holds 85 to 105 players. Each offseason the oldest leave, some go to the NFL, and your recruits arrive.',
      'The small green ▲ or red ▼ under an overall is how much he has changed since the season began, including what he gained over the offseason.',
      'A player’s page lists his stats for every season and school, with his career totals. Previous and Next (or the arrow keys on a computer) step through the list you opened him from, in the same order; Back returns to it. On the depth chart, pick a player and tap Player page.',
      'Draft watch: players tagged May leave would declare early for the NFL Draft if the season ended today; Draft watch means next in line. The news warns you after the regular season. On a May leave player’s page, Ask him to stay (once a season, before the season ends) shows his chance: higher if he starts and your program is strong, lower the better a prospect he is. If he agrees, he stays another year and your roster plan counts on him.',
      'Filter the roster by position, class and potential tier, or show only who is leaving after this season (his last season of eligibility, or likely to declare for the draft). Filters stay set when you go Back.',
      'Compare: tap Compare on a player’s page, a prospect’s page or a portal entrant, or Compare two on the roster and tap two players, to see two people side by side. The better value on each line is highlighted. Recruits show only what your scouting knows, so a range only counts as better when it clearly is.',
      'The depth chart warns when a position will be short next season of its starters and a few backups, counting the players coming back, transfers coming in and your commits. Tap a warning to recruit at that position (or to search the portal while it is open).',
    ],
  },
  {
    id: 'playbook',
    title: 'Playbooks and the game plan',
    summary: 'Choosing your offense and defense, and the nine sliders.',
    blocks: [
      'Playbook (in the menu) sets the style your team plays. Pick one of 8 offenses (Air Raid, Spread RPO, Pistol, Pro-Style, West Coast, Run and Shoot, Power I, Flexbone Triple Option) and one of 8 defenses (4-3, 3-4, 4-2-5 Nickel, 3-3-5 Tite, 3-3-5 Stack, 3-2-6 Dime, 4-4 Quarters, 46 Bear).',
      'Each playbook shows how well your roster fits it (from Best fit to Poor fit), and which one your coordinator likes. A playbook that suits your players leans on what they do best, and prospects who fit your scheme like you more.',
      'The game plan’s sliders change what gets called and the risks taken, never how well your players play:',
      [
        'Offense: Run or pass, Tempo (slow or no-huddle), Deep shots, Fourth down (punt or go for it) and Two-point tries.',
        'Defense: Blitz (rush four or send more), Safeties (one deep or two), Man or zone, and Press (corners up on the receivers or off them).',
        'Each slider says in words what it will make the team do. Left alone, a slider follows the playbook; Reset puts them all back.',
      ],
      'During a live game, the Plan and Depth tabs under the field change things for that game only, from the next snap.',
      'Saved plans keeps a game plan under a name: both playbooks and every slider, and the depth chart if you switch it on. Load it later to put it all back; players who have left are skipped and the gaps fill as Auto-fill would. Saving under a name you’ve used replaces that plan; you can keep 20.',
    ],
  },
  {
    id: 'watching',
    title: 'Watching a game live',
    summary: 'Watch or Sim, before kickoff, Field view, the modes, speed, finishing early, watching again.',
    blocks: [
      'On Home, Watch opens your next game live; Sim plays it instantly. Watched or simmed, a game you leave to the AI ends exactly the same way: watching changes nothing unless you make calls yourself.',
      'The field is seen from the sideline, like a TV game, in pixel art: the end zones stay put at the left and right, so a drive marches across the screen. The home team attacks right in the 1st and 3rd quarters (and overtime) and left in the 2nd and 4th, the visitors the other way, and the field’s ends don’t flip when the ball changes hands. The home team wears its colors and the visitors white; players run, block, throw, catch, dive, go down and get up, and celebrate touchdowns, and the crowd jumps on big plays. Linemen square up to the man they block, the quarterback keeps his eyes downfield, and after the whistle everyone gets up and walks back to the huddle. On kicks you see the snap, the hold or the punter’s drop, the kicker’s swing, and the ball arcing up with its shadow on the grass. Camera → Coach’s view (overhead) shows the same players from high up behind the offense. The scorebug shows the score, the quarter, the game clock, the down and distance and each side’s timeouts.',
      'Before kickoff of your own game, a short sheet asks what you call (Offense, Defense, Both or Just watch), whether to ask you on 4th downs and tries, how the clock runs while you choose, and whether to watch every play or the highlights. It starts from Settings’ Watching games and remembers what you pick; you can change any of it during the game.',
      'Field view (the default on a phone) is the field alone, filling the screen, with a small scorebug and a menu (pause, speed, mode, what you call, the clock, timeout, Detailed view, Finish game). Between plays both teams jog back to their huddles; when it’s your call, the play cards slide up over the lower field (along the side with the phone turned sideways, which gives the best view), and after your pick the huddle breaks and the ball is snapped. Detailed view adds the controls and the tabs; switch between them at any time.',
      [
        'Modes: Full shows every play; Highlights skips to the big ones (scores, turnovers, long plays, key stops) and always shows the last minutes of a close game; Scores shows only scoring plays.',
        'Speed: 1×, 2×, 4× or 8×, and Pause.',
        'Finish game plays the rest instantly.',
        'The tabs under the field: Box (the stats so far), Plays (every play), Drives, and, in your own games, Depth and Plan.',
        'Afterwards, any of your games can be watched again from its page (Watch again).',
      ],
      'Replay: tap Replay (the circular arrow next to the menu, Replay in the Detailed view’s controls, or under a play in the Plays tab) to see one of the last 10 plays again. Drag the bar to scrub, pick 1×, ½× or ¼×, and tap Back to live. The game waits while you watch, even when it’s your call.',
      'Sound and vibration: a crowd that swells on big plays, the whistle, hits you can hear, and cheers or groans for your team; the phone taps on big hits and buzzes on your scores and takeaways. On an iPhone the sound follows the silent switch and plays over your music.',
      'Camera: Side view (the default, either way up) follows the ball from the sideline, going wider for passes and kicks and closer on runs; Coach’s view (overhead) shows the field from above. Change it in the game’s menu or in Settings → Watching games, which also has Sound, Volume and Vibration.',
      'Exhibition (in the menu, or from the start page) plays any two teams, FBS or FCS, without touching your career. Play gives the result at once; Watch it live lets you coach one side or just watch.',
    ],
  },
  {
    id: 'calling',
    title: 'Calling plays',
    summary: 'You call, the picture cards, Simple mode, 4th downs, tries, timeouts, the clocks.',
    blocks: [
      'In a live game, You call: Offense and Defense choose which side you call yourself; the rest is up to your coordinators. In a career game the AI starts out calling both; switch on the side you want. When it’s your call, a sheet of picture cards comes up.',
      [
        'Simple (the default) groups plays by what you want to do. On offense: Run inside, Run outside, Short pass, Medium pass, Deep shot, Screen and Play-action. On defense: Stop the run, Balanced, Stop the pass and Blitz. Each card is your coordinator’s best call of that kind right now.',
        'All shows your coordinator’s top three, then the whole playbook by formation (on defense, his call and the alternatives, then your own front, coverage and blitz).',
        'Tap a card for a bigger picture: what the play is, what it’s good against, and Call it.',
        'Let the AI call it (or closing the sheet) lets your coordinator decide that snap.',
      ],
      'On 4th down you choose Go for it, Punt or Field goal; after a touchdown, Kick the PAT (one point) or Go for two (from the 3); on a kickoff, Kick deep or Onside kick. The coordinator’s suggestion is marked. When the AI calls the offense, “When the AI calls: ask me…” decides whether it still asks you on 4th downs and tries.',
      'Timeout: each team has three a half (one each in overtime). Use one to stop the clock late in a half, or to think on a call: the Timeout button on the play-call sheet freezes both clocks where they stand.',
      'The clocks: with Clock while I choose set to Real time (the default), the game clock and the play clock (40 seconds, or 25 after a stoppage) run in real seconds while you choose, so a slow call costs time, and if the play clock runs out your coordinator’s call is snapped. Stopped freezes them instead. Settings has the same choice, and Delay of game, which makes a run-out play clock a 5-yard penalty.',
    ],
  },
  {
    id: 'recruiting',
    title: 'Recruiting',
    summary: 'Prospects, the board, scouting, offers, commitments, signing days, the assistant.',
    blocks: [
      'Recruiting is how you bring in next year’s freshmen. While a season is played, about 3,000 high-school prospects choose their schools. Each has stars (five is the best: 35 five-stars a year, 350 four-stars), a national ranking, a position and a home state, and three or four things that matter most to him, from these ten: prestige, being close to home, a pipeline from his state, playing time, the coaches, winning, the conference, facilities, NIL money and scheme fit.',
      [
        'Your board: add the prospects you want from the Prospects list (filter by position, stars or state) or from the assistant’s suggestions. Up to 60 at once. Only prospects on your board get your contacts (see Recruiting contacts and visits).',
        'Interest (0 to 100) is how keen he is on you. It starts low when he goes on your board, grows with contact, and fades without any. How fast it grows depends on how well your program matches what matters to him (his appeal) and on your staff’s recruiting skill. Top schools shows who else he likes.',
        'Scouting: a prospect’s true rating and potential are hidden; you see a range. Each week you have scouting points (Scouting, at the top of the page); Scout spends some on one prospect and narrows his range. Well scouted, his development trait shows too. The services’ stars are a guess: some five-stars bust and some two-stars become stars.',
        'Offers: a prospect only commits to a school that has offered him. An offer gives his interest a jump and a little more every week it stands. You can have up to 60 open, and pull one at any time.',
      ],
      'He commits when he is ready to decide and one offer is clearly ahead of the rest (it weighs his interest and how well each school fits what he wants). A commitment can still flip to a much better offer, or fall apart if his interest sinks, so keep in touch with your commits. Most commitments sign on the early signing day (early December); National Signing Day in February signs the rest, and then it’s final. A class holds at most 28, and never takes your roster past 105. The page lists the positions you still need.',
      'Your needs come from the roster plan (Portal → Plan): next season’s depth at each position, after the players likely to leave, so the class fills the real holes; the Recruiting page links to it and lists the starters better found in the portal.',
      'The recruiting assistant can run your board for you each week: targets, offers, calls and visits. Turn it off to do it yourself; it still suggests prospects who fit your needs. Your class and the national class rankings are on the same page.',
      'Each prospect shows your chances: Good fit, Reach, Long shot or Out of reach. It weighs your prestige against what a recruit of his ranking expects, how far he lives from you, and where you stand in his race; a commitment elsewhere counts against you. Turn on Realistic for you to see only Good fits and Reaches.',
    ],
  },
  {
    id: 'contacts',
    title: 'Recruiting contacts and visits',
    summary: 'The weekly hours, calls, texts, in-home visits, official and unofficial visits, a weekly routine.',
    blocks: [
      'Each week your staff have about 40 hours for contacting prospects (Hours, at the top of the Recruiting page). A better recruiting coordinator and head coach give you more: a recruiting coordinator with a recruiting rating of 80 instead of 60 adds about 12%. For each prospect on your board you plan calls, texts and an in-home visit. Calls and texts carry on from week to week until you change them; an in-home visit is for one week.',
      [
        'Call: half an hour, worth 2 points of effort. Up to 3 a week per prospect. Each week you call him you also learn a little more about him (a small bit of scouting).',
        'Text: a tenth of an hour (6 minutes), worth 0.4 points. Up to 5 a week per prospect.',
        'In-home visit: 6 hours, worth 12 points, all in one week. At most 2 per prospect in a recruiting year.',
      ],
      'Effort points turn into interest: more for a program that fits what he wants, more with a good staff and a good position coach, and less as his interest gets near the top. With no contact at all in a week, his interest drops by 1.5. Even a single text stops that.',
      'Calls and texts are twice as efficient as an in-home visit (4 points an hour against 2), but they are capped per prospect: the most you can give one prospect by phone is 3 calls and 5 texts, 8 points for 2 hours. An in-home visit is the only way to give one prospect a big push in a single week.',
      'Visits to campus (Visit on a prospect, on your board or his page):',
      [
        'Official visit: he comes to one of your home games, and the result counts. After a win by 17 or more the boost is 30% bigger than after a win; after a loss it is half as big; after a loss by 17 or more, a quarter. The boost is about 15 interest points, more if your program appeals to him and less if it doesn’t. He can make one official visit to you and 5 in all, and a home game can host up to 8.',
        'Unofficial visit: a smaller boost, about 5 points, scaled the same way, counted at the next weekly update. No game needed. Up to 3 a week.',
      ],
      'A routine that works, each week:',
      [
        '1. Fill your hours: 3 calls and 5 texts (2 hours) to each of your top targets, about 15 of them, keeping 6 hours for each in-home visit you plan.',
        '2. Use in-home visits on the one or two most important targets who are close to deciding, especially where you are second in his Top schools.',
        '3. Keep one text a week going to each prospect committed to you, so his interest doesn’t fade.',
        '4. Offer early to the prospects you really want, and set official visits for your biggest home games, the ones you expect to win well.',
        '5. Spend your scouting points before offering to unrated or low-ranked prospects, so you don’t take a bust.',
        '6. Take prospects you can’t win off the board, and add new ones from the assistant’s suggestions.',
      ],
      'Short on time? Contact top targets, on your board, plans the week for you: in-home visits (up to 2) for keen prospects you have offered and where you are first or second, then as many calls and texts as the hours allow, best chances first, and a text to each of your commits. It replaces the week’s plan; change anything afterwards. (It shows while the assistant is off; with the assistant on, the assistant plans the week.) The Recruiting page’s How this works fold has the same rules in a table.',
    ],
  },
  {
    id: 'portal',
    title: 'The transfer portal',
    summary: 'Keeping your players, and bidding for transfers in January.',
    blocks: [
      'The portal opens in early January. Players with eligibility left may enter it to change schools: most often for playing time, a coaching change, being underpaid or low morale. About one in eight players in the country enters.',
      [
        'Before it opens, Portal shows which of your players are Likely to leave, and you can make each a retention offer: revenue share for next season, NIL money and a promised role (starter or rotation). Retention closes when the window opens.',
        'Once it is open, every entrant is listed with where he came from and why he left. Make an offer the same way; other schools bid too. Over several weekly rounds each player picks the offer he likes best: money against what he’s worth, his role, the school’s prestige, distance from home and how well he fits your scheme.',
        'Offers must fit under next season’s revenue-share cap and what your NIL collective has, and your roster can’t go past 105. You can withdraw an offer while he hasn’t decided.',
      ],
      'Transfers join you at the start of the next season.',
      'Plan (the Portal page opens on it) shows next season by position: who is back, each player’s chance of leaving and why, the commits and transfers coming, and the places still to fill from high school and from the portal. Recruiting works from the same plan.',
      'The portal assistant works from the plan. Off, it suggests: Keep (players at risk the plan needs, starters first, with a retention offer it would make), Let go (the rest, with the reason) and, while the window is open and afterwards as long as entrants are still deciding (until the last round in early February), Chase (the best entrants for each place you need). Each has a one-tap button that opens the offer, filled in. On, it makes the retention offers as the window opens and the transfer offers each round, through the decision rounds after the window closes, within about a third of next season’s cap.',
    ],
  },
  {
    id: 'money',
    title: 'Money and the budget',
    summary: 'Where the money comes from and goes, the revenue-share cap, NIL, the budget, reserves and deficits.',
    blocks: [
      'Schools now pay their players, and your program has its own books. Finances shows them; every figure here is for the football program.',
      'Money in:',
      [
        'TV: about $45 million a year in a Power Four conference, $25 million for an independent, $6 million in the Group of Six. Paid monthly.',
        'Donors: from about $1 million a year at the smallest programs to over $25 million at the biggest, and more after a winning season.',
        'Tickets: each home game, seats × the share filled × the price. Prestige raises both the price and the crowd, a winning season fills more seats, and so does a bigger stadium facility.',
        'Institutional support: Group of Six universities put in about $12 million a year.',
        'Postseason: $4 million for every playoff game you play, and $1.5 million for a bowl.',
      ],
      'Money out:',
      [
        'Staff salaries (yours included).',
        'Revenue share: what you pay your players.',
        'Facility upkeep: $200,000 a year for each facility level, so five facilities at level 5 cost $5 million a year.',
        'Recruiting travel: from about $500,000 a year, more at bigger programs.',
        'Operations: 45% of what football earns goes to running the department (travel, equipment, medical, the other sports).',
      ],
      [
        'Revenue share: you may pay your players up to a cap, $21.58 million in 2026–27, rising about 4% a year. Each player has a worth, set by his position and his overall (a 75-overall quarterback is worth about $600,000 a year, doubling every 6 points of overall; under 55 overall a player is worth nothing). Auto split shares the money by worth; you can change it yourself in the preseason only. A player worth $50,000 or more who is paid less than 80% of his worth loses morale every week and is likelier to enter the portal.',
        'NIL collective: booster money, separate from your own books. It pays the NIL part of your transfer and retention offers, and its size against the biggest collectives is the NIL factor recruits weigh. It starts from your prestige and stadium size, grows with wins, conference titles and playoff runs, and drifts back a quarter of the way toward your prestige level each year.',
        'Budget: your athletic director sets a yearly budget and a goal (from improvement to a bowl, a conference title or the playoff) with the wins he expects. Budget left shows how you are spending against it. The expected wins are what count: falling short heats up your hot seat.',
        'Reserves: everything that has ever come in, less everything that has gone out. A new career starts with some. Facility upgrades are paid from them, so you can only upgrade what your reserves cover.',
        'Deficits: if your reserves go below zero, nothing stops you playing, but you can’t upgrade. At the end of each season the university covers 75% of the shortfall, so a program in the red climbs back slowly.',
      ],
    ],
  },
  {
    id: 'facilities',
    title: 'Facilities',
    summary: 'What each facility does, what it costs, upkeep, and when an upgrade is worth it.',
    blocks: [
      'Finances lists your five facilities, each at a level from 1 to 10 (bigger programs start higher). Upgrade raises one by a level: you pay at once from your reserves, it is ready some months later, and each level adds $200,000 a year in upkeep. Only one upgrade per facility at a time.',
      [
        'Stadium: each level above 5 fills 1% more of your seats at home games (each level below 5, 1% fewer), so more ticket money. The next level costs $3 million × the level (level 6: $18 million) and takes 10 months.',
        'Training center: helps your players improve in the offseason. Together with the weight room: each level of the two’s average above 5 adds 2% to every player’s growth. Next level: $1.2 million × the level (level 6: $7.2 million), 6 months.',
        'Weight room: the same effect on growth as the training center, cheaper. Next level: $700,000 × the level (level 6: $4.2 million), 4 months.',
        'Academic center: counts toward your facilities score only. Next level: $600,000 × the level (level 6: $3.6 million), 5 months.',
        'Recruiting lounge: counts toward your facilities score only. Next level: $500,000 × the level (level 6: $3 million), 4 months.',
      ],
      'The facilities score is the average of all five levels, from 0 to 100; each level of any facility adds about 2 points. It is one of the ten things recruits weigh: about 6% of how much your program appeals to a prospect who doesn’t mention facilities, and nearly a quarter for one who puts them first.',
      'When an upgrade is worth it:',
      [
        'For recruiting, upgrade the cheapest facilities: a level of the recruiting lounge or academic center lifts the score exactly as much as a level of the stadium, for a fraction of the price.',
        'For player development, only the average of the training center and the weight room counts, and the weight room costs about 60% as much for the same effect, so raise it first.',
        'The stadium seldom pays for itself in tickets (a level is worth under $100,000 a home game even at the biggest stadiums), so build it for the score once the cheaper ones are high, or at a big, full stadium.',
        'Keep enough in reserve for the upkeep: every level costs money every year from then on.',
      ],
    ],
  },
  {
    id: 'staff',
    title: 'Staff and practice',
    summary: 'Coordinators, position coaches, the budget, the coaching carousel, practice focus.',
    blocks: [
      'Staff lists your 13 assistants: the offensive, defensive and special teams coordinators, a coach for each position group, a recruiting coordinator and a strength coach. Each is rated for play-calling, development, recruiting and discipline.',
      [
        'The coordinators call the plays when you don’t, and how good they are counts in every game.',
        'Position coaches help their players improve in the offseason; the recruiting coordinator gives your staff more contact hours.',
        'Fire a coach to open his job, then Find a coach among the free agents. Salaries come out of the staff budget, so a star coordinator may mean a cheaper position coach.',
        'After each season the coaching carousel turns: coaches retire, get fired or are hired away by bigger programs. Nobody fills your empty jobs for you.',
      ],
      'Practice (on Home) sets what the team works on before each game: Balanced, Offense, Defense, Special teams, Develop young players, Conditioning (fewer injuries) or Game prep (sharper calls, more injury risk). What each focus does explains the trade-offs.',
    ],
  },
  {
    id: 'postseason',
    title: 'The postseason',
    summary: 'Title games, the 12- and 24-team playoff, bowls.',
    blocks: [
      'After the regular season come the conference championship games (in 2026 every conference plays one; from 2027 only the smaller Group of Six conferences do), then selection day, when the committee picks the playoff field and the bowls.',
      [
        '2026: the College Football Playoff has 12 teams: the four Power Four champions, the best-ranked Group of Six team and the best of the rest. Seeds 1 to 4 get a bye; seeds 5 to 8 host first-round games on campus.',
        'From 2027: 24 teams: the four Power Four champions, the best-ranked Group of Six team and 19 at-large teams. Seeds 1 to 8 get a bye.',
        'Settings can keep either format every season.',
        'Bowls: 36 bowl games for good teams outside the playoff. Playing in one, and winning it, helps your reputation.',
      ],
      'During the season, Rankings → CFP shows the projected bracket under the committee’s rankings: who would be in if the season ended today, with the current conference leaders as champions. Once selection day picks the real field, it links to the Postseason page.',
      'Postseason (in the menu) draws the bracket and lists the bowls and every champion. The FCS has its own playoff too.',
    ],
  },
  {
    id: 'coach',
    title: 'Your coaching career',
    summary: 'Reputation, the contract, the hot seat, job offers, being fired.',
    blocks: [
      'The Coach page shows your reputation (out of 100), your contract and your record season by season.',
      [
        'Reputation rises with wins above what your athletic director expected, conference titles, playoff places and wins, bowls and good recruiting classes, and falls when you miss.',
        'The hot seat (Secure, Warm, Hot, On the brink) is how close you are to being fired. It heats up when your team is on course to win fewer games than expected.',
        'Fired: in a coach career, or with Allow firing on, the athletic director may let you go after the regular season if the seat is Hot. You can still follow the season; in a coach career, wait for offers from other schools; or retire.',
        'Offers (coach career only): after the regular season, schools with an opening may offer you their job, better ones the higher your reputation. Accept to move there for next season, decline, or decide later; offers expire before the early signing period.',
        'Goals: each season your athletic director sets two to four goals (a number of wins, a bowl, the playoff, a conference finish, beating your rival or a top recruiting class). Home and the Coach page show them with progress. A goal reads Not started until there is something to judge it by (your first game, your first conference game, your first commitment) and a young recruiting class short of the mark reads In progress until it has ten commits or the early signing period begins. Each goal met cools the hot seat and each one missed heats it, within a limit; goals on track or behind count half during the season. At the season’s end each also moves your reputation a little.',
        'A coach with a year left on his contract and a good reputation gets an extension.',
      ],
    ],
  },
  {
    id: 'history',
    title: 'Awards, the draft, records and the Hall of Fame',
    summary: 'The Heisman, All-Americans, the NFL Draft, records, the Hall of Fame.',
    blocks: [
      [
        'Awards: in mid-December, as in real life. The national awards, Coach of the Year, conference players of the year, and the All-America and all-conference teams come on the awards show’s day, the Thursday before the Heisman; the Heisman (voted on, with four finalists) is presented the Saturday after the conference championship games. Every vote counts the regular season and the conference title games only, not the bowls or the playoff. Home shows the Heisman watch until the vote is in.',
        'NFL Draft: in April, seven rounds and 257 picks. Players out of eligibility go in, and the best underclassmen may leave early to join them.',
        'Records: single-game, season and career records, for the whole FBS and for your school, kept from the start of your career.',
        'Hall of Fame: great players and retired coaches are inducted each offseason. You can get in too.',
      ],
      'They are all under History in the menu, with every finished season and every champion. History starts with your program’s totals (conference titles first), marks each season you won your conference with a trophy, and shows your title game results; a team’s page shows the same for its seasons.',
      'Alumni (from History) lists everyone who has played for you in this career: years, games, stats, honours, the draft and where they are now. The greats and your starred favourites get cards at the top; tap ☆ to star a player.',
      'A team page’s Recent moves lists its transfers in and out, signed recruits, draft declarations and coaching changes, newest first.',
      'Leaders (from History, or the Heisman watch on Home) lists the FBS’s leaders in passing, rushing, receiving and defense for any season, across the FBS or one conference. The Heisman watch opens after week 2 and ranks the candidates the way the voters will, with a line on why each is there; it closes when the Heisman is presented and shows the vote instead.',
      'Trophy games (the Little Brown Jug, Floyd of Rosedale, the Old Oaken Bucket and the rest) show the trophy, who holds it and the series in this career on your schedule and the game’s page. History’s Trophies section lists the ones you hold and the ones you have won each season.',
    ],
  },
  {
    id: 'nfl',
    title: 'The NFL season',
    summary: 'NFL scores, standings, ties, the playoffs, the Super Bowl, awards and leaders.',
    blocks: [
      'The NFL plays its season alongside yours every year, on the same calendar: Continue plays its Thursday, Sunday and Monday games along with college football’s (after the day’s college games). The 2026 schedule is the real one, kicking off Wednesday, September 9; later seasons are made by the NFL’s formula, from each team’s place the season before.',
      [
        'NFL in the menu (under More on a phone) has tabs across the top: Scores (any week’s games and the teams on a bye; a final game opens its box score), Standings (each division in order, and the weekly power rankings), Playoffs, Awards, Moves, Free agents, Draft and Your players. The Scoreboard and Standings pages have a College / NFL switch, and so does Leaders.',
        'A regular-season game can end in a tie after overtime; a tie counts as half a win in the standings. Teams level on their record are split the NFL’s way: head-to-head, then the division record, common games, the conference record, strength of victory, strength of schedule and, last, a coin toss. z marks a team that has won its division, x one that is in the playoffs.',
        'The playoffs: seven teams from each conference (the four division winners, then three wild cards). Only the top seed has a bye; after the Wild Card round the teams are reseeded, so the top seed plays the lowest left. The conference champions meet in the Super Bowl at a neutral site in February (Super Bowl LXI is at SoFi Stadium on February 14, 2027), after your college season has ended; Continue in the offseason plays the NFL’s games, and Next season plays whatever is left before the new year starts.',
        'Awards: the All-Pro teams come out after the regular season, and the MVP, Offensive and Defensive Player of the Year and the two Rookie of the Year awards at NFL Honors, the Thursday before the Super Bowl. The Super Bowl MVP is named after the game.',
        'An NFL team’s page shows its record, its place in the division, its schedule and results, its stats and leaders. Home has a folded Around the NFL card, and the news has an NFL section.',
        'Watch an NFL game: on Scores, the games of the coming game day (from a week before it) have a Watch button, and the week’s best game is picked out first. You only watch: nobody coaches. A game you watch ends exactly as it would have without you, and Continue then plays the rest of the day.',
        'Watch again: an NFL game’s page can show the game again, this season’s and last season’s. A quick result can’t be watched, because there are no plays behind it; the page says so.',
        'Pick a favorite NFL team in Settings: its last result and next game lead the Around the NFL card on Home, its news has a star, Sim to (beside Continue) can go to the morning of its next game, and its games are always played out in full, so you can watch them again. Sim to can also go to the morning of the Super Bowl.',
        'NFL rules you’ll see: kickoffs start with both teams lined up close together and nobody moving until the ball comes down; the extra point is kicked from the 15; there’s a two-minute warning in each half; and overtime is a timed period in which both teams get the ball before the next score wins.',
        'Quick results (Settings) covers the NFL’s regular season too unless you pick NFL among the leagues you follow; its playoffs and your favorite team’s games are always played out in full.',
      ],
      'The 32 teams run themselves all year: contracts under the salary cap ($301.2 million in 2026, more each year), a 53-man roster and a practice squad in the season, trades, and an offseason in the real order. After the Super Bowl players retire and teams re-sign their own; one franchise tag a team; free agency from March 11; the draft from late April. Players age, improve and decline.',
      [
        'An NFL team’s page shows its cap (room, used, and the dead money left by players it cut or traded), every contract, its draft picks, and on the roster each player’s pay and the last season of his deal. PS marks the practice squad, IR injured reserve.',
        'A pro’s page has his contract by season: salary, his share of the signing bonus, the cap hit, and what cutting him would leave on the cap. Below are his NFL seasons, his honours and, if he played college football in your career, his college seasons.',
        'Moves lists the signings, trades, cuts, tags and retirements, newest first; pick a kind of move, a team or a season. Free agents lists everyone without a team and what he asks.',
        'There is one NFL Draft. The players who leave college are chosen as before, and the NFL’s teams pick them: the worst records first, the playoff teams last, trades and compensatory picks included. The Draft tab shows it by NFL team and links each college; the college Draft page (from History) shows the same picks. Drafted players join their NFL teams on July 1, and the best of the undrafted sign too.',
        'Your players lists everyone you coached who is now in the NFL, with his team, stats and honours, then the pros who played for your school before you.',
        'Continue in the offseason also stops when the tag window closes, when free agency opens and after the draft; draft night’s news says where your players went.',
      ],
      'A career saved before the NFL gets it when it loads; if the NFL season was already under way, it joins with the next season. A career that had the NFL without contracts gets them, and its teams’ front offices, when it loads.',
    ],
  },
  {
    id: 'nflcoach',
    title: 'Coaching in the NFL',
    summary: 'An NFL career: the season, game days, the owner, and moving between the leagues.',
    blocks: [
      'Pick NFL when you start a career and you run one of the 32 clubs, as head coach and general manager. The list shows each club’s rating and place in the league, last season’s record, its cap room and the wins its owner expects. A coach career starts at one of a few of the weakest clubs.',
      [
        'Continue stops on the morning of each of your games, Thursday, Sunday or Monday, with Watch or Sim on Home; in your bye week it plays the week. After the regular season come the playoffs if you made them, then the spring, where Continue goes from one front-office day to the next, to the end of the draft. The new season starts on July 1.',
        'Game day works as in college: your playbook, game plan and depth chart, a scouting report, play calling, timeouts and fourth downs when you watch, and a summary afterwards. The rules are the NFL’s, and a regular-season game can end in a tie.',
        'Only the 53 active players can play: not the practice squad, not injured reserve. If your depth chart has a hole on game day, your staff fills it.',
        'Practice is about the coming game. Pros don’t grow on the practice field as college players do.',
        'Coordinators: an offensive, a defensive and a special teams coordinator, hired and let go on their page. A good one may leave to become a head coach.',
        'The owner sets goals and expects a number of wins from your roster’s strength. Miss them and the seat heats up. In a coach career (or with Allow firing on) you can be fired the day after the regular season, but never after making the playoffs.',
        'Moving between the leagues (coach career): one reputation counts in both. A college coach with a big name can hear from NFL clubs after his season, and an NFL coach, fired or not, from colleges. Accept, and next season is yours there. The Coach page and History keep both, with your record in each league.',
        'College football plays on around you. Home has it folded away at the bottom, and its scores, standings and rankings are in the menu.',
      ],
    ],
  },
  {
    id: 'nfl-gm',
    title: 'Running an NFL team',
    summary: 'The cap, contracts, free agency, trades, the draft room and your assistant GM.',
    blocks: [
      'As an NFL coach you are also the general manager. When you start, you choose who runs the front office: your assistant, or you (a college coach’s first NFL team starts with the assistant). Change it any time, area by area, under Front office, Assistant. In the areas you run, Continue stops for each decision and Front office lists what needs you now; miss a deadline and your assistant does only the least the rules demand, which makes for a weak team.',
      [
        'Front office shows your cap room this year and the next three, dead money, your needs against the rest of the league, and every contract. Tap a player for his moves: cut him, restructure his deal, re-sign him in its last year, or use the fifth-year option or the franchise tag. Each says what it does to the cap this year and next, or why it can’t be done.',
        'The cap: the biggest 51 cap hits count until the final cutdown, then everybody’s does. Unused room carries over. Cutting a player leaves the rest of his bonus on your cap as dead money: all at once before June 1, over two years after it. A restructure makes room now and costs you later, and next year’s cap can only be loaded so far.',
        'Your own players: talk to those whose deals run out before free agency opens in March. Each wants about what the market will pay him, some more, and a few would rather test free agency. One a year can get the franchise tag in the two weeks after the Super Bowl: a year at the average of the best-paid at his position.',
        'Free agency comes in waves. The good players hear every club’s offer: put in a bid (years, yearly pay, bonus and how much is guaranteed), see how many clubs are in for him and how he is likely to answer, and find out when the wave signs. The others sign at once. More guaranteed money helps; none at all costs you.',
        'A player you cut won’t come back until next March, unless he plays for about the minimum.',
        'Trades: pick a club, add players and picks on both sides, and see its answer as you go, with the reason. What would you want? asks for the cheapest deals it would take. Clubs call you too, a few times a year; an offer stands for a while. A player you just signed has no trade value yet, a pile of late picks doesn’t buy a first, and after the deadline trades wait for March.',
        'The draft room opens in March. Your scouts grade each prospect and give ranges for how good he is and could become: other clubs see some players differently, and nobody knows for sure. On the day, sim to your next pick, take a player, trade the pick, or let your assistant finish. Afterwards list the undrafted players you want; they sign on July 1.',
        'The players in the draft are the ones college football sends: everybody on the board will be picked by somebody, so late in the last round the choice gets small.',
        'Cutdown day: 53 players by the end of August. The next day you can claim players other clubs cut (the worst records choose first) and list your practice squad, 16 places. In the season, a player out for four weeks or more can go on injured reserve, which frees his place.',
        'The assistant has a switch for contracts, free agency, trades, the squad and the draft. What you switch on he runs as the other clubs’ front offices do, and Front office keeps a list of what he did.',
      ],
    ],
  },
  {
    id: 'basics',
    title: 'Football basics',
    summary: 'Downs, the line to gain, scoring, the clock.',
    blocks: [
      'Two teams of 11. The offense has the ball and tries to move it down the field into the end zone; the defense tries to stop it.',
      [
        'Downs: the offense gets four tries (downs) to move the ball 10 yards. Make it and it gets a new set of four: a first down. “3rd and 4” means the third try, with 4 yards still to go.',
        'The line to gain: the amber line on the field marks where the first down is; the blue line, the line of scrimmage, is where the play starts.',
        '4th down: go for it and fail, and the other team gets the ball right there. So teams usually punt (kick it away) or, when close enough, try a field goal.',
        'Scoring: a touchdown is 6 points, then a try: kick for 1 or run or pass from the 3 for 2. A field goal is 3. A safety (tackling the ball carrier in his own end zone) is 2 for the defense.',
        'Turnovers: an interception (a pass caught by the defense) or a fumble (the ball dropped and recovered by the defense) gives the other team the ball.',
        'The clock: four quarters of 15 minutes. It stops after an incomplete pass, when a player runs out of bounds, after a score and for timeouts. College overtime starts at the 25-yard line; from the second overtime a touchdown must be followed by a two-point try, and from the third it is a two-point play each.',
      ],
    ],
  },
  {
    id: 'plays',
    title: 'Plays and coverages in plain words',
    summary: 'Runs, passes, play-action, RPOs, blitzes, man and zone, Cover 1 to Cover 6.',
    blocks: [
      'Offense:',
      [
        'Inside run: straight ahead between the tackles. Outside run: to the edge, around the end.',
        'Short, medium and deep passes: quick throws are safer; deep shots gain more but are completed less often.',
        'Screen: a short pass behind the line with blockers set up in front.',
        'Play-action: a fake handoff to freeze the defense, then a pass. Best when the run game is working.',
        'RPO (run-pass option) and the option: the quarterback reads a defender after the snap and runs, hands off or throws depending on what he does.',
        'Formations: shotgun and pistol put the quarterback a few yards back; under center he takes the snap from the center. More receivers spread the defense out; a fullback or extra tight end adds blockers.',
      ],
      'Defense:',
      [
        'Front: how many linemen and linebackers line up near the ball. More in the box (close to the line) stops the run; more defensive backs stops the pass.',
        'Blitz: sending extra rushers at the quarterback. It can cause a sack, but leaves fewer to cover.',
        'Man coverage: each defender follows one receiver. Zone: each defender covers an area.',
        'Cover 0 and Cover 1: man coverage with no deep safety or one. Aggressive, but a missed tackle can mean a long play.',
        'Cover 2, Cover 3, Cover 4 (quarters) and Cover 6: zones with two, three or four deep. Safer against deep passes, softer underneath. Two-high looks (Cover 2, 4 and 6) guard against the deep ball; one-high (Cover 1 and 3) put more players near the line.',
      ],
    ],
  },
  {
    id: 'tips',
    title: 'Tips',
    summary: 'Getting started, winning more, recruiting well.',
    blocks: [
      [
        'New to football? Start a Classic career at a strong school, leave the play-calling to your coordinators and press Continue. Watch a game or two to see how it looks, then try calling one side.',
        'Pick the playbooks your roster fits best before the first game, rather than the ones you like the sound of.',
        'Check the depth chart after injuries: an injured starter’s backup plays, and a better player may be stuck at another position.',
        'Know what your athletic director expects (Finances and Coach): beating it keeps the hot seat cool.',
        'Recruit for your needs: the recruiting page lists the positions you still need. Spend every hour each week (see Recruiting contacts and visits), offer early to the prospects whose top schools include you, and save official visits for big home games.',
        'Before January, look at the portal’s Likely to leave list and keep your best players with retention offers.',
        'In Simple mode, mix it up: the same call every down gets easier to stop.',
      ],
    ],
  },
  {
    id: 'version',
    title: 'The version, and reporting a problem',
    summary: 'What the version number means, the orange warning, copying it for a bug report.',
    blocks: [
      [
        'The version tag (on the start page and at the foot of the menu; on a phone, in More) shows the game’s version, for example v1.12, and its commit. The number goes up with every update. What’s new lists what each update brought.',
        'Orange text means the page and the server are on different builds: reload the page, or rebuild it.',
        'To report a problem, press Copy for a bug report at the top of this window and paste the line into your message. It names the version, the commit and when the page was built.',
      ],
    ],
  },
]

/** The topics that match a search: every word must appear in the title, the summary or the text. */
export function matchingTopics(topics: HelpTopic[], query: string): HelpTopic[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0) return topics
  return topics.filter((topic) => {
    const text = [topic.title, topic.summary, ...topic.blocks.flat()].join(' ').toLowerCase()
    return words.every((word) => text.includes(word))
  })
}
