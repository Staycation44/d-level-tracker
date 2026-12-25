# What is D Level?

**D Level is a single skill number for 5 Fret Guitar**

A metric like this requires 3 parts:
- **A unified difficulty system** used for all charts
- **Score data** from the player
- **A fixed model** to rate player performance against the difficulty system consistently

D Level uses:
- **Unified Difficulty:** [fretwork](https://github.com/Staycation44/fretwork)'s D for Lead Guitar
- **Score Data:** CH's scoredata.bin, YARG's scores.db, *or* a Rock Band 3 save file to provide accuracy scores
- **Fixed Model:** A log scale linear model, balancing miss rate vs chart D

## How It Works

### Miss Rate

The model looks at your miss rate to estimate performance fit against D. Miss rate scales more consistently across difficulty and skill level compared to other options available in the data (scores / stars).

The score file for CH doesn't record exact miss rates, so each result becomes a range calculated from the song's note count. YARG provides exact percentages so the fit can be more precise.

| Result | What it tells the model |
| --- | --- |
| Clone Hero 97% | Real miss rate is between 2% & 3%, for a 1000 note song between 21-30 notes missed |
| Clone Hero 99% | At least one note missed but fewer than 1%, for 1000 note song between 1-10 notes |
| YARG Results | The exact miss rate (<3 YARG) |
| FC / 100% | Miss rate of less than one missed note (A full combo can't tell you how much better than 100% you are, so it only counts as a floor) |


### Player D Level

The model finds the maximum likelihood D Level that fits your miss rate history using a fixed slope.

![synthfit](_graphs/Synthetic%20Fit_SLOPE.png)

### Model Pieces
**Anchor Point:** The expected miss rate of 2% (98% accuracy)

**The Slope:** Power law, set so that misses on a chart are expected to be halved for every 25% reduction in D.

**Logistic Scatter:** 1 standard deviation of expected misses (between double or half expected).

**Fade:** steady down-weight of charts well below player level.

**Fit:** one dimensional search along the anchor line, so that the pull (after fade and scatter) balance above and below the slope.

Since the fade depends on your D Level, the model searches for the point where the level doesn't change with faded weights applied.

### Logistic Scatter

The logistic scatter caps how hard any one result can influence the model. A more normal shape (uncapped) would allow high and low accuracy results to warp the results too much.

![squish graph](_graphs/Capped%20Scatter_LABELS.png)

### Fade

As your skill goes up, accuracy (good or bad) on easier charts becomes less useful to the model. To account for this, charts below 70% of your D Level count for less, fading to nothing at 50% of your D Level.

![fade graph](_graphs/Fade%20Weights_LABELS.png)

### Expected Result

Because of the slope, the model can essentially run in reverse to use your level to predict how well you might perform on a chart.

![curve fit graph](_graphs/Expected%20Linear_LABELS.png)

This shows up in the Report in a few ways:
- **Expected Result:** The accuracy range predicted from your D Level for a chart (displayed for both played and unplayed charts). The middle of the range is used in calculations.
- **Climb:** the songs nearest your D Level, each at the level that fits: the highest level above the one you've beaten (90%+) whose chart is 0.8-1.1x your D Level, so its Expected is about 96-99%, useful to develop from E>M>H>X and extend your skills if already at Expert
- **Below Expected:** Played charts at any EMHX ≥50% of your D Level where you're furthest under Expected, a good list of replays
- **+D Level at Expected:** Estimated increase to your D Level if a below-expected result reaches its Expected %

## D Level compared to osu!'s pp

If you've played **osu!**, you'll be familiar with **performance points (pp)**. Both pp & D Level look at how hard a map/chart is and how well you played it, but they present very different information back to the player.

**pp is a running total:** Your best play on each map is worth points based on the map's difficulty and how well you played it. Your best scores count the most, and playing more adds points up to a limit. The number almost never falls from playing (based on what I understand it usually only drops when the formula is updated).

**D Level is a moving measurement:** A fitted estimate based on best recorded results, on the same D scale from fretwork. Playing more can raise it, but typically just makes the estimate more certain. One excellent play barely moves it, easy charts stop counting once you've outgrown them, and it falls whenever new results come in below what it expects.

D Level is a bit more comparable to **Etterna's skill rating.** Chart difficulty (MSD) and player rating share the same scale, accuracy is the measure of performance, and your rating is found by searching for a level that fits your best results. The main difference is that Etterna's fit excludes results below a threshold, meaning it can't really go down. D Level counts results on both sides of the fit so new charts can drop your Level.

## dd in the Report

The report also keeps **dd**, an osu!-style running total of your best plays. How it works is in [DD.md](DD.md).

`RATING` in settings.py determines what the report shows you:

| `RATING` | What you get |
| --- | --- |
| `"both"` (default) | D Level and dd together on the report |
| `"d_level"` | D Level only report |
| `"dd"` | dd only report |

dd is built on the same model: a play's **performance D** is based on D Level, so a 98% is worth the chart's D, and better results are worth more. The **dd Gains** tab ranks each chart at the top of its Expected range, so overperformance is rewarded.

**Below Expected** and **dd Gains** are separate lists. Below Expected finds results under what your level predicts (consistency) & dd Gains shows charts where a high expected run would add to your total (top performance).

## Limitations

### D score as a representation of difficulty

Fretwork's D is a decent measure of difficulty (I'm extremely biased), but it isn't perfect. When a result is far from Expected, it's worth considering if the chart may be over or under rated by D. Complex tapping/strumming patterns, heavy chord switching, and big swings in difficulty are typically the things that confuse D.

### Selection bias

D Level suffers from selection bias due to the songs you've added to your library, and the songs you actually play. Two players' D Levels are only comparable if their libraries and played songs are similar in terms of D, and comparing across games brings in engine & scoring differences along with CH storing whole percentage accuracy vs YARG's precise percentages. Use it to track yourself over time, not to rank people.

### Score skills
High score skills like star power optimization, squeezes, etc are out of the scope of D Level. Luckily standard leaderboard scoring is pretty good at measuring those on a chart by chart basis, but it is a distinct skill set that D Level cannot account for.