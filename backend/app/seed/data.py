"""Static demo-campus data for the seed script.

Sized so both routine makers have real work to do:
2 departments, 4 batches, 8 sections (40 students each = 320), 28 courses
(9 labs), 14 rooms, 12 teachers, and a few retake students whose courses
cross batches (so the exam clash matrix is not trivial).
"""
from datetime import date, time

SEMESTER = {"name": "Fall 2026", "start_date": date(2026, 9, 1), "end_date": date(2026, 12, 31)}

DEPARTMENTS = [
    {"code": "CSE", "name": "Computer Science and Engineering", "name_bn": "কম্পিউটার সায়েন্স অ্যান্ড ইঞ্জিনিয়ারিং"},
    {"code": "EEE", "name": "Electrical and Electronic Engineering", "name_bn": "ইলেকট্রিক্যাল অ্যান্ড ইলেকট্রনিক ইঞ্জিনিয়ারিং"},
]

# batch code -> (department, intake year)
BATCHES = {
    "CSE-52": ("CSE", 2024),
    "CSE-54": ("CSE", 2025),
    "EEE-30": ("EEE", 2024),
    "EEE-32": ("EEE", 2025),
}
SECTIONS = ["A", "B"]
STUDENTS_PER_SECTION = 40

# Class time slots. Lunch break 13:00-14:00, so slot 4 -> 5 is NOT continuous
# (the solver must not place a lab across it).
TIME_SLOTS = [
    ("Slot 1", time(9, 0), time(9, 50)),
    ("Slot 2", time(10, 0), time(10, 50)),
    ("Slot 3", time(11, 0), time(11, 50)),
    ("Slot 4", time(12, 0), time(12, 50)),
    ("Slot 5", time(14, 0), time(14, 50)),
    ("Slot 6", time(15, 0), time(15, 50)),
]

# code, building, floor, capacity, exam_capacity, type, department (labs only)
ROOMS = [
    ("401", "Academic Building 1", 4, 50, 30, "classroom", None),
    ("402", "Academic Building 1", 4, 50, 30, "classroom", None),
    ("403", "Academic Building 1", 4, 45, 28, "classroom", None),
    ("404", "Academic Building 1", 4, 45, 28, "classroom", None),
    ("405", "Academic Building 1", 4, 60, 36, "classroom", None),
    ("406", "Academic Building 1", 4, 60, 36, "classroom", None),
    ("501", "Academic Building 1", 5, 50, 30, "classroom", None),
    ("502", "Academic Building 1", 5, 50, 30, "classroom", None),
    ("HALL-A", "Academic Building 2", 1, 120, 70, "hall", None),
    ("HALL-B", "Academic Building 2", 1, 120, 70, "hall", None),
    ("CSE-LAB-1", "Academic Building 2", 3, 40, 0, "lab", "CSE"),
    ("CSE-LAB-2", "Academic Building 2", 3, 40, 0, "lab", "CSE"),
    ("EEE-LAB-1", "Academic Building 2", 2, 40, 0, "lab", "EEE"),
    ("EEE-LAB-2", "Academic Building 2", 2, 40, 0, "lab", "EEE"),
]

# email-prefix, name, Bangla name, dept, designation, aliases used in chat
TEACHERS = [
    ("rahim", "Abdur Rahim", "আব্দুর রহিম", "CSE", "Associate Professor", ["Rahim sir", "রহিম স্যার"]),
    ("farhana", "Farhana Akter", "ফারহানা আক্তার", "CSE", "Assistant Professor", ["Farhana mam", "ফারহানা ম্যাম"]),
    ("mahmud", "Mahmudul Hasan", "মাহমুদুল হাসান", "CSE", "Assistant Professor", ["Mahmud sir", "মাহমুদ স্যার"]),
    ("tasnim", "Tasnim Chowdhury", "তাসনিম চৌধুরী", "CSE", "Lecturer", ["Tasnim mam", "তাসনিম ম্যাম"]),
    ("shahid", "Shahidul Islam", "শহিদুল ইসলাম", "CSE", "Professor", ["Shahid sir", "শহিদ স্যার"]),
    ("nafisa", "Nafisa Rahman", "নাফিসা রহমান", "CSE", "Lecturer", ["Nafisa mam", "নাফিসা ম্যাম"]),
    ("kamrul", "Kamrul Hossain", "কামরুল হোসেন", "EEE", "Professor", ["Kamrul sir", "কামরুল স্যার"]),
    ("sabrina", "Sabrina Sultana", "সাবরিনা সুলতানা", "EEE", "Assistant Professor", ["Sabrina mam", "সাবরিনা ম্যাম"]),
    ("jahid", "Jahid Ahmed", "জাহিদ আহমেদ", "EEE", "Associate Professor", ["Jahid sir", "জাহিদ স্যার"]),
    ("rubina", "Rubina Begum", "রুবিনা বেগম", "EEE", "Assistant Professor", ["Rubina mam", "রুবিনা ম্যাম"]),
    ("anwar", "Anwar Hossain", "আনোয়ার হোসেন", "EEE", "Lecturer", ["Anwar sir", "আনোয়ার স্যার"]),
    ("mehedi", "Mehedi Hasan", "মেহেদী হাসান", "EEE", "Lecturer", ["Mehedi sir", "মেহেদী স্যার"]),
]

# batch -> list of (code, title, credit, type, weekly_classes, lab_span, is_core, teacher)
CURRICULUM = {
    "CSE-54": [
        ("CSE-201", "Data Structures", 3.0, "theory", 3, 1, True, "rahim"),
        ("CSE-202", "Data Structures Lab", 1.5, "lab", 1, 2, False, "nafisa"),
        ("CSE-203", "Digital Logic Design", 3.0, "theory", 3, 1, False, "mahmud"),
        ("CSE-204", "Digital Logic Design Lab", 1.5, "lab", 1, 2, False, "mahmud"),
        ("CSE-205", "Object Oriented Programming", 3.0, "theory", 3, 1, True, "tasnim"),
        ("CSE-206", "Object Oriented Programming Lab", 1.5, "lab", 1, 2, False, "tasnim"),
        ("MAT-201", "Linear Algebra and Complex Variables", 3.0, "theory", 3, 1, False, "shahid"),
        ("HUM-201", "Principles of Economics", 2.0, "theory", 2, 1, False, "nafisa"),
    ],
    "CSE-52": [
        ("CSE-301", "Operating Systems", 3.0, "theory", 3, 1, True, "rahim"),
        ("CSE-302", "Operating Systems Lab", 1.5, "lab", 1, 2, False, "rahim"),
        ("CSE-303", "Database Systems", 3.0, "theory", 3, 1, True, "farhana"),
        ("CSE-304", "Database Systems Lab", 1.5, "lab", 1, 2, False, "farhana"),
        ("CSE-305", "Computer Networks", 3.0, "theory", 3, 1, False, "mahmud"),
        ("CSE-307", "Software Engineering", 3.0, "theory", 3, 1, False, "tasnim"),
        ("MAT-301", "Numerical Methods", 3.0, "theory", 3, 1, False, "shahid"),
    ],
    "EEE-32": [
        ("EEE-201", "Electronics I", 3.0, "theory", 3, 1, True, "jahid"),
        ("EEE-202", "Electronics I Lab", 1.5, "lab", 1, 3, False, "mehedi"),
        ("EEE-203", "Signals and Systems", 3.0, "theory", 3, 1, True, "rubina"),
        ("EEE-205", "Electrical Machines I", 3.0, "theory", 3, 1, False, "anwar"),
        ("EEE-206", "Electrical Machines I Lab", 1.5, "lab", 1, 3, False, "anwar"),
        ("MAT-203", "Differential Equations", 3.0, "theory", 3, 1, False, "mehedi"),
    ],
    "EEE-30": [
        ("EEE-301", "Power Systems I", 3.0, "theory", 3, 1, True, "kamrul"),
        ("EEE-302", "Power Systems I Lab", 1.5, "lab", 1, 3, False, "kamrul"),
        ("EEE-303", "Digital Signal Processing", 3.0, "theory", 3, 1, True, "sabrina"),
        ("EEE-304", "Digital Signal Processing Lab", 1.5, "lab", 1, 2, False, "sabrina"),
        ("EEE-305", "Microprocessors and Interfacing", 3.0, "theory", 3, 1, False, "jahid"),
        ("EEE-307", "Control Systems", 3.0, "theory", 3, 1, False, "rubina"),
        ("HUM-301", "Financial and Managerial Accounting", 2.0, "theory", 2, 1, False, "mehedi"),
    ],
}

# Retake students: (batch, roll numbers) -> retake (course, target section of the junior batch)
RETAKES = [
    ("CSE-52", [5, 12, 19, 26, 33, 45, 58, 71], "CSE-201", "CSE-54", "A"),
    ("EEE-30", [3, 17, 44, 62], "EEE-203", "EEE-32", "B"),
]

FIRST_NAMES = [
    "Nusrat", "Tanvir", "Sadia", "Rakib", "Farzana", "Arif", "Mim", "Sakib", "Jannatul", "Imran",
    "Tahmina", "Rifat", "Sumaiya", "Fahim", "Anika", "Shuvo", "Lamia", "Nayeem", "Raisa", "Mehedi",
    "Tasnia", "Sajid", "Afsana", "Riyad", "Nabila", "Tanjim", "Sharmin", "Ashik", "Mithila", "Zubair",
    "Ishrat", "Rafsan", "Samia", "Hasib", "Tamanna", "Junaid", "Nadia", "Shafin", "Maisha", "Rezaul",
]
LAST_NAMES = [
    "Ahmed", "Hossain", "Rahman", "Islam", "Chowdhury", "Akter", "Khan", "Uddin", "Begum", "Sarker",
    "Talukder", "Miah", "Das", "Roy", "Paul", "Siddique", "Karim", "Haque", "Alam", "Barua",
]

# Teacher availability samples: (teacher, weekday, slot sort_orders, status)
# weekday: 0=Mon 1=Tue 2=Wed 3=Thu 4=Fri 5=Sat 6=Sun
AVAILABILITY = [
    ("rahim", [6, 0, 1, 2], [1, 2, 3], "preferred"),
    ("rahim", [3], [5, 6], "unavailable"),
    ("farhana", [0], [1, 2, 3, 4, 5, 6], "unavailable"),
    ("shahid", [5], [1, 2, 3, 4, 5, 6], "unavailable"),
    ("mehedi", [6, 0, 1, 2, 3], [5, 6], "preferred"),
    ("kamrul", [2], [5, 6], "unavailable"),
]

HOLIDAYS = [
    (date(2026, 12, 16), "Victory Day"),
    (date(2026, 12, 25), "Christmas Day"),
]

SYSTEM_SETTINGS = {
    "weekly_off_days": [4],  # Friday (weekday numbers, 0 = Monday)
    "attendance_threshold_percent": 75,
    "exam_default_slots": [{"start": "10:00", "end": "12:00"}, {"start": "14:00", "end": "16:00"}],
    "exam_min_gap_days": 1,
    "exam_max_per_day": 1,
    "chat_rate_limit_per_minute": 20,
    "timezone": "Asia/Dhaka",
}

# Sample approved questions so the question bank and chatbot have content to demo.
# course, exam_type, year, type, chapter, difficulty, marks, body, answer, topics
QUESTIONS = [
    ("CSE-301", "final", 2023, "long", "Deadlock", "medium", 10,
     "Define deadlock. State the four necessary conditions for a deadlock to occur and explain each with an example.",
     "Mutual exclusion, hold and wait, no preemption, circular wait.", ["Deadlock"]),
    ("CSE-301", "final", 2023, "long", "Deadlock", "hard", 10,
     "Apply the Banker's algorithm to the given allocation and maximum matrices and determine whether the system is in a safe state. Show the safe sequence if one exists.",
     None, ["Deadlock", "Banker's Algorithm"]),
    ("CSE-301", "mid", 2024, "short", "Deadlock", "easy", 5,
     "Differentiate between deadlock prevention and deadlock avoidance.", None, ["Deadlock"]),
    ("CSE-301", "final", 2024, "long", "CPU Scheduling", "medium", 10,
     "For the given set of processes, draw Gantt charts for FCFS, SJF and Round Robin (quantum = 4) and compute the average waiting time for each.",
     None, ["CPU Scheduling"]),
    ("CSE-301", "mid", 2023, "mcq", "CPU Scheduling", "easy", 1,
     "Which scheduling algorithm can cause starvation of long processes?",
     "Shortest Job First", ["CPU Scheduling"]),
    ("CSE-301", "final", 2024, "short", "Memory Management", "medium", 5,
     "What is thrashing? How can the working-set model prevent it?", None, ["Memory Management", "Virtual Memory"]),
    ("CSE-303", "final", 2023, "long", "Normalization", "medium", 10,
     "Normalize the given relation up to BCNF. Show each functional dependency you used.", None, ["Normalization"]),
    ("CSE-303", "mid", 2024, "short", "Transactions", "easy", 5,
     "Explain the ACID properties of a database transaction.", None, ["Transactions"]),
]
MCQ_OPTIONS = {
    "Which scheduling algorithm can cause starvation of long processes?":
        ["First Come First Serve", "Round Robin", "Shortest Job First", "None of these"],
}

NOTICES = [
    ("Fall 2026 mid-term exam routine", "The mid-term exam routine for Fall 2026 will be published on the portal. Check your exam room and seat number before the exam day.", "all", None, True),
    ("CSE-52: CT-2 on Operating Systems", "CT-2 for CSE-301 covers Deadlock and Memory Management. Bring your ID card.", "batch", "CSE-52", False),
]
