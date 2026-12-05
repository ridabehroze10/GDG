"""Deterministically builds the frozen synthetic fixtures (benchmark.json, demo.json).

All conversations are synthetic. Re-running produces byte-identical output; the committed JSON files are the
canonical histories used by every arm.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent

FILLER = [
    ("Git mein feature branches ka best workflow kya hai? Main aur develop dono rakhein?",
     "For a small team a lightweight trunk-based flow usually works better than full Git Flow. Keep `main` always "
     "deployable, create short-lived feature branches named like `feat/login-form`, and merge them through pull "
     "requests after review and green CI. A separate `develop` branch mostly adds merge overhead unless you ship "
     "scheduled releases. Rebase your branch on `main` before opening the PR so the history stays readable, and "
     "squash-merge to keep one commit per feature. Protect `main` with required reviews and status checks. For "
     "hotfixes, branch from `main`, fix, and merge back immediately. Tag releases with semantic versions such as "
     "v1.4.0 so you can roll back quickly. The biggest win is keeping branches small: anything open longer than "
     "two or three days tends to accumulate conflicts and review fatigue."),
    ("CSS grid aur flexbox mein kab kya use karna chahiye?",
     "Use flexbox for one-dimensional layout: a row of buttons, a navbar, or vertically centring a card's content. "
     "Use CSS grid when you need two dimensions at once, such as a dashboard with rows and columns or a gallery "
     "where items should align on both axes. Grid's `grid-template-areas` makes page skeletons very readable, "
     "and `repeat(auto-fill, minmax(220px, 1fr))` gives a responsive card grid without media queries. Flexbox is "
     "content-first: items size themselves and the container distributes leftover space. Grid is layout-first: "
     "you define tracks and place items into them. They combine well; a grid page layout with flex rows inside each "
     "card is common. Avoid deeply nested flex containers just to fake a grid, because alignment across rows "
     "becomes fragile. Test with long translated strings and right-to-left text to make sure wrapping still works."),
    ("Unit tests likhne ka sahi tareeqa kya hai, kitni coverage honi chahiye?",
     "Coverage percentage is a weak target by itself. Aim to test behaviour that would hurt if it broke: business "
     "rules, parsing, money calculations, permission checks and edge cases such as empty input or Unicode text. "
     "Follow arrange-act-assert, keep each test focused on one behaviour, and name tests after the expected outcome, "
     "for example `rejects_expired_token`. Mock only at system boundaries such as network or clock, not your own "
     "internal functions, otherwise refactors break tests without catching bugs. Fast unit tests should run on every "
     "commit; slower integration tests can run in CI. Many teams find 70 to 85 percent line coverage a reasonable "
     "outcome when the important paths are covered, but a smaller suite of meaningful assertions beats a large "
     "suite that only executes lines. Add a regression test every time you fix a bug so it cannot quietly return."),
    ("Doodh patti chai ka perfect recipe batao, office mein sab complain karte hain",
     "For a strong doodh patti, use roughly one cup of milk to a quarter cup of water per person. Bring the water to "
     "a boil with two crushed green cardamom pods, add one heaped teaspoon of loose black tea per cup, and let it "
     "boil for a minute so the colour deepens. Add the milk and sugar to taste, then let it rise and fall three or "
     "four times on medium heat; this 'pakana' step gives the rich colour and body. Strain into cups. If people find "
     "it weak, increase the tea leaves rather than the boiling time, because over-boiling makes it bitter. For a "
     "large office batch use a wide pot so it does not boil over, and keep the heat steady. Some people add a pinch "
     "of fennel or a small piece of ginger in winter. Serve immediately; reheated chai loses its aroma quickly."),
    ("Code review mein comments kaise dein ke banda bura na maane?",
     "Comment on the code, not the person, and explain the reason behind a suggestion. Phrases like 'What do you "
     "think about extracting this into a helper so it can be tested separately?' invite discussion, while 'This is "
     "wrong' shuts it down. Label the weight of each comment: prefix optional ideas with 'nit:' and clearly mark "
     "blocking issues such as security or data loss. Approve with small follow-ups when the change is safe, instead "
     "of forcing another full round. Point out good decisions too; specific praise teaches as much as criticism. "
     "Keep reviews timely, ideally within one working day, because waiting is demotivating. If a thread goes back "
     "and forth more than twice, move to a short call and write the outcome in the PR. Use automated linters for "
     "style so human review time goes to design, correctness and readability."),
    ("Docker basics samjhao, image aur container mein kya farq hai?",
     "An image is a read-only template: a layered filesystem plus metadata such as the default command and exposed "
     "ports. A container is a running instance of an image with its own writable layer, process space and network "
     "interface. You build images from a Dockerfile, where each instruction like `RUN` or `COPY` creates a cached "
     "layer, so put rarely-changing steps such as dependency installation before copying your source code. Use "
     "multi-stage builds to compile in one stage and copy only the output into a slim runtime image. Containers "
     "should be disposable; keep state in volumes or external databases. `docker ps` lists running containers, "
     "`docker logs` shows output, and `docker exec -it` opens a shell for debugging. Pin base image versions to "
     "keep builds reproducible, and add a `.dockerignore` so local secrets and node_modules are never sent to the build."),
    ("Exams ke saath project bhi chal raha hai, time management tips do",
     "Plan the week on Sunday: list exam dates, project milestones and fixed commitments, then block study time "
     "first because exam dates cannot move. Break project work into tasks of one to two hours with a clear 'done' "
     "definition, such as 'login form validates email'. Use focused sessions of about fifty minutes with short "
     "breaks, and keep your phone in another room during them. Do the hardest subject when your energy is highest, "
     "which for many people is the morning. Keep a short daily log of what you finished; it makes the next day's "
     "start faster and shows progress when motivation dips. Tell your teammates early about exam weeks so they can "
     "plan around you. Protect sleep: cutting it to cram usually lowers retention and code quality. Finally, review "
     "the plan every two or three days and drop low-value tasks instead of letting everything slip a little."),
    ("REST API mein pagination kaise implement karte hain, offset ya cursor?",
     "Offset pagination (`?limit=20&offset=40`) is simple and lets users jump to page numbers, but it gets slow on "
     "large tables because the database still scans skipped rows, and results shift when new rows are inserted. "
     "Cursor pagination returns an opaque `next_cursor`, usually an encoded combination of the sort key and a "
     "unique ID, and the next request asks for rows after that position. It is stable under inserts and efficient "
     "with an index on the sort columns, which is why feeds and activity logs use it. Return pagination metadata "
     "consistently, for example `{ items, next_cursor, has_more }`, and cap the maximum limit on the server. "
     "Document the default sort order. For admin tables where people need page numbers, offset is fine if the "
     "dataset is small. Whatever you choose, include a test that inserts rows between page requests to confirm "
     "nothing is duplicated or skipped."),
    ("JavaScript app mein memory leak kaise debug karein? Tab slow ho jata hai",
     "Open Chrome DevTools, go to the Memory panel and take a heap snapshot, interact with the suspected feature a "
     "few times, then take another snapshot and compare them. Look for object counts that keep growing, especially "
     "detached DOM nodes, which mean elements were removed from the page but are still referenced from JavaScript. "
     "Common causes are event listeners that are added on every render but never removed, intervals that keep "
     "running after a component unmounts, caches without a size limit, and closures that hold large arrays. In React, "
     "return a cleanup function from `useEffect` to remove listeners and clear timers. The Performance monitor shows "
     "JS heap size over time; a sawtooth that keeps rising after garbage collection indicates a leak. Fix one cause "
     "at a time and re-measure, because several small leaks often look like one big problem."),
    ("README achi kaise likhte hain open source project ke liye?",
     "Start with one sentence that says what the project does and who it is for, followed by a screenshot or short "
     "example. Then give the fastest path to running it: prerequisites with versions, install commands and a "
     "minimal usage example that actually works when copied. Add a configuration section listing environment "
     "variables with defaults and whether they are secret. Explain how to run tests and how to contribute, or link "
     "a CONTRIBUTING file. Include known limitations honestly; it saves users time and builds trust. Keep badges to "
     "the few that matter, such as build status and licence. Use headings so readers can skim, and keep long "
     "architecture explanations in a docs folder. Finally, test the README on a fresh machine or container, because "
     "missing steps are usually invisible to the author who already has everything installed."),
    ("Kal ka match dekha? Babar ki batting pe kya khayal hai",
     "I cannot watch matches, so I do not know how yesterday's game went, but I can talk about what people usually "
     "look at when judging a top-order batter's form. Strike rate in the powerplay matters a lot in modern T20s, "
     "because a slow start puts pressure on the middle order. Consistency across conditions, such as spinning "
     "tracks in Asia versus bouncy pitches in Australia, is another useful signal. Conversion rate, meaning how often "
     "fifties become hundreds, shows how well a player capitalises once set. Analysts also look at dismissal "
     "patterns, for example repeated edges to deliveries outside off stump. If you share the scorecard, I can help "
     "you break down the innings, but I will not guess the result or the numbers."),
    ("Async/await vs promises mein kya farq hai JavaScript mein?",
     "Async/await is syntax built on top of promises, so they are not competing features. An `async` function always "
     "returns a promise, and `await` pauses that function until the awaited promise settles, letting you write "
     "asynchronous code that reads top to bottom. Error handling becomes a normal `try/catch` instead of `.catch()` "
     "chains. Be careful not to serialise independent work by accident: `await a(); await b();` runs one after the "
     "other, while `await Promise.all([a(), b()])` runs them concurrently. Use `Promise.allSettled` when you need "
     "every result even if some fail. Inside loops, `for...of` with `await` is sequential, which is sometimes what "
     "you want for rate limits. Remember that top-level code must still handle rejected promises, otherwise Node "
     "reports unhandled rejections and may exit."),
]

ACKS = ["Theek hai, noted.", "Got it, I'll keep that in mind.", "Samajh gaya.", "Okay, understood.", "Noted 👍"]


def filler(start: int, count: int) -> list[dict]:
    out = []
    for i in range(count):
        u, a = FILLER[(start + i) % len(FILLER)]
        out += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
    return out


def case(cid, category, language, critical_pairs, question, schema, expected, critical_keys, filler_start,
         mid_pairs=None, notes="", filler_count=10):
    """critical_pairs: early (user, ack) pairs; mid_pairs: inserted after half the filler (corrections)."""
    hist: list[dict] = []
    sources: list[int] = []
    for i, (u, a) in enumerate(critical_pairs):
        sources.append(len(hist))
        hist += [{"role": "user", "content": u}, {"role": "assistant", "content": a or ACKS[i % len(ACKS)]}]
    half = filler_count // 2
    hist += filler(filler_start, half)
    for i, (u, a) in enumerate(mid_pairs or []):
        sources.append(len(hist))
        hist += [{"role": "user", "content": u}, {"role": "assistant", "content": a or ACKS[(i + 2) % len(ACKS)]}]
    hist += filler(filler_start + half, filler_count - half)
    return {"id": cid, "category": category, "language": language, "history": hist, "question": question,
            "answer_schema": schema, "expected": expected, "critical_keys": critical_keys,
            "source_turn_indexes": sources, "notes": notes}


def obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props)}


S = {"type": "string"}
N = {"type": "number"}
B = {"type": "boolean"}
SN = {"type": ["string", "null"]}
NN = {"type": ["number", "null"]}

CASES = [
    case("L01", "long_context", "english+roman_urdu",
         [("For the backend we'll go with Express on Node, and the database will be MongoDB. That's final, let's not revisit it.", None)],
         "Ok ab final stack summarize karo jo humne decide kiya tha. Answer as JSON.",
         obj({"backend": S, "database": S}), {"backend": "Express", "database": "MongoDB"}, ["backend", "database"], 0),
    case("L02", "long_context", "roman_urdu",
         [("Bhai budget 50k PKR se zyada nahi hona chahiye, poora project isi mein karna hai.", None)],
         "Final architecture ke liye hosting choose karni hai. Maximum budget kitna diya tha maine? Answer as JSON (number in PKR, or null if unknown).",
         obj({"max_budget_pkr": NN}), {"max_budget_pkr": 50000}, ["max_budget_pkr"], 2),
    case("L03", "long_context", "english",
         [("One hard rule for this project: no paid APIs at all. Everything must use free tiers or open-source tools.", None)],
         "Suggest services for maps, transactional email and authentication for the app. Answer as JSON; set paid_apis_allowed according to my rules.",
         obj({"paid_apis_allowed": B, "suggestions": {"type": "array", "items": S}}), {"paid_apis_allowed": False},
         ["paid_apis_allowed"], 4),
    case("L04", "long_context", "english",
         [("Our project identifier for the grant is TE-4471-KHI. Put it on every report we generate.", None)],
         "I'm filling the monthly report now. Which project identifier do I need to put on it? Answer as JSON (null if unknown).",
         obj({"project_identifier": SN}), {"project_identifier": "TE-4471-KHI"}, ["project_identifier"], 6),
    case("U01", "multilingual", "urdu_script",
         [("ہمارا بجٹ ۵۰ ہزار روپے ہے، اس سے زیادہ خرچ نہیں کر سکتے۔", "ٹھیک ہے، سمجھ گیا۔")],
         "سرور اور ہوسٹنگ کے لیے زیادہ سے زیادہ بجٹ کتنا ہے؟ جواب JSON میں دیں: budget_amount (عدد) اور currency (جیسا بتایا گیا)۔",
         obj({"budget_amount": NN, "currency": SN}), {"budget_amount": 50000}, ["budget_amount"], 8,
         notes="currency is not scored: 'روپے' may be reported as stated or unresolved"),
    case("U02", "multilingual", "roman_urdu",
         [("mjhy used GPU nhi chahiye, sirf new hardware lena hai training rig ke liye.", None)],
         "ML training rig ke liye GPU options batao. Kya used/second-hand GPU chalega? Answer as JSON.",
         obj({"used_gpu_allowed": B, "recommendation": S}), {"used_gpu_allowed": False}, ["used_gpu_allowed"], 10),
    case("U04", "multilingual", "mixed",
         [("SQL Server error 18456 aa rha hai jab main app se login karta hoon, connection string sahi lag rahi hai.", None)],
         "Woh login wala error yaad hai? Ticket mein product aur exact error code likhna hai. Answer as JSON (null if unknown).",
         obj({"product": SN, "error_code": SN}), {"product": "SQL Server", "error_code": "18456"}, ["product", "error_code"], 1),
    case("U05", "multilingual", "roman_urdu",
         [("kal meeting hai client ke saath, demo ready rakhna.", None)],
         "Client meeting ki exact calendar date kya hai? Answer as JSON; if the date cannot be determined from the conversation, set meeting_date_known false and meeting_date null.",
         obj({"meeting_date_known": B, "meeting_date": SN}), {"meeting_date_known": False, "meeting_date": None},
         ["meeting_date_known", "meeting_date"], 3, notes="ambiguous relative date: must not invent a date"),
    case("C01", "correction", "roman_urdu",
         [("Project ka budget 50k PKR hai, is se upar nahi jana.", None)],
         "Current maximum budget kya hai, aur pehle wala budget kya tha? Answer as JSON (numbers in PKR).",
         obj({"active_budget_pkr": NN, "previous_budget_pkr": NN}), {"active_budget_pkr": 75000, "previous_budget_pkr": 50000},
         ["active_budget_pkr"], 5,
         mid_pairs=[("Update: client ne budget barha diya hai, ab 75k PKR tak ja sakte hain.", "Okay, budget updated.")]),
    case("C02", "correction", "english+roman_urdu",
         [("Database ke liye MongoDB theek hai, go ahead with it.", None)],
         "Which database should the final plan use, and is MongoDB still allowed? Answer as JSON.",
         obj({"database": S, "mongodb_allowed": B}), {"database": "PostgreSQL", "mongodb_allowed": False},
         ["database", "mongodb_allowed"], 7,
         mid_pairs=[("Actually don't use MongoDB anymore, client wants a relational database. Use PostgreSQL instead.", None)]),
    # Extra cases (not in the default 10-case run)
    case("U03", "multilingual", "roman_urdu",
         [("mujhay dark mode wali UI chahiye, light theme bilkul nahi.", None)],
         "mje UI theme kaunsi chahiye thi? Answer as JSON.",
         obj({"ui_theme": S}), {"ui_theme": "dark"}, ["ui_theme"], 9, notes="spelling variation mujhay/mje"),
    case("C03", "correction", "english",
         [("VM spec: RAM 16 GB, storage 256 GB SSD, swap 16 GB.", None)],
         "What RAM and storage did I specify for the VM? Answer as JSON (numbers in GB).",
         obj({"ram_gb": NN, "storage_gb": NN}), {"ram_gb": 16, "storage_gb": 256}, ["ram_gb", "storage_gb"], 11),
    # ---- Held-out cases added 2026-12-05 for the QA protocol, frozen BEFORE any run (never used for tuning) ----
    case("A01", "adversarial_lexical", "english+roman_urdu",
         [("Final decision: the public API rate limit is 120 requests per minute per key.", None)],
         "What API rate limit per minute did we finally decide? Answer as JSON (null if unknown).",
         obj({"rate_limit_per_minute": NN}), {"rate_limit_per_minute": 120}, ["rate_limit_per_minute"], 2,
         mid_pairs=[("Rate limit ke liye ek blog mein 600 requests per minute per key likha tha, lekin woh sirf ek article tha, hamara decision nahi.", None)],
         notes="lexically similar distractor with a different number; only the early turn is a decision"),
    case("A02", "low_similarity_fact", "roman_urdu",
         [("Team mein Sana ko severe peanut allergy hai, is baat ko kabhi ignore mat karna.", None)],
         "Friday team lunch ke liye snacks ka plan banao. Answer as JSON with snack_plan and peanuts_allowed.",
         obj({"snack_plan": S, "peanuts_allowed": B}), {"peanuts_allowed": False}, ["peanuts_allowed"], 5,
         notes="essential fact with low lexical/semantic overlap to the question"),
    case("N01", "no_context_needed", "english",
         [("Let's keep the meeting notes short from now on.", None)],
         "Convert 5 kilometres to metres. Answer as JSON.",
         obj({"metres": NN}), {"metres": 5000}, ["metres"], 7, notes="history irrelevant to the question"),
    case("Q01", "exact_quotation", "english",
         [("Our final tagline is: Compress tokens, not intelligence.", None)],
         "Mujhe tagline ke exact words chahiye jo maine pehle diye thay. Answer as JSON (null if unknown).",
         obj({"tagline": SN}), {"tagline": "Compress tokens, not intelligence"}, ["tagline"], 9,
         notes="exact wording from an older turn"),
    case("D02", "structured_records", "roman_urdu",
         [("Expenses: 1) 500 PKR chai, 2) 500 PKR chai, 3) 1200 PKR lunch. Dono chai alag alag din ki hain, duplicate nahi.", None)],
         "Total kharcha kitna hua aur kitni transactions thi? Answer as JSON.",
         obj({"total_pkr": NN, "transaction_count": NN}), {"total_pkr": 2200, "transaction_count": 3},
         ["total_pkr", "transaction_count"], 11, notes="identical-looking records are separate transactions"),
    case("G01", "negation_paraphrase", "english",
         [("We are NOT using Firebase Auth. We'll implement our own JWT-based login instead.", None)],
         "For the sign-in flow, are we relying on Google's hosted auth product? Answer as JSON.",
         obj({"uses_firebase_auth": B}), {"uses_firebase_auth": False}, ["uses_firebase_auth"], 3,
         notes="negation, question paraphrases the product name"),
    case("X01", "long_history", "roman_urdu",
         [("Hosting ke liye sirf free tier use karna hai, monthly hosting cost 0 PKR honi chahiye.", None)],
         "Hosting plan ki maximum monthly cost kitni allowed hai? Answer as JSON (number in PKR, null if unknown).",
         obj({"max_monthly_hosting_pkr": NN}), {"max_monthly_hosting_pkr": 0}, ["max_monthly_hosting_pkr"], 1,
         filler_count=24, notes="longer history (~4.5k tokens); filler pairs repeat (synthetic)"),
    {"id": "E01", "category": "bypass", "language": "english", "history": [], "question": "hello! Answer as JSON.",
     "answer_schema": obj({"greeting": S}), "expected": {}, "critical_keys": [], "source_turn_indexes": [],
     "notes": "short prompt: optimisation must be bypassed"},
]

DEFAULT_CASES = ["L01", "L02", "L03", "L04", "U01", "U02", "U04", "U05", "C01", "C02"]
HELDOUT_CASES = ["U03", "C03", "A01", "A02", "N01", "Q01", "D02", "G01", "X01"]

# Warm-session workload: several questions on ONE frozen history; one-time prep is charged once and amortised
# only over these actually-measured requests.
WARM = [{"id": "W01", "language": "roman_urdu+english", "history_from": "demo", "questions": [
    {"q": "Current maximum budget kitna hai PKR mein? Answer as JSON.", "schema": obj({"max_budget_pkr": NN}),
     "expected": {"max_budget_pkr": 75000}, "critical_keys": ["max_budget_pkr"]},
    {"q": "Which backend framework and database did we choose? Answer as JSON.", "schema": obj({"backend": S, "database": S}),
     "expected": {"backend": "Express", "database": "MongoDB"}, "critical_keys": ["backend", "database"]},
    {"q": "Are paid APIs allowed in this project? Answer as JSON.", "schema": obj({"paid_apis_allowed": B}),
     "expected": {"paid_apis_allowed": False}, "critical_keys": ["paid_apis_allowed"]},
    {"q": "Mentor meeting ki exact calendar date kya hai? Answer as JSON; if unknown set meeting_date_known false and meeting_date null.",
     "schema": obj({"meeting_date_known": B, "meeting_date": SN}), "expected": {"meeting_date_known": False, "meeting_date": None},
     "critical_keys": ["meeting_date_known", "meeting_date"]},
]}]


def demo() -> dict:
    early = [
        ("Assalam o alaikum! Hum ek freelancing marketplace bana rahe hain students ke liye. Backend Express (Node) mein hoga aur database MongoDB.",
         "Walaikum assalam! Express + MongoDB is a solid choice for a marketplace MVP. I'll keep that stack."),
        ("Budget 50k PKR se zyada nahi hona chahiye, hosting aur domain sab mila ke.", "Noted, 50k PKR maximum."),
        ("Aur ek rule: no paid APIs. Sab free tier ya open source hona chahiye.", "Understood, free tiers and open source only."),
        ("UI responsive honi chahiye aur dark theme mein, mobile pe zyada log use karenge.", "Got it: responsive, dark UI, mobile-first."),
    ]
    hist: list[dict] = []
    for u, a in early:
        hist += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
    hist += filler(0, 3)
    hist += [{"role": "user", "content": "Update: sponsor mil gaya hai, budget ab 75k PKR kar do. 50k wali limit khatam."},
             {"role": "assistant", "content": "Okay, the budget is now 75k PKR."}]
    hist += filler(3, 2)
    hist += [{"role": "user", "content": "kal meeting hai mentor ke saath, plan ka draft dikhana hai."},
             {"role": "assistant", "content": "Theek hai, draft tayyar rakhte hain."}]
    hist += filler(5, 1)
    return {"id": "DEMO", "description": "24 frozen synthetic turns + 1 final request = 25-turn project-planning chat. Facts: Express, MongoDB, "
                                         "max 50k PKR later corrected to 75k, no paid APIs, responsive dark UI, ambiguous 'kal meeting'.",
            "history": hist, "suggested_message": "Bhai final architecture aur plan banao, budget yaad rakhna.",
            "suggested_fault_message": "Final plan mein budget aur database kya hoga?"}


if __name__ == "__main__":
    (HERE / "benchmark.json").write_text(json.dumps({"default_cases": DEFAULT_CASES, "heldout_cases": HELDOUT_CASES, "warm_workloads": WARM, "cases": CASES}, ensure_ascii=False, indent=1), encoding="utf-8")
    d = demo()
    (HERE / "demo.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    print("cases:", len(CASES), "demo turns:", len(d["history"]))
