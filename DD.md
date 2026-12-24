# dd in the D Level Tracker

The tracker's report can show two numbers for 5-fret Guitar:

- **D Level** says where you are now: the chart difficulty you'd play at about 98% accuracy.
- **dd** adds up what you've done: your best plays on hard charts, counted using similar math to osu!'s pp (performance points).

Set `RATING` in `settings.py` to `"both"`, `"d_level"` or `"dd"` to see both or just your preferred system

## How a play earns dd

Every chart's best counted play is worth dd from two things:

- **How hard the chart is.** fretwork's D for the chart, cubed (the same curve osu! uses)
- **How well you played it.** Your accuracy against that chart's difficulty

Plays above 100% speed count as a harder chart. Plays below 100% speed don't count. Every EMHX level counts, but easier charts count for less due to lower D scores.

## How your total dd is developed

Your plays are sorted best first, and each one counts 95% as much as the one above it:


Total = best + 2nd x 0.95 + 3rd x 0.95² + ...


So your top 40 or so plays make up about 90% of your total. The best results on the hardest charts count the most.


## How to gain dd

dd only moves when a play lands near the top of your list. A result that's just "as expected" usually lands far down and adds very little. The **dd gains** tab lists the charts where a realistic good run adds to your total (high end of expected). **dd stretch** does the same for songs you haven't played: hard charts you'd still likely get 90%+ on. `MIN_DD_GAIN` in `settings.py` sets how much a chart has to add to be listed.

## How it compares to osu!

It works like osu!'s pp for the most part: 
- best play per chart
- 95% cascading weights on top plays
- Hard charts played well are what count

Big differences:
- Difficulty rating comes from fretwork's D
- Accuracy instead of timing judgments
- No bonus for the number of charts played - osu! has one because everyone plays from the same ranked maps. Libraries in 5-fret are all different, so a bonus would mostly reward a big library