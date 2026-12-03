"""The postseason, as pure functions of plain inputs (standings, rankings, records) and the
definitions in data/config/postseason/: conference title games (``title_games``), the College
Football Playoff (``cfp``, on the brackets in ``bracket``), bowl selection (``bowls``) and the FCS
playoff (``fcs_playoff``). Nothing here reads a save or the clock: the season loop passes in what
it knows and stores what comes back."""
