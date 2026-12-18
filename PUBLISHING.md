# Publishing to the Omarchy plugin marketplace

Written 2026-09-08. Status: **listed and verified as
`costafot.omarchy-android-dev`** at
https://plugins.omarchy.org/plugin.html?id=costafot.omarchy-android-dev,
from #18888 at `cd2eb40` (v2.0.1), with a maintainer's manual-setup
override: the listing reads "Manual setup" and shows no install command
(see the Submission log at the end). The first listing,
`costafot.android-dev` from #5546 at `91acdb8` (v1.13.0), was removed in
the marketplace's QA sweep of 14–16 December 2026 and that id is retired
for good; 2.0.0 is the plugin under the new id, filed as a new
submission. This mirrors what was done for `costafot.markets`
(`~/Work/omarchy-markets/PUBLISHING.md`, the short version) and
`costafot.clippy` (`~/Work/omarchy-inappropriate-clippy/PUBLISHING.md`,
the long one, with the form's fields and the prior art).

## The flow (https://plugins.omarchy.org/publish.html)

Marketplace repo: https://github.com/omacom/omarchy-plugin-marketplace
(docs there: `SUBMISSION.md`, `SECURITY.md`, `VERIFICATION.md`).

1. Repo prep: root `manifest.json`, README with install **and remove**
   commands, `LICENSE`, root `preview.png` (16:9; the marketplace makes the
   card and detail images from it). Public repo, pushed, a GitHub release
   per version (the listing links `releases/latest`). All done.
2. `omarchy plugin validate ~/Work/omarchy-android-dev` on the real
   checkout, not the symlink in `~/.config/omarchy/plugins`.
3. First submission: the "Submit a plugin" issue form, title
   `[Plugin]: Android Dev`. Later releases: the "Verify plugin" form
   (`issues/new?template=verify-plugin.yml`, action "Verify and publish a
   newer upstream commit") with the full 40-character target SHA.
4. Two bots comment on the issue: "Marketplace validation" (structure and
   Quattro compatibility at the exact commit) and "Automated security
   baseline" (`passed`, `review-required` or `needs-fixes`). Editing the
   issue body re-runs them; a comment or a push triggers nothing.
5. A maintainer reviews by hand and labels `approved-and-verified`. The
   publication bot runs separately, in batches: it labels `listed`,
   comments the URL and closes the issue. The listing will be
   https://plugins.omarchy.org/plugin.html?id=costafot.omarchy-android-dev.

## The branch rule

**`main` is the marketplace.** The listing pins a commit, but the badge
follows HEAD of the default branch: the catalog re-validates every new HEAD
on its own, and any HEAD newer than the verified commit shows as
"Update unverified" until the next Verify issue is approved, docs-only
commits included. While a Verify issue is open, a push breaks the approval
outright (`update-upstream-changed`: HEAD must still be the target commit).

So `main` sits on the last release tag and moves only at release time.
Everything between releases is committed on `next`, which can be pushed
freely. A release is one sitting: merge `next` into `main`, bump
`manifest.json` and the CHANGELOG (this repo bumps them with every change,
so the merge already carries the version), tag `vX.Y.Z`, push `main`,
`gh release create vX.Y.Z --title X.Y.Z --notes-file <the CHANGELOG entry>`,
then file the Verify issue at that HEAD and record its number below. If a
fix lands while the Verify issue is still unreviewed, edit its Target
commit rather than pushing after approval.

## What the security baseline reads

The baseline flags a fixed set of tokens as capabilities and a maintainer
then has to rule on each. This tree names none of them, in prose or in
code, and `tests/test_tree.py` fails if any tracked or untracked file does
(the test assembles them from halves so it does not name them either).
The list itself is on the board, in the submission issue (COS-109), on
purpose not here. The README says "install the `android-tools` package or
the SDK platform-tools" and never gives a command line for it; keep it so.

The scanner also probes every binary asset whose file name contains
`install`, `installer`, `setup` or `uninstall` and fails closed on one it
cannot read as text (`security-baseline-scope.mjs`; seen 2026-09-08 with
`apks-installed.png`: "is not a supported text file", no approval possible).
`test_tree.py` pins that no file in the tree carries such a name. The
scanner can be run locally against a pushed commit: clone the marketplace
repo, then `runSecurityBaseline(repoUrl, sha, { requiredPaths })` from
`scripts/security-baseline.mjs` with `GITHUB_TOKEN` set (`gh auth token`);
Markets' listed commit is the control that passes. On this tree the scan
completes as `review-required` with one capability, `package-manager`: its
regex reads the word `apk` followed by `install` in any scanned text as
Alpine's package manager, and the helper's APK verb is spelled that way in
the README and in `cli.py`. Renaming the verb would look like evading the
scanner (Costa, 2026-09-08), so it stays and the maintainer notes explain
it; a maintainer accepts a capability by hand, as Clippy's were.

What a maintainer will read, and what the notes below say up front:

- The QML never runs `adb`. One Python helper (`bin/omarchy-android-dev`,
  stdlib only, no pip, no venv, no binaries) is started as
  `/usr/bin/python3 <plugin dir>/bin/omarchy-android-dev …` through
  `/bin/sh -c 'exec "$0" "$@"'`, absolute interpreter and absolute path,
  and answers one JSON line; every error rides inside the JSON and the
  helper never crashes. Every adb call is an argument list with `-s SERIAL`,
  a deadline and an output cap, never a shell string on the host; the whole
  run has a 60 s alarm and the store a SIGTERM/SIGKILL pair behind it.
- The device end is a shell: adbd runs the joined arguments of `adb shell`
  and `adb exec-out` with `sh -c`. Every argument of a device command is
  quoted for it (`Adb.shell`, since 2.0.1); the three fixed read scripts
  are the only lines run as written, with nothing from a device or the
  user in them.
- A recording comes off the device through `adb exec-out cat` into a file
  the helper writes, at most 1 GiB, the partial file removed at the cap
  (since 2.0.1; it was an unbounded `adb pull`).
- Children: `adb` (the user's own), `omarchy-notification-send`, `wl-copy`
  and `wl-paste` as argv; `scrcpy`, the SDK `emulator` and
  `xdg-terminal-exec` for logcat, launched detached through `uwsm-app` the
  way Omarchy's launchers do and never signalled; `qrencode` for the pairing
  QR with the payload on its stdin. Nothing is killed by name, no PID
  files, no `/tmp`.
- Network: none of the plugin's own. adb talks to its server on
  `127.0.0.1:5037`, to the device over USB, and to a phone's address on the
  LAN for wireless debugging; adb's mDNS discovery is multicast on that LAN.
  No internet, no accounts, no telemetry.
- State in `~/.local/state/omarchy/costafot.omarchy-android-dev/` (0700, checked on
  every run, atomic 0600 writes; the pairing PNG while a session runs).
  Config writes: only the plugin's own entry in `~/.config/omarchy/shell.json`
  on Save in the Settings page, one `updateEntryInline`.
- The device changes it makes are the ones the user asks for on a page:
  developer toggles, `pm clear`, `uninstall` (behind a dialog), `install`,
  permission grants, `input text`, key events, `wm density`, the font
  scale, dark mode. The pairing code goes to `adb pair` on stdin, never on
  an argv.
- Every QML `Text` is `Text.PlainText`; `preview.png` and the screenshots
  are my own captures.

## What the maintainer's review refuses

The bots are the first gate; a maintainer reads the tree after them and
applies `needs-fixes` for what the scanner cannot see. Seen on this
submission and on four others in the same week (2026-09-06 to 2026-09-08,
the same reviewer): a root `AGENTS.md` in the validated commit. The
installed folder is the repository cloned whole and the manifest
has no packaging exclusion, so a coding agent opened in or above it reads
that file as instructions nobody reviewed. The fix every submitter made is
the file leaving the tree, and that is this repo's rule since 1.13.0: the
reference is `docs/reference.md`, the session notes are an untracked
`AGENTS.md` that `.gitignore` keeps out (with `CLAUDE.md`), and
`tests/test_tree.py` refuses a tracked agent-instruction file at any depth.
The same reviewer had listed omarchy-markets with its `AGENTS.md` in place,
so an update to that plugin will meet the rule too.

The review of 2.0.0 on #18888 (2026-12-18, HANCORE-linux) read the adb
surface itself and found two things, both fixed in 2.0.1:

- **A host argv is not a device argv.** `adb shell` joins its arguments
  with spaces and the device runs the line with `sh -c`, so the deep link
  URL, passed as one argv entry, could carry shell syntax onto the phone
  (reproduced on the emulator: a `;touch${IFS}…` link made the file). The
  rule since 2.0.1: `Adb.shell` quotes every argument, nothing pre-quotes,
  and `tests/test_adb.py` refuses an unquoted `shell` or `exec-out` argv
  outside `adb.py` and any `shell_script` caller but the three
  `READ_SCRIPT`s.
- **Every transfer to the host has a byte cap.** The recording's `adb pull`
  had none; a stdout cap does not cover a file adb writes itself. The rule:
  the bytes pass through the helper and stop at a cap, and the partial file
  is removed.

## What gets a plugin delisted

The marketplace's README has a "QA & Lifecycle Policy". It re-validates
the default branch's HEAD on its own schedule, and a plugin is delisted when
it fails that compatibility check and has had no upstream commit for long
enough: 30 days for a `Compatibility failed`, 90 days for confirmed Omarchy
4.5 / 4.6+ errors (`needs-fixes`). Stars never count; a listing with an open
verification request is skipped. **A delisted id is retired for good**
(`registry.json`'s `retiredPluginIds`), and the only way back is a fresh
submission under a new id. Nobody files an issue or sends a notice first.

Android Dev went in the sweep of 14–16 December 2026 (about 2,000 ids):
`qt612-unqualified-color`, a bare `Color.*` in the QML, which Qt 6.12
shadows with its own QtQuick `Color` type, and no commit on `main` since
2026-09-08 (`next` had some until 2026-09-10, but the catalog reads `main`). The check lives
in `site/assets/js/compat-check.js` of the marketplace repo
(`checkQmlCompatibility`); `tests/test_tree.py` now refuses a bare `Color.`
in any QML file. Two things keep it from happening again: the check is in
the tests, and a release reaches `main` before 90 days pass without one.

## The form (first submission)

- Category: Developer Tools. Tags: Bar, Quickshell; suggested tag
  "android".
- Maintainer notes: the bullets above, in prose, with the current HEAD SHA
  and the release URL.
- Five checkboxes, all ticked; the six headings must stay in order or the
  bot ignores the issue.

## After it's listed

- Add the marketplace URL to the README under the install command, on
  `next`, and it ships with the next release (a docs-only push to `main`
  turns the badge to "Update unverified").
- Close COS-109 on the board with the issue number and the listing URL; the
  projects page entry on the site gains its Marketplace link.

## Submission log

- 2026-09-08: v1.12.4 tagged and released; `next` branched off `main` for
  the work between releases. Running the baseline scanner locally against
  that commit failed closed on `apks-installed.png` (the rule above), so
  v1.12.5 renames the screenshot and is the commit submitted, with the
  `package-manager` capability above disclosed in the notes. Filed as
  **#5546** (https://github.com/omacom/omarchy-plugin-marketplace/issues/5546),
  Developer Tools, bar + quickshell, suggested tag "android", at
  `90a7dd27eba5f5350856deae868c5e4155251ae5`. Both bots answered in a
  minute: validation passed, the baseline `review-required` with the one
  capability.
- 2026-09-08 07:12 UTC: the maintainer marked #5546 `needs-fixes` over the
  root `AGENTS.md` (the rule above), with the full review of the adb, APK,
  wireless and process surface to follow at the corrected SHA. v1.13.0
  moves the reference to `docs/reference.md`; tagged and released at
  `91acdb892a94eb53d7639ae88463b41390c3c2e7`, `main` fast-forwarded onto
  it, the issue body edited to name that commit (an edit reruns both bots)
  and a comment left for the maintainer with the diff summary. The full
  review is theirs from here.
- 2026-09-08 23:59 UTC: #5546 closed `approved-and-verified` and `listed`.
  The publication bot: *Published and verified Android Dev*, at
  https://omarchyplugins.com/plugin.html?id=costafot.android-dev
  (`plugins.omarchy.org` serves the same page), verification method
  `maintainer-reviewed`, which applies to that snapshot and is not a
  security audit. `main` is free again: the next release goes out the
  usual way, and the badge reads "Update unverified" until the listing is
  moved to the new commit.
- 2026-12-14 to 16: delisted in the marketplace's QA sweep (the section
  above); `costafot.android-dev` joined `retiredPluginIds`. Found
  2026-12-18 while going through the board (COS-378). 2.0.0 on `next`
  qualifies the palette, takes the id `costafot.omarchy-android-dev` (free in the
  catalog and the retired list on 2026-12-18), moves an old install's state
  folder over once, and the README has the remove-and-add for an existing
  install. The resubmission is a new "Submit a plugin" issue, not a Verify:
  the old listing is gone, and the repository URL is the same.
- 2026-12-18: v2.0.0 tagged and released at
  `a495a616b2c76b2972d6ae599710d0444d81410f`, `main` fast-forwarded onto
  it, and filed as **#18888**
  (https://github.com/omacom/omarchy-plugin-marketplace/issues/18888),
  Developer Tools, bar + quickshell, suggested tag "android", with #5546's
  maintainer notes plus a paragraph on the resubmission and the state
  folder move. Both bots answered within a minute: validation passed, the
  baseline `review-required` with the one `package-manager` capability and
  no findings, as on #5546. The listing will be
  https://plugins.omarchy.org/plugin.html?id=costafot.omarchy-android-dev;
  the README's link to it goes on `next` once it is listed.
- 2026-12-18 19:38 UTC: the maintainer (HANCORE-linux) marked #18888
  `needs-fixes` with two Medium findings on 2.0.0 (the review in the
  section above): the deep link reaching the device's `sh -c` unquoted, and
  the recording's `adb pull` with no byte limit. v2.0.1 fixes both; tagged
  and released at `cd2eb404296613c73cda8392563efd14191c5c4e`, `main`
  fast-forwarded onto it after the baseline scanner, run locally against
  that commit, answered as before (`review-required`, the one
  `package-manager` capability, no findings). The issue body was edited to
  name that commit and the reply posted at
  https://github.com/omacom/omarchy-plugin-marketplace/issues/18888#issuecomment-7852642330.
  Both bots updated their comments for `cd2eb40` within a minute:
  validation passed (Android Dev 2.0.1, ready for listing review), the
  baseline `review-required` with the same capability; `needs-fixes` came
  off. The review is the maintainer's again.
- 2026-12-18 20:39 UTC: HANCORE-linux labelled #18888 `manual-setup` and
  `approved-and-verified`. At 20:41 the publication bot posted *Published
  and verified Android Dev* at
  https://omarchyplugins.com/plugin.html?id=costafot.omarchy-android-dev
  (it redirects to `plugins.omarchy.org`), verification method
  `maintainer-reviewed`, which applies to that snapshot (`cd2eb40`,
  v2.0.1) and is not a security audit, labelled it `listed` and closed it
  at 20:42. `manual-setup` reads "Standard install cannot produce a
  functioning plugin": the catalog lists it as "Manual setup" with
  `installAvailable: false` and no `omarchy plugin add` command. The
  verify form has a standard-installation request that takes the override
  off (`VERIFICATION.md` in the marketplace repo); none filed. The README
  links the listing again, on `next`, so it ships with the next release
  (COS-379).
