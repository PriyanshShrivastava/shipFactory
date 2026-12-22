# Context measurements

Run `python3 -m benchmarks.context` at the repository root. The [raw sample](context.json) measures three synthetic file retrieval tasks with a full-input baseline and bounded ranking. Each retrieval assertion checks that an expected file is represented. Timing varies by machine. Prompt counts use UTF-8 bytes divided by four, rounded up. Model output, human corrections and review quality are unmeasured. Null means unknown.

With the [decision module](../factory/decisions.py) installed and routing enabled, `--jev` adds a remote routing case with the same synthetic inputs. This can incur charges. Inspect recorded fallbacks before interpreting results.

The live dispatcher loads the selected role only. It includes matching path and line windows subject to stage-specific character limits. The limits apply to file context, excluding the skill, prior artifacts and reviewed diff. Development uses a file map with excerpts. QA prefers matching tests. USAGE.md reports estimated input size and reserved cost for completed calls. Compare the evidence and tests before changing model tiers or narrowing context.
