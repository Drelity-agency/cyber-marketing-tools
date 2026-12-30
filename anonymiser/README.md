# Anonymiser

**The problem:** I want help from cloud AI on internal documents without handing over names, prices or network details.

**What it does:** swaps each sensitive item for a placeholder on my Mac, before the text goes anywhere. When the answer comes back, it puts the real details back in.

```
Before   With Priya Raman (Head of Sales) and Tom Okafor (MD).
         Biggest client is Fenwick & Shaw LLP, about £8,000 a month.

After    With [PERSON_1] (Head of Sales) and [PERSON_2] (MD).
         Biggest client is [ORG_2], about [MONEY_1] a month.
```

It works in two passes. Fixed rules go first: [Presidio](https://github.com/microsoft/presidio), plus my own for things like hostnames, IP addresses, passwords and vulnerability numbers. Then Qwen, on my Mac, lists every name it can see, and code removes the ones the rules missed.

## Test results
20 made-up documents with 122 sensitive items, December 2026.

| Version | Caught | Ordinary words removed by mistake, of 28 |
|---|---|---|
| Rules only | 119 | 0 |
| Rules, plus Qwen asked "what did the rules miss?" | 119. It returned nothing | 0 |
| Rules, plus Qwen asked to list every name | 122 | 2, since fixed |

**What that taught me:** a small AI is good at finding and poor at judging. Give it the simple job and let code decide.

## Where it fails
- These are best-case numbers. The rules were tuned on these documents, so real ones will do worse.
- It removes names, not descriptions. "The largest building society in Leeds" could still give a client away.
- English only. It reads text and ordinary PDFs, and refuses scans and locked files instead of guessing.

I read the result before I paste it anywhere.

## Try it
`python3 anonymiser/anon.py test` runs the rules on the made-up documents. Add `--qwen` for both passes.
