"""Demo knowledge-base documents for the chatbot.

These are sample policies written for the demo campus, NOT official Sylhet International
University documents. Replace them with the real handbook, exam rules and notices from
Admin -> Knowledge base before using the assistant with students. Amounts that only the
university can state (fees) are deliberately left out: the assistant should send people to
the right office instead of guessing.
"""

DEMO_SOURCE = "Demo content: replace with the official SIU document"

# title, category, body
DOCUMENTS = [
    ("Attendance policy", "attendance", """Attendance policy

Minimum attendance
Students must attend at least 75% of the classes of each course in a semester. Attendance is counted separately for every course, including lab courses. Classes cancelled by the teacher are not counted.

Below the minimum
A student whose attendance in a course falls below 75% is not allowed to sit the final examination of that course unless the department grants an exemption. Such a student has to retake the course in a later semester.

Late arrival
A student who enters more than 10 minutes after the class starts is marked late. Three late marks count as one absence.

Medical and other leave
If you miss classes because of illness or an emergency, submit a leave application to your department office within 7 days of returning, with a medical certificate or other supporting document. Approved leave is shown on your attendance record, and the department may count it towards the 75% requirement.

Checking your attendance
Your attendance for each course is on the Attendance page of the portal, with a warning when you are close to the limit."""),

    ("Examination rules", "exams", """Examination rules

Before the exam
Check your exam date, time, room and seat number on the Exams & seat page. Download your admit card from the same page; it is issued after the exam routine is published. Arrive at the exam hall at least 15 minutes before the exam starts.

What to bring
Bring your admit card and university ID card. Students without an admit card are not allowed into the exam hall. Bring your own pens, pencils, ruler and a non-programmable calculator if the course allows one.

In the exam hall
Sit only in the seat given in the seat plan. Mobile phones, smart watches and any written material must be switched off and left in your bag at the front of the room. Talking, copying or helping others is treated as unfair means and is reported to the exam committee. You may not leave during the first 30 minutes of the exam.

Missed exams
If you miss an exam because of illness or an emergency, apply to the Controller of Examinations within 3 working days with supporting documents. If the application is approved, you may sit a make-up exam on a date set by the exam office.

Results and re-checks
Results are published on the portal after the exam committee approves them. To request a re-check of a final exam script, apply to the Controller of Examinations within 7 days of the result being published."""),

    ("Grading system and retakes", "academic", """Grading system and retakes

Letter grades
Course results use the uniform grading system of private universities in Bangladesh:
80% and above: A+ (4.00)
75% to 79%: A (3.75)
70% to 74%: A- (3.50)
65% to 69%: B+ (3.25)
60% to 64%: B (3.00)
55% to 59%: B- (2.75)
50% to 54%: C+ (2.50)
45% to 49%: C (2.25)
40% to 44%: D (2.00)
Below 40%: F (0.00)

Marks distribution
For a theory course: attendance 10%, class tests 20% (best two of three), mid-term exam 30%, final exam 40%. Lab courses are assessed on lab work, reports, a lab test and a viva, as announced by the course teacher.

Retake and improvement
A student who gets an F must retake the course. A student with a grade of C+ or lower may take the course again to improve it; the better grade counts. Register for retake or improvement courses during the semester's registration period. Retake students sit the exam of the course with the batch they retake it with.

CGPA
Your CGPA is the credit-weighted average of your grade points over all completed courses."""),

    ("Course registration and payments", "fees", """Course registration and payments

Registration
Course registration for each semester opens before classes begin, as announced on the notice board. Register through your department office. Late registration may be allowed for one week with a late fee.

Payment deadlines
Semester fees are paid in instalments: the first at registration, the second before the mid-term exam and the rest before the final exam. Admit cards for an exam are issued only after the dues up to that exam are cleared.

Fee amounts
Tuition and other fees depend on your program and the number of credits you take. The accounts office publishes the current rates: ask the accounts office or check the latest fee notice for exact amounts.

Waivers and scholarships
Merit scholarships and waivers (for example for siblings, or for good results) are decided each semester. Apply to your department office with the form and documents named in the scholarship notice."""),

    ("Using the SIU portal", "portal", """Using the SIU portal

Signing in
Sign in with your university email and password. If you forget your password, contact the IT help desk or the academic office to reset it.

Class routine
Your weekly class routine is on the Class routine page (students) or My routine (teachers). You can download it as a PDF or add it to your phone's calendar. When a teacher cancels or moves a class you get a notification.

Exams, seats and admit cards
The Exams & seat page shows each exam's date, time, room and your seat number, with a map of the room. Download your admit card there.

Question bank and practice
Students can search past questions, bookmark them and take practice quizzes. The Weak topics page shows the topics that need more practice.

The assistant
Ask SIU Assistant answers questions about your classes, exams, seats, free rooms and university rules in Bangla, English or Banglish. It answers from the published routines and these documents; for anything else it tells you which office to ask."""),

    ("সাধারণ জিজ্ঞাসা (FAQ)", "general", """সাধারণ জিজ্ঞাসা

ক্লাস রুটিন কোথায় পাব?
পোর্টালের "Class routine" পেজে আপনার সাপ্তাহিক ক্লাস রুটিন আছে। সেখান থেকে PDF ডাউনলোড করতে বা ফোনের ক্যালেন্ডারে যোগ করতে পারবেন।

প্রবেশপত্র (এডমিট কার্ড) কীভাবে পাব?
পরীক্ষার রুটিন প্রকাশের পর "Exams & seat" পেজ থেকে প্রবেশপত্র ডাউনলোড করুন। পরীক্ষার দিন প্রবেশপত্র ও আইডি কার্ড সাথে আনতে হবে।

উপস্থিতি কম হলে কী হবে?
কোনো কোর্সে উপস্থিতি ৭৫%-এর কম হলে সেই কোর্সের ফাইনাল পরীক্ষায় বসা যাবে না, যদি না বিভাগ বিশেষ অনুমতি দেয়।

পাসওয়ার্ড ভুলে গেলে কী করব?
আইটি হেল্প ডেস্ক বা একাডেমিক অফিসে যোগাযোগ করুন, তারা পাসওয়ার্ড রিসেট করে দেবে।

পরীক্ষা মিস করলে কী করব?
অসুস্থতা বা জরুরি কারণে পরীক্ষা মিস করলে ৩ কর্মদিবসের মধ্যে প্রমাণসহ পরীক্ষা নিয়ন্ত্রকের কাছে আবেদন করুন।"""),
]
