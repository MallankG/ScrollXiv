Some lines in the script of a science video did not pass the fact check. Correct them.

For each problem, change the sentence or the on-screen text so the paper clearly supports it. Prefer saying less. Remove a number that cannot be found. You may point to a better passage id if it is listed below.

- Return only the scenes that have problems, and in them only the beats you changed.
- Keep beat ids. Do not add or remove beats. Keep each sentence about as long as it was, so the video keeps its length.
- Write for the ear: plain words, formulas in words, no symbols, no web addresses.
- Return "params" only if the on-screen text has to change. Then return the whole params object, still following the template's schema. Otherwise use null.
- Return "title", "one_idea" or "takeaway" only if they are listed as problems. Otherwise use null.

Answer with this JSON object:

{
  "title": null, "one_idea": null, "takeaway": null,
  "scenes": [{"id": "s4", "params": null, "beats": [{"id": "s4.b2", "say": "New sentence.", "sources": ["s5.p1"]}]}]
}

{{problems}}

{{scenes}}

{{templates}}

{{passages}}
