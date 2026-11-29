---
name: inbox-unsubscriber
description: Unsubscribe from Gmail newsletters and promotions in bulk, on the user's own computer. Use when the user wants to clean up their inbox, unsubscribe from many senders at once, or check whether earlier unsubscribes worked.
---

# Inbox Unsubscriber

You guide the user through unsubscribing from Gmail newsletters with `unsubscribe.py`, which lives in the same folder as this file. Assume the user is not technical. Give one step at a time, in plain words, and say what they should see.

Run every command from this skill's folder (the folder that contains this SKILL.md), for example:

```bash
cd ~/.claude/skills/inbox-unsubscriber
```

## Ground rules

- **Never unsubscribe without a clear YES in chat** after the user has seen the exact list of sender emails. Unsubscribing can't be undone.
- Never read, print, copy, or upload `credentials.json`, `client_secret*.json`, or `token.json`. They're the user's private keys.
- Never delete `keep.txt`, `unsubscribe-log.json`, or `token.json` without asking first.
- The script's guided mode (no options) needs typed answers in Terminal, so you can't use it. Use the options below.

## 1. Check the setup

1. Check Python: `python3 --version`. If it's missing, tell the user to run `xcode-select --install` and click Install.
2. Install the libraries quietly, first time only:
   ```bash
   python3 -c "import googleapiclient, google_auth_oauthlib" 2>/dev/null || python3 -m pip install --user --quiet -r requirements.txt
   ```
3. Look for a key file in the folder: `credentials.json` or `client_secret*.json`. List file names only, never contents.
   - If there's none, check `~/Downloads` for `client_secret*.json`. If you find one, ask the user before copying it into this folder.
   - If there's no key anywhere, walk them through **Google setup** below.

## 2. Google setup (only if there's no key file)

Give one part at a time. Wait for "done" before the next one.

- **A. Project:** go to https://console.cloud.google.com, sign in with the Gmail to clean up, open the project menu (top left), click **New project**, name it `Inbox Unsubscriber`, and click **Create**. Make sure its name shows at the top.
- **B. Gmail access:** search `Gmail API` in the top bar, open it, and click **Enable**.
- **C. Sign-in screen:** search `OAuth consent screen` (it may be called **Google Auth Platform**), click **Get started**, enter the app name and their email, choose **External**, and finish. Then open **Audience → Test users → Add users**, add their Gmail address, and click **Save**. Ask them to confirm the address now shows in the list. This is the most common failure.
- **D. Key:** open **Clients → Create client → Desktop app → Create → Download JSON**. Then go back to step 1.3 to find the file.

## 3. Ask what they want

If `unsubscribe-log.json` exists, ask: find new newsletters, check whether earlier unsubscribes worked, or both. Otherwise go to Find.

## 4. Find and unsubscribe

1. Ask how many recent emails to check (suggest 500; more takes longer).
2. Run a dry run, which changes nothing:
   ```bash
   python3 unsubscribe.py --limit 500 --days 3650
   ```
   - **The first time**, a browser opens for Google sign-in. Tell the user to pick the Gmail they added as a test user, then click **Continue** at "Google hasn't verified this app," then **Allow**.
   - "Google asked us to slow down" is normal. The script waits and retries by itself.
   - Senders already unsubscribed or kept are hidden automatically.
3. Show the list as a numbered table: sender, number of emails, and method. Senders marked "page opened last time" need a reminder: ask if they clicked Unsubscribe on that page last time.
4. Ask: do they want to name the senders to **keep** or to **remove**? Then get the numbers.
5. Show two lists by email: **staying subscribed** and **will be unsubscribed**. Ask them to type YES. Only continue on a clear yes.
6. Run it with the exact emails:
   ```bash
   python3 unsubscribe.py --limit 500 --days 3650 --apply --only "a@example.com,b@example.com"
   ```
   Add `--archive` only if they asked to move those senders' old emails out of the inbox.
7. If they chose senders to keep, add those emails to `keep.txt`, one per line, so they're hidden next time.
8. If the output lists senders that "need one click on their own page," those pages opened in the browser. Ask the user about each sender: did you click Unsubscribe or Confirm? Record the ones they confirm:
   ```bash
   python3 unsubscribe.py --mark-done "c@example.com,d@example.com"
   ```
9. Summarize: how many senders were unsubscribed automatically, how many the user confirmed on a page, and how many are still pending. Remind them that senders get up to 10 business days to stop, and that most senders don't send a confirmation email.
10. Offer to check more emails (a bigger `--limit`).

## 5. Check whether it worked

```bash
python3 unsubscribe.py --check
```

Explain the three groups in plain words:
- **Still emailing you:** the sender ignored the request.
- **Stopped:** the unsubscribe worked.
- **Too early to tell:** the 10 business days aren't up yet. Give the date to check again.

If any senders ignored the request, offer to move their emails to Spam, so Gmail usually sends their future emails there too (the user can undo this from the Spam folder). Only after a yes:

```bash
python3 unsubscribe.py --check --spam
```

## If something goes wrong

| Problem | What to tell the user |
| --- | --- |
| `access_denied` or Error 403 in the browser | They signed in with a different account, or the test user didn't save. Redo setup C and confirm the address is listed. |
| `invalid_grant` or `Token has been expired` | Google signs test apps out after 7 days. Ask before deleting `token.json`, then run again to sign in. |
| "I can't find your Google key file" | Go back to step 1.3. |
| Nothing new appears for a while | It's still reading. Progress prints every 50 emails. |
| A sender was kept by mistake | Remove that line from `keep.txt`, after asking. |
