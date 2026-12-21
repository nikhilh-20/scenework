# Scenework: design handoff

Written from a design conversation on 2026-12-18. It records the decisions reached, in their final form. Designs that were rejected are left out on purpose.

## Goal

A personal tool. The user gives it a book (PDF or EPUB). It:

1. extracts the book's concepts as cards,
2. asks the user about their job and daily life once,
3. builds practice scenarios from the user's own life,
4. runs roleplay practice with feedback,
5. schedules repeats on the weak concepts.

It is general, not negotiation-specific. First test book: a book on negotiation. The user's problem: they understand the concepts but don't recall them in real time.

## Constraints

- Build as Claude Code skill(s) and subagents, running on the user's Claude subscription. No API spend for now.
- Phone use for now: Claude Code Remote Control (the session runs on the host machine, the phone is a window into it). Check early that the skill triggers properly from the phone.
- Possible later phone app with an API: third-party apps cannot offer claude.ai login or route through a subscription, so that version needs an API key. Keep all state as plain files and keep prompts provider-neutral so they carry over. Grading quality must be retested on a new model.
- The software does the work. Do not ask the user to verify book facts or choose cards. The only input asked of the user is the profile, once.
- The user prefers blunt, concise communication.

## Architecture

Once per book: Splitter -> Book analyst -> Card checks (quote check and recall check; re-read check later) -> Ranker (fed by the user's profile) -> Reality collector (later).

Each session: Scheduler -> Scenario writer -> Brief check -> (Blind check, later) -> Roleplay -> Judge -> Quote check and log -> back to the Scheduler. After a graded scene, the Ideal writer also shows a better version of the conversation.

State lives in local files: cards, profile, resume text, scene briefs, transcripts, grades, ideal conversations.

Diagram (Mermaid; dashed arrows and boxes marked "later" are added later and stay off until tested):

```mermaid
flowchart TB
  subgraph PB["Once per book"]
    SP["Splitter (script)<br/>chapters + key lessons"] --> AN["Book analyst<br/>(subagent per chapter)"]
    AN --> QK["Card quote check (script)"]
    QK --> RCK["Recall check (subagent)<br/>cards vs. key lessons"]
    QK --> RK["Ranker (subagent)"]
    PR["User profile + resume<br/>(asked once)"] --> RK
    QK -.-> RR["Card re-read check<br/>(subagent, later)"]
    RK -.-> RC["Reality collector<br/>(subagent, later)"]
  end
  subgraph PS["Each session"]
    SC["Scheduler (script)"] --> SW["Scenario writer (subagent)"]
    UQ["User's request<br/>(optional focus)"] --> FM["Focus matcher (subagent)"]
    FM --> SC
    SW --> BK["Brief check (script)"]
    BK --> RP["Roleplay<br/>(main session + hooks)"]
    BK -.-> BC["Blind check (subagent, later)"]
    BC -.-> RP
    RP --> JG["Judge (fresh subagent)"]
    JG --> QC["Quote check + log (script)"]
    QC --> IW["Ideal writer (subagent)"]
    IW --> IJ["Judge, not told it is the ideal<br/>(fresh subagent)"]
    IJ --> SH["Ideal conversation<br/>shown to the user"]
    QC --> SC
  end
  RK --> SC
  PR --> SW
  RC -.-> SW
```

Reading the diagram: the Ranker's output feeds the Scheduler. When the user asks for a situation, the Focus matcher narrows the Scheduler's pool to the cards that fit it. The profile also feeds the Scenario writer. After each graded scene, the Ideal writer shows a better version of the same conversation. The Reality collector feeds only the Scenario writer, never the Judge. The Judge grades against the cards only.

### Components

**Splitter (script).** Splits the book by chapter and checks the chapters against the contents page. Prefer EPUB over PDF. A PDF has no contents page, so its bookmarks (outline) are used instead: only leaf bookmarks become chapters, a bookmark points to a page and not to a place on it (the chapter starts at the block whose text matches the bookmark's title, looked for on that page and then on the following pages up to the next bookmark's page, because some bookmarks point a few pages early), and a PDF with no bookmarks is refused. The same checks then run as for an EPUB, so a bookmark whose heading is not found stops the split with a message naming the chapter.

**Book analyst (one subagent per chapter).**
- Each runs in a clean context and returns a condensed result (about 1,000 to 2,000 tokens).
- Card schema: technique, when to use it, how, common misuse, exact quote, chapter. Only keep a card if the technique can actually be done in a conversation.
- Every card must carry an exact quote.
- Recall check: strip the book's "Key Lessons" style summaries before extraction, then compare the cards against them. For books without such sections, hand-label one chapter as an answer key. Add a second extraction pass only if the check shows gaps.
- Do not use a vector database. The job is coverage of the whole book, not retrieval for a question.

**Card checks.**
- A script confirms each quote appears verbatim in the book.
- Later: a fresh subagent reads only the quoted passage and states what it teaches. Mismatches with the card are dropped or redone.
- Known limits: two instances of the same model can share an error, omissions are hard to detect, and none of this shows the book's advice is correct.

**Ranker (subagent).**
- Dedupes and links related cards.
- Scores cards against the user's profile and how central the technique is to the book.
- Ranks every card (the primary card of every group), best first, and starts practice without asking the user anything. Practice goes through all of them over time; none is rotated out, and a card with relevance 0 is simply last.
- One ranking per book, in `ranking.json` of that book. Each group carries its "score" (centrality + relevance). Scores are on the same scale in every book, and the Scheduler compares them across books.
- Adapts later as the profile changes or the user struggles with particular techniques. An optional "not useful to me" button during practice is allowed but must not be required.

**Profile.** A few questions asked once: work (the user's resume file, PDF or DOCX, plus who they deal with at work), daily life (with prompts: people they deal with, regular activities, situations that tend to be hard), and what the user wants to improve. The user removes contact details from the file before giving it.

**Scheduler (script).** Picks the concept and the setting. Varies settings. Practice spans every book that is ready: a book is ready when it is split, the profile is valid and its ranking is current. Books that are not ready are left out (and named to the user). Storage stays per book (cards, ranking, history, scenes, keys, grades and `focus.json` live in the book's own folder, and a scene belongs to the book of its card); only the choice of the next card and the progress report look across books. Inside that code a card is named by the pair (book, card id), because card ids repeat from book to book.

The pool is the primary card of every group of every ready book, merged into one order: higher score first, then higher relevance, then the card's place in its own book's order, then the book's name. The books are interleaved by how useful each card is. The grades of all ready books are merged oldest first by their time (equal times keep the book order), so "other graded scenes since a card's latest grade" counts graded scenes of all books (a scene that practised two cards counts once, and the other card of the card's own scene does not count), and so does the "most recent scene" used for the setting. The card of the previous scene is the card of the newest scene that was not abandoned in any book, found by the scene state files' creation time. The concept comes from three tiers, in this order:
1. Weak cards that are due: the latest score is below 2 and at least 2 other graded scenes have happened since that card's latest grade. The lowest mean of the last 3 scores comes first; ties go to the better-ranked card.
2. Cards with no grade, in rank order.
3. Every other card (weak but not due yet, and strong cards), practised longest ago first; ties go to the better-ranked card.

The card of the previous scene is skipped (the same card id in another book is another card). Each scene also gets a difficulty for its card, one of three levels in order: "easy", "firm", "hard". The level is never stored per card. It is worked out from the card's effective grades (the same grades the tiers above use, so an overrule or an undo changes it too): start at "easy", walk the card's scores oldest first, a score of 3 moves one level up (not past "hard"), a score of 1 or lower moves one level down (not below "easy"), and a 2 keeps the level. `scene prepare` works it out when the scene is created, stores it in the scene's state file and prints it. A scene that is waiting for its brief, or has an accepted brief that is not played yet, is reused with the level it was created with. The level is not written to the answer key, so the Judge never sees it. The level of a card comes from its own book's grades. A `progress` command (refused during a scene, because it names a technique) sums over the ready books: how many cards were practised, how many are at each level, how many are weak, the level each card of the newest graded scene (of any book) will get next ("last_scene": one item, or two for a pair scene), and the books that were left out because they are not ready.

**Pair scenes.** Besides single-card scenes, an unfocused scene may practise two related techniques together, because real conversations need more than one. After the Scheduler has chosen the main card by the rules above, the scene becomes a pair scene when all of these hold:
- the main card has at least one effective grade;
- at least 3 graded scenes (`PAIR_SCENE_GAP`) have happened since the last pair scene, or in all when there has been none, counted across books like the weak-card gap. A pair scene is a scene with two records in the history, graded or not, so the last pair scene is found from the history and no counter is stored;
- the ranking group of the main card lists related cards that, mapped to the primary card of their own group (a related id may be a duplicate inside another group), are in the pool, are not the main card, and have at least one effective grade. Related cards are always in the main card's own book.
The second card is the candidate with the lowest mean of its last 3 scores; ties go to the better-ranked card. A focused scene always has one card. The answer key holds "cards": the main card first, then the second. The scene's difficulty is the lower of the two cards' levels. The state file names the main card only, which the "card of the previous scene" and reuse rules use. A scene that is waiting is reused only if every card of its key is still in the pool. The user is not told that a scene is a pair scene.

A focus (below) narrows the pool to the cards that fit it in each ready book that has a `focus.json` (the union, in the same merged order), and the same rules pick among them. A scene that is waiting for its brief, or has an accepted brief that is not played yet, in any ready book is reused if every card of its key is in this call's pool and its key has the focus of its book; a waiting scene in a book that is not ready is left alone. Scenarios may be generated in batches ahead of time so sessions start quickly.

**Focus matcher (subagent).** When the user adds words after `/practice` (anything that is not a book path), this subagent reads the card files and the user's words and returns only the ids of the cards whose technique would help in that situation, best fit first, at most 10. It returns no technique names or reasons, because the main session plays the other person. One matcher runs per ready book, each with only that book's card files. A script checks the reply (exact keys, known ids, no repeats), maps each id to the primary card of its ranking group, puts them in practice order and writes the book's `focus.json`. When no book has a match, the user is told plainly; a book whose matcher failed is skipped. The user's words travel only in the matcher's reply file, never on a command line. One focus serves one scene: the next scene without a focus goes back to the usual order.

**Scenario writer (subagent).** Reads the answer key, which holds one or two cards and also holds the user's focus words when there are any, and builds the scene around that situation, with the other person behaving as the focus describes. The message also gives the scene's difficulty, which says how hard the other person is to move, and shapes "gives ground if", "holds if", "leaves if" and "how they argue":
- easy: they argue plainly, answer what was said and give ground readily once their concern is met.
- firm: they hold their position, push back with one or two pressure tactics, and give ground only when their concern is clearly met.
- hard: they push hard with pressure tactics, treat the matter as settled or give an ultimatum, are slow to give ground and quick to lose patience when the talk goes in circles. They can still be moved, and good play can win.

When there is a focus, the focus says what kind of person this is and the level says how hard they are to move. Produces a fixed scene brief:
- role of the counterpart,
- scene,
- what the counterpart wants,
- hidden concern,
- gives ground if ...,
- holds if ...,
- leaves if ... (what would make this person end the conversation, in terms of their own time, patience and mood),
- how they argue ... (plainly, or with the pressure tactics a real person in the situation would use, such as shifting blame, moral posturing, cutting in, ignoring points and repeating their position, treating the matter as settled or giving an ultimatum, or rambling that ends on it; and what makes them ease off),
- end conditions (deal, the other person leaves, or the user stops). There is no turn limit.

When the key holds two cards, the scene is one where both techniques are natural to try, at different moments or together, and other reasonable approaches still work. Every rule applies to both cards: neither technique is named and neither card's wording is copied, and the brief check looks for the names, the quotes and the withheld problem messages of every card of the key.

Concessions depend on what would move a real person, not on whether the user performed a named technique. The answer key is kept separate from the roleplay partner.

**Roleplay (main session, not a subagent).** Subagents are poor at back-and-forth dialogue.
- One scene per fresh session. It lasts as long as the user wants, unless the other person leaves.
- When the conversation goes in circles, the other person reacts as the brief's "leaves if" describes: shorter replies, irritation, other work to get to, and in the end they leave.
- A script counts turns. A `UserPromptSubmit` hook re-injects the brief and turn number on every message so the goal does not depend on the model remembering it.
- The partner gets the brief only: no answer key and no technique names.
- During a scene only one Claude Code session is recorded and voiced: the one that started the scene, or the one that last resumed it by running `/practice` (the session id is stored in the active scene file). Other sessions open in the same folder are not recorded, spoken to or cut off by the voice, and after `/clear` the session no longer owns the scene. Running `/practice` in another session moves the scene to that session. The safety guards (the shell guard and the answer-key guard) do not depend on the owner: while a scene is in play they apply to every session in the folder, so that moving the scene never opens the answer key to a session.
- When voice is on, each partner line is read aloud by an offline text-to-speech voice (Piper, on the CPU); the user can speak with Claude Code's dictation. The speaker is a separate process that gets the text on its standard input only, so model text never reaches a shell or an argument list. Sending the next message stops the voice.
- A status line shows how full Claude Code's context is, and warns from 65% that replies may get worse in a long conversation.

**Judge (fresh subagent).**
- Grades against the cards only. One run grades every card of the scene's key (one, or two in a pair scene), each on its own with the same rubric and evidence rules. The reply has one grade per card, in the key's order, plus the partner's flags and note once.
- Quotes the user's own lines as evidence.
- Accepts valid alternatives to the card's technique.
- Reports whether the partner stayed in character and was fair.
- The user can overrule it.

**Quote check and log (script).** Confirms the judge's quotes exist in the transcript, then logs card, transcript and grade so any grade can be traced and undone. The history has one "grade" record per card of the scene (an "ungraded" record per card when the judge fails), keyed by the scene and the card. An overrule names the card (`scene overrule <scene_id> <score> [<card_id>]`; the card id is needed for a pair scene and optional for a single-card scene); an overrule record written before pair scenes has no card id and applies to the scene's only card. Undo works on the whole scene and removes every card's grade.

**Ideal writer (subagent).** After a graded scene, writes a realistic better version of the same conversation so the user can learn from it.
- Starts from the real opening line and keeps the other person as they were: rambling, vague, slow to give ground, giving ground only as the brief allows.
- Includes at least one hard-to-follow moment where the user checks what was meant instead of agreeing to something they did not follow.
- Gets the key (one or two cards) and uses every card's technique where it fits.
- A fresh judge, not told it is an ideal version, grades it like a real scene. It is shown only if every card scores 3 and the partner was judged in character and fair; otherwise it is redone, with at most 3 attempts in all. The accepted file names the scene's cards ("card_ids"); the ideal files are only checked for existence later, so files from before pair scenes need no conversion.
- It does not change the user's score.

### Added later

**Blind check (subagent).** Tries to solve the scenario without the answer key, to catch ambiguous scenarios. Add it when spot checks show a need.

**Reality collector (off by default).** Searches the web for real accounts of the situations the top cards apply to, per book.
- Keep only what counterparts did ("the manager said the budget was frozen"). Discard verdicts such as "technique X doesn't work", because the collector cannot settle them and web sources (Reddit especially) skew negative or manipulative.
- Notes go only to the Scenario writer, never to the Judge. The book and its cards always win. If a claim contradicts the book, mark it "disputed" and don't use it.
- Source tiers: practitioner interviews, transcripts and studies rank above forum threads. Use forum threads only for color, and only if a different platform corroborates. Independence is hard to verify, so treat corroboration as weak.
- Store paraphrases with source links, not copied text. Check site terms before scraping. Drop anything without a source.
- Research datasets (CaSiNo, Craigslist Bargain) are crowd workers role-playing for bonus pay, not real stakes. Don't treat them as real negotiations.
- If nothing usable is found, write an empty notes file and carry on.
- Enable only if the user's own blind comparison, with and without notes, prefers the notes.

## Known limitation

An LLM partner is helpful by default. Left alone, it doesn't get bored, leave, or have somewhere else to be. The brief's "leaves if" rule and the partner's rules push it to lose patience and leave when the conversation goes nowhere, but it still won't react exactly like a real person. Expect the roleplay to be useful for rehearsing how to use a technique and much weaker at teaching how real people will react. In text the partner cannot truly interrupt; it can only answer part of a message and talk over the rest, so the time pressure of a live interruption is not reproduced. With voice on this is unchanged: dictation is push-to-talk, so the partner hears nothing until the user finishes speaking. When the user cuts the voice off by sending a message, the partner does not know how much of its line was heard. The difficulty level changes how the brief is written before the scene. It is not a meter during the scene: nothing in the scene moves with a score, and the rule against behavior-simulation features still holds. Do not add other behavior-simulation features (for example, a numeric patience or interest score) unless the user asks for them.

## Evaluation

- **Judge:** write about 5 transcripts with known grades, including one using a valid alternative technique and one that only name-drops a technique. Rerun them whenever the judge prompt changes.
- **Roleplay partner:** play each scene once badly and once well. If bad play wins, it is a pushover. If good play can't win, it is unreasonable. Fix the rules before adding agents.
- **Card extraction:** compare against the book's own key-lessons sections or a hand-labelled chapter.
- **Overall effect:** record 5 unseen scenarios now and 5 more after three weeks, scored blind with the same rubric. Also note real conversations where a technique came to mind unprompted. No solid evidence exists that AI roleplay practice transfers to real conversations, so measure it.

## Build order

1. Splitter, Book analyst with quote check, Ranker, profile, Scheduler, Scenario writer, Roleplay with hook, Judge, Quote check and log.
2. Card re-read check and Blind check, when spot checks show they are needed.
3. Reality collector, last.

## Rules for Claude Code

- Don't ask the user to verify book facts or pick cards.
- Don't add components or behaviors beyond this document without asking.
- Keep every model-written claim tied to a quote or a source link.
