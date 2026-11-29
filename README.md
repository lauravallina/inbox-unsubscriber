# Inbox Unsubscriber

A Python tool that unsubscribes you from Gmail newsletters and promotions in bulk. Start it with a double-click on a Mac, or use it as a [Claude Code](https://claude.com/claude-code) skill.

![Inbox Unsubscriber running in Terminal](assets/preview.svg)

1. **Finds** every sender in your Gmail that offers an unsubscribe option, using the Gmail API.
2. **Asks you** which senders to keep and which to remove, and shows the final list by name before anything happens.
3. **Unsubscribes** you from the rest, then checks two weeks later which senders actually stopped.

Everything runs locally on your computer. Your emails are never uploaded anywhere, and nothing changes until you type **YES**.

## Why this exists

Unsubscribing one email at a time takes forever, and the free services that do it for you usually read your whole inbox on their own servers. I wanted the same result without handing my inbox to anyone, and simple enough for people who have never opened Terminal. It uses the official unsubscribe option that real senders build into their emails, so it never clicks random links inside an email. It also keeps a record, so it can tell you later which senders ignored the request.

Only have a few newsletters? Gmail's built-in **Manage subscriptions** page (left menu) is enough. This tool is for cleaning up dozens of senders at once.

## Requirements

- **macOS** for the double-click start. Windows and Linux work from Terminal (see [Usage](#usage)).
- **Python 3**. Macs include it with Apple's free developer tools; the start file offers to install them if they're missing.
- **Google API libraries for Python** (`google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`). They install automatically the first time.
- **A Gmail account** and a free **Google Cloud** key with the **Gmail API** turned on (setup below, about 15 minutes, once).
- **Optional: Claude Code**, to use it as the `/inbox-unsubscriber` skill.

## Install

**Option 1: Double-click (no coding)**
1. At the top of this page, click the green **Code** button, then **Download ZIP**.
2. Open **Downloads** and double-click the ZIP. Drag the folder that appears to your **Desktop**.
3. Do the one-time Google setup below.

**Option 2: Claude Code skill**
```bash
git clone https://github.com/lauravallina/inbox-unsubscriber.git ~/.claude/skills/inbox-unsubscriber
```
Restart Claude Code and type `/inbox-unsubscriber`. Claude walks you through the Google setup and everything else in chat.

### One-time Google setup

Google requires each person to create their own free key before a tool can use their Gmail.

1. **Create a project.** Go to [console.cloud.google.com](https://console.cloud.google.com/), sign in with the Gmail to clean up, open the project menu (top left), click **New project**, name it `Inbox Unsubscriber`, and click **Create**. Make sure its name shows at the top.
2. **Turn on Gmail access.** Search `Gmail API` in the top bar, open it, and click **Enable**.
3. **Set up the sign-in screen.** Search `OAuth consent screen` (Google may call it **Google Auth Platform**). Click **Get started**, enter the app name and your email, choose **External**, and finish. Then open **Audience → Test users → Add users**, add your Gmail address, and click **Save**. **Check that your address is listed.** This is the most common reason sign-in fails.
4. **Download your key.** Open **Clients → Create client → Desktop app → Create → Download JSON**. Move the downloaded `client_secret...json` file into the Inbox Unsubscriber folder. No renaming needed.

## Usage

1. Double-click **Start Unsubscriber** in the folder.
   - **First time only:** if macOS says it can't be opened, right-click it, choose **Open**, then **Open** again. It also installs the Python libraries, which takes about a minute.
2. **First time only:** a browser opens. Sign in with the Gmail you added as a test user. At **"Google hasn't verified this app,"** click **Continue**, then **Allow**. That warning is expected, because the key is your own.
3. Answer the questions in Terminal:
   1. **How many emails to check:** press Return for 500, or type a number like `800`.
   2. **K or R:** K means you type the senders to keep. R means you type the senders to remove.
   3. **The numbers**, for example `2, 5, 7-9`.
   4. **The final list by name:** type `YES` to unsubscribe, or press Return to stop.
4. Some senders need one click on their own website. The tool opens those pages, then asks **"Did you unsubscribe from …? Type yes or no"** for each one.
5. At **"Check more emails?"**, type a bigger number to keep going, or press Return to finish.

**Next time**, senders you kept or already unsubscribed from are hidden, and it starts with a menu: **1** find newsletters, **2** check whether earlier unsubscribes worked, **3** both.

### Checking that it worked

Most senders don't send a confirmation email, so silence is normal. Senders are allowed up to 10 business days to stop. About two weeks after a run, start the tool and choose **2**. It sorts every sender into **Still emailing you**, **Stopped**, or **Too early to tell**, and offers to move senders that ignored you to Spam.

### If something goes wrong

| What you see | What to do |
| --- | --- |
| "Error 403: access_denied" in the browser | You signed in with a different account, or the test user didn't save. Redo setup step 3. |
| "I can't find your Google key file" | Move the `client_secret...json` file into the folder. |
| "Google asked us to slow down" | Nothing. It waits and continues by itself. |
| Sign-in stopped working after a week | Delete `token.json` in the folder and start again. Google signs test apps out every 7 days. |
| You kept a sender by mistake | Open `keep.txt` in TextEdit, delete that line, and save. |
| You want to stop partway | Press **Control** and **C** together. |

### Terminal options (Windows, Linux, or advanced)

```bash
pip3 install -r requirements.txt
```

```bash
python3 unsubscribe.py
```

With no options, it runs the guided mode above. With any option, it does a dry run (a preview that changes nothing) unless you add `--apply`.

| Option | What it does |
| --- | --- |
| `--limit 2000` | How many emails to check (default 1000) |
| `--days 90` | How far back to look (default 90) |
| `--min 2` | Only senders who emailed you at least this many times |
| `--apply` | Actually unsubscribe |
| `--only "a@x.com,b@y.com"` | With `--apply`, unsubscribe only from these senders |
| `--ask` | Ask yes or no for each sender |
| `--yes` | Skip the keep step and confirmation |
| `--archive` | Move their emails out of your inbox (they stay in All Mail) |
| `--no-browser` | Print leftover links instead of opening them |
| `--mark-done "a@x.com"` | Record senders you unsubscribed from on their own page |
| `--check` | Check whether earlier unsubscribes worked |
| `--spam` | With `--check`, move senders that ignored you to Spam |

## How it works

1. **Reads** only the sender and unsubscribe details of recent promotional emails through the Gmail API, never the message text, and groups them by sender.
2. **Hides** senders in `keep.txt` and senders already unsubscribed in `unsubscribe-log.json`.
3. **Unsubscribes** each sender you remove with the one-click unsubscribe standard (RFC 8058, the same one behind Gmail's own Unsubscribe button). If a sender refuses, it sends the sender's unsubscribe email instead. Pages that need a human click open in your browser.
4. **Records** every result with the date and time. The check waits 10 business days per sender, then searches Gmail for newer emails from them.
5. **Slows down** on its own if Google says it's going too fast.

Your Google key (`client_secret...json`), sign-in (`token.json`), `keep.txt`, and `unsubscribe-log.json` stay on your computer. This repo's `.gitignore` blocks them from ever being uploaded.

## Repo structure

```
Start Unsubscriber.command   # double-click to start (macOS)
unsubscribe.py               # the tool: scan, choose, unsubscribe, check
SKILL.md                     # Claude Code skill instructions (/inbox-unsubscriber)
requirements.txt             # Google API libraries for Python
assets/preview.svg           # the image at the top of this page
README.md
LICENSE
```

## License

MIT. See [LICENSE](LICENSE).
