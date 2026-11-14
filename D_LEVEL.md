# What is D Level?

**D level is a single skill number for 5 Fret Guitar**

A metric like this requires 3 parts:
1 - **A unified difficulty system** used for all charts
2 - **Score data** from the player
3 - **A fixed model** to rate player performance against the difficulty system

D Level uses:
1 - **Unified Difficulty:** [fretwork](https://github.com/Staycation44/fretwork)'s D for Lead Guitar
2 - **Score Data:** CH's scoredata.bin *or* YARG's scores.db to provide accuracy scores
3 - **Fixed Model:** Log-space miss rate compared to D, fitted to score history

**Combined:** Your D level is the best fit D score of a chart where you'd score 98%+ about half the time, based on your best accuracy results from played songs in your library.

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

The model finds the maximum likelihood D Level that fits your miss rate history using a fixed slope. The fit itself is a one-dimensional search, run on a log scale over a wide range.

**curve fit graph**

**Model Pieces**:
- **Anchor Point:** The expected miss rate of 2% (98%).
- **The Slope:** Misses are predicted to double every time the chart gets a third harder, and halve every time it gets a quarter easier. This slope is fixed for every player and is the core assumption of the model. 
- **Scatter:** Real results will never perfectly align to the expected value, so the model uses a logistic distribution for scatter, chosen so that one standard deviation is twice the misses. The scatter also has heavier tails so extreme outliers (good and bad) don't shift your score too much

The slope's shape is a fixed assumption shared by every player, which is what makes D levels comparable and keeps the estimate stable even on a limited record.

## logistic scatter

SCATTER

**squish graph**

- **Bounded influence.** With logistic scatter, the hardest any single result can pull the estimate is capped. A normal shaped model (uncapped) would let high and low outliers pull level too much on their own.

**SAMPLE SIZE GRAPH**

- **Sample Size:** D level can be developed from a small number of plays, but refines and gets less swingy as plays are added to the record. The margin of error is not usually reported to the player outside of the Step Up process.

## Fade

**fade graph**

As your skill goes up, high accuracy on easier charts becomes less useful to the model. To account for this, charts below 70% of your D level count for less, fading to nothing at 50% of your D level. At D level 20, 14+ D charts count fully, a 12 D chart counts about half, and a 10 D or easier chart doesn't count at all. This also helps when moving up EMHX levels, and why adding a lot of easy FCs doesn't inflate D level.

Each fit search is a loop, where the fit solves for D level with fixed weights, recalculates the weights at the new level, and then repeats until the weights are consistent.

## Expected Result

The model can also use D and your level to predict how well you might perform on a chart.

**expected result graph**

This shows up in the Report in a few ways:
- **Expected Result:** The accuracy % predicted from your D level & that charts D against the curve (displayed for both played and unplayed charts).
- **Below expected:** Played charts near your level where you're furthest under Expected, a good list of what to practice
- **Gain at Expected / D level gain:** How much your D level would rise if a result improved

A few other details:
- **Same scale across Easy, Medium, Hard and Expert.** Every chart has a D whatever its level, so one fit covers all of them.
- **Only full-speed plays or higher count.** Slowed-down plays are left out. For YARG, so are plays on engine presets other than your main one.
- **It moves slowly, on purpose.** After a few hundred results, one great play shifts it by hundredths. A real rise comes from many results improving.
- **Don't compare across games blindly.** Clone Hero and YARG each get their own fit, from their own scoring and score files, in addition to engine/preset differences, CH uses whole % steps, while YARG has added precision.

### D Level compared to osu!'s PP

If you've played **osu!**, you'll be familiar with **performance points (PP)**. Both PP & D Level look at how hard a map/chart is and how well you played it, but they present very different information back to the player. 

**PP shows accumulated achievement** 
**D level shows estimated typical level**

**PP is a running total:** Your best play on each map is worth points based on the map's difficulty and how well you played it. Your best scores count the most, and playing more always adds to the total. A single excellent play can sit at the top of your list and count in full, easier maps keep adding a little, and the number almost never falls from playing (based on what I understand it usually only drops when the formula is updated).

**D level is a moving measurement:** it's a fitted estimate of the level you typically play at, on the same scale the charts are rated by fretwork. Playing more can raise it, but typically just makes the estimate more certain. One excellent play barely moves it, easy charts stop counting once you've outgrown them, and it falls whenever your results come in below what it expects. D level also has some predictive power about your Expected result on a new chart.


## Limitations

### D scoring as a representation of difficulty

D level assumes the same simple shape for every player and every chart. Fretwork's D is a decent measure of difficulty (I'm biased), but it doesn't track everything. When a result is far from Expected, it's worth looking at the chart. Complex patterns, very high level CH tapping shapes, and big spikes in difficulty away from the average are typically the things that confuse D.

### Selection Bias

D level suffers from selection bias due to the songs selected for your library, and the songs you play. Two players' D levels are only comparable if their libraries and played songs are similar in terms of D, and comparing across games brings in engine & scoring differences along with the CH whole % vs YARG precise fit problem. Use it to track yourself over time, not to rank people.

### Scoring & FC skills
- Score skills like star power optimization, squeezes, etc are out of the scope of D level and are distinct skills. Luckily standard leaderboard scoring is pretty good at measuring those on a chart by chart basis.
- FC ability is also somewhat excluded from D level. Because 100% results act as a floor, as you FC more and more of your library D level actually becomes less predictive unless you start playing harder and harder charts. While a high D level will usually mean you're able to FC easier charts, this model doesn't predict when you can FC a song.