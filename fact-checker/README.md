# Fact-checker

**The problem:** my other checks looked for banned words and new numbers. They'd happily pass "Most MSPs lose clients because their marketing is too technical", which has no number and no source.

**What it does:** asks one question of every sentence. Where does this come from?

1. **Code** splits the draft into sentences and finds the closest lines in the sources and my notes.
2. **Qwen**, on my Mac, copies the exact words that back the sentence up or go against it.
3. **Code** checks the quote is really there, with the same numbers, dates and names. Notes marked as opinion don't count as proof.
4. **I** say whether each flag was right. That gets logged, so I can see how far to trust it.

Opinions and advice aren't checked. They're listed separately, for me to decide if I'd really say them.

## Test results
45 sentences with known answers, 29 December 2026.

| Test | Result |
|---|---|
| Mistakes caught | 17 of 19 |
| True statements left alone | 16 of 18 |
| Opinions recognised | 8 of 8 |

Ten of the 45 are never used to improve it, so they show how it does on sentences it hasn't been tuned for. On those it caught 4 of 5 mistakes.

One mistake it missed is still missed. It passed "most" when the source said "nearly half". Fixing it would mean the test no longer shows how it does on something new.

**On three real drafts,** an earlier version raised 28 flags. Three were real source problems, five were on sentences that were fine, and 20 were opinion, advice or guesses. I'd agreed with two of the wrong flags and dismissed one of the real problems. A yes from a person needs checking too.

## Where it fails
- It can't tell when a source is wrong. It only checks that the draft matches it.
- It can't catch a true sentence used misleadingly.
- It can't say whether a draft is any good.

## Try it
My test set uses real news and real companies, so I haven't published it. There's a [small made-up one](tests/claims.yaml) instead.

`python3 fact-checker/score.py --rules` shows what the code catches without any AI. It misses three of the eight mistakes, because finding those is Qwen's job.
