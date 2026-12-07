import os, re, time, requests

BASE = "https://ai-interview.azzurrohotels.com:3007/api/hotel/v1"
KEY = os.getenv("HOTEL_API_KEY", "hotel_zI-ibbY2mr56iCp1UsTTua7U")
S = requests.Session()
S.headers.update({"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})

cursor, last_call, last_refresh = 0, 0.0, 0.0      # cursor = the "next" value the events API gave us
seen, cache, occ, told = set(), {}, {}, set()      # handled event ids, bookings by id, occupant -> room
waiting, cleaning, repairing, repair_q = [], set(), set(), []
notices, replies = [], {}                          # notices: {"rooms","due","end","ok"}; replies: message_id -> state
SIZE = {"single": 1, "double": 2, "family": 3}


class Finished(Exception):
    pass


def safe(fn, *a):
    """Run one step; a bug or odd data in it must never stop the whole agent."""
    try:
        return fn(*a)
    except Finished:
        raise
    except Exception as ex:
        print(f"[ERROR] {fn.__name__} failed: {ex!r}")


def call(method, path, body=None):
    """One throttled API call (max ~4/s). Returns parsed JSON, or None on failure."""
    global last_call
    time.sleep(max(0, 0.25 - (time.time() - last_call)))
    last_call = time.time()
    try:
        r = S.request(method, BASE + path, json=body, timeout=15)
    except requests.RequestException as e:
        print(f"[ERROR] {method} {path}: {e}")
        return None
    if r.status_code == 410:
        raise Finished
    if not r.ok:
        print(f"[ERROR] {method} {path} -> {r.status_code}: {r.text[:200]}")
        return None
    try:
        return r.json()
    except ValueError:
        return {}


def items(data, key):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in (key, "data", "results"):
            if isinstance(data.get(k), list):
                return data[k]
    return []


def minutes(text):
    m = re.search(r"(\d{1,2}):(\d{2})", str(text))
    return int(m[1]) * 60 + int(m[2]) if m else None


# ---------------------------------------------------------------- bookings
def refresh():
    global last_refresh
    for b in items(call("GET", "/bookings"), "bookings"):
        if b.get("booking_id") is not None:
            cache[str(b["booking_id"])] = b
    last_refresh = time.time()


def booking(bid):
    if str(bid) not in cache and time.time() - last_refresh > 10:   # the report can be out of date
        refresh()
    return cache.get(str(bid))


def room_of(b):
    return occ.get(str(b.get("guest"))) or occ.get(str(b.get("booking_id"))) or (str(b["room"]) if b.get("room") else None)


# ---------------------------------------------------------------- rooms
def size(text):
    t = str(text).lower()
    return next((v for k, v in SIZE.items() if k in t), 0)


def room_size(r):  # the room "type" from the API, else the number rule (ends 1-2 single, 3-4 double, 5 family)
    return size(r.get("type")) or {1: 1, 2: 1, 3: 2, 4: 2, 5: 3}.get(int(str(r["room"])[-1]), 0)


def floor(r):
    return int(r.get("floor", str(r["room"])[0]))


def reserved(now):
    out = set()
    for n in notices:
        if now is None or now < n["end"]:
            out |= n["rooms"]
    return out


def pick(b, rs, blocked):
    need = size(b.get("room_type"))
    text = str(b.get("comment") or "").lower()
    step = str(b.get("step_free")).lower() == "true" or bool(
        re.search(r"step[- ]free|wheelchair|no stairs|mobility|ground floor|first floor", text))
    high = bool(re.search(r"quiet|high floor|higher floor|upper floor|top floor", text))
    prefer = set(re.findall(r"\b\d{3}\b", text))
    ok = [r for r in rs
          if not r.get("occupied_by") and r.get("clean") and not r.get("cleaner_inside")
          and str(r["room"]) not in blocked and room_size(r) >= need > 0
          and (not step or floor(r) == 1)]
    return min(ok, key=lambda r: (str(r["room"]) not in prefer, room_size(r),
                                  -floor(r) if high else 0, int(r["room"])), default=None)


def assign(bid, rs, blocked, move=False):
    """True = nothing left to do for this booking; False = retry next tick."""
    b = booking(bid)
    if not b:
        return False  # the booking report may be out of date: try again later
    if str(b.get("status", "")).lower() in ("cancelled", "canceled", "checked_out"):
        return True
    if not move and any(str(r.get("occupied_by")) in (str(bid), str(b.get("guest"))) for r in rs):
        return True   # already seated: never move a guest without a reason
    r = pick(b, rs, blocked)
    if not r:
        if (bid, move) not in told:
            told.add((bid, move))
            print(f"[WAIT] No suitable clean room yet for {b.get('guest', bid)}; will retry")
        return False
    print(f"[ACTION] Suitable clean room found: {r['room']}")
    if call("POST", "/assign", {"booking_id": b.get("booking_id", bid), "room": r["room"]}) is None:
        print("[ERROR] Room assignment failed; will retry")
        return False
    r["occupied_by"], b["room"] = b.get("guest") or True, str(r["room"])
    print(f"[SUCCESS] Room assigned successfully: {b.get('guest', bid)} -> {r['room']}")
    return True


# ---------------------------------------------------------------- messages
TOPICS = [
    ("safety", r"\b(?:fire|smoke|gas|unsafe|danger|injur|hurt|bleed|shock|spark|flood|threat|attack|assault|ambulance|emergency|medical|faint|chok|break-?in|intruder|stuck|trapped|locked in)"),
    ("refund", r"\b(?:refund|money back|reimburs|compensat)"),
    ("room_problem", r"\b(?:broken|not working|faulty|leak|no hot water|no heating|no power|air ?con|ac\b|wi-?fi|tv\b|toilet|shower|dirty|smell|mold|stain|lights?\b)"),
    ("noise", r"\b(?:noise|noisy|loud|music|party)"),
    ("late_arrival", r"\b(?:late arrival|arriv\w* late|arrive after|late check)"),
    ("early_checkin", r"\b(?:early check|arriv\w* early|early arrival)"),
    ("lost_property", r"\b(?:lost|left behind|missing|forgot)"),
]
REPLY = {
    "safety": "Your safety comes first. We have alerted our manager and are acting on this right now.",
    "refund": "Thank you for telling us. I have passed your request to a manager, who will review it. I cannot approve a refund myself.",
    "room_problem": "We are sorry about the problem. A maintenance worker has been requested for your room.",
    "noise": "We are sorry about the noise. We will look into it right away.",
    "late_arrival": "Thank you for letting us know. We will keep your room ready for your late arrival.",
    "early_checkin": "Thank you for asking. We will do our best to have your room ready early.",
    "lost_property": "Thank you for telling us. Our team will search for your item and update you.",
    "question": "Thank you for your message. We have received it and will help you shortly.",
}


def send_reply(mid):
    r = replies[mid]
    if r["done"] or r["tries"] >= 6:
        return
    r["tries"] += 1
    if call("POST", "/reply", r["payload"]) is not None:
        r["done"] = True
        print(f"[SUCCESS] Guest response submitted ({mid}).")
    else:
        print(f"[ERROR] Guest response failed ({mid}); will retry")


def on_message(d):
    mid, text = d.get("message_id"), str(d.get("text", ""))
    if mid is None or str(mid) in replies:
        return
    low = text.lower()
    topics = [t for t, p in TOPICS if re.search(p, low)] or ["question"]
    escalate = "safety" in topics or "refund" in topics
    reply = REPLY[topics[0]] + (" " + REPLY["refund"] if "refund" in topics and topics[0] != "refund" else "")
    replies[str(mid)] = {"done": False, "tries": 0,
                         "payload": {"message_id": mid, "text": reply, "topics": topics, "escalate": escalate}}
    print(f"[EVENT] Guest message received.\n[INFO] Classifying message topic: {', '.join(topics)}"
          + (" (escalating)" if escalate else "") + "\n[ACTION] Preparing guest response...")
    send_reply(str(mid))
    b = booking(d.get("booking_id")) if d.get("booking_id") is not None else None
    room = room_of(b) if b else None
    fix = re.search(TOPICS[2][1] + r"|\b(?:spark|shock|leak|flood|smoke|gas)", low)
    if fix and room and room not in repair_q and room not in repairing:
        print(f"[EVENT] Maintenance request detected for room {room}.")
        repair_q.append(room)


# ---------------------------------------------------------------- notices
def on_notice(d, now):
    text = str(d.get("text", "")) if isinstance(d, dict) else str(d)
    m = re.search(r"rooms?\s+((?:\d{3}\s*(?:,|and|&)?\s*)+)", text, re.I)
    rooms = set(re.findall(r"\d{3}", m[1] if m else text))
    due = minutes(text)
    due = due if due is not None else (now or 0)
    dur = re.search(r"for\s+(\d+|an?|one|two|three)\s+(hour|minute)", text, re.I)
    span = 60
    if dur:
        q = dur[1].lower()
        q = int(q) if q.isdigit() else {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3}[q]
        span = q * 60 if dur[2].lower() == "hour" else q
    notices.append({"rooms": rooms, "due": due, "end": due + span, "ok": False})
    hm = lambda x: f"{x // 60 % 24:02d}:{x % 60:02d}"
    print(f"[EVENT] Safety notice received.\n[INFO] Notice text: {text}\n[INFO] Required rooms: {', '.join(sorted(rooms))}"
          f"\n[INFO] Deadline: {hm(due)}\n[ACTION] Moving affected guests..."
          f"\n[ACTION] Reserving rooms until {hm(due + span)}.\n[ACTION] Prioritizing required cleaning...")
    refresh()


def occupant_booking(who):
    for _ in range(2):
        b = next((x for x in cache.values() if str(who) in (str(x.get("booking_id")), str(x.get("guest")))), None)
        if b or time.time() - last_refresh < 10:
            return b
        refresh()


def evacuate(rs, now):
    blocked = reserved(now)
    for n in notices:
        if now is not None and now >= n["end"]:
            continue
        for r in rs:
            if str(r["room"]) in n["rooms"] and r.get("occupied_by"):
                b = occupant_booking(r["occupied_by"])
                if b:
                    assign(b.get("booking_id"), rs, blocked, move=True)


def verify(rs, now):
    """Print the notice success line only when the rooms really are empty and clean."""
    by = {str(r["room"]): r for r in rs}
    for n in notices:
        rooms = [by[x] for x in n["rooms"] if x in by]
        if not n["ok"] and rooms and all(r.get("clean") and not r.get("occupied_by") for r in rooms):
            n["ok"] = True
            late = now is not None and now > n["due"]
            print("[WARN] Notice rooms were ready after the deadline." if late
                  else "[SUCCESS] Notice requirements verified.")


# ---------------------------------------------------------------- cleaning / repair
def clean(rs, now):
    cleaning.intersection_update(str(r["room"]) for r in rs if not r.get("clean"))
    busy = cleaning | {str(r["room"]) for r in rs if r.get("cleaner_inside")}
    due, needs = {}, []
    for n in notices:
        if now is None or now < n["end"]:
            for room in n["rooms"]:
                due[room] = min(due.get(room, 10**9), n["due"])
                for r in rs:   # guests who must move out will need clean rooms of their size
                    if str(r["room"]) == room and r.get("occupied_by"):
                        b = occupant_booking(r["occupied_by"])
                        needs.append(size(b.get("room_type")) if b else 1)
    needs += [size((cache.get(str(w)) or {}).get("room_type")) or 1 for w in waiting]
    low = min(needs, default=9)
    todo = [r for r in rs if not r.get("clean") and not r.get("occupied_by")
            and not r.get("cleaner_inside") and str(r["room"]) not in busy]
    todo.sort(key=lambda r: (due.get(str(r["room"]), 10**9), room_size(r) < low, int(r["room"])))
    for r in todo[:max(0, 2 - len(busy))]:
        print(f"[INFO] Room {r['room']} requires cleaning.\n[ACTION] Checking cleaner availability...")
        if call("POST", "/clean", {"room": r["room"]}) is not None:
            cleaning.add(str(r["room"]))
            print(f"[SUCCESS] Cleaning request submitted: room {r['room']}")


def repair():
    if repair_q and not repairing:
        room = repair_q[0]
        print(f"[ACTION] Dispatching repair worker to room {room}...")
        if call("POST", "/repair", {"room": room}) is not None:
            repair_q.pop(0)
            repairing.add(room)
            print("[SUCCESS] Repair request submitted.")


# ---------------------------------------------------------------- loop
def fetch_events():
    """The API gives up to 50 events and a 'next' value to pass as 'after' for newer ones."""
    global cursor
    out = []
    for _ in range(20):
        d = call("GET", f"/events?after={cursor}")
        if d is None:
            break
        evs = items(d, "events")
        out += evs
        nxt = next((v for k, v in d.items() if "next" in k.lower()), None) if isinstance(d, dict) else None
        if nxt is not None:
            cursor = nxt
        if len(evs) < 50 or nxt is None:
            break
    return out


def handle(e, now):
    eid = e.get("event_id")  # ids look like "E1": never convert them, just remember them
    if eid is not None:
        if str(eid) in seen:
            return
        seen.add(str(eid))
    t, d = str(e.get("type", "")), e.get("data") or {}
    if t == "guest.arrived" and d.get("booking_id") is not None:
        b = booking(d["booking_id"]) or {}
        print(f"[EVENT] New guest arrival detected.\n[INFO] Guest: {b.get('guest', d['booking_id'])}"
              f"\n[INFO] Requested room type: {b.get('room_type', '?')}"
              "\n[INFO] Checking room availability and suitability...")
        waiting.append(str(d["booking_id"]))
    elif t == "guest.checked_out":
        print(f"[EVENT] Guest checked out.\n[INFO] Room {d.get('room', '?')} requires cleaning.")
    elif t.startswith("booking."):
        if t == "booking.cancelled" and str(d.get("booking_id")) in waiting:
            waiting.remove(str(d.get("booking_id")))
        refresh()
    elif t == "message.received":
        on_message(d)
    elif t == "notice":
        on_notice(d, now)
    elif t == "cleaning.finished":
        cleaning.discard(str(d.get("room")))
    elif t == "repair.finished":
        repairing.discard(str(d.get("room")))


def main():
    print("=" * 52, "\n       AZZURRO HOTELS AUTOMATION AGENT\n" + "=" * 52)
    print("\n[INFO] Connecting to hotel API...")
    try:
        st = None
        while st is None:
            st = call("GET", "/status")
            if st is None:
                time.sleep(0.5)
        print("[SUCCESS] API connection established.")
        print(f"[INFO] Assessment status: {'FINISHED' if st.get('finished') else 'ACTIVE'}")
        print(f"[INFO] Hotel time: {st.get('hotel_time')}\n\n[INFO] Fetching rooms and bookings...")
        refresh()
        print(f"[SUCCESS] Room information retrieved.\n[SUCCESS] Booking information retrieved ({len(cache)}).\n")
        idle = False
        while True:
            st = call("GET", "/status")
            if st is None:
                time.sleep(0.5)
                continue
            if st.get("finished") is True:
                break
            now = minutes(st.get("hotel_time"))
            evs = fetch_events()
            for e in evs:
                safe(handle, e, now)
            if evs:
                idle = False
            if time.time() - last_refresh > 30:
                refresh()
            rs = items(call("GET", "/rooms"), "rooms")
            if rs:
                occ.clear()
                occ.update({str(r["occupied_by"]): str(r["room"]) for r in rs if r.get("occupied_by")})
                for mid in list(replies):
                    safe(send_reply, mid)
                safe(evacuate, rs, now)
                blocked = reserved(now)
                for bid in list(waiting):
                    if safe(assign, bid, rs, blocked):
                        waiting.remove(bid)
                safe(clean, rs, now)
                safe(repair)
                safe(verify, rs, now)
            if not evs and not idle:
                print("\n[INFO] Waiting for new events...")
                idle = True
    except Finished:
        pass
    except KeyboardInterrupt:
        print("\n[INFO] Stopped manually.")
    print("[INFO] Assessment finished. Agent stopped.")


if __name__ == "__main__":
    main()