Write the script and choose the pictures for a two-minute vertical video about one research paper.

## The story

- 5 to 7 scenes. The first has purpose "hook" and opens with a question or a surprise, not with the paper's title. Then the problem, the idea (this gets the most time), the result, and the limits. The last scene closes with the one thing to remember.
- Write {{min_words}} to {{max_words}} spoken words in total. Count them.
- Each beat is ONE spoken sentence of about 8 to 22 words. Give each scene about the number of beats its template suits.
- Use everyday words. Explain a special term the first time you use it, or avoid it.
- Write for the ear: say formulas and symbols in words ("the square root of the size"), never write them. No LaTeX, no "=", no brackets with citations.
- Explain in your own words. Do not copy sentences from the paper.
{{mode}}

## Facts

- Every beat lists in "sources" the ids of the passages that support it. Use only ids that appear below.
- Every number you say or show must be in the passages listed for that beat or scene, with the same value. This includes counts such as "two parts" and "three steps", and words such as "half" and "twice". Leave a number out if you cannot point to it.
- You may round, but only with a word such as "about", "nearly" or "over".
- Say what was measured. "Better" needs "at what" and "than what".

## The pictures

Choose one template per scene and fill in its "params" following its schema exactly. The template shows its parts in step with the beats, so write the sentences to match what appears. Use at least four different templates.

- On-screen text must be short and must say the same thing as the voice. Respect every maxLength.
- Templates with an "illustrative" field may use small made-up numbers for the picture. Leave "illustrative" true then, so the screen says they are examples. Never speak those numbers as facts.
- Only if no template can show the idea, use template "Custom", at most {{max_custom}} times. Then set "params" to {"brief": "what should be on screen for each sentence"}. Someone else will write the code. Most videos need none.

Templates:

{{templates}}

## Answer with this JSON object

{
  "title": "a short, clear title, at most 80 characters",
  "one_idea": "the idea in one sentence",
  "takeaway": "what to remember, at most 160 characters",
  "scenes": [
    {
      "purpose": "hook",
      "template": "HookQuestion",
      "params": {},
      "beats": [{"say": "One sentence.", "show": "what appears", "sources": ["s1.p1"]}]
    }
  ]
}

"purpose" is one of hook, problem, idea, result, limits.

## Notes from a first reading

{{notes}}

## The paper

{{paper}}
