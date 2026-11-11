"""Answer wording in English, Bangla and Banglish, plus date/time formatting.

Used to build the data blocks (which Claude rewrites into a natural reply) and, when no API key
is set, the reply itself. Bangla replies use Bangla digits for dates and times; course codes and
room numbers stay as printed on the routine.
"""
from __future__ import annotations

from datetime import date, time

from app.ai.chatbot.lang import to_bn_digits
from app.models.enums import ChatLang

WEEKDAY = {
    ChatLang.EN: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    ChatLang.BN: ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"],
    ChatLang.BANGLISH: ["Sombar", "Mongolbar", "Budhbar", "Brihospotibar", "Shukrobar", "Shonibar", "Robibar"],
}
WEEKDAY_FULL_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTH_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_BN = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট", "সেপ্টেম্বর", "অক্টোবর",
            "নভেম্বর", "ডিসেম্বর"]


def fmt_date(d: date, lang: ChatLang, *, weekday: bool = True) -> str:
    if lang == ChatLang.BN:
        s = f"{d.day} {MONTH_BN[d.month - 1]}"
        return to_bn_digits(f"{WEEKDAY[lang][d.weekday()]}, {s}" if weekday else s)
    s = f"{d.day} {MONTH_EN[d.month - 1]}"
    return f"{WEEKDAY[lang][d.weekday()]}{',' if lang == ChatLang.BANGLISH else ''} {s}" if weekday else s


def fmt_time(t: time, lang: ChatLang) -> str:
    s = f"{t:%H:%M}"
    return to_bn_digits(s) if lang == ChatLang.BN else s


def fmt_span(a: time, b: time, lang: ChatLang) -> str:
    return f"{fmt_time(a, lang)}–{fmt_time(b, lang)}"


def num(n: int | float, lang: ChatLang) -> str:
    s = f"{n:g}" if isinstance(n, float) else str(n)
    return to_bn_digits(s) if lang == ChatLang.BN else s


def when(d: date, today: date, lang: ChatLang) -> str:
    """'today (Sat 7 Nov)' / 'আজ (শনিবার, ৭ নভেম্বর)' / 'kal (Robibar, 8 Nov)'."""
    rel = {0: P["today"], 1: P["tomorrow"]}.get((d - today).days)
    label = fmt_date(d, lang)
    if rel is None:
        return P["on_day"][lang].format(day=label)
    return f"{rel[lang]} ({label})"


# key -> {lang: text}. `{...}` placeholders are filled with str.format.
P: dict[str, dict[ChatLang, str]] = {
    "today": {ChatLang.EN: "today", ChatLang.BN: "আজ", ChatLang.BANGLISH: "aj"},
    "tomorrow": {ChatLang.EN: "tomorrow", ChatLang.BN: "আগামীকাল", ChatLang.BANGLISH: "kal"},
    "on_day": {ChatLang.EN: "on {day}", ChatLang.BN: "{day}", ChatLang.BANGLISH: "{day}"},
    "room": {ChatLang.EN: "Room {code}", ChatLang.BN: "কক্ষ {code}", ChatLang.BANGLISH: "Room {code}"},
    "floor": {ChatLang.EN: "floor {n}", ChatLang.BN: "{n} তলা", ChatLang.BANGLISH: "{n} tola"},
    "section": {ChatLang.EN: "Section {label}", ChatLang.BN: "সেকশন {label}", ChatLang.BANGLISH: "Section {label}"},
    "seat": {ChatLang.EN: "Seat {n}", ChatLang.BN: "আসন {n}", ChatLang.BANGLISH: "Seat {n}"},
    "seats": {ChatLang.EN: "{n} seats", ChatLang.BN: "{n} আসন", ChatLang.BANGLISH: "{n} seat"},
    "and_more": {ChatLang.EN: "and {n} more", ChatLang.BN: "আরও {n}টি", ChatLang.BANGLISH: "ar o {n}ta"},
    "cancelled": {ChatLang.EN: "Cancelled", ChatLang.BN: "বাতিল", ChatLang.BANGLISH: "Cancelled"},
    "moved_to": {ChatLang.EN: "moved to {day} {span}", ChatLang.BN: "{day} {span}-এ সরানো হয়েছে",
                 ChatLang.BANGLISH: "{day} {span} e shorano hoyeche"},
    "moved_from": {ChatLang.EN: "make-up class, moved from {day}", ChatLang.BN: "মেকআপ ক্লাস, {day} থেকে সরানো",
                   ChatLang.BANGLISH: "make-up class, {day} theke shorano"},
    "now_running": {ChatLang.EN: "happening now", ChatLang.BN: "এখন চলছে", ChatLang.BANGLISH: "ekhon cholche"},
    # Semester / routine state
    "no_semester": {ChatLang.EN: "No semester is marked as current yet, so there's no schedule to look up.",
                    ChatLang.BN: "এখনো কোনো সেমিস্টার চালু করা হয়নি, তাই দেখার মতো কোনো সময়সূচি নেই।",
                    ChatLang.BANGLISH: "Ekhono kono semester current kora hoyni, tai kono schedule nei."},
    "routine_unpublished": {
        ChatLang.EN: "The class routine for {semester} isn't published yet. You'll get a notification when it is.",
        ChatLang.BN: "{semester}-এর ক্লাস রুটিন এখনো প্রকাশ হয়নি। প্রকাশ হলে আপনাকে নোটিফিকেশন দেওয়া হবে।",
        ChatLang.BANGLISH: "{semester} er class routine ekhono publish hoyni. Publish hole notification paben."},
    "holiday": {ChatLang.EN: "No classes {when}: it's a holiday ({title}).",
                ChatLang.BN: "{when} কোনো ক্লাস নেই: ছুটি ({title})।",
                ChatLang.BANGLISH: "{when} kono class nei: chhuti ({title})."},
    "weekly_off": {ChatLang.EN: "No classes {when}: it's the weekly off day.",
                   ChatLang.BN: "{when} কোনো ক্লাস নেই: সাপ্তাহিক ছুটির দিন।",
                   ChatLang.BANGLISH: "{when} kono class nei: weekly off day."},
    "outside_semester": {ChatLang.EN: "{when} is outside the {semester} semester ({start} to {end}).",
                         ChatLang.BN: "{when} {semester} সেমিস্টারের ({start} থেকে {end}) বাইরে।",
                         ChatLang.BANGLISH: "{when} {semester} semester er ({start} theke {end}) baire."},
    # Classes
    "classes_title": {ChatLang.EN: "Your classes {when}", ChatLang.BN: "{when} আপনার ক্লাস",
                      ChatLang.BANGLISH: "{when} apnar class"},
    "classes_title_course": {ChatLang.EN: "{course} classes {when}", ChatLang.BN: "{when} {course}-এর ক্লাস",
                             ChatLang.BANGLISH: "{when} {course} er class"},
    "no_classes": {ChatLang.EN: "No classes {when}.", ChatLang.BN: "{when} কোনো ক্লাস নেই।",
                   ChatLang.BANGLISH: "{when} kono class nei."},
    "week_title": {ChatLang.EN: "Your weekly routine ({semester})", ChatLang.BN: "আপনার সাপ্তাহিক রুটিন ({semester})",
                   ChatLang.BANGLISH: "Apnar weekly routine ({semester})"},
    "week_title_course": {ChatLang.EN: "{course} weekly classes", ChatLang.BN: "{course}-এর সাপ্তাহিক ক্লাস",
                          ChatLang.BANGLISH: "{course} er weekly class"},
    "no_week_classes": {ChatLang.EN: "No classes found in the published routine.",
                        ChatLang.BN: "প্রকাশিত রুটিনে কোনো ক্লাস পাওয়া যায়নি।",
                        ChatLang.BANGLISH: "Published routine e kono class pawa jayni."},
    "admin_name_course": {
        ChatLang.EN: "Admins don't have a personal routine. Name a course, teacher or room, e.g. \"CSE-301 classes on Monday\".",
        ChatLang.BN: "অ্যাডমিনের ব্যক্তিগত রুটিন নেই। একটি কোর্স, শিক্ষক বা কক্ষের নাম বলুন, যেমন \"CSE-301 সোমবারের ক্লাস\"।",
        ChatLang.BANGLISH: "Admin er personal routine nei. Course, teacher ba room er nam bolen, jemon \"CSE-301 Sombar er class\"."},
    "next_title": {ChatLang.EN: "Your next class", ChatLang.BN: "আপনার পরের ক্লাস", ChatLang.BANGLISH: "Apnar porer class"},
    "no_next": {ChatLang.EN: "No more classes in the next two weeks.",
                ChatLang.BN: "আগামী দুই সপ্তাহে আর কোনো ক্লাস নেই।",
                ChatLang.BANGLISH: "Samner dui soptahe ar kono class nei."},
    # Exams
    "exams_title": {ChatLang.EN: "Your upcoming exams", ChatLang.BN: "আপনার আসন্ন পরীক্ষা",
                    ChatLang.BANGLISH: "Apnar upcoming exam"},
    "exams_title_day": {ChatLang.EN: "Exams {when}", ChatLang.BN: "{when} পরীক্ষা", ChatLang.BANGLISH: "{when} exam"},
    "exams_title_course": {ChatLang.EN: "{course} exam", ChatLang.BN: "{course}-এর পরীক্ষা",
                           ChatLang.BANGLISH: "{course} er exam"},
    "teacher_exams_title": {ChatLang.EN: "Exams of the courses you teach", ChatLang.BN: "আপনার কোর্সগুলোর পরীক্ষা",
                            ChatLang.BANGLISH: "Apnar course gulor exam"},
    "schedules_title": {ChatLang.EN: "Published exam routines", ChatLang.BN: "প্রকাশিত পরীক্ষার রুটিন",
                        ChatLang.BANGLISH: "Published exam routine"},
    "schedule_line": {ChatLang.EN: "{title}: {start} to {end}, {n} exams",
                      ChatLang.BN: "{title}: {start} থেকে {end}, {n}টি পরীক্ষা",
                      ChatLang.BANGLISH: "{title}: {start} theke {end}, {n}ta exam"},
    "no_exams": {ChatLang.EN: "No upcoming exams in a published exam routine.",
                 ChatLang.BN: "প্রকাশিত পরীক্ষার রুটিনে কোনো আসন্ন পরীক্ষা নেই।",
                 ChatLang.BANGLISH: "Published exam routine e kono upcoming exam nei."},
    "no_exam_routine": {ChatLang.EN: "No exam routine is published for this semester yet.",
                        ChatLang.BN: "এই সেমিস্টারের পরীক্ষার রুটিন এখনো প্রকাশ হয়নি।",
                        ChatLang.BANGLISH: "Ei semester er exam routine ekhono publish hoyni."},
    "exams_done": {ChatLang.EN: "All your exams in the published routine are over.",
                   ChatLang.BN: "প্রকাশিত রুটিনের আপনার সব পরীক্ষা শেষ।",
                   ChatLang.BANGLISH: "Published routine er apnar sob exam shesh."},
    "seat_title": {ChatLang.EN: "Your exam seat", ChatLang.BN: "আপনার পরীক্ষার আসন", ChatLang.BANGLISH: "Apnar exam seat"},
    "seat_more": {ChatLang.EN: "You have {n} more upcoming exam(s); ask about a course or a day for its seat.",
                  ChatLang.BN: "আপনার আরও {n}টি পরীক্ষা আছে; আসন জানতে কোর্স বা দিনের নাম বলুন।",
                  ChatLang.BANGLISH: "Apnar ar o {n}ta exam ache; seat jante course ba din er nam bolen."},
    "admit_card": {ChatLang.EN: "Admit card {serial}: download it from Exams & seat.",
                   ChatLang.BN: "প্রবেশপত্র {serial}: \"Exams & seat\" পেজ থেকে ডাউনলোড করুন।",
                   ChatLang.BANGLISH: "Admit card {serial}: \"Exams & seat\" page theke download korun."},
    "seat_students_only": {
        ChatLang.EN: "Seat numbers belong to students. Admins can see every room's seat plan on Seat plan & duty.",
        ChatLang.BN: "আসন নম্বর শিক্ষার্থীদের জন্য। অ্যাডমিন \"Seat plan & duty\" পেজে সব কক্ষের আসন বিন্যাস দেখতে পারেন।",
        ChatLang.BANGLISH: "Seat number student der jonno. Admin \"Seat plan & duty\" page e sob room er seat plan dekhte paren."},
    "seat_teacher": {
        ChatLang.EN: "Seat numbers belong to students. Ask about your invigilation duties instead, e.g. \"my duties this week\".",
        ChatLang.BN: "আসন নম্বর শিক্ষার্থীদের জন্য। আপনার পরিদর্শন ডিউটি জানতে জিজ্ঞেস করুন, যেমন \"এই সপ্তাহে আমার ডিউটি\"।",
        ChatLang.BANGLISH: "Seat number student der jonno. Apnar invigilation duty jante bolen, jemon \"ei soptahe amar duty\"."},
    # Duties
    "duties_title": {ChatLang.EN: "Your invigilation duties", ChatLang.BN: "আপনার পরিদর্শন ডিউটি",
                     ChatLang.BANGLISH: "Apnar invigilation duty"},
    "duties_title_of": {ChatLang.EN: "Invigilation duties of {name}", ChatLang.BN: "{name}-এর পরিদর্শন ডিউটি",
                        ChatLang.BANGLISH: "{name} er invigilation duty"},
    "no_duties": {ChatLang.EN: "No upcoming invigilation duties in a published exam routine.",
                  ChatLang.BN: "প্রকাশিত পরীক্ষার রুটিনে কোনো আসন্ন পরিদর্শন ডিউটি নেই।",
                  ChatLang.BANGLISH: "Published exam routine e kono upcoming invigilation duty nei."},
    "chief": {ChatLang.EN: "Chief invigilator", ChatLang.BN: "প্রধান পরিদর্শক", ChatLang.BANGLISH: "Chief invigilator"},
    "assistant": {ChatLang.EN: "Assistant invigilator", ChatLang.BN: "সহকারী পরিদর্শক",
                  ChatLang.BANGLISH: "Assistant invigilator"},
    "with_people": {ChatLang.EN: "with {names}", ChatLang.BN: "সাথে {names}", ChatLang.BANGLISH: "sathe {names}"},
    "duties_teachers_only": {
        ChatLang.EN: "Invigilation duties are for teachers. Ask about your exams or your seat instead.",
        ChatLang.BN: "পরিদর্শন ডিউটি শিক্ষকদের জন্য। আপনার পরীক্ষা বা আসন সম্পর্কে জিজ্ঞেস করুন।",
        ChatLang.BANGLISH: "Invigilation duty teacher der jonno. Apnar exam ba seat niye jiggesh korun."},
    "duties_admin": {
        ChatLang.EN: "Name a teacher to see their duties, e.g. \"Rahim sir's duties\", or open Seat plan & duty.",
        ChatLang.BN: "কোনো শিক্ষকের ডিউটি দেখতে তাঁর নাম বলুন, যেমন \"রহিম স্যারের ডিউটি\", অথবা \"Seat plan & duty\" পেজ খুলুন।",
        ChatLang.BANGLISH: "Kono teacher er duty dekhte nam bolen, jemon \"Rahim sir er duty\", ba \"Seat plan & duty\" page khulun."},
    # Rooms
    "free_title": {ChatLang.EN: "Free rooms {when}, {span}", ChatLang.BN: "{when} {span} খালি কক্ষ",
                   ChatLang.BANGLISH: "{when} {span} khali room"},
    "free_day_title": {ChatLang.EN: "Free rooms {when}, by time slot", ChatLang.BN: "{when} স্লট অনুযায়ী খালি কক্ষ",
                       ChatLang.BANGLISH: "{when} slot onujayi khali room"},
    "no_free": {ChatLang.EN: "Every room is in use then.", ChatLang.BN: "ওই সময়ে সব কক্ষ ব্যবহৃত।",
                ChatLang.BANGLISH: "Oi shomoy sob room busy."},
    "none": {ChatLang.EN: "none", ChatLang.BN: "নেই", ChatLang.BANGLISH: "nei"},
    "room_free": {ChatLang.EN: "{room} is free {when}, {span}.", ChatLang.BN: "{when} {span} {room} খালি।",
                  ChatLang.BANGLISH: "{when} {span} {room} khali."},
    "room_busy": {ChatLang.EN: "{room} is in use {when}, {span}: {what}.", ChatLang.BN: "{when} {span} {room} ব্যবহৃত: {what}।",
                  ChatLang.BANGLISH: "{when} {span} {room} busy: {what}."},
    "room_day_title": {ChatLang.EN: "{room} {when}", ChatLang.BN: "{when} {room}", ChatLang.BANGLISH: "{when} {room}"},
    "free": {ChatLang.EN: "free", ChatLang.BN: "খালি", ChatLang.BANGLISH: "khali"},
    "exam_in_room": {ChatLang.EN: "exam ({courses})", ChatLang.BN: "পরীক্ষা ({courses})", ChatLang.BANGLISH: "exam ({courses})"},
    "no_slot_at": {ChatLang.EN: "No class slot runs at {time}; classes are {first}–{last}. Rooms are free then unless an exam is on.",
                   ChatLang.BN: "{time}-এ কোনো ক্লাস স্লট নেই; ক্লাস চলে {first}–{last}। পরীক্ষা না থাকলে তখন কক্ষগুলো খালি।",
                   ChatLang.BANGLISH: "{time} e kono class slot nei; class hoy {first}–{last}. Exam na thakle tokhon room khali."},
    "campus_closed": {ChatLang.EN: "{when} is a day off ({why}), so no classes are scheduled.",
                      ChatLang.BN: "{when} ছুটির দিন ({why}), তাই কোনো ক্লাস নেই।",
                      ChatLang.BANGLISH: "{when} chhutir din ({why}), tai kono class nei."},
    "weekly_off_word": {ChatLang.EN: "weekly off day", ChatLang.BN: "সাপ্তাহিক ছুটি", ChatLang.BANGLISH: "weekly off"},
    "rooms_no_routine": {ChatLang.EN: "The class routine isn't published, so room bookings aren't known yet.",
                         ChatLang.BN: "ক্লাস রুটিন প্রকাশ হয়নি, তাই কক্ষ বুকিং এখনো জানা নেই।",
                         ChatLang.BANGLISH: "Class routine publish hoyni, tai room booking ekhono jana nei."},
    # Teachers / courses
    "teacher_title": {ChatLang.EN: "Who teaches {course}", ChatLang.BN: "{course} কে পড়ান",
                      ChatLang.BANGLISH: "{course} ke poran"},
    "teacher_profile_title": {ChatLang.EN: "{name}", ChatLang.BN: "{name}", ChatLang.BANGLISH: "{name}"},
    "teaches": {ChatLang.EN: "Teaches this semester: {courses}", ChatLang.BN: "এই সেমিস্টারে পড়াচ্ছেন: {courses}",
                ChatLang.BANGLISH: "Ei semester e poracchen: {courses}"},
    "your_section": {ChatLang.EN: "your section", ChatLang.BN: "আপনার সেকশন", ChatLang.BANGLISH: "apnar section"},
    "no_offering": {ChatLang.EN: "{course} isn't offered this semester.", ChatLang.BN: "{course} এই সেমিস্টারে চালু নেই।",
                    ChatLang.BANGLISH: "{course} ei semester e offer kora hoyni."},
    "not_assigned": {ChatLang.EN: "teacher not assigned yet", ChatLang.BN: "শিক্ষক এখনো ঠিক হয়নি",
                     ChatLang.BANGLISH: "teacher ekhono thik hoyni"},
    "which_course": {ChatLang.EN: "Which course? For example: \"Who teaches CSE-301?\"",
                     ChatLang.BN: "কোন কোর্স? যেমন: \"CSE-301 কে পড়ান?\"",
                     ChatLang.BANGLISH: "Kon course? Jemon: \"CSE-301 ke poran?\""},
    "unknown_course": {ChatLang.EN: "I couldn't find that course. Use its code, e.g. CSE-301.",
                       ChatLang.BN: "কোর্সটি খুঁজে পাইনি। কোর্স কোড লিখুন, যেমন CSE-301।",
                       ChatLang.BANGLISH: "Course ta khuje paini. Course code likhen, jemon CSE-301."},
    # Notices, quiz, knowledge
    "notices_title": {ChatLang.EN: "Latest notices", ChatLang.BN: "সাম্প্রতিক নোটিশ", ChatLang.BANGLISH: "Latest notice"},
    "no_notices": {ChatLang.EN: "No current notices for you.", ChatLang.BN: "আপনার জন্য এখন কোনো নোটিশ নেই।",
                   ChatLang.BANGLISH: "Apnar jonno ekhon kono notice nei."},
    "att_title": {ChatLang.EN: "Your attendance (minimum {min}%)", ChatLang.BN: "আপনার উপস্থিতি (ন্যূনতম {min}%)",
                  ChatLang.BANGLISH: "Apnar attendance (minimum {min}%)"},
    "att_line": {ChatLang.EN: "{course} {title}: {pct}% ({att} of {held} classes)",
                 ChatLang.BN: "{course} {title}: {pct}% ({held}টি ক্লাসের মধ্যে {att}টি)",
                 ChatLang.BANGLISH: "{course} {title}: {pct}% ({held} ta class er moddhe {att} ta)"},
    "att_can_miss": {ChatLang.EN: "you can miss {n} more", ChatLang.BN: "আর {n}টি ক্লাস মিস করা যাবে",
                     ChatLang.BANGLISH: "ar {n} ta class miss kora jabe"},
    "att_no_more": {ChatLang.EN: "attend every remaining class", ChatLang.BN: "বাকি সব ক্লাসে উপস্থিত থাকতে হবে",
                    ChatLang.BANGLISH: "baki shob class e thakte hobe"},
    "att_cannot": {ChatLang.EN: "below the minimum, and it can't reach {min}% this semester: talk to your teacher",
                   ChatLang.BN: "ন্যূনতমের নিচে, এই সেমিস্টারে {min}% আর হবে না: শিক্ষকের সাথে কথা বলুন",
                   ChatLang.BANGLISH: "minimum er niche, ei semester e {min}% ar hobe na: teacher er sathe kotha bolun"},
    "att_low": {ChatLang.EN: "below the minimum", ChatLang.BN: "ন্যূনতমের নিচে", ChatLang.BANGLISH: "minimum er niche"},
    "att_unmarked": {ChatLang.EN: "{course} {title}: no classes marked yet",
                     ChatLang.BN: "{course} {title}: এখনো কোনো ক্লাসের হাজিরা নেওয়া হয়নি",
                     ChatLang.BANGLISH: "{course} {title}: ekhono kono class er attendance neya hoyni"},
    "att_none": {ChatLang.EN: "You aren't enrolled in any course this semester.",
                 ChatLang.BN: "এই সেমিস্টারে আপনি কোনো কোর্সে নিবন্ধিত নন।",
                 ChatLang.BANGLISH: "Ei semester e apni kono course e enrolled nei."},
    "att_teacher_title": {ChatLang.EN: "Attendance in your sections (minimum {min}%)",
                          ChatLang.BN: "আপনার সেকশনগুলোর উপস্থিতি (ন্যূনতম {min}%)",
                          ChatLang.BANGLISH: "Apnar section gulor attendance (minimum {min}%)"},
    "att_teacher_line": {ChatLang.EN: "{course} · {section}: average {pct}% over {n} classes, {risk} below the minimum",
                         ChatLang.BN: "{course} · {section}: {n}টি ক্লাসে গড় {pct}%, ন্যূনতমের নিচে {risk} জন",
                         ChatLang.BANGLISH: "{course} · {section}: {n} ta class e average {pct}%, minimum er niche {risk} jon"},
    "att_teacher_none": {ChatLang.EN: "{course} · {section}: no attendance taken yet",
                         ChatLang.BN: "{course} · {section}: এখনো হাজিরা নেওয়া হয়নি",
                         ChatLang.BANGLISH: "{course} · {section}: ekhono attendance neya hoyni"},
    "att_admin": {ChatLang.EN: "Attendance by course section is on the Reports page.",
                  ChatLang.BN: "কোর্স সেকশন অনুযায়ী উপস্থিতি রিপোর্টস পেজে আছে।",
                  ChatLang.BANGLISH: "Course section onujayi attendance Reports page e ache."},
    "weak_title": {ChatLang.EN: "Topics to practise", ChatLang.BN: "যেসব টপিকে আরও অনুশীলন দরকার",
                   ChatLang.BANGLISH: "Je topic gula aro practice dorkar"},
    "weak_line": {ChatLang.EN: "{course} · {topic}: {correct}/{answered} correct ({pct}%)",
                  ChatLang.BN: "{course} · {topic}: {answered}টির মধ্যে {correct}টি সঠিক ({pct}%)",
                  ChatLang.BANGLISH: "{course} · {topic}: {answered} tar moddhe {correct}ta thik ({pct}%)"},
    "no_weak": {ChatLang.EN: "No weak topics yet. Take a few practice quizzes and I'll track them.",
                ChatLang.BN: "এখনো কোনো দুর্বল টপিক নেই। কয়েকটি প্র্যাকটিস কুইজ দিন, আমি হিসাব রাখব।",
                ChatLang.BANGLISH: "Ekhono kono weak topic nei. Koyekta practice quiz din, ami track korbo."},
    "weak_students_only": {ChatLang.EN: "Weak topics come from students' practice quizzes.",
                           ChatLang.BN: "দুর্বল টপিক শিক্ষার্থীদের প্র্যাকটিস কুইজ থেকে আসে।",
                           ChatLang.BANGLISH: "Weak topic student der practice quiz theke ashe."},
    "kb_title": {ChatLang.EN: "From the university's documents", ChatLang.BN: "বিশ্ববিদ্যালয়ের নথি থেকে",
                 ChatLang.BANGLISH: "University r document theke"},
    "kb_none": {
        ChatLang.EN: "I couldn't find that in the university's documents. Please ask the academic office or your course teacher.",
        ChatLang.BN: "বিশ্ববিদ্যালয়ের নথিতে এটি খুঁজে পাইনি। অনুগ্রহ করে একাডেমিক অফিস বা কোর্স শিক্ষকের সাথে যোগাযোগ করুন।",
        ChatLang.BANGLISH: "University r document e eta khuje paini. Academic office ba course teacher er sathe jogajog korun."},
    "kb_more": {ChatLang.EN: "More in: {titles}", ChatLang.BN: "আরও আছে: {titles}", ChatLang.BANGLISH: "Aro ache: {titles}"},
    "ai_failed": {ChatLang.EN: "(The AI writer is unavailable right now, so here is the data directly.)",
                  ChatLang.BN: "(এই মুহূর্তে AI উত্তর লিখতে পারছে না, তাই সরাসরি তথ্য দেখানো হলো।)",
                  ChatLang.BANGLISH: "(Ekhon AI answer likhte parche na, tai sorasori data dekhano holo.)"},
}


def t(key: str, lang: ChatLang, **kw) -> str:
    return P[key][lang].format(**kw)


# --- Social replies ----------------------------------------------------------------------------------------------

EXAMPLES = {
    "student": {
        ChatLang.EN: ["What classes do I have tomorrow?", "When is my CSE-301 exam?", "Where is my exam seat?",
                      "Who teaches Database Systems?", "What is the attendance rule?"],
        ChatLang.BN: ["আগামীকাল আমার কী ক্লাস আছে?", "আমার পরের পরীক্ষা কবে?", "আমার পরীক্ষার সিট কোথায়?",
                      "ডেটাবেস সিস্টেমস কে পড়ান?", "উপস্থিতির নিয়ম কী?"],
        ChatLang.BANGLISH: ["kalke amar ki class ache?", "CSE-301 exam kobe?", "amar exam seat kothay?",
                            "amar attendance koto?", "attendance er niyom ki?"],
    },
    "teacher": {
        ChatLang.EN: ["What are my classes today?", "Do I have invigilation duty tomorrow?", "Which rooms are free at 2 pm?",
                      "When is the CSE-301 exam?", "Latest notices"],
        ChatLang.BN: ["আজ আমার কী ক্লাস?", "আগামীকাল আমার কোনো ডিউটি আছে?", "দুপুর ২টায় কোন কক্ষ খালি?",
                      "CSE-301 পরীক্ষা কবে?", "সাম্প্রতিক নোটিশ"],
        ChatLang.BANGLISH: ["ajke amar class koyta?", "amar duty kobe?", "ekhon kon room khali?",
                            "Room 401 bikal 3tay khali?", "notice ki ache?"],
    },
    "admin": {
        ChatLang.EN: ["Which rooms are free now?", "Is HALL-A free on Thursday at 11?", "Who teaches CSE-303?",
                      "Rahim sir's invigilation duties", "Published exam routines"],
        ChatLang.BN: ["এখন কোন কক্ষ খালি?", "বৃহস্পতিবার ১১টায় HALL-A খালি?", "CSE-303 কে পড়ান?",
                      "রহিম স্যারের ডিউটি", "প্রকাশিত পরীক্ষার রুটিন"],
        ChatLang.BANGLISH: ["ekhon kon room khali?", "HALL-A brihospotibar 11tay khali?", "CSE-303 ke poran?",
                            "Rahim sir er duty kobe?", "exam routine ki publish hoise?"],
    },
}

GREETING = {
    ChatLang.EN: "Hello {name}! I'm the SIU Assistant. Ask me about your {things} in English, Bangla or Banglish.",
    ChatLang.BN: "হ্যালো {name}! আমি SIU অ্যাসিস্ট্যান্ট। আপনার {things} নিয়ে বাংলা, ইংরেজি বা বাংলিশে প্রশ্ন করুন।",
    ChatLang.BANGLISH: "Hello {name}! Ami SIU Assistant. Apnar {things} niye Bangla, English ba Banglish e jiggesh korun.",
}
THINGS = {
    "student": {ChatLang.EN: "classes, exams, seat, teachers and university rules",
                ChatLang.BN: "ক্লাস, পরীক্ষা, আসন, শিক্ষক ও বিশ্ববিদ্যালয়ের নিয়ম",
                ChatLang.BANGLISH: "class, exam, seat, teacher ar university r niyom"},
    "teacher": {ChatLang.EN: "classes, invigilation duties, free rooms, exams and notices",
                ChatLang.BN: "ক্লাস, পরিদর্শন ডিউটি, খালি কক্ষ, পরীক্ষা ও নোটিশ",
                ChatLang.BANGLISH: "class, invigilation duty, khali room, exam ar notice"},
    "admin": {ChatLang.EN: "free rooms, courses, teachers, exam routines and university rules",
              ChatLang.BN: "খালি কক্ষ, কোর্স, শিক্ষক, পরীক্ষার রুটিন ও বিশ্ববিদ্যালয়ের নিয়ম",
              ChatLang.BANGLISH: "khali room, course, teacher, exam routine ar university r niyom"},
}
THANKS = {
    ChatLang.EN: "You're welcome! Ask me anything else about your semester.",
    ChatLang.BN: "আপনাকেও ধন্যবাদ! সেমিস্টার নিয়ে আর কিছু জানতে চাইলে জিজ্ঞেস করুন।",
    ChatLang.BANGLISH: "Welcome! Semester niye ar kichu jante chaile jiggesh korun.",
}
HELP_INTRO = {
    ChatLang.EN: "I answer from the university's live data and documents. Try:",
    ChatLang.BN: "আমি বিশ্ববিদ্যালয়ের সর্বশেষ তথ্য ও নথি থেকে উত্তর দিই। যেমন জিজ্ঞেস করুন:",
    ChatLang.BANGLISH: "Ami university r live data ar document theke answer dei. Jemon jiggesh korun:",
}


def greeting(name: str, role: str, lang: ChatLang) -> str:
    return GREETING[lang].format(name=name, things=THINGS[role][lang])


def help_text(role: str, lang: ChatLang) -> str:
    return HELP_INTRO[lang] + "\n" + "\n".join(f"- {q}" for q in EXAMPLES[role][lang])
