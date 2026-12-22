# Launch rehearsal

## Traqco example

Reproduce a planning handoff for WhatsApp screenshot expense logging with a fictional receipt.

```sh
./shipfactory plan --brief "Traqco: preview one expense from a WhatsApp screenshot. Synthetic merchant Blue Cafe, INR 120, 2026-01-02. Require confirmation before saving, prevent duplicate imports and discard the image."
```

Expected worksheet sections include scope, approach, verification and release. A suitable acceptance test imports the synthetic receipt twice, confirms one preview, then checks for one saved expense and no retained image. The worksheet describes the task. It does not process an actual screenshot.

## Publication checklist

- GitHub: verify the clean-clone instructions, release notes and public issue links.
- Product Hunt: show the local failed test, repair and final result in the demo.
- Peerlist: link the repository and describe the approval checkpoints.
- Indie Hackers: share the reproduction command and ask where setup failed.
- Builder communities: check posting rules and remove private content from any screenshots.
- Review the generated Markdown card and evidence before posting. Publish cost comparisons only alongside raw measurements.
