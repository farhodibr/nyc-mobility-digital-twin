# Subway disruption research speaker guide

## Open with the finding

> I wanted to know whether completed Uber and Lyft pickups increase near a subway disruption. I used alerts to identify incidents, reconstructed train records to measure where service was lost, and compared the pickup change in affected taxi zones with the change in similar zones at the same hours. For the matched sample, I estimate **18.06 additional pickups per hour** during measured weekday daytime service loss. The 95% confidence interval is **12.06 to 24.05**, based on **368 episode–zone pairs from 163 incidents**.

If you have another 20 seconds, explain why the comparison matters. Pickup activity can rise across a borough as the day gets busier. The analysis subtracts the change in comparison zones and then adjusts for each pair’s usual weekday and hour pattern and for weather. The outcome is completed pickups in taxi zones, so the study can speak to local ride activity. Identifying individual riders who switched from the subway would require a different dataset.

## 1. Measure the subway disruption

**The logic.** An alert gives you the incident, stated cause, and routes to investigate. Reconstructed train stop records let you ask which route, direction, and station complex actually show reduced service. The notebook counts trains in 15-minute bins. It compares those counts with the median counts from up to six earlier comparable days with usable data and no known route disruption, requiring at least three days.

**Worked example.** Suppose five trains would ordinarily appear across two 15-minute bins, and no train of the affected route appears in either bin. That meets the weekday daytime threshold for a route-loss flag. If another route still serves the station in that direction, riders retain some subway service. The stronger access-loss flag requires the absence of trains from all routes in that direction. Partial loss captures service that continues at no more than about half of expected train volume, subject to the run rules.

**Why multiple sources?** Alerts can cover reroutes, skipped stops, and alternative routes. An alert may begin after service changes or end before the train pattern recovers. Feed outages can also make trains disappear from the records. The notebook checks archive and feed coverage and carries uncertain exposure forward as unknown. The train archive reconstructs stops from real-time records, so it provides evidence about service patterns with measurement error. The manual review recorded two supported cases out of 50 sampled rows. That review is a check on how the rule used the available train records, with limited breadth and the same source limitations. [Measurement notebook](../notebooks/03_mta_disruptions_measured_v3_1.ipynb) · [Validation notebook](../notebooks/04_mta_disruptions_validation.ipynb)

## 2. Decide which taxi-zone hours count

**The logic.** The measurement notebook maps stop records to station complexes and then to TLC taxi zones. In the causal notebook, a qualifying loss spell has at least four consecutive 15-minute bins in the same episode, route, direction, and station complex. It must contain at least one complete clock hour. A treatment hour can then enter if that spell overlaps at least 45 minutes of the hour and the other quality checks pass. This keeps brief or disconnected gaps from accumulating into a treated hour.

**Worked example.** A qualifying loss spell from **10:15 a.m. to 12:15 p.m.** overlaps the 10 a.m. hour by 45 minutes and the 11 a.m. hour by 60 minutes. Both hours can enter. The noon hour has only 15 minutes of loss and stays out. A spell from **10:15 to 11:15** spans 60 minutes but contains no complete clock hour, so the spell does not qualify. Pickups are measured over the whole clock hour.

**Why those windows?** The main design focuses on selected causes and nonholiday weekday daytime treatment hours, from 6 a.m. through 7:59 p.m. It takes three complete baseline hours before the earlier of first recorded alert and first attributed exposure. That reduces the chance of including already-affected hours in the baseline. If an episode has no recorded ending, the notebook excludes it as a treatment and blocks its mapped zone-hours through 48 hours after the last active update. That buffer protects the comparison sample when recovery timing is uncertain.

The hourly panel spans July 2024 through June 2026. Effects are estimated starting in September 2024 so each candidate has eight earlier weeks available for matching. The join retained 2,890,800 zone-hours across 165 subway-served zones. From 679 candidate episode–zone pairs, 370 acquired a historical match. Two lacked a usable weekday–hour combination, leaving 368 pairs. The final estimate describes this retained sample. [Causal notebook, sections 2–7](../notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb)

## 3. Choose the comparison zones

**The logic.** A comparison zone should have had similar pickup activity before the disruption and remain free of known exposure and quality problems in the event window. The notebook chooses candidates in the same borough. It excludes the affected zone, zones sharing a station complex, and zones exposed to the same episode. Comparison zones must stay usable from the first baseline hour through the last treatment hour.

To compare histories, use the eight earlier weeks at the same timestamps. A candidate needs at least 280 common usable hours and at least 50% coverage. Its mean pickup volume must be between half and twice the affected zone’s mean. Rank the remaining candidates by the root mean squared difference in their pickup counts and keep up to three.

**Matching score**

```text
Pickup-count RMSE = √[average((affected pickups − candidate pickups)²)]
```

**Illustrative example.** Over three comparable hours, the affected zone records 100, 120, and 140 pickups. Candidate A records 95, 125, and 135. Candidate B records 90, 110, and 150. Both profiles rise over time. A has an RMSE of 5 pickups and B has an RMSE of 10, so A ranks ahead under this score. The real comparison uses hundreds of eligible hours. Similar history helps select plausible controls. The causal interpretation still depends on how those zones would have moved during the event without service loss.

**What selection changes.** About 54.5% of candidate pairs obtained a historical match. Coverage differed by borough, from about 37% in Manhattan to 66% in Brooklyn. This is one reason to describe the matched incidents and zones rather than generalize the estimate to the entire city. [Causal notebook, section 6](../notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb)

## 4. Calculate the estimated pickup change

### Start with two changes

At each hour, subtract the mean pickup count across the selected comparison zones from the affected zone’s count. For each episode–zone pair, compare the average gap during service loss with the average gap before it. This is the raw matched difference-in-differences.

```text
Raw contrast = (affected during − affected before)
             − (comparison during − comparison before)
```

**Illustrative example.** The affected zone rises from 100 to 150 pickups per hour. Its comparisons rise from 80 to 100. The affected zone gained 50 and the comparisons gained 20, so the raw contrast is **30 additional pickups per hour**. In the actual raw sample, the affected zones gained **45.35** and comparisons gained **28.02**, leaving **17.33**. Those three numbers are a good way to show why a before-and-after comparison alone would exaggerate the study’s estimate.

### Subtract the usual weekday and hour gap

A treated zone might normally pull ahead of its comparisons at noon. The notebook estimates their usual pickup gap at each weekday and hour using clean, earlier observations for the same pair. It subtracts that expected gap from the event-hour gap. Missing historical combinations prevent this adjustment, which is why two matched pairs leave the primary sample.

**Illustrative example.** Before the event, the observed gap is 20 and the usual gap is 15. During the event, the observed gap is 50 and the usual gap is 25. The weekday–hour-adjusted change is **(50 − 25) − (20 − 15) = 20**. If the fitted weather adjustment accounts for three more pickups per hour, the remaining contrast is **17**.

### Account for weather and pair baselines

```text
Adjusted pickup gap = pair baseline + β × during disruption
                    + weather terms + unexplained variation
```

The dependent variable is the treated-minus-comparison pickup gap after removing its usual weekday–hour pattern. Each pair has its own baseline. The during-disruption indicator is zero before the loss and one during the loss. The coefficient **β** is the common adjusted pickup contrast. The model uses linear terms for rain, snow, wind, and temperature, with separate weather slopes for the affected zone and the average of its comparisons. It estimates the slopes across event windows, since one pair’s history might contain too little weather variation to estimate its own.

Each pair gets equal weight within the baseline and treatment portions. A pair with a longer disruption therefore does not gain weight simply because it has more treated hours. An incident affecting several retained zones can contribute several pairs. The primary estimate is **18.06** after these adjustments. The weekday–hour-only estimate was **18.40**, so including weather changed the overall contrast by about one-third of a pickup per hour in this specification. [Causal notebook, section 7 and specification comparison](../notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb)

## 5. Interpret uncertainty and borough results

The notebook clusters uncertainty by incident because several affected zones can move together within one disruption. The 95% interval **12.06–24.05** describes uncertainty around the average contrast under the fitted model. It does not describe the spread of individual incidents. Exposure labels, comparison-zone choices, and the estimated historical baseline are taken as given in this interval. The median pair contrast was **11.93**, and the 10% trimmed mean was **13.94**. Some large positive pairs pull the mean upward.

| Area | Estimated additional pickups per hour | 95% interval |
| --- | ---: | ---: |
| Study-wide | 18.06 | 12.06 to 24.05 |
| Brooklyn | 22.11 | 11.98 to 32.24 |
| Queens | 19.73 | 7.21 to 32.24 |
| Bronx | 12.42 | 2.81 to 22.03 |
| Manhattan | 10.21 | −1.19 to 21.62 |

The borough results come from a model that allows separate borough contrasts with shared weather slopes. Brooklyn and Queens also show positive estimates using the same-zone historical approach. The Bronx is more sensitive to the approach. Manhattan’s interval includes zero, so the study leaves that borough inconclusive. Comparing separate intervals does not formally test whether the borough effects differ. [Causal notebook, sections 7, 10, and 11](../notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb)

## 6. Explain what each robustness check can tell you

| Check | What it changes | What to say aloud |
| --- | --- | --- |
| Event study | Plots the pickup gap relative to the hour before the earlier alert or exposure anchor. | On the 201 pairs observed throughout the window, pre-anchor estimates were close to zero and their intervals included zero. That supports the timing story. The pre-event plot is a visual diagnostic, and there was no joint pretrend test. |
| Placebo dates | Moves matched windows by whole weeks to other clean dates with the same clock hours and zones. | On 338 pairs with placebo dates, the real estimate was 18.02 and the placebo estimate was 1.62. Because placebo dates were drawn separately by pair, including within some shared incidents, treat the simulation as descriptive evidence. |
| Nearby comparison zones | Drops adjacent or nearly adjacent comparison zones and rematches on the common eligible sample. | The estimate moved from 18.21 to 18.08. Nearby controls did not drive the result under this check. Spillovers can still extend farther or affect driver movements. |
| Leave-one-incident-out | Drops each incident in turn while keeping the fitted adjustments fixed. | The average ranged from 16.94 to 18.77. The strongest incident moves it, and the overall increase remains when that incident is left out. |
| Same-zone history | Predicts the affected zone’s usual activity from its earlier history and removes its baseline prediction error. | The linear reference gives 14.81 additional pickups per hour, with a 95% interval of 7.94 to 21.68. The result is smaller, which shows the estimate depends in part on the counterfactual. |
| Full-hour treatment rule | Compares the earlier full-hour rule with the revised rule allowing 45 minutes in a qualifying spell. | The overall estimate changed from 18.08 to 18.06. This particular timing choice mattered more for sample size than for the average. |

For the same-zone method, the formula is **average(observed − predicted) during minus average(observed − predicted) before**. The XGBoost appendix produced **14.53**. The linear model had slightly lower MAE and RMSE on the reported validation hours, so it remains the primary same-zone reference. Those validation hours were used to select XGBoost settings. Both alternatives use related data and can share the same biases as the main analysis. [Causal notebook, sections 8–12](../notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb)

## 7. Walk through one real incident

On **May 20, 2025**, incident **201488** began at **9:17 a.m. New York time** in the exported records. The alert describes westbound L train disruption between Myrtle–Wyckoff Avenues and Bedford Avenue after a train’s brakes activated near Jefferson Street. In **Bushwick North**, the observed average during eligible disruption hours was **268.5 completed pickups per hour**. Its adjusted pickup contrast was **+165.46 per hour**. In **Ridgewood**, the observed average was **129.0**, and the adjusted contrast was **+5.53**.

> This example shows how differently taxi zones can respond to the same incident. It was the most influential incident in the leave-one-out check, so I use it as a walkthrough and then show what happens when it is removed.

The adjusted contrasts compare before-to-during changes after matching and adjustments. The export does not supply a separate confidence interval for each incident–zone estimate or an independent count of riders who switched modes. [Exported matched incidents](../website/dist/subway_incidents.json) · [Causal notebook, influence check](../notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb)

## 8. Practice likely audience questions

**What makes this causal?** The design compares how an affected zone changed with how comparable zones changed at the same time. The central assumption is that, without service loss, their adjusted gaps would have evolved similarly around the incident. Matching, pre-event plots, and placebo dates help examine that assumption. A local shock that changes pickups at the same time as the loss could still bias the estimate.

**Why use alerts at all if train records measure the loss?** The alert ties a change in service to a specific incident and identifies routes and timing to inspect. The train records help locate the loss and estimate how long it lasted. The study keeps those clocks separate.

**Why compare zones in the same borough?** It keeps the comparison geographically closer and narrows the pool toward zones with similar travel conditions. The eight-week pickup history then screens how similar their observed pickup patterns were. Shared exposure and spillovers remain possible, which is why the study also tests excluding nearby controls.

**Did 18 people per hour switch from subway to ride-hail?** The estimate is about additional completed pickup events near affected stations during the study’s service-loss windows. It can reflect several responses, including people changing pickup locations or drivers repositioning. The records contain no link between an individual pickup and a subway rider.

**Why should I trust the estimate if a different model gets 14.81?** Both approaches point to an increase. The main one asks how similar zones moved at the same time. The other asks what the affected zone’s history predicts. Their difference shows how sensitive the magnitude is to the comparison choice.

**Can you say the effect is bigger in Brooklyn than in Queens?** Brooklyn’s point estimate is larger. The study did not run a formal Brooklyn-versus-Queens contrast, so I describe both estimates and support strongest conclusions about their direction.

**What surprised you?** The comparison zones also gained about 28 pickups per hour in the raw sample. An affected-zone-only story would have assigned much of that shared increase to the disruption. I was also surprised by how much the estimates varied by incident and how sensitive the Bronx was to the comparison method.

**Why report pickups per hour instead of a percentage?** Pickups per hour is the primary model’s directly interpretable scale. A secondary calculation gave about **11.23%**, but it divides by estimated expected pickups, and two pair-level denominators were negative. I use the count result in the headline and discuss the percentage as approximate.

**Does it tell us when pickups go back to normal?** The event study checks timing around the alert or exposure anchor. A recovery study would need a separate measured service-restoration time and enough clean post-restoration hours.

**What would you improve next?** Expand independent validation of measured exposure, check how sensitive results are to different comparison rules and possible spillovers, and add a separate recovery design. I would also document the next study’s analysis choices before reviewing the pickup results.

## Numbers to keep handy

- **18.06** additional completed pickups per hour, **95% interval 12.06–24.05**.
- **368 episode–zone pairs from 163 incidents** in the primary model.
- **45.35 − 28.02 = 17.33** pickups per hour before the weekday–hour and weather adjustments.
- **14.81** pickups per hour in the same-zone linear check.
- **Brooklyn and Queens** were positive in both main approaches. **Manhattan** remains inconclusive.

For a presentation, start with the finding, explain one simple comparison, then show one robustness check chosen for the audience’s question. Keep the full sample rules, model equation, and method comparisons ready for follow-ups.
