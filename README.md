# Scenework

**AI roleplay coach for negotiation practice, persuasion and difficult conversations, built from the books you read.**

Give it a book on negotiation or communication. It turns the book's techniques into short roleplay scenes from your own life, grades how you did, and shows you how the same conversation could have gone. It runs in Claude Code on your own machine.

![After a practice scene in Claude Code: the other person's lines, better lines for you with notes, what you actually said, and a takeaway](docs/images/ideal-conversation.png)

*How it looks in Claude Code after a scene is graded: a better version of the same conversation, a note on the lines that matter, and, in red, what was actually said at that point. Names and details are invented.*

## Why practice conversations

You read a book on how to negotiate or how to talk to people, you understand it, and then in a real conversation none of it comes to mind. Reading teaches the ideas. Recalling them under pressure, while someone is talking at you, takes practice.

Scenework is a conversation simulator for that practice. It plays the other person in a realistic scene: your manager pushing back on a deadline, a landlord who won't fix the heating, a salesperson who won't move on price. You reply in your own words, and a separate AI judge grades whether you used the book's technique, quoting your own lines.

## What you can practice

Any skill a book teaches that is used while talking to someone. For example:

- **Negotiation:** salary negotiation, asking for a raise, negotiating a job offer, haggling on price, getting a better deal from a vendor or contractor.
- **Persuasion and influence:** how to convince people, getting buy-in for a proposal, handling a firm "no", winning over a skeptical colleague.
- **Difficult conversations:** pushing back on your boss, saying no without burning a bridge, handling an upset customer, splitting costs or chores, handling someone who shifts the blame onto you, or who talks over you and keeps repeating their position.
- **Communication skills:** how to talk effectively, active listening, asking good questions, staying on track when the other person rambles, checking what they meant instead of agreeing to something you did not follow.

The scenes come from your own life. You describe your work (a resume is optional) and your daily life once, and every scene is built from what you tell it about the people you deal with.

## How it works

![How Scenework works: once per book, the book is split into chapters, an analyst subagent per chapter writes concept cards, a script checks each card's quote, and a ranker puts every card in order, best fit for your profile first. Each session, a scheduler picks a card (or a focus matcher narrows the choice to cards that fit a situation you name), a scenario writer builds a scene, a script checks the brief, you play the scene, a fresh judge grades it, a script checks the judge's quotes, and an ideal writer shows a better version of the conversation.](docs/images/architecture.png)

- **Every card is tied to an exact quote** from the book, and a script checks the quote is really there.
- **The other person never sees the answer key.** They get only the scene brief: who they are, what they want, what they hide, how they argue, and what would make them give ground or leave.
- **The judge did not take part in the scene.** It quotes your own lines as evidence, and a script checks those quotes are in the transcript.
- Dashed boxes are planned and not built yet.

Full design, with the same diagram in Mermaid: [docs/design.md](docs/design.md).

## How to use it

You need [Claude Code](https://claude.com/claude-code) on a Claude subscription (no API key), Python 3.10 or newer, macOS or Linux (on Windows, use WSL), and a book as an EPUB file (preferred) or a PDF that has bookmarks.

**1. Get the code and install it.**

```sh
git clone https://github.com/nikhilh-20/scenework.git
cd scenework
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Keep the virtual environment named `.venv` inside the folder: the hooks run that exact path.

**2. Start Claude Code in that folder.**

```sh
claude
```

You don't need to copy anything into your Claude Code skills folder. The `/practice` skill, its subagents and its hooks live in this repo's `.claude/` folder, and Claude Code loads them when you start it here. The first time, Claude Code asks whether you trust the folder: say yes, or the hooks that run the scene and the status line won't start. It will also ask, several times, before running a `.venv/bin/python -m scenework` command or writing a file under `data/`. Allow them; for the command, pick the option that stops it asking again.

**3. Give it your book.** Add as many books as you like, one at a time. Make a `books` folder, copy the book into it under a simple name with no spaces (letters, digits, `-` and `_`; git ignores `.epub` and `.pdf` files), and type:

```
/practice books/my-book.epub
```

or, for a PDF, `/practice books/my-book.pdf`. To add another book later, type `/practice` with the path of the new book; the books you added before stay in your practice.

EPUB preferred: a PDF needs bookmarks (chapter entries in the PDF's outline), because that is how the chapters are found. A PDF without bookmarks is refused with a message saying why. A chapter's heading is looked for on the bookmark's page and on the following pages, up to the page of the next bookmark; if it is not found, the split stops with a message naming the chapter.

**4. Answer three questions, once.** Your work, your daily life, and what you want to get better at. Short answers are fine. A resume (PDF or DOCX) is optional: remove your phone number, email, address and profile links from a copy first, then give its full path (for example `/home/you/cv.pdf`) or a path inside the folder. No `~` and no quotes, and only letters, digits, spaces and `_ . / -` in the path; if it's refused, rename or move the file.

![The three profile questions and an example answer](docs/images/step-profile.png)

**5. Wait while it prepares the book.** One subagent reads each chapter and writes concept cards, a script checks every card's quote against the book, and a ranker puts every technique in order, the ones that fit your life best first. This happens once per book and can take several minutes, depending on the book's length. When it's done, it says how many techniques are in your practice, names the first five, and tells you to type `/clear`, then `/practice`.

**6. Play a scene.** Only the Claude Code window that started the scene (or last resumed it with `/practice`) has its messages recorded and its replies spoken; another window open in the same folder is not recorded, and after `/clear` the window no longer owns the scene. The scene's safety rules (no reading the answer key, no free shell) still apply to every Claude Code window in the folder while a scene is on. Each `/practice` in a fresh session sets up one scene from your own life and plays the other person. Type your lines as you would say them. There is no turn limit: the scene ends when you reach an agreement, when the other person loses patience and leaves, or when you type `stop`. The status line shows how full Claude Code's context is and warns from 65%, when long conversations can start to get worse.

![A scene in progress: the situation, the other person's opening line, and the first turns](docs/images/step-scene.png)

**7. Read your grade.** A fresh judge that did not take part in the scene grades your lines against the technique, quoting what you said. It also says whether the other person played fair. You can overrule the score or undo the grade: just say so, for example "overrule to 2" or "undo the grade". Some scenes practise two related techniques together (see "Scenes with two techniques" below); then each technique gets its own score, summary and quotes, and to overrule you name the technique you mean, for example "overrule the first one to 2". Undo removes the grades of both.

![The grade: the technique, the score, the judge's summary and comments on your own lines](docs/images/step-grade.png)

**8. See the better version.** Then it usually shows the same conversation done well, with notes on the lines that matter and, under each better line, what you actually said at that point, like the example at the top of this page. If it can't write one that passes its own check, it says so and skips this step.

**9. Next scene.** Type `/clear`, then `/practice`. A plain `/practice` goes through every technique of all your prepared books over time. The techniques of the books are mixed by how useful each one is for your life, best first, and none is dropped. A scene belongs to the book of its technique. If you change your answers, a plain `/practice` redoes the rankings of your prepared books itself. A book that is not ready, for example one that was split but whose preparation did not finish, so it has no ranking yet, is left out until you run `/practice` with its path again, and the tool tells you which. A technique you scored below 2 comes back after two other scenes, ahead of techniques you have not tried yet. If you close Claude Code in the middle of a scene, `/practice` in the new window picks it back up. Running `/practice` in another window moves the scene to that window.

**Difficulty and progress.** Each technique has its own level: easy, firm or hard. At "easy" the other person argues plainly and gives ground readily once their worry is met. At "firm" they hold their position and push back. At "hard" they push hard, treat the matter as settled or give an ultimatum, and are slow to give ground, but they are still a real person who can be moved. Every technique starts at easy. A score of 3 moves it up one level, a score of 1 or 0 moves it down one level, and a 2 keeps it, so a technique you handle well gets harder and one you struggle with gets easier. The level is worked out from your grades each time, so an overrule or an undo changes it. After each grade the tool tells you the level of that technique's next scene and a short count: techniques practised out of all your prepared books, how many are at each level, and how many are weak (latest score below 2). You can ask for the count at any time with `.venv/bin/python -m scenework progress` (not during a scene). The judge never sees the level. It changes how the other person is written, it is not a score that moves during the scene.

**Scenes with two techniques.** Real conversations need more than one technique, so from time to time a plain `/practice` scene practises two techniques of the same book that the ranking marked as related. It happens only after you have been graded on the main technique, and at least three graded scenes come between two of them. The second technique is the related one you have scored lowest on lately. You are not told in advance. The judge grades each technique on its own, and the better version has to use both well. The scene is as hard as the easier of the two techniques' levels. A scene for a situation you name, below, always practises one technique.

**Practise a particular situation.** Add your own words after `/practice` to practise the situation you have in mind instead of the next technique in order:

```
/practice someone pushes back hard or gives me an ultimatum and I fold
```

(If the words end in `.epub` or `.pdf`, they are read as the path of a book.) A subagent per book picks the techniques that would help in that situation, without telling you which, and the scene is built around it: the other person behaves the way you described. If no technique in any of your books fits, it says so. The words are used for one scene; the next plain `/practice` goes back to the usual order.

The example screenshots are from test runs with an invented profile, shortened to fit. The grade comes from an earlier run of the same scene.

## Voice (optional)

You can talk instead of type, and hear the other person instead of reading.

- **Your side:** use Claude Code's `/voice` dictation (hold Space and speak). Your words are typed for you like any other message.
- **Their side:** in a terminal, in this folder, run `.venv/bin/python -m scenework voice on`. The first time it downloads a small offline voice (about 60 MB) and checks that the computer has an audio player (`paplay`, `aplay` or `pw-play`; if one is installed but fails, the next is tried). Turn it off with `voice off`; `voice status` shows the setting. Run these in a separate terminal: while a scene is on, Claude Code's own shell tool, in every window in this folder, is blocked from running them. If you turn the voice on in the middle of a scene, the other person's last line may be spoken once.
- **Headphones:** wear them if you start dictating while the other person is still speaking. Otherwise the microphone picks up their voice.

The voice output works on Linux (it uses `/proc` and one of the audio players above). On other systems `voice on` refuses with the message that no audio player was found.

The voice is made on your own computer's processor, with no internet after the download, so it needs no graphics card. The whole line is made before it plays, so it starts about a second after the reply appears, or a second or two for a long reply. It plays on the computer that runs Claude Code, not on a phone that is connected with Remote Control. The reply is still shown as text, so for listening practice look away from the screen. When you send your next message, the voice stops at once, so you can cut the other person off. They do not know how much of it you heard.

## Questions

### How do I practice negotiation on my own?

Pick a negotiation book you have as an EPUB file or a PDF with bookmarks, run `/practice` with it, and play the scenes. Each scene is one conversation with no turn limit: it lasts until you agree, you stop, or the other person runs out of patience and leaves, with a grade and a better version at the end. Practice goes through every technique of every book you added, and the ones you score lowest on come back sooner.

### Can it help me negotiate my salary or ask for a raise?

It can help you rehearse. Scenes are built from what your profile says, so if you mention pay or workload talks with your manager, scenes can be set there. It does not give salary advice or tell you what number to ask for; it trains you to use your book's techniques in the conversation.

### Can I roleplay a book with AI?

Yes, for books that teach conversation techniques. The tool reads the book chapter by chapter, pulls out each technique with an exact quote, and builds scenes for the ones most useful in your life. You never have to pick the techniques or check the book's facts.

### How do I apply what I read in a book?

Use it in conversation. This tool turns each technique into a scene where you have to use it, then shows where you did and where you missed. Each session is one scene, and the techniques you score lowest on come back sooner.

### How is this different from asking a chatbot to roleplay?

The other person follows a written scene brief with their own goals, a hidden concern, and rules for what would make a real person give ground. They never see the answer key. A separate judge that was not in the conversation does the grading, and a script checks that every line it quotes is really yours.

### Is it like a real person?

Not fully. The other person is played by an AI. Each one has written limits on their time and patience, and a written way of arguing. If the conversation goes in circles, a busy person gets short with you and eventually leaves; someone who pushes pushes harder instead. With the voice on, you can hear them and cut them off by sending your next message, but you speak a whole message before they hear anything, and they do not know how much of their line you heard. They can't really interrupt you: they can only answer the start of your message and talk over the rest. It is still an AI and will not react exactly like a real person. Use it to rehearse a technique until it comes to you in the moment; real conversations will still surprise you.

### What does it cost?

It runs inside Claude Code on your Claude subscription. It makes no API calls and needs no API key.

## Your data stays local

Your profile, resume text, transcripts and grades are saved in `data/`, which git ignores. Remove contact details from your resume before giving it to the tool.

## Tests

```sh
.venv/bin/python -m pytest -q
```

## License

MIT. See [LICENSE](LICENSE).
