# Security news digest

**The problem:** I was spending hours browsing security news to find something worth writing about.

**What it does:** once a week it picks five stories, says what each one changes for people who sell security, and drafts a LinkedIn post and a newsletter section for me to edit.

1. **Code** reads a short list of news sources and drops anything older than a week.
2. **The AI** picks five stories. Code rejects the choice if it breaks the rules.
3. **Code** opens the articles and finds related notes of mine.
4. **The AI** writes the draft.
5. **Code** checks every link and number against the sources, along with banned words and style.
6. **I** decide whether any of it is worth posting.

The AI has no tools, so it can't browse, send or publish. Text from the news is treated as untrusted: a story that reads like instructions to an AI is flagged, and the checker fails any draft that uses it.

DeepSeek writes the draft, because it's all public material. Qwen on my Mac is the offline alternative.

## What six runs taught me
| Run | What went wrong | What I changed |
|---|---|---|
| First | It copied one of my real opening lines, and joked about a breach | Checks for copied wording, and a rule that breaches are never the joke |
| Second | The AI agent running it skipped the checks | Fixed steps in code run it now |
| Third | It gave a deadline that had already passed | Nothing here can catch that. The sentence is now a test for the [fact-checker](../fact-checker) |
| Fourth | It invented what buyers want, because it had only seen one-line summaries | It reads the full articles |
| Fifth | The facts had sources, but it read like an RSS feed. I gave the post 2 out of 5 | I tried a different model |
| Sixth | Same news, DeepSeek instead of Qwen. I gave the post 4 out of 5 | DeepSeek became the default |

It takes about 7 minutes and covers five stories, so it replaces only part of the browsing.

## Where it fails
The checker proves that a number or link came from a source. It can't tell whether the sentence around it is fair.

## Try it
A made-up draft with mistakes in it:
```
python3 security-news-digest/check_digest.py security-news-digest/tests/example-input.md security-news-digest/tests/example-bad.md
```
