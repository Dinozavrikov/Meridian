# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Until 1.0.0 (a fully finished product),
a minor version marks a new feature and a patch marks a fix.
The project is under active development: some features are unfinished and may not work, and the data model, API and interface can change without notice.

## [Unreleased]

## [0.29.2] - 2026-12-12

### Fixed

- Scheduled jobs (daily reminders, garbage collection, snapshot anchoring) now run at fixed UTC times. Previously every backend restart postponed them by 24 hours, so frequent deployments could stop them from ever running. The anchor upgrade now runs every six hours at a fixed time.
- Deleting an account now also removes the user's avatar file from disk.
- Role and file links in the lab members and files tabs are now large enough to tap on a phone (at least 24 px).

## [0.29.1] - 2026-12-11

### Fixed

- Checkpoint verification: verify_checkpoint recalculates commit_hash using the version from the checkpoint's own schema_version column rather than the global SCHEMA_VERSION constant, ensuring that older checkpoints remain verifiable after a format version bump. commit_hash takes v as a required keyword-only argument with no default value.

## [0.29.0] - 2026-12-10

### Added

- External anchor for snapshots: once a day the hashes of new snapshots are collected into one tree and its root is stamped with OpenTimestamps, which writes it into the Bitcoin blockchain, so a snapshot no longer rests on trust in our server. A snapshot row shows a short status with a one-sentence hint, and an anchored snapshot offers a proof file for download; how to check it is described in the snapshot docs.

### Changed

- Snapshot row: the copy-hash button and the anchor status are large enough to hit with a finger on a phone.

## [0.28.1] - 2026-12-09

### Changed

- Fork worker: keeps a heartbeat while it copies and copies up to two branches at once, so a long copy is no longer taken for a dead one and a big branch no longer blocks the others.
- Calibration test: the "guessing" answer is a separate button in the middle, and the confidence steps are tinted by strength, so the scale reads without text.

### Fixed

- Updates of a fork's original: the counter in the origin block no longer shows a stale zero for up to 30 seconds after the original changed, and the bell count is cached for 15 seconds instead of 5 minutes.

## [0.28.0] - 2026-12-09

### Added

- One notification center. The bell in the header now gathers replies and unread comments, contradictions waiting for your decision and updates in the originals of your branches, each group with its own count.
- Updates in the original of a branch. When the author changes a record you copied, or adds a new record connected to it, the bell shows it, and one letter a day (on by default, switchable in settings) lists everything that changed.
- A page to merge those updates into your branch: both versions side by side, with accept, keep mine, add a new record to the branch, or hide it. Several records can be ticked and decided at once. An accepted text replaces your copy, links inside it lead to the copies of your branch, and the change can be undone from the history of the record. A closed prediction cannot be accepted, only kept.
- A counter of pending updates in the origin plaque of a branch.
- A calibration test on the home page: pick a topic, answer eight statements with true or false and say how sure you are, and the result compares your confidence with how often you were right. It runs in the browser and stores nothing.
- The branching example on the home page is interactive: copy the record, make your own forecast, then see how the update of the original arrives.

### Changed

- The separate contradictions bell is replaced by the notification center.
- Documentation, features map and roadmap describe updates and merging; merging moves to the prototype stage.
- The first screen of the home page leads with the test; a signed-in visitor gets it next to the button into the app.

## [0.27.0] - 2026-12-08

### Added

- The account deletion screen tells you in advance what happens to branches other people made from your records, how many of your records are public and what becomes of your comments in other people's branches.

### Fixed

- Links to other records inside the text of a forked record or result now lead to the copies made in the same branch instead of back to the originals. Links to records that were not copied keep pointing to the original.
- Deleting a laboratory now also erases the translations of its results, which used to stay behind.
- Deleting an account now clears a laboratory exactly like deleting the laboratory does, so provenance rows and result translations no longer stay behind.

## [0.26.0] - 2026-12-08

### Added

- Branching of a laboratory. A public laboratory, or your own closed one, can be forked into a new closed laboratory where you are the only member: all of it, or only the part reachable from its goal to a depth you pick. Records, links and the results you may read are copied; other authors' closed material is left behind and the dialog says how much before you start. Deleting a branch removes the copies, and the new laboratory with them when nobody else has joined it.
- A branch remembers the exact state of what it was copied from (the fork point), the groundwork for noticing updates in the original and, later, merging.
- A fork button and an origin plaque on the laboratory page.
- A worked example of branching on the home page: someone else's closed forecast, even a failed one, becomes a starting point for your own check.

### Changed

- The fork dialog serves records and laboratories alike.
- Documentation, features map, roadmap and README describe the branching of laboratories.

## [0.25.1] - 2026-12-07

### Security

- Updated minimatch, a dependency of the development tooling, to a patched version (Dependabot alert). The running application is unaffected.

## [0.25.0] - 2026-12-07

### Added

- Branching of a record. A hypothesis or a worldview record can be forked into your own copy together with its surroundings (linked observations, predictions, questions, tasks, comments and attachments). The copy is built in the background by a separate worker, remembers where it came from (an origin block on every record page), and can be published when you decide.
- A foreign prediction that was already closed arrives closed, with its result shown as inherited; it adds nothing to the signal of the copy and does not enter your calibration.
- A warning about the CC BY-SA license appears wherever you can make a record public: visibility pickers, the hypothesis form, the task form and forms locked to a public laboratory.

### Changed

- Public now always means CC BY-SA. There is no choice of terms any more: to keep a record from being reused, keep it private. A migration grants the license to all existing public records, and the per-user default terms setting is removed. The terms page is updated (revision 2.1).
- Every link to an external site, including links written by users, now carries `rel="nofollow noopener noreferrer"` and passes no ranking weight.
- Documentation, features map, roadmap and README describe branching and the new terms.

### Security

- Updated dompurify to 3.5.1 (Dependabot alert).

## [0.24.4] - 2026-12-02

### Security

- Updated the transitive development dependency cross-spawn to a patched version. The issue concerned spawning batch files on Windows and did not affect the Linux server.

## [0.24.3] - 2026-12-02

### Fixed

- Deleting an account now cleans up after itself: attachment and image files are erased from disk once the deletion is committed, the user's comments are removed, and records of other people that were kept inside the owner's laboratory become personal instead of staying in an invalid state.
- The owner of a laboratory that still has other participants can no longer delete the account by accident: the request is refused with an explanation (hand the laboratory over or delete it first) and nothing is changed.
- The delete-account dialog now shows the reason when the deletion is refused.

## [0.24.2] - 2026-12-02

### Added
- Repost windows now show in advance who will be able to see the reposted record, based on the chosen laboratory.

### Changed
- Repost of a record or comment now follows laboratory access rules: the source must be readable by the person reposting, and the copy's visibility is computed by the same rule as normal record creation — private when saved to personal notes, or the laboratory's visibility (public for an open laboratory, lab-members-only for a closed one) when saved to a laboratory, with mandatory membership.
- Foreign personal notes and their reply threads can no longer be copied via comment repost — they are treated as if they did not exist.
- Foreign non-public content cannot be reposted into a public laboratory.
- Repost to a public laboratory is now saved with that laboratory's visibility instead of only being available to members.
- The repost window does not offer a destination the server would reject: it shows a rejection reason up front, disables submission, displays the server's error on failure, and preserves the entered text.

## [0.24.1] - 2026-12-01

### Fixed

- The link menu of a prediction now offers a hypothesis, both for linking an existing one and for creating a new one. A link made this way is shown with both records but does not change the hypothesis signal.
- The menus for adding and linking records now close after you choose an item, and the search field of the link dialog receives focus.
- The feed and your assemblies now see the link between a prediction and the hypothesis it was created for or assigned to. Such records could be shown as having no links although the prediction page showed one. Because these links now take part in grouping, some feed cards may be arranged differently. The card shows whether the prediction confirms or refutes the hypothesis.

## [0.24.0] - 2026-11-30

### Added

- Feed assemblies: gather a card of your own around any record in the feed or on its discussion page, holding the records of that feed linked to it directly. Only you see the assembly, and the visibility and links of the records stay as they were. The card is marked as your assembly, explains itself and can be taken apart in one action.
- After you assemble a card, the feed brings it into view, loading further pages if needed, and says so when a filter hides it. Cards leave, appear and change places smoothly, and stay still under reduced motion.
- A feed filter for your assemblies, with lists of those still waiting for links and those whose record is not in the chosen feed. A record you can no longer open is listed without its title or text.
- A record with no linked records in the feed offers linking at the bottom of its card, and task cards now have the menu for adding related records.

### Changed

- The data export includes your feed assemblies, and the export settings page takes the list of contents from the same source as the documentation.

### Fixed

- In a public laboratory, the task, question and belief forms opened from the hypotheses list showed laboratory visibility while the record was saved as public. All creation forms opened from a laboratory now state the resulting visibility instead of offering a choice.
- A record that a member creates from a laboratory feed card or from the discussion page of a laboratory record now belongs to that laboratory. It used to be private by default and did not appear there.
- People who are not members of a public laboratory get ordinary creation forms from its hypotheses list, which used to attach the record to the laboratory and be rejected.
- A translation is accepted only when it can be matched to its source reliably. Missing strings are requested again and otherwise stay untranslated, instead of being filled in by their order in the answer.
- The feed now refreshes after linking existing records, and after undoing that link.
- The evidence legend on feed cards now agrees the Russian verb with the number.

## [0.23.1] - 2026-11-28

### Changed
- The home page, documentation and features page now describe maturity, source diversity, calibration and undo as the code works, with practical examples.

### Fixed
- The server now rejects hypothesis maturity, risk, stability and research load values outside their scales.
- Linking two records in the opposite direction no longer creates a second link for the same pair.
- The evidence signal now reads an author's own links in a stable order.
- Social preview images now use both bundled PT Serif files, so Latin letters, digits and punctuation no longer depend on a font downloaded at render time.
- The idea check export buttons now say next to them why they are inactive, and stay reachable from the keyboard.
- Interface translations cached in the browser are dropped once their Russian source changes, and switching the language no longer leaves strings of the previous one on screen. Older interface caches are discarded once.

## [0.23.0] - 2026-11-26

### Added

- A public home page at the root address: it explains how the method works, what Meridian computes for you, what a record is, who it is for and what happens to your data, with a sample idea passport, has a header with links and a way to sign in or open the app, and every page of the site now has a link back to it; the root address no longer redirects to the feed
- Signed-in people get a way back to the home page: an About Meridian icon in the side menu and a row at the end of the mobile menu
- Registration is limited by address; after too many attempts a message asks to try again later
- An account that signs in only through Google can now set a password: "Forgot password" sends a link instead of a refusal
- The home page background shows a slowly drifting network of nodes. It stays still when the system asks for reduced motion and pauses while it is scrolled out of view.
- A sandbox on the home page: write a claim, pick how sure you are, and see which of the source, the refutation criterion and the deadline are still missing. The text stays in the browser, and the result can be downloaded or copied as Markdown.

### Changed

- The site description in search results and link previews now names the problem Meridian closes ("in half a year you will say I always knew it") and says what it does about it; the same wording is used in the page tags, the share tags and the structured data

### Fixed

- An account created in advance with someone else's e-mail no longer stays open to its creator after the owner signs in through Google: the old password is turned off, other sessions end, the owner gets a letter, and the records stay
- The registration page now shows the attempt limit message instead of a generic error, and its two check messages can be translated for guests
- Signing in through Google can no longer take over an account that is already linked to a different Google account with the same e-mail address: the sign-in is refused and nothing is changed
- A failed sign-in through Google now explains what went wrong on the sign-in page instead of showing an empty form, and a refusal from a blocked region or an expired Google session comes back to that page instead of a raw error
- Pinch-to-zoom works again on phones: the page no longer forbids changing the scale, which people with low vision need
- Text fields use a 16px font on touch screens, so iOS no longer zooms the page in when a field gets focus
- The drifting network background on the not-found and onboarding pages now stays still when the system asks for reduced motion, and moves at the same pace on 60 Hz and high refresh rate screens.

## [0.22.19] - 2026-11-23

### Added

- Sign-in and password reset attempts are limited by address, by name and by e-mail; after too many attempts a message asks to try again later, and a stranger from another address cannot lock the owner out

### Fixed

- The forgot-password page no longer says the e-mail was sent when the attempt limit is reached

### Changed

- The architecture notes describe the client address, feed previews, translation of record text with links and search sharing, and their guard test no longer finds names in the document itself

## [0.22.18] - 2026-11-22

### Fixed

- Link previews of section pages use the site image with the logo and the caption instead of a plain one-word card
- An uploaded avatar is shrunk to a small WebP; before, the original file was stored as it was and could weigh several megabytes for every visitor of the feed
- A broken avatar upload no longer removes the previous avatar

## [0.22.17] - 2026-11-22

### Fixed

- Section pages (feed, observations, hypotheses and others) have the page type and a share image with its size in their link previews; before, these tags were missing

## [0.22.16] - 2026-11-22

### Fixed

- The share image of a public record is drawn again: it answered with an error because its fonts were read in a way the server does not support
- A discussion page rendered while the backend is briefly unavailable is no longer kept without the record text

## [0.22.15] - 2026-11-22

### Added

- The text of a public record is in the server HTML of its discussion page, and the record title is the main heading of the page, so search engines see what the record says

### Fixed

- Public beliefs are listed in the sitemap again: they had been left out while their pages were hidden from search engines, which is no longer the case

## [0.22.14] - 2026-11-22

### Added

- Discussion pages of public records have their own share image with the title and the record type, and structured data for search engines; shared links show a large preview
- The observations, hypotheses, predictions and beliefs pages have their own title, description and canonical address

### Changed

- The sitemap lists only pages that have text for search engines and public records, without invented modification dates
- In feed cards the links inside a record text appear right after the page loads, so the server and the browser draw the same markup

## [0.22.13] - 2026-11-21

### Fixed

- Public beliefs without a title are no longer hidden from search engines: the title is taken from the text
- Shared links of discussion pages carry the site name and a Twitter card

### Changed

- The site root redirects to the feed permanently, and the sitemap lists the final addresses instead of the redirecting root

### Fixed

- Public beliefs without a title are no longer hidden from search engines: the title is taken from the text
- Shared links of discussion pages carry the site name and a Twitter card

### Changed

- The site root redirects to the feed permanently, and the sitemap lists the final addresses instead of the redirecting root

## [0.22.12] - 2026-11-21

### Fixed

- The graph button in feed cards is visible on phones: it is a full-width row with a caption and a counter instead of a hidden thumbnail

## [0.22.11] - 2026-11-21

### Fixed

- Links inside the text of a record in the feed work again: the card shows the record body and notes with their links instead of stripping them
- Feed previews are cut by visible text, so a link is no longer lost when the cut falls inside a tag

### Changed

- Translating a record in the feed keeps its links: tags are set aside before the model sees the text and put back from the original, so an address can never be altered by the translation

## [0.22.10] - 2026-11-21

### Fixed

- The client address is read from the proxy header in one place for sign-in sessions, country checks and the guest request limit; the guest limit is now counted per client

### Changed

- The README lists the host requirements and the current stack; the encryption key is generated with `openssl`, so Python is not needed on the host to start the app

## [0.22.9] - 2026-11-20

### Fixed

- The language and translation-mode menu is translated like the rest of the interface
- A guest now sees ready translations of public records (before, the request failed with 401 and the record stayed in the original language); the model never works for a guest, and private records and other record types are not returned
- The translation mode (interface, everything, content only) is remembered between page reloads; before, a reload silently switched content translation off
- A guest page that mixed sign-in strings with other texts got no translation for the sign-in strings; the model now translates the allowed strings and the rest comes from the cache
- The cache warm-up script can warm the sign-in strings (`--auth`) and takes the languages from the cache instead of a typed list

## [0.22.8] - 2026-11-20

### Changed

- The Russian interface dictionary is written without the letter yo, as the rest of the product texts; a test keeps it that way
- Error messages, e-mails, sign-in screens and scale labels no longer use the letter yo; statuses are stored as before and shown without it, and user-written text is never changed

## [0.22.7] - 2026-11-20

### Security

- The backend image now installs a patched pip instead of the one bundled with the base image

## [0.22.6] - 2026-11-20

### Security

- Test tooling (vitest) updated to 4.1.12, which closes the last known vulnerabilities in the frontend development dependencies

## [0.22.5] - 2026-11-19

### Security

- Frontend dependencies updated: no known vulnerabilities remain in the production dependency tree, including two critical ones (Next.js and DOMPurify)
- Backend dependencies upgraded (FastAPI, Starlette, cryptography, Pillow, python-multipart, aiosmtplib); JWT handling moved from python-jose to PyJWT, and tokens issued before the upgrade stay valid

### Fixed

- Tests that look up routes no longer walk the application route list directly (newer FastAPI nests included routers), so the route guard tests check every route again; a test now fails if a direct walk comes back
- A test that added a route to the shared application no longer leaves it behind for later tests
- The cache warm-up script failed on every run (it called the endpoint without a request); it now uses the shared translation function, and the test container mounts scripts so such tests run the current code
- New pages (documentation, privacy, terms) were translated last because the whole dictionary went in one long queue: strings the screen needs now go first, and a batch is limited by text volume
- A guest now sees ready translations of the interface from the cache (before, any page outside the sign-in screens got an error and no translation); the model never works for a guest

## [0.22.4] - 2026-11-19

### Fixed

- The public maturity simulator now rejects control characters in its input like the rest of the API

### Added

- ARCHITECTURE.md: how Meridian is put together, with a test that fails when the document refers to code that no longer exists or stores numbers that go stale
- The sitemap now lists public records (hypotheses, observations, predictions, questions, tasks) so search engines find them without crawling the feed; the backend gets a public list endpoint that returns only type, id and update time

## [0.22.3] - 2026-11-18

### Changed

- The footer tagline and description now match the project's current wording: ideas checked against reality

### Fixed

- Every public page had the same title and description; they now have their own, and a record page takes its title and description from the record (only public records are indexable)
- The default page description no longer uses a non-standard spelling of the word for "will come"

## [0.22.2] - 2026-11-18

### Fixed

- Public pages are now rendered before the session check finishes, so their text is in the server HTML (before, crawlers without JavaScript saw an empty screen)
- The public feed is now rendered on the server for the first page, so crawlers that do not run JavaScript see the records too (needs `INTERNAL_API_URL`, otherwise the feed loads in the browser as before); the feed page has its own title and description

## [0.22.1] - 2026-11-18

### Fixed

- Search engines saw an empty feed: `robots.txt` blocked the whole `/api/`, so a crawler that runs JavaScript could not load the public feed and record cards. The public read endpoints are now allowed; everything else under `/api/` stays closed

## [0.22.0] - 2026-11-18

### Added

- A support page (`/support`) with payment links, copyable crypto addresses and ways to help without money; the footer now links to it and to the source code on GitHub

## [0.21.1] - 2026-11-18

### Fixed

- Self-hosting in production: CORS origins and the Turnstile site key were fixed inside `docker-compose.yml`, so sign-up could not work on another domain; they now come from `.env` (CORS accepts a comma-separated list)
- Login cookies are now marked `Secure` automatically when `ENVIRONMENT=production` (before, this needed a variable that compose did not even forward)
- Risky production settings are caught at startup: a placeholder `SECRET_KEY` stops the backend; the test Turnstile secret, a local mail catcher and cookies without `Secure` are warned about
- A documented production setup: a Caddy reverse proxy overlay (`docker-compose.prod.yml`) that overwrites `X-Real-IP`, and a "Production deployment" guide in the README
- The frontend build now says explicitly that the API is reached at a relative address by default
- The Caddy proxy keeps retrying the connection for up to 20 seconds while the backend or frontend restarts (an update, `git pull`), instead of answering 502 to sign-up and login
- Startup warnings about risky settings are printed once per start instead of three times
- The backend no longer writes the visitor's IP address to its log during sign-up checks

## [0.21.0] - 2026-11-16

First public release. Development history before this point was condensed.

### Added

- Public feed with reposts, type filters and laboratory scoping
- Global community graph
- Predictions with confidence, outcomes and per-tag calibration
- Worldviews, questions and tasks as first-class entities linked to the rest
- Tools for honest thinking: falsification criteria, evidence diversity index, fact/interpretation classification, hypothesis maturity
- Background re-checking of contradictions
- Laboratories with roles, a unified access policy and a members' calibration leaderboard
- Results: rich editor, `meridian://` links, publish workflow
- File attachments: code, documents and other files
- Laboratory snapshots (checkpoints) with a hash-chained history
- Entity stages: an eight-step research track
- Change history with per-field undo
- Trash: soft delete, restore, permanent delete
- Private messages, encrypted at rest
- Accounts: email notifications, password reset, Google sign-in, Turnstile on sign-up
- Interface and content translation backed by a local model
- Automated encrypted backups with restore verification
- Redesigned entity pages, navigation and thematic feed; documentation, features, roadmap and privacy pages with a maturity calculator

### Security

- Login cookies are now marked `Secure` in production: `COOKIE_SECURE` is passed from `.env` to the backend container (it was not forwarded before)
- Image build contexts exclude `.env*` files at any depth
