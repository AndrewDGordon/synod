# Synod archive data

Published business of General Synod, by topic. Edit these files, then run
`python3 agent/make_timeline.py` to rebuild the pages. The script stops if an item has no source or a counted vote is incomplete.

| Folder | Topic | Page |
| --- | --- | --- |
| this one | Safeguarding, February 2025 to December 2026 | `docs/safeguarding.html` |
| `llf/` | Living in Love and Faith, February 2023 to November 2026 | `docs/living-in-love-and-faith.html` |

Each folder has the same files:

| File | One row for each |
| --- | --- |
| `sessions.csv` | group of sessions, with the Synod's term. GS numbers are reissued, so any link to a member needs the number and the term |
| `items.csv` | item of business, amendment or procedural motion (`parent` gives the main item), paper or milestone |
| `votes.csv` | House in a counted vote: totals only, never names |
| `documents.csv` | source document: a link to the Church of England's copy. No PDFs are kept here |
| `questions.csv` | question on the topic, with its page in the PDF |
| `summary.csv` | entry in the "At a glance" timeline, with a short label. `date` is needed only when the item has none; `place` puts the label above or below the line; `more` adds a sentence to the box shown on hover |
| `issues.csv` | issue label |
| `item-issues.csv` | label on an item |

- `sources` and `papers` list `doc` values from `documents.csv`, separated by semicolons. `#114` means page 114 of the PDF file.
- `status` and `issue_status` are `suggested` until a label is approved, then `approved`.
- `scope` is `core` for safeguarding business and `related` for the Clergy Conduct Measure and Rules.
- `video_time` lists moments in the video as `h:mm:ss label`, separated by semicolons. They come from YouTube's automatic captions; the transcripts are not kept here.
- Question titles in square brackets are ours, used where the original names a person whose case is being asked about.
- In `llf/`, `moved_by` names bishops by office and other members only as clergy or lay members.
- Votes are taken from the voting reports. A `note` says where another record differs.
