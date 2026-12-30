# Ask router

**The problem:** choosing the right AI for each job was a rule in my head, and nothing made me follow it.

**What it does:** one command for any AI job. It asks how private the material is, sorts the job, asks for what's missing, then sends it to the right place.

| Step | Who decides | Why |
|---|---|---|
| How private is it? | Me. Code can raise my answer, never lower it | A model must not make a privacy call |
| What kind of job is it? | The AI on my Mac suggests, I confirm | Sorting is a job small models do well |
| Which AI? | Code, from [routes.yaml](routes.yaml) | Privacy first, then quality |
| Is the request good enough? | The AI finds what's there, code asks for the rest | Small models find things well and judge badly |
| Run it? | Me, after seeing the exact prompt | Nothing leaves the Mac without my yes |

## Where jobs can go
| Material | Allowed |
|---|---|
| Public | Qwen, DeepSeek, Claude |
| Internal | Qwen, or Claude after the anonymiser |
| Client confidential | Qwen only |
| Restricted (passwords, network details, deal values) | Qwen only |

Replies to people, compliance wording, choosing an offer and personal favours never go to an AI. If DeepSeek fails, Qwen takes over. If Qwen fails, the router stops.

## Where it fails
- It only guards jobs that go through it. I can still paste anything into a chat by hand.
- It spots passwords, IP addresses, emails, phone numbers and client names I've listed. Private material with none of those is only as safe as my first answer.
- The route to Claude through the anonymiser hasn't been tested on real work yet.

## Test results
31 made-up requests, 29 December 2026.

| Test | Result |
|---|---|
| Privacy rules, in code | 31 of 31 |
| Sorting the job, by Qwen | 31 of 31 |
| Spotting what a request already says or leaves out, by Qwen | 41 of 43 |

I changed the tool slightly after that run and haven't repeated the two Qwen tests.

## Try it
`python3 ask-router/route.py --rules` checks the privacy rules without any AI.
