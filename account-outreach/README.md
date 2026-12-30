# Account outreach

**The problem:** personal outreach takes time, and outreach written by AI invents familiarity. Security people notice both.

**What it does:** researches one company from its public pages and drafts three emails. It has no send button.

| Step | Who |
|---|---|
| Open the public pages | Code |
| Find business facts and quote them | Qwen, on my Mac |
| Throw out any quote that isn't on the page | Code |
| Check the fit, choose the facts, set the angle | Me |
| Write three emails | DeepSeek, Claude or both |
| Check length, sources, numbers, promises and tone | Code |
| Score, edit, decide | Me |

If I don't give it a point of my own, it stops with this message: "Without a point of your own this would be spam, so I stopped."

It also won't use a breach as a reason to write, promise a result, or pretend to have been following someone. Code adds my name and a way to opt out to every email.

## Test results
One company, 29 December 2026.

- About 12 minutes, against at least 90 by my own estimate.
- I scored Claude's emails 4 out of 5 and DeepSeek's 3. That wasn't a fair race, because Claude already knew some of the background.
- Every check passed, and two of the emails were still wrong. They said "your site says" about something on an investor's page. Code now looks for that. Run again on the same six emails, it flagged both wrong ones and left the other four alone.

## Where it fails
It can check that a quote is on the page. It can't tell whether the sentence built on it is fair, so I read each source before I use a line.

The rules are in [rules.yaml](rules.yaml).
