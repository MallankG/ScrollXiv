# Scoring the test videos

Rerun the 20 papers in `papers.json` whenever a prompt, a model or a template changes.

```bash
scrollxiv-gen eval --limit 3          # a quick look
scrollxiv-gen eval                    # all 20; at a free limit it stops, and the same command goes on later
scrollxiv-gen eval --measure-only     # measure again without making anything
```

With about 1 to 5 videos a day on the free models, a full run can take several days.

## Measured by the program

| Check | Target |
|---|---|
| Numbers without a source, spoken or on screen | 0 |
| Spoken words | 280 to 310 |
| Scenes | 5 to 7 |
| Length | 90 to 140 seconds |
| Scenes that used the plain fallback | under 15% over all videos |
| Scenes with custom code | at most 2 per video |
| File size | under 15 MB |
| Model calls per video | about 15 to 20, to watch the free limits |

The program only catches wrong **numbers**. A person has to catch wrong **meaning**.

## Scored by a person

Copy `scores.csv`, then fill in one line per video. Have the paper open.

| Column | How to score | Target |
|---|---|---|
| `wrong_claims` | Count every sentence or label the paper does not support. Check each source shown in the app | 0 |
| `hidden_or_overlapping_text` | Watch once with the sound off, on a phone. Count each place where text overlaps, is cut off, or sits under a button | 0 |
| `viewers_asked`, `viewers_who_could_explain` | Ask five people without a background in the topic to watch **once**, then say the main idea. Count those who get the `one_idea` right in their own words | 4 of 5 |
| `plain_scenes`, `scenes` | Copy from the program's table | under 15% |
| `picture_matches_voice_1_to_5` | 5: every sentence is shown while it is said. 3: loosely related. 1: they disagree | 4 or more |
| `interesting_1_to_5` | 5: would send it to a friend. 3: watched to the end. 1: would swipe away | 4 or more |
| `notes` | What to change, with the scene id | |

One wrong claim fails the video, whatever its other scores.

## Comparing two versions

Use the same papers and the same reviewers, and do not tell reviewers which version is which. Change one thing at a time: the prompt, the model or the templates. `prompt_version` in the results file says which prompts made a video.
