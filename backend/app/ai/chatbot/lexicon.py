"""Word lists for the chatbot in English, Bangla and Banglish (Bangla typed in Latin letters).

A pattern ending in "*" matches any word that starts with it, which absorbs Bangla and Banglish
suffixes (পরীক্ষার, পরীক্ষাগুলো, porikkhar, roome). Patterns with a space are phrases. Everything
is matched after `normalise()` in lang.py (lower case, NFC, Bangla digits -> ASCII).
"""

CONCEPTS: dict[str, list[str]] = {
    "GREET": ["hi", "hello", "hey", "hii", "salam", "salaam", "assalamualaikum", "assalamu*", "asalamu*",
              "good morning", "good afternoon", "good evening", "kemon acho", "kemon achen", "kmn acho",
              "হ্যালো", "হাই", "সালাম", "আসসালামু*", "আস্সালামু*", "নমস্কার", "শুভ সকাল", "কেমন আছ*"],
    "THANKS": ["thanks", "thank", "thx", "tnx", "dhonnobad", "dhonyobad", "dhanyabad", "donnobad", "shukria",
               "ধন্যবাদ", "শুকরিয়া"],
    "HELP": ["help", "what can you do", "what do you do", "how to use", "sahajjo", "shahajjo", "ki korte paro",
             "ki korte paren", "ki ki paro", "সাহায্য*", "কী করতে পার*", "কি করতে পার*"],
    "CLASS": ["class", "classes", "lecture*", "klass", "clas", "ক্লাস*", "লেকচার*"],
    "ROUTINE": ["routine*", "schedule*", "timetable*", "time table", "রুটিন*", "সময়সূচ*", "shomoysuchi"],
    "NEXT": ["next", "upcoming", "porer", "poroborti", "erpor", "er por", "পরের", "পরবর্তী", "এরপর*", "এর পর*"],
    "EXAM": ["exam*", "midterm*", "mid", "final", "finals", "ct", "class test", "পরীক্ষ*", "porikkh*", "porikh*",
             "poriksh*", "porikha", "পরিক্ষ*", "এক্সাম*", "মিড", "ফাইনাল"],
    "SEAT": ["seat*", "sitting", "seat plan", "sit plan", "আসন*", "সিট*", "সীট*", "বসব*", "bosbo", "boshbo"],
    "ADMIT": ["admit", "admit card", "প্রবেশপত্র*", "এডমিট*", "অ্যাডমিট*"],
    "ROOM": ["room*", "classroom*", "hall*", "venue", "rum", "রুম*", "কক্ষ*", "ক্লাসরুম*"],  # not হল/হলে: "if"/"was"
    "FREE": ["free", "empty", "vacant", "unused", "unoccupied", "khali", "khaali", "faka", "fhaka", "fanka",
             "খালি*", "ফাঁকা*", "ফাকা*"],
    "DUTY": ["duty", "duties", "dutys", "invigilat*", "guard", "proctor*", "ডিউটি*", "পরিদর্শ*", "গার্ড*"],
    "TEACHER": ["teacher*", "faculty", "instructor*", "lecturer", "professor", "who teaches", "who takes",
                "who is taking", "course teacher", "shikkhok*", "sikkhok*", "poray", "porai", "poran", "nen ke",
                "শিক্ষক*", "পড়ায়*", "পড়ান*", "পড়াবে*", "টিচার*"],
    # Honorifics name a teacher ("Rahim sir") without asking who teaches.
    "HONORIFIC": ["sir", "madam", "mam", "maam", "স্যার*", "ম্যাম*", "ম্যাডাম*"],
    "CONTACT": ["email", "e-mail", "mail", "contact", "phone", "jogajog*", "যোগাযোগ*", "ইমেইল*", "ইমেল*", "ফোন*"],
    "WHO": ["who", "whom", "ke", "kara", "কে", "কারা"],
    "NOTICE": ["notice*", "announcement*", "news", "notish*", "নোটিশ*", "বিজ্ঞপ্তি*", "ঘোষণা*"],
    "ATTENDANCE": ["attendance", "attendence", "atendance", "presence", "uposthiti", "upostiti", "uposthit",
                   "upasthiti", "hajira", "hajiri", "উপস্থিতি*", "হাজিরা*", "হাজিরি*", "অ্যাটেনডেন্স*", "এটেনডেন্স*"],
    # "How much / mine": with ATTENDANCE it asks for the user's own numbers, not the rule.
    "STAT": ["my", "amar", "আমার", "koto", "কত", "how much", "how many", "percentage", "percent", "parcent",
             "persent", "পার্সেন্ট*", "শতাংশ*", "status", "situation", "obostha", "অবস্থা*"],
    "WEAK": ["weak*", "improve*", "struggl*", "durbol*", "kharap", "দুর্বল*", "খারাপ*"],
    "TOPIC": ["topic*", "chapter*", "টপিক*", "অধ্যায়*", "বিষয়*"],
    "WHEN": ["when", "what time", "which day", "what date", "kobe", "kokhon", "koyta baje", "koytay", "kon din",
             "kon tarikh", "কবে", "কখন", "কয়টায়", "কোন দিন", "কত তারিখ*"],
    "WHERE": ["where", "which room", "kothay", "kothai", "kothae", "koi", "kon room", "কোথায়*", "কই", "কোন রুম*",
              "কোন কক্ষ*"],
    "COUNT": ["how many", "koyta", "koiti", "কয়টা", "কয়টি", "কতগুলো"],
    "ALL": ["all", "every", "sob", "shob", "সব*", "সকল"],
    "LAB": ["lab", "labs", "laboratory", "ল্যাব*"],
    # Rules, fees and procedures: answered from the knowledge base, not from schedules.
    "POLICY": ["rule*", "policy", "policies", "regulation*", "fee", "fees", "fine", "penalty", "miss", "missed",
               "absent", "apply", "application", "procedure", "process", "requirement*", "eligib*", "allowed",
               "retake", "improvement", "grade*", "grading", "gpa", "cgpa", "transcript*", "certificate*",
               "scholarship*", "waiver", "admission", "library", "hostel", "transport", "bus", "payment", "pay",
               "sick", "ill", "illness", "medical", "emergency", "osustho", "osusto", "অসুস্থ*", "অসুখ*",
               "deadline", "registration", "register", "drop", "withdraw", "how to", "how do i", "how can i",
               "what happens", "niyom", "niom", "fi", "jorimana", "abedon", "kivabe", "kibhabe", "kemne",
               "miss korle", "na gele", "নিয়ম*", "ফি", "ফিস", "জরিমানা*", "আবেদন*", "কিভাবে", "কীভাবে", "বৃত্তি*",
               "ছাড়*", "গ্রেড*", "সনদ*", "ভর্তি*", "রেজিস্ট্রেশন*", "নিবন্ধন*", "অনুপস্থিত*",
               "লাইব্রেরি*", "হোস্টেল*", "বাস"],
}

# Date and time words. Values: day offset from today, or a marker.
DAY_WORDS: dict[str, int] = {}
for _w in ["today", "tonight", "aj", "aaj", "ajke", "aajke", "ajk", "আজ*"]:
    DAY_WORDS[_w] = 0
for _w in ["tomorrow", "tmrw", "tmr", "tomorow", "kal", "kalke", "kalk", "agamikal", "agamikal*", "আগামীকাল*",
           "কাল", "কালকে", "কালকের", "কাইলকা"]:
    DAY_WORDS[_w] = 1
for _w in ["day after tomorrow", "porshu", "poshu", "porsu", "পরশু*"]:
    DAY_WORDS[_w] = 2

NOW_WORDS = ["now", "right now", "currently", "at the moment", "this moment", "ekhon", "akhon", "ekhn", "এখন*",
             "এই মুহূর্তে"]
WEEK_WORDS = ["this week", "week", "weekly", "whole week", "full routine", "soptah", "shoptah", "ei soptah",
              "সপ্তাহ*", "পুরো রুটিন"]

# Python weekday numbers: 0 = Monday ... 6 = Sunday.
WEEKDAYS: dict[int, list[str]] = {
    0: ["monday", "sombar", "shombar", "somvar", "সোমবার*"],
    1: ["tuesday", "mongolbar", "mongalbar", "mangalbar", "মঙ্গলবার*"],
    2: ["wednesday", "budhbar", "budbar", "budhvar", "বুধবার*"],
    3: ["thursday", "brihospotibar", "brihaspatibar", "bishudbar", "bisudbar", "বৃহস্পতিবার*", "বিষ্যুদবার*"],
    4: ["friday", "shukrobar", "sukrobar", "shukkurbar", "শুক্রবার*"],
    5: ["saturday", "shonibar", "sonibar", "shanibar", "শনিবার*"],
    6: ["sunday", "robibar", "rabibar", "roibar", "রবিবার*"],
}

MONTHS: dict[int, list[str]] = {
    1: ["jan", "january", "জানুয়ারি*"], 2: ["feb", "february", "ফেব্রুয়ারি*"], 3: ["mar", "march", "মার্চ"],
    4: ["apr", "april", "এপ্রিল"], 5: ["may", "মে"], 6: ["jun", "june", "জুন"], 7: ["jul", "july", "জুলাই"],
    8: ["aug", "august", "আগস্ট", "অগাস্ট"], 9: ["sep", "sept", "september", "সেপ্টেম্বর*"],
    10: ["oct", "october", "অক্টোবর*"], 11: ["nov", "november", "নভেম্বর*"], 12: ["dec", "december", "ডিসেম্বর*"],
}

# Parts of the day that turn "2" into 14:00.
PM_WORDS = ["pm", "afternoon", "evening", "noon", "dupur", "bikal", "bikel", "bikale", "sondha", "দুপুর*", "বিকাল*",
            "বিকেল*", "সন্ধ্যা*"]
AM_WORDS = ["am", "morning", "sokal", "shokal", "sokale", "সকাল*"]

# Words that mark Latin-script text as Banglish rather than English.
BANGLISH_WORDS = {
    "ami", "amar", "amake", "amr", "amra", "amader", "tumi", "tomar", "apni", "apnar", "apnake", "tui", "tor",
    "ki", "kii", "keno", "kivabe", "kemne", "kobe", "kokhon", "kothay", "kothai", "kothae", "koi", "kon",
    "konta", "kontay", "konti", "koyta", "koytay", "koiti", "ache", "achhe", "ase", "asey", "nai", "nei", "na",
    "hobe", "hbe", "hoibo", "hoy", "hocche", "hochhe", "korbo", "korte", "korben", "koro", "koren", "jabe",
    "jabo", "dekhao", "dekhaw", "bolo", "bolen", "bolben", "janao", "janan", "lagbe", "chai", "dao", "den",
    "ajke", "aj", "aaj", "kal", "kalke", "porshu", "ekhon", "akhon", "porer", "erpor", "khali", "faka",
    "porikkha", "porikkhar", "porikha", "porikhar", "sob", "shob", "ar", "o", "er", "te", "e", "ta", "ti",
    "gula", "gulo", "guli", "sir", "mam", "valo", "bhalo", "kemon", "acho", "achen", "dhonnobad", "shukria",
    "sombar", "mongolbar", "budhbar", "brihospotibar", "shukrobar", "shonibar", "sonibar", "robibar",
    "baje", "tay", "dupur", "bikal", "sokal", "sondha", "ke", "kara", "poray", "porai", "jonno", "theke",
    "porjonto", "hoise", "hoyeche", "dorkar", "bujhi", "bujhlam", "thik", "accha", "acha", "naki",
}
# Short, ambiguous Banglish words that only count when other Banglish words are present.
BANGLISH_WEAK = {"o", "e", "ta", "ti", "te", "er", "ar", "na", "ke", "sir", "mam", "aj", "kal", "den", "dao"}
