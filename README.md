# Mini tools for cyber marketing

**Small AI tools for cybersecurity marketing, and an honest record of where they fail.**

By Maria Alexandre, [Drelity](https://drelity.com). December 2026.

Cybersecurity buyers are paid to be sceptical, and generic AI copy gives them a reason to be. One wrong claim can lose them for good.

I wanted to understand AI well enough to have an opinion on it, and to build something useful with it. These tools sit where my interests meet: cybersecurity first, then AI, systems architecture and the psychology of trust.

They research, draft, prepare calls and check claims. They never publish or send anything.

## What worries me about AI, and what I did about it

### 1. Privacy and safety
When I use cloud AI, privacy depends on someone else's promise. I still use it, so I decide what it gets to see.

- **[Ask router](ask-router).** Asks how private a job is before it picks an AI. Client material stays on the AI on my Mac. Internal material has names and details removed before it goes to Claude. Public material can go to whichever model tested best.
- **[Anonymiser](anonymiser).** Swaps names, companies, prices, passwords and network details for placeholders before text leaves my Mac.

**Where they fail:** the router only guards jobs that go through it, and I haven't yet tested its route to Claude with the anonymiser switched on. The anonymiser removes names, but someone could still recognise a company from its description.

### 2. Hallucination
AI writes what's likely, which isn't always what's true. So every fact needs a source.

- **[Fact-checker](fact-checker).** Looks for a source behind every factual sentence, and flags the ones without one.
- **[Notes search](notes-search).** Answers questions from my own market notes and shows where each answer came from.

**Where they fail:** the fact-checker can't tell when the source itself is wrong, or when a true sentence is used misleadingly. It missed 2 of the 19 mistakes in its test.

### 3. Everything sounding the same
Decent content is now easy to make, and decent isn't enough.

Two AI rewrites followed my rules and still didn't sound like me. Giving the AI my real posts worked better than giving it more rules. The point of view and the final edit stay with me.

- **[Security news digest](security-news-digest).** Picks five stories a week from a short list of security news sources and drafts a post, so I start from something real.

**Where it fails:** the same news gave me a post I scored 4 out of 5 from one model and 2 out of 5 from another. The second one had its facts sourced. It also read like an RSS feed.

### 4. Spam and low-quality content
AI has made it very easy to say a lot without saying anything. Threat intelligence has a good habit here: always ask "so what?" If a buyer can't do anything with what we wrote, we shouldn't publish it.

- **[Account outreach](account-outreach).** Researches one company from its public pages and drafts three emails. I choose the facts and the angle. If I don't have a point of my own to make, it stops, because without one it would be spam.
- **[Check-in brief](check-in-brief).** Prepares me for a call: who they are, what changed and what I promised. If something is still open, it tells me to fix that before I sell anything.

**Where they fail:** they can check that a quote is on the page. They can't tell whether the sentence built on it is fair.

## What I measured

| Test | Result | How solid is this? |
|---|---|---|
| Privacy rules applied correctly | 31 of 31 requests | Test requests, not months of real use |
| Private details removed | 122 of 122 | Made-up documents, and the rules were tuned on them. Real ones will do worse |
| Mistakes caught by the fact-checker | 17 of 19 | A small test set |
| True statements it left alone | 16 of 18 | The same small set |
| Research and draft three emails | 12 minutes | One company, before final source checks. By hand I'd estimate at least 90 |
| Prepare for a call | About 10 minutes | A practice run on a made-up client. By hand it's about 90 |
| Answer three market questions | Seconds, against 18 minutes by hand | One of the three answers had a wrong fact, since fixed |

These are small tests, mostly on my own work. They tell me what to trust next, not that the job is finished.

## What testing taught me

**A tool can pass every check and still be wrong.** The check-in brief scored 18 out of 18, then turned my private opinion into a line for the client. Now the test covers that, and I read the output as well as the score.

**A rule in a prompt is advice. A rule in code is a rule.** An early version of the news digest let an AI agent run the whole task. It skipped its own checks. Now fixed steps do the running, and the AI reads and writes.

**The human check needs designing too.** I reviewed 28 flags from my own fact-checker. Checked against the sources, I'd agreed with two that were wrong and dismissed one that was right. "A human reviews everything" sounds safe, but people stop looking properly when there's too much to look at.

## What I kept human
Conversations, asking for referrals, deciding what a prospect should buy, compliance wording, and pressing send.

If a relationship is automated, it isn't one. Trust also means accepting a risk. A security buyer who picks the wrong supplier may have to explain that choice to their board, so they want a person who will answer for it. An AI has nothing to lose.

## How it was made
I designed the system, set the rules, ran the tests and decided what was good enough. Claude wrote the code, which I can't do, and drafted documents for me to correct.

I don't need to write code to direct it. I do need to know what good looks like, and how to tell when it's wrong.

---

## Under the bonnet

```mermaid
flowchart TD
  A[A marketing job] --> B{How private is it?}
  B -->|Client or restricted| C[Local AI on my Mac]
  B -->|Internal, names removed| D[Claude]
  B -->|Public| E[Whichever model tested best]
  K[(Brand voice, approved claims, market notes)] --> C & D & E
  C & D & E --> F[Draft]
  F --> G[Code checks the wording and numbers]
  G --> H[Fact-checker looks for a source for each claim]
  H --> I[I decide]
```

### Why I built it this way

**Local AI or cloud AI?** Privacy decides first, then quality. Claude scored 4.5 out of 5 on a post in my voice, and Qwen, the AI on my Mac, scored 2. That's one post, scored by me. So Claude writes in my voice, and Qwen handles anything private. Qwen is also good at narrow jobs: it found the last 3 of 122 private details that the fixed rules had missed.

**Script or AI?** If a step has to happen the same way every time, it's a script. If it needs reading or writing, it's AI. I learned this when an AI agent skipped its own checks.

**Why not one big AI agent?** An agent chooses its own next step. That's useful for exploring, and risky when a check can't be skipped.

**Two safety rules**
- **If a model fails, the job can only move somewhere more private.** It never falls back to a less private one.
- **Outside text is treated as untrusted.** The news digest flags stories that read like instructions to an AI, and won't use them.

| Tool | What does the work |
|---|---|
| Ask router | Python for the rules, Qwen on my Mac to sort the job |
| Anonymiser | Presidio (open source), my own cyber rules, and Qwen on my Mac |
| Notes search | Keyword and meaning search together, on my Mac. Also available to AI agents through MCP, read-only |
| Security news digest | Python to fetch and check, DeepSeek to pick the stories and write. Public material only |
| Account outreach | Qwen to find facts, DeepSeek or Claude to write, Python to check. Public pages only |
| Check-in brief | Python to pick what it may suggest, Qwen on my Mac to word it |
| Fact-checker | Qwen on my Mac to find the quote, Python to confirm it's really there |

This is a showcase of how I work, not supported software. It's one person, one Mac, and tools I start by hand. The [examples](example-workspace) use made-up companies, and my client material, voice guide and approved claims aren't included. I rearranged the files to publish them, so the results come from my own setup.
