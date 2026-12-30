# Notes search

**The problem:** the answer was in my notes, but finding it took longer than guessing.

**What it does:** answers a question from my own market notes, on my Mac, and shows which note each fact came from. If the notes don't cover it, it's told to say so.

1. Notes are cut into sections at their headings. Anything I've struck out is skipped.
2. A question is matched two ways: by keyword, which needs the exact word, and by meaning, which finds related ideas.
3. The best six sections go to Qwen, with instructions to give a source for every fact.

AI agents can use it too, through [kb_mcp.py](kb_mcp.py), an MCP server. It's read-only, and code refuses any file outside the folders I've chosen, whatever the agent asks for.

## Test results
| Test | Result |
|---|---|
| Right note in the top five, 20 questions | 20 of 20 with both searches together. Each one alone missed a question |
| Three market questions | Seconds, against 18 minutes by hand |
| Were those three answers right? | One had a wrong fact, since fixed |

The wrong fact came from a line in my notes that didn't say who it was about. Every line now has to make sense by itself.

## Where it fails
- It's only as good as the notes.
- Qwen sometimes states an opinion from my notes as if it were a fact, even when told not to.

## Try it
`python3 notes-search/kb.py search "Who has to report an incident?"` searches the made-up notes. It needs [Ollama](https://ollama.com) and the `nomic-embed-text` model.
