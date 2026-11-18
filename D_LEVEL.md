# What is D Level?

**D Level is a single skill number for 5 Fret Guitar**

A metric like this requires 3 parts:
- **A unified difficulty system** used for all charts
- **Score data** from the player
- **A fixed model** to rate player performance against the difficulty system

D Level uses:
- **Unified Difficulty:** [fretwork](https://github.com/Staycation44/fretwork)'s D for Lead Guitar
- **Score Data:** CH's scoredata.bin *or* YARG's scores.db to provide accuracy scores
- **Fixed Model:** Log-space miss rate compared to D, fitted to score history

**Combined:** Your D Level is the best fit D score of a chart where you'd score 98%+ about half the time, based on your best accuracy results from played songs in your library.

## How It Works

### Misses as the measure

The model looks at your miss rate to estimate performance fit against D. Miss rate scales more consistently across difficulty and skill level compared to other options available in the data (scores / stars).

The score file for CH doesn't record exact miss rates, so each result becomes a range calculated from the song's note count. YARG provides exact percentages so the fit can be more precise.

| Result | What it tells the model |
| --- | --- |
| Clone Hero 97% | Real miss rate is between 2% & 3%, for a 1000 note song between 21 & 30 notes missed |
| Clone Hero 99% | At least one note missed but fewer than 1%, for 1000 note song between 1 & 10 notes |
| YARG Results | The exact miss rate (<3 YARG) |
| FC / 100% | miss rate of less than one missed note (A full combo can't tell you how much better than 100% you are, so it counts as a floor) |


### Player D Level

The model finds the maximum likelihood D Level that fits your miss rate history using a fixed slope. The fit itself is a one-dimensional search, run on a log scale.

![synthfit](https://github.com/Staycation44/d-level-tracker/blob/main/_graphs/Synthetic%20Fit_SLOPE.png)

**Model Pieces**:
- **Anchor Point:** The expected miss rate of 2% (98%).
- **The Slope/Curve:** Misses are predicted to double every time the chart gets a third harder, and halve every time it gets a quarter easier. 
- **Spread:** One standard deviation around the fit.

The slope's shape is a fixed assumption shared by every player, which is what makes D Levels comparable and keeps the estimate stable even on a limited record.

## Expected Result

The model also uses D and your level to predict how well you might perform on a chart.

![curve fit graph](https://github.com/Staycation44/d-level-tracker/blob/main/_graphs/Expected%20Linear_LABELS.png)

This shows up in the Report in a few ways:
- **Expected Result:** The accuracy % predicted from your D Level & that charts D against the curve (displayed for both played and unplayed charts).
- **Below expected:** Played charts near your level where you're furthest under Expected, a good list of what to practice
- **Gain at Expected / D Level gain:** How much your D Level would rise if a result improved

### Logistic Scatter

![squish graph](https://github.com/Staycation44/d-level-tracker/blob/main/_graphs/Capped%20Scatter_LABELS.png)

**Bounded influence:** A normal shaped model (uncapped) would let high and low outliers pull level too much. Real results will never perfectly align to the expected value, so the model uses a logistic distribution for scatter, chosen so that one standard deviation is twice the misses. With logistic scatter, the amount any single result can pull the estimate is capped.

### Fade

![fade graph](https://github.com/Staycation44/d-level-tracker/blob/main/_graphs/Fade%20Weights_LABELS.png)

As your skill goes up, high accuracy on easier charts becomes less useful to the model. To account for this, charts below 70% of your D Level count for less, fading to nothing at 50% of your D Level. This helps when moving up EMHX levels (Easy fades as you play Medium, Medium fades as you play Hard, etc), and limits the influence of FCing songs below your level.

Each fit search is a loop, where the fit solves for D Level with fixed weights (1.0x), recalculates the weights at the new level, and then repeats until the weights are consistent across 2 fits.

### Sample Size
![samplesize](https://github.com/Staycation44/d-level-tracker/blob/main/_graphs/Sample%20Size%20Impact.png)

**More plays, more refinement:** D Level can be developed from a small number of plays, but gets less swingy as plays are added to the record. The margin of error is not reported to the player, but shrinks as sample grows.

A few other details:
- **Only full-speed plays or faster count:** Slowed-down plays are left out.
- **Don't compare across games:** engine/preset differences as well as scoring storage differences change the fit (CH uses rounded integer % steps, while YARG keeps precise %)

## D Level compared to osu!'s pp

If you've played **osu!**, you'll be familiar with **performance points (pp)**. Both pp & D Level look at how hard a map/chart is and how well you played it, but they present very different information back to the player. 

**pp shows accumulated achievement** 

**pp is a running total:** Your best play on each map is worth points based on the map's difficulty and how well you played it. Your best scores count the most, and playing more always adds to the total. A single excellent play can sit at the top of your list and count in full, easier maps keep adding a little, and the number almost never falls from playing (based on what I understand it usually only drops when the formula is updated).

**D Level shows estimated typical level**

**D Level is a moving measurement:** it's a fitted estimate of the level you typically play at, on the same scale the charts are rated by fretwork. Playing more can raise it, but typically just makes the estimate more certain. One excellent play barely moves it, easy charts stop counting once you've outgrown them, and it falls whenever your results come in below what it expects. D Level also has some predictive power about your Expected result on a new chart.


## Limitations

### D score as a representation of difficulty

D Level assumes the same simple shape for every player and every chart. Fretwork's D is a decent measure of difficulty (I'm biased), but it doesn't track everything. When a result is far from Expected, it's worth consider the chart may be over or under rated by D. Complex patterns, very high level CH tapping shapes, and big spikes in difficulty away from the average are typically the things that confuse D.

### Selection bias

D Level suffers from selection bias due to the songs selected for your library, and the songs you play. Two players' D Levels are only comparable if their libraries and played songs are similar in terms of D, and comparing across games brings in engine & scoring differences along with CH storing whole % vs YARG precise fit problem. Use it to track yourself over time, not to rank people.

### Score skills
High score skills like star power optimization, squeezes, etc are out of the scope of D Level. Luckily standard leaderboard scoring is pretty good at measuring those on a chart by chart basis, but it is a distinct skill set that D Level cannot account for.

