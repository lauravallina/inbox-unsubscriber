"""Inbox Unsubscriber: find newsletters and promotions in Gmail and unsubscribe in bulk.

Run it with nothing extra for guided mode: it asks plain questions, one at a time.
Advanced: with any option (for example --limit 500), it does a dry run that only lists
senders. Add --apply to unsubscribe.
"""
import warnings

# Hide long Python version warnings that bury the sign-in link.
warnings.filterwarnings("ignore")

import argparse
import base64
import glob
import json
import os
import re
import sys
import datetime
import time
import urllib.error
import webbrowser
import urllib.parse
import urllib.request
from collections import defaultdict
from email.message import EmailMessage

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]
TOKEN_FILE = "token.json"
CREDENTIALS_FILE = "credentials.json"
KEEP_FILE = "keep.txt"


def call(request, tries=8):
    """Run a Gmail request. If Google says we're going too fast, wait and try again."""
    wait = 5
    for attempt in range(tries):
        try:
            return request.execute()
        except HttpError as e:
            reason = str(e) + (e.content or b"").decode("utf-8", "ignore")
            too_fast = e.resp.status == 429 or (e.resp.status == 403 and "ateLimitExceeded" in reason)
            if not (too_fast or e.resp.status >= 500) or attempt == tries - 1:
                raise
            print(f"  Google asked us to slow down. Waiting {wait} seconds, then continuing...", flush=True)
            time.sleep(wait)
            wait = min(wait * 2, 60)


def find_credentials():
    """Use credentials.json, or Google's downloaded client_secret_*.json without renaming."""
    if os.path.exists(CREDENTIALS_FILE):
        return CREDENTIALS_FILE
    matches = sorted(glob.glob("client_secret*.json"))
    return matches[0] if matches else None


def get_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            key_file = find_credentials()
            if not key_file:
                sys.exit(
                    "\nI can't find your Google key file.\n"
                    "Put the file you downloaded from Google Cloud (it starts with client_secret)\n"
                    "in this folder, then try again. See the README, step 2."
                )
            print("\nA browser window will open. Sign in with the Gmail account you added as a test user.")
            print("If no browser opens, Command-click the link below.\n")
            flow = InstalledAppFlow.from_client_secrets_file(key_file, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
    return build("gmail", "v1", credentials=creds)


def load_keep_list():
    """Senders or domains you never want to unsubscribe from, one per line."""
    if not os.path.exists(KEEP_FILE):
        return set()
    with open(KEEP_FILE) as f:
        return {line.strip().lower() for line in f if line.strip() and not line.startswith("#")}


def header(headers, name):
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def parse_unsubscribe(value):
    """Split a List-Unsubscribe header into https and mailto targets."""
    links = re.findall(r"<([^>]+)>", value)
    https = [l for l in links if l.lower().startswith("https://")]
    mailto = [l for l in links if l.lower().startswith("mailto:")]
    return https, mailto


def sender_email(from_value):
    match = re.search(r"<([^>]+)>", from_value)
    return (match.group(1) if match else from_value).strip().lower()


def scan(service, days, limit):
    query = f"newer_than:{days}d (category:promotions OR category:updates OR unsubscribe)"
    senders = defaultdict(lambda: {"count": 0, "ids": [], "https": [], "mailto": [], "one_click": False, "name": ""})
    page_token = None
    seen = 0
    while seen < limit:
        resp = call(service.users().messages().list(
            userId="me", q=query, maxResults=min(500, limit - seen), pageToken=page_token
        ))
        for n, item in enumerate(resp.get("messages", []), 1):
            if n % 50 == 0:
                print(f"  Checked {seen + n} emails...", flush=True)
            msg = call(service.users().messages().get(
                userId="me", id=item["id"], format="metadata",
                metadataHeaders=["From", "List-Unsubscribe", "List-Unsubscribe-Post"],
            ))
            headers = msg["payload"].get("headers", [])
            unsub = header(headers, "List-Unsubscribe")
            if not unsub:
                continue
            frm = header(headers, "From")
            email = sender_email(frm)
            s = senders[email]
            s["name"] = frm
            s["count"] += 1
            s["ids"].append(item["id"])
            https, mailto = parse_unsubscribe(unsub)
            s["https"] = s["https"] or https
            s["mailto"] = s["mailto"] or mailto
            if "one-click" in header(headers, "List-Unsubscribe-Post").lower():
                s["one_click"] = True
        seen += len(resp.get("messages", []))
        page_token = resp.get("nextPageToken")
        if not page_token:
            break
    return senders


BROWSER_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def one_click(url):
    """RFC 8058 one-click unsubscribe: a POST with a fixed body.
    Sent with browser-like headers, since some senders block requests that don't look like a browser."""
    data = b"List-Unsubscribe=One-Click"
    req = urllib.request.Request(url, data=data, method="POST", headers=BROWSER_HEADERS)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return 200 <= resp.status < 300


def mailto_unsubscribe(service, mailto):
    parsed = urllib.parse.urlparse(mailto)
    params = urllib.parse.parse_qs(parsed.query)
    msg = EmailMessage()
    msg["To"] = parsed.path
    msg["Subject"] = params.get("subject", ["unsubscribe"])[0]
    msg.set_content(params.get("body", ["unsubscribe"])[0])
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    call(service.users().messages().send(userId="me", body={"raw": raw}))
    return True


def archive(service, ids):
    for i in range(0, len(ids), 1000):
        call(service.users().messages().batchModify(
            userId="me", body={"ids": ids[i:i + 1000], "removeLabelIds": ["INBOX"]}
        ))


def parse_numbers(text, total):
    """Turn '2, 5, 7-9' into {2, 5, 7, 8, 9}. Ignores anything out of range."""
    picked = set()
    for part in text.replace(" ", "").split(","):
        if "-" in part:
            start, _, end = part.partition("-")
            if start.isdigit() and end.isdigit():
                picked.update(range(int(start), int(end) + 1))
        elif part.isdigit():
            picked.add(int(part))
    return {n for n in picked if 1 <= n <= total}


def choose_keepers(ranked):
    """Let the user pick senders to keep before anything is unsubscribed."""
    print("\nWant to keep any of these? Type their numbers (for example: 2, 5, 7-9).")
    answer = input("Press Enter to unsubscribe from all of them: ").strip()
    keep_numbers = parse_numbers(answer, len(ranked)) if answer else set()
    kept = [ranked[n - 1][0] for n in sorted(keep_numbers)]
    remaining = [item for n, item in enumerate(ranked, 1) if n not in keep_numbers]

    if kept:
        print("\nKeeping:")
        for email in kept:
            print(f"  {email}")
        if input("Save these to keep.txt so they're skipped next time? [Y/n] ").strip().lower() != "n":
            with open(KEEP_FILE, "a") as f:
                f.write("\n".join(kept) + "\n")
            print("Saved to keep.txt.")

    print(f"\nReady to unsubscribe from {len(remaining)} senders.")
    if input("Continue? [y/N] ").strip().lower() != "y":
        print("Stopped. Nothing changed.")
        return []
    return remaining


LOG_FILE = "unsubscribe-log.json"


def read_log():
    if not os.path.exists(LOG_FILE):
        return []
    try:
        with open(LOG_FILE) as f:
            return json.load(f)
    except (ValueError, OSError):
        return []


def past_results():
    """From earlier runs: senders already unsubscribed, and senders whose page was opened for a click."""
    done, clicked = set(), set()
    for entry in read_log():
        sender = str(entry.get("sender", "")).lower()
        (done if entry.get("unsubscribed") else clicked).add(sender)
    return done, clicked - done


def rank_senders(senders, keep, min_count, already_done=()):
    """Senders with enough emails, not kept, not already unsubscribed, most emails first."""
    return sorted(
        ((e, s) for e, s in senders.items()
         if s["count"] >= min_count and e not in keep and e.split("@")[-1] not in keep
         and e not in already_done),
        key=lambda x: -x[1]["count"],
    )


def print_senders(ranked, clicked=()):
    for n, (email, s) in enumerate(ranked, 1):
        method = "one-click" if s["one_click"] and s["https"] else "email" if s["mailto"] else "link only"
        note = "  <- page opened last time: did you click Unsubscribe?" if email in clicked else ""
        print(f"  {n:>3}. {email}  ({s['count']} emails, {method}){note}")


def unsubscribe_senders(service, ranked, archive_too=False, ask=False):
    """Unsubscribe from each sender. Returns (unsubscribed emails, [(email, link) needing a click])."""
    done_list, manual, log = [], [], []
    for email, s in ranked:
        if ask and input(f"Unsubscribe from {email}? [y/N] ").strip().lower() != "y":
            continue
        done = False
        # Try one-click first, then the sender's email option if one-click is refused.
        if s["one_click"] and s["https"]:
            try:
                done = one_click(s["https"][0])
            except (urllib.error.URLError, OSError):
                done = False
        if not done and s["mailto"]:
            try:
                done = mailto_unsubscribe(service, s["mailto"][0])
            except Exception:
                done = False
        if done:
            print(f"  Unsubscribed: {email}", flush=True)
            done_list.append(email)
            if archive_too:
                archive(service, s["ids"])
        elif s["https"]:
            manual.append((email, s["https"][0]))
        log.append({"sender": email, "emails": s["count"], "unsubscribed": done,
                    "date": time.strftime("%Y-%m-%d"), "time": int(time.time())})
    save_log(log)
    return done_list, manual


def save_log(entries):
    """Add to unsubscribe-log.json instead of replacing it, so past runs aren't lost."""
    old = read_log()
    with open(LOG_FILE, "w") as f:
        json.dump(old + entries, f, indent=2)


def confirm_pages(manual):
    """Ask, one sender at a time, whether the person finished unsubscribing on the page. Logs each yes."""
    print("\nGo through the tabs. After each one, come back here and answer for that sender.")
    print("(If you closed a page by accident, type open to reopen it.)")
    confirmed, entries = [], []
    for email, link in manual:
        while True:
            answer = input(f"  Did you unsubscribe from {email}? Type yes or no: ").strip().lower()
            if answer == "open":
                webbrowser.open_new_tab(link)
                continue
            if answer in ("yes", "y", "no", "n"):
                break
            print("    Type yes or no (or open to reopen the page).")
        if answer.startswith("y"):
            confirmed.append(email)
            entries.append({"sender": email, "unsubscribed": True, "method": "you clicked on their page",
                            "date": time.strftime("%Y-%m-%d"), "time": int(time.time())})
    if entries:
        save_log(entries)
    not_done = len(manual) - len(confirmed)
    print(f"\nSaved: {len(confirmed)} confirmed.", end="")
    print(f" {not_done} not done yet. They'll show up next time with a reminder." if not_done else "")
    return confirmed


def open_pages(manual):
    for _, link in manual:
        webbrowser.open_new_tab(link)
        time.sleep(0.5)


def save_keepers(emails):
    if emails:
        with open(KEEP_FILE, "a") as f:
            f.write("\n".join(emails) + "\n")


def ask_numbers(prompt, total, allow_empty):
    """Ask for numbers like '2, 5, 7-9' until the answer makes sense."""
    while True:
        answer = input(prompt).strip()
        if not answer:
            if allow_empty:
                return set()
            print("  Please type at least one number, or press Control-C to stop.")
            continue
        picked = parse_numbers(answer, total)
        if picked:
            return picked
        print(f"  I didn't understand that. Type numbers from 1 to {total}, like: 2, 5, 7-9")


def senders_word(n):
    return f"{n} sender" if n == 1 else f"{n} senders"


GRACE_BUSINESS_DAYS = 10


def add_business_days(ts, days):
    """The moment `days` weekdays after timestamp ts (holidays not counted)."""
    d = datetime.datetime.fromtimestamp(ts)
    added = 0
    while added < days:
        d += datetime.timedelta(days=1)
        if d.weekday() < 5:
            added += 1
    return int(d.timestamp())


def unsubscribe_times():
    """Latest unsubscribe attempt per sender, as {sender: (timestamp, unsubscribed)}.
    Older log entries only have a date (or nothing), so they count from the end of that day."""
    entries = read_log()
    dates = [e["date"] for e in entries if e.get("date")]
    fallback = min(dates) if dates else time.strftime("%Y-%m-%d")
    out = {}
    for e in entries:
        sender = str(e.get("sender", "")).lower()
        if not sender:
            continue
        if e.get("time"):
            ts = int(e["time"])
        else:
            day = datetime.datetime.strptime(e.get("date") or fallback, "%Y-%m-%d")
            ts = int((day + datetime.timedelta(days=1)).timestamp())
        if sender not in out or ts >= out[sender][0]:
            out[sender] = (ts, bool(e.get("unsubscribed")))
    return out


def message_ids(service, query, cap=500):
    ids, token = [], None
    while len(ids) < cap:
        resp = call(service.users().messages().list(
            userId="me", q=query, maxResults=min(500, cap - len(ids)), pageToken=token))
        ids += [m["id"] for m in resp.get("messages", [])]
        token = resp.get("nextPageToken")
        if not token:
            break
    return ids


def nice_date(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%b %d").replace(" 0", " ")


def check_results(service, spam=None):
    """spam: True = move ignorers to Spam, False = don't, None = ask."""
    times = unsubscribe_times()
    if not times:
        print("\nThere's nothing to check yet. Unsubscribe from some senders first.")
        return
    now = int(time.time())
    print(f"\nChecking {senders_word(len(times))} you unsubscribed from...", flush=True)
    stopped, ignored, waiting = [], [], []
    for n, (sender, (ts, done)) in enumerate(sorted(times.items()), 1):
        if n % 10 == 0:
            print(f"  Checked {n} of {len(times)}...", flush=True)
        deadline = add_business_days(ts, GRACE_BUSINESS_DAYS)
        since = message_ids(service, f"from:{sender} after:{ts}", cap=50)
        if deadline <= now:
            late = message_ids(service, f"from:{sender} after:{deadline}", cap=50)
            (ignored if late else stopped).append((sender, ts, deadline, len(late), done))
        else:
            waiting.append((sender, ts, deadline, len(since), done))

    print("\nRESULTS\n")
    if ignored:
        print(f"STILL EMAILING YOU ({len(ignored)}): they ignored the request")
        for sender, ts, deadline, count, done in ignored:
            note = "" if done else "  (their page was opened for you: did you click Unsubscribe?)"
            print(f"  {sender}  ({count} email{'' if count == 1 else 's'} after {nice_date(deadline)}){note}")
        print()
    if stopped:
        print(f"STOPPED ({len(stopped)}): no emails since their 10 business days ran out")
        for sender, *_ in stopped:
            print(f"  {sender}")
        print()
    if waiting:
        last = max(w[2] for w in waiting)
        print(f"TOO EARLY TO TELL ({len(waiting)}): senders get 10 business days to stop")
        for sender, ts, deadline, count, done in waiting:
            so_far = "no emails since" if count == 0 else f"{count} since, still allowed"
            print(f"  {sender}  ({so_far}; check after {nice_date(deadline)})")
        print(f"\nCheck again after {nice_date(last)} for a full answer.")

    if ignored:
        print(f"\n{senders_word(len(ignored))} ignored you. I can move all their emails to Spam.")
        print("Gmail usually sends their future emails to Spam too. You can undo this from the Spam folder.")
        if spam is None:
            if not sys.stdin.isatty():
                print("To move them to Spam, run again with --check --spam.")
                return
            spam = input("Move their emails to Spam? Type YES, or press Return to skip: ").strip().lower() in ("yes", "y")
        if spam:
            for sender, *_ in ignored:
                ids = message_ids(service, f"from:{sender}")
                for i in range(0, len(ids), 1000):
                    call(service.users().messages().batchModify(userId="me", body={
                        "ids": ids[i:i + 1000], "addLabelIds": ["SPAM"], "removeLabelIds": ["INBOX"]}))
                print(f"  Moved {len(ids)} emails from {sender} to Spam.")


def guided_session(service):
    """Run guided mode, then offer to check more emails without restarting."""
    print("\n=== Inbox Unsubscriber ===")
    print("Nothing changes until you type YES at the end.\n")
    if read_log():
        print("What do you want to do?")
        print("  1 = Find newsletters to unsubscribe from")
        print("  2 = Check whether my earlier unsubscribes worked")
        print("  3 = Both: check first, then find more newsletters")
        choice = ""
        while not choice:
            answer = input("Type 1, 2, or 3, then press Return: ").strip().lower()
            if "3" in answer or "both" in answer or ("1" in answer and "2" in answer):
                choice = "3"
            elif answer in ("1", "2"):
                choice = answer
        if choice in ("2", "3"):
            check_results(service)
        if choice == "2":
            if not input("\nFind newsletters to unsubscribe from now? [y/N]: ").strip().lower().startswith("y"):
                print("\nAll done.")
                return
        print("\n" + "-" * 40 + "\n" if choice == "3" else "")
    limit = None
    while True:
        guided(service, limit)
        answer = input("\nCheck more emails? Type how many (for example: 1000), "
                       "or press Return to finish: ").strip()
        if not (answer.isdigit() and int(answer) > 0):
            print("\nAll done.")
            return
        limit = int(answer)
        print()


def guided(service, limit=None):
    """Plain questions, one at a time. Nothing changes until the person types YES."""
    print("STEP 1 of 4: Check your email")
    if limit is None:
        answer = input("How many recent emails should I check?\n"
                       "Type a number (for example: 800), or press Return for 500: ").strip()
        limit = int(answer) if answer.isdigit() and int(answer) > 0 else 500
    print(f"\nChecking your last {limit} newsletter and promo emails. This can take a few minutes...")
    keep = load_keep_list()
    senders = scan(service, 3650, limit)  # no 90-day cap: the number typed decides
    done_before, clicked = past_results()
    ranked = rank_senders(senders, keep, 2, done_before)
    hidden_done = sum(1 for e in senders if e in done_before)

    if not ranked:
        print("\nI didn't find any new newsletters to unsubscribe from. Try again with a bigger number.")
        if hidden_done:
            print(f"({senders_word(hidden_done)} you already unsubscribed from were skipped.)")
        return

    print(f"\nI found {len(ranked)} senders you can unsubscribe from:\n")
    print_senders(ranked, clicked)
    print()
    if hidden_done:
        print(f"  ({senders_word(hidden_done)} you already unsubscribed from are hidden.)")
    if keep:
        print(f"  ({len(keep)} senders you kept before are hidden. They're listed in keep.txt.)")

    print("\nSTEP 2 of 4: Choose")
    print("Do you want to type the senders to KEEP, or the senders to REMOVE?")
    print("  K = I'll type the ones to KEEP. Everyone else gets unsubscribed.")
    print("  R = I'll type the ones to REMOVE. Everyone else stays.")
    mode = ""
    while mode not in ("k", "r"):
        mode = input("Type K or R, then press Return: ").strip().lower()[:1]

    total = len(ranked)
    if mode == "k":
        picked = ask_numbers(
            "\nType the numbers to KEEP (for example: 2, 5, 7-9).\n"
            "Press Return to keep none of them: ", total, allow_empty=True)
        to_remove = [item for n, item in enumerate(ranked, 1) if n not in picked]
    else:
        picked = ask_numbers(
            "\nType the numbers to REMOVE (for example: 2, 5, 7-9): ", total, allow_empty=False)
        to_remove = [item for n, item in enumerate(ranked, 1) if n in picked]
    kept = [email for email, _ in ranked if email not in {e for e, _ in to_remove}]

    if not to_remove:
        print("\nYou're keeping all of them. Nothing changed.")
        return

    archive_too = input(
        "\nAlso move their old emails out of your inbox? They'll still be in All Mail. [y/N]: "
    ).strip().lower().startswith("y")

    print("\nSTEP 3 of 4: Check the list")
    if kept:
        print(f"\nYou'll STAY subscribed to {senders_word(len(kept))}:")
        for email in kept:
            print(f"  {email}")
    print(f"\nYou'll be UNSUBSCRIBED from {senders_word(len(to_remove))}:")
    for email, _ in to_remove:
        print(f"  {email}")
    print("\nThis can't be undone.")
    if input("Type YES to unsubscribe, or press Return to stop: ").strip().lower() not in ("yes", "y"):
        print("\nStopped. Nothing changed.")
        return

    print("\nSTEP 4 of 4: Unsubscribing...\n")
    done_list, manual = unsubscribe_senders(service, to_remove, archive_too)
    if mode == "k":
        save_keepers(kept)

    failed = len(to_remove) - len(done_list) - len(manual)
    print(f"\n{len(done_list)} unsubscribed automatically.")
    confirmed = []
    if manual:
        open_pages(manual)
        print(f"\n{senders_word(len(manual))} need one click from you. I opened their pages in your browser:")
        for email, _ in manual:
            print(f"  {email}")
        print("On each tab, click Unsubscribe or Confirm.")
        confirmed = confirm_pages(manual)
    print(f"\nDone. {len(done_list) + len(confirmed)} unsubscribed in total.")
    if failed:
        print(f"{failed} senders couldn't be reached. They're marked in unsubscribe-log.json.")
    if kept and mode == "k":
        print("The senders you kept are saved in keep.txt, so they won't show up next time.")
    print("Emails can take up to 10 business days to stop.")


def main():
    if len(sys.argv) == 1:
        guided_session(get_service())
        return

    p = argparse.ArgumentParser(description="Unsubscribe from Gmail newsletters and promotions. "
                                            "Run with no options for guided mode.")
    p.add_argument("--days", type=int, default=90, help="How far back to look (default 90).")
    p.add_argument("--limit", type=int, default=1000, help="Max emails to scan (default 1000).")
    p.add_argument("--min", type=int, default=2, help="Only senders with at least this many emails (default 2).")
    p.add_argument("--apply", action="store_true", help="Actually unsubscribe. Without it, nothing changes.")
    p.add_argument("--ask", action="store_true", help="With --apply, ask yes/no for each sender.")
    p.add_argument("--yes", action="store_true", help="With --apply, skip the keep list step and confirm automatically.")
    p.add_argument("--no-browser", action="store_true", help="Print leftover links instead of opening them in your browser.")
    p.add_argument("--archive", action="store_true", help="With --apply, also move their emails out of the inbox.")
    p.add_argument("--check", action="store_true", help="Check whether earlier unsubscribes worked.")
    p.add_argument("--spam", action="store_true", help="With --check, move senders that ignored you to Spam.")
    p.add_argument("--only", help="With --apply, unsubscribe only from these senders (comma-separated emails).")
    p.add_argument("--mark-done", metavar="EMAILS",
                   help="Record senders you unsubscribed from on their own page (comma-separated emails).")
    args = p.parse_args()

    if args.mark_done:
        emails = [e.strip().lower() for e in args.mark_done.split(",") if e.strip()]
        save_log([{"sender": e, "unsubscribed": True, "method": "you clicked on their page",
                   "date": time.strftime("%Y-%m-%d"), "time": int(time.time())} for e in emails])
        print(f"Recorded {senders_word(len(emails))} as unsubscribed.")
        return

    service = get_service()
    if args.check:
        check_results(service, spam=True if args.spam else None)
        return
    keep = load_keep_list()
    print(f"Reading up to {args.limit} emails from the last {args.days} days. This can take a few minutes.")
    senders = scan(service, args.days, args.limit)
    done_before, clicked = past_results()
    ranked = rank_senders(senders, keep, args.min, done_before)

    if not ranked:
        print("No new senders found. Try a larger --days or a lower --min.")
        return

    print(f"\n{senders_word(len(ranked))} with an unsubscribe link:\n")
    print_senders(ranked, clicked)

    if not args.apply:
        print("\nDry run: nothing changed. Run again with --apply to unsubscribe.")
        return

    if args.only:
        wanted = {e.strip().lower() for e in args.only.split(",") if e.strip()}
        missing = wanted - {e for e, _ in ranked}
        ranked = [item for item in ranked if item[0] in wanted]
        if missing:
            print("\nNot in this list, so skipped: " + ", ".join(sorted(missing)))
        if not ranked:
            print("None of those senders are in the list. Nothing changed.")
            return
        print(f"\nUnsubscribing only from {senders_word(len(ranked))}.")
    elif not args.yes:
        ranked = choose_keepers(ranked)
        if not ranked:
            print("Nothing left to unsubscribe from.")
            return

    _, manual = unsubscribe_senders(service, ranked, args.archive, args.ask)

    if manual:
        print(f"\n{senders_word(len(manual))} need one click on their own page:")
        for email, _ in manual:
            print(f"  {email}")
        if args.no_browser:
            for email, link in manual:
                print(f"  {email}: {link}")
        elif args.yes or not sys.stdin.isatty() or input("Open their unsubscribe pages in your browser now? [Y/n] ").strip().lower() != "n":
            open_pages(manual)
            print("Opened. Click Unsubscribe or Confirm on each tab.")
        if not args.yes and sys.stdin.isatty():
            confirm_pages(manual)
    print("\nDone. A log was saved to unsubscribe-log.json.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nStopped.")
    except EOFError:
        print("\n\nThis step needs answers typed in Terminal. Run it in Terminal, or see --help for options.")
