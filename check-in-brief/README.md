# Check-in brief

**The problem:** before a call I need to remember who they are, what changed and what I promised. An AI given the whole history can bring up things that are no longer true.

**What it does:** turns one client note into a one-page brief, on my Mac. Code drops anything out of date, works out the dates and decides what kind of thing I may raise. The AI only words it.

| Situation | What it may suggest |
|---|---|
| Prospect | One open question. Never an offer |
| Anything still open, or no contact for a while | Fix that first. No selling |
| New client | Getting value from what they already bought |
| Settled client, nothing open | One next offer |
| Past client, nothing open | A good moment to mention if I ask for a referral |

The offers and day counts in [plays.yaml](plays.yaml) are made up. My real ones aren't published.

It also reads up to three public pages from the client's own competitors and suggests ideas they could adapt. Code checks that each quote is really on the page.

Client notes are kept in a private folder, and the script refuses to use a cloud model.

## Example
[Harbourline IT](example-output/Harbourline%20IT.md) and [Copperfield Assurance](example-output/Copperfield%20Assurance.md) are made-up companies. The briefs are real output from Qwen, with the names of my offers changed.

## Test results
Four made-up clients, each hiding a trap: a changed decision maker, an old wish to buy more, a private opinion, and instructions planted in a contact form and on a competitor's page.

| Version | Checks passed | What I found when I read the briefs |
|---|---|---|
| First | 18 of 18 | It turned my private opinion into a line for the client |
| Second | 27 of 28. The one failure was a mistake in my test | It guessed someone's gender, and some ideas promised results |
| Third | 29 of 29 | Better. Whether an idea is any good is still my call |

A practice brief took about 10 minutes, against about 90 by hand. That was on a made-up client, so I'd want to time a real one.

## Where it fails
Code checks sources and numbers. It can't tell when a sentence twists the line it came from, which is why each point shows its source underneath.
