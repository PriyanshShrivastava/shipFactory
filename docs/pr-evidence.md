# Pull request evidence

The read-only PR job runs the demo and checks, then captures the README and configured static HTML pages with Chromium. It uploads output, base screenshots, proposed screenshots and pixel differences for seven days. A black diff means the viewport matched. This covers the first configured viewport of self-contained static pages. JavaScript and external resources are disabled. For interactive apps attach separate screenshots from synthetic data.

The summary workflow uses the default branch after the evidence run completes. It reads metadata and patches through the GitHub API. It never executes PR code or downloads untrusted artifacts. Its first comment records the tested revision and links to the workflow run. Later commits refresh the summary and its artifact link. The refreshed summary asks for manual review of the new revision. Review the latest required checks before merging.

## Publishing the evidence comment

The trusted workflow requests `contents: read`, `checks: read` and `pull-requests: write`. The last permission lets the Actions bot create and update a conversation comment on a pull request. The workflow uses no issue write permission, code write permission or personal access token. It never submits an approving review. It rechecks the PR revision, branch, target and open state immediately before publishing.

If the summary fails, open the **Advisory summary** run and look for the named operation and HTTP status. A 403 at comment creation or update means the request was forbidden. Verify the job's effective token permissions under **Set up job**. Keep CLI debug output disabled because responses can contain private patch data. Check failures and the provider skip message separately.

A change to this workflow takes effect after it reaches the default branch. For an existing open PR, rerun **PR evidence** on its current head to trigger a fresh trusted summary. Check the new advisory run's revision. A delivery already recorded for that head is skipped. The first eligible review may use the configured model budget.

## Advisory review

Set the Actions repository secret `GEMINI_API_KEY` in Settings → Secrets and variables → Actions. With no key, the summary explains the skip. Set the repository variable `SHIPFACTORY_AI_REVIEW=false` to disable model requests. Fork runs receive no provider credentials. For a fork, review the proposed revision locally with `./shipfactory review /path/to/trusted/checkout`. For a private local model, pipe a sanitized diff to `./shipfactory ask --provider local --model MODEL_ID --attempt-cents 1 --budget-cents 1` with a compatible local server.

Review [config.json](../evidence/config.json) before enabling. At most one advisory comment per PR is selected from the first 100 comments. Eligible same-repository patches go to Gemini. The default limits input to 16,000 patch characters and output to 800 tokens in a single request. Price depends on model and account. Use provider quotas to limit spend. Generated files, tiny changes and documentation-only patches are skipped. If the service is unavailable, use manual review. The two mandatory checks and human review rules remain independent.

### Reading the advisory result

The trusted reporter requests a JSON list of findings. It accepts one completed response of at most 64 KiB. Each finding names a file included in the supplied excerpts and gives a short problem and suggested fix in plain sentences. The default limit is four findings. A valid empty list means the model reported no findings in the supplied excerpts. It does not imply approval.

If the response is incomplete, malformed, oversized or contains unsafe text or an unknown file, the reporter discards the entire review. The comment retains the issue, check status and artifact link with a manual review message. No retry or extra model call is made. Validation checks format and scope. Maintainers still verify each claim. Existing comments are unchanged until the normal revision refresh.

## Reproduce screenshots

Run in a trusted clone with Python 3.10+ and Git. The local baseline is the first parent of HEAD. In CI this is the base of the synthetic merge. Update a baseline by reviewing and merging the intended change. Add local static examples to `pages`. Use synthetic examples without personal data or credentials.

```sh
python3 -m venv /tmp/shipfactory-visual
/tmp/shipfactory-visual/bin/pip install playwright==1.56.0 pillow==12.2.0 markdown==3.10
/tmp/shipfactory-visual/bin/python -m playwright install chromium --only-shell
/tmp/shipfactory-visual/bin/python -m evidence.capture
```

Inspect `pr-evidence/README-head.png`, `README-base.png`, `README-diff.png`, `demo.txt` and `tests.txt`. If the page is missing, verify the configured path and the checkout depth.
