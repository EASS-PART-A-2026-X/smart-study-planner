"""Every interface text in English and Hebrew, and the user's language.

What users type themselves (course names, task titles, notes) is never translated.
English is the default. The language lives in st.session_state["lang"]; while
logged in it is also saved to the account (see account.py).
"""

from datetime import date, datetime

import streamlit as st

import api

LANGUAGES = {"en": "English", "he": "עברית"}

TEXTS: dict[str, dict[str, str]] = {
    # ---- Landing, log in, sign up ----
    "tagline": {
        "en": "Every exam, assignment and project, in one place",
        "he": "כל המבחנים, המטלות והפרויקטים, במקום אחד",
    },
    "log_in": {"en": "Log in", "he": "התחברות"},
    "sign_up": {"en": "Sign up", "he": "הרשמה"},
    "email": {"en": "Email", "he": "אימייל"},
    "password": {"en": "Password", "he": "סיסמה"},
    "password_help": {"en": "At least 8 characters", "he": "לפחות 8 תווים"},
    "create_account": {"en": "Create account", "he": "יצירת חשבון"},
    "back": {"en": "Back", "he": "חזרה"},
    "logged_out": {"en": "You have logged out.", "he": "ההתנתקות הצליחה."},
    "session_ended": {
        "en": "Your session has ended. Please log in again.",
        "he": "החיבור הסתיים. יש להתחבר מחדש.",
    },
    "log_out": {"en": "Log out", "he": "התנתקות"},
    "language": {"en": "Language", "he": "שפה"},
    "account": {"en": "Account", "he": "חשבון"},
    # ---- The app ----
    "view": {"en": "View", "he": "תצוגה"},
    "view_course": {"en": "By course", "he": "לפי קורס"},
    "view_urgency": {"en": "By due date", "he": "לפי מועד"},
    # ---- The import window ----
    "import": {"en": "Import from text", "he": "ייבוא מטקסט"},
    "dlg_import": {"en": "Import tasks and exams", "he": "ייבוא מטלות ומבחנים"},
    "import_source": {"en": "Source", "he": "מקור"},
    "import_paste": {"en": "Paste text", "he": "הדבקת טקסט"},
    "import_pdf": {"en": "PDF file", "he": "קובץ PDF"},
    "import_text": {"en": "Text", "he": "טקסט"},
    "import_file": {"en": "PDF file", "he": "קובץ PDF"},
    "import_placeholder": {
        "en": "An announcement, a syllabus or a lecture transcript",
        "he": "הודעה מהמרצה, סילבוס או תמלול של הרצאה",
    },
    "written_on": {
        "en": "When was it written, or the lecture given?",
        "he": "מתי הטקסט נכתב, או מתי הייתה ההרצאה?",
    },
    "written_on_help": {
        "en": 'Words such as "next Sunday" are counted from this day.',
        "he": 'ביטויים כמו "ביום ראשון הבא" מחושבים מהיום הזה.',
    },
    "import_find": {"en": "Find tasks and exams", "he": "חיפוש מטלות ומבחנים"},
    "import_reading": {
        "en": "Reading the text. This can take up to a minute...",
        "he": "קוראים את הטקסט. זה יכול לקחת עד דקה...",
    },
    "import_need_text": {"en": "Paste a text first.", "he": "קודם מדביקים טקסט."},
    "import_need_day": {
        "en": "Choose the day the text was written.",
        "he": "צריך לבחור מתי הטקסט נכתב.",
    },
    "import_failed": {
        "en": "Reading texts isn't working right now. The problem is not in your text, "
        "and nothing was saved. Try again in a few minutes.",
        "he": "קריאת טקסטים לא פועלת כרגע. הבעיה היא לא בטקסט שלך, "
        "ושום דבר לא נשמר. אפשר לנסות שוב בעוד כמה דקות.",
    },
    "import_failed_bad": {
        "en": "Couldn't find reliable details in this text. Nothing was saved. "
        "Try a shorter part of it, or add the tasks by hand.",
        "he": "לא הצלחנו למצוא בטקסט הזה פרטים אמינים. שום דבר לא נשמר. "
        "אפשר לנסות חלק קצר יותר, או להוסיף ידנית.",
    },
    "import_nothing": {
        "en": "No tasks, exams or due dates were found in this text.",
        "he": "לא נמצאו בטקסט הזה מטלות, מבחנים או מועדים.",
    },
    "import_partly": {
        "en": "The text is long, so only the parts about tasks and dates were read. "
        "It is worth checking that nothing is missing.",
        "he": "הטקסט ארוך, ולכן נקראו רק החלקים על מטלות ומועדים. "
        "כדאי לבדוק ששום דבר לא חסר.",
    },
    "import_found_one": {
        "en": "Found 1 item. You can edit it before saving.",
        "he": "נמצא פריט אחד. אפשר לתקן אותו לפני השמירה.",
    },
    "import_found_many": {
        "en": "Found {n} items. You can edit them before saving.",
        "he": "נמצאו {n} פריטים. אפשר לתקן אותם לפני השמירה.",
    },
    "import_edit": {"en": "Edit details", "he": "עריכת הפרטים"},
    "import_save_none": {"en": "Nothing is ticked", "he": "לא סומן שום פריט"},
    "import_save_one": {"en": "Save 1 item", "he": "שמירת פריט אחד"},
    "import_save_many": {"en": "Save {n} items", "he": "שמירת {n} פריטים"},
    "import_saved_one": {"en": "Saved 1 item.", "he": "נשמר פריט אחד."},
    "import_saved_many": {"en": "Saved {n} items.", "he": "נשמרו {n} פריטים."},
    "import_again": {"en": "Another text", "he": "טקסט אחר"},
    "import_incomplete": {
        "en": "Fill in what is missing, or untick: {titles}",
        "he": "צריך להשלים את מה שחסר, או לבטל את הסימון: {titles}",
    },
    "import_repeated": {
        "en": "Nothing was saved yet. These may already be in your list, so they are "
        "now unticked: {titles}. To add them anyway, tick them and save.",
        "he": "עוד לא נשמר כלום. אולי הפריטים האלה כבר ברשימה שלך, ולכן הסימון שלהם "
        "בוטל: {titles}. כדי להוסיף אותם בכל זאת, צריך לסמן אותם ולשמור.",
    },
    "untitled": {"en": "an item with no title", "he": "פריט בלי כותרת"},
    "date": {"en": "Date", "he": "תאריך"},
    "moved_to": {
        "en": "new date: {new} (was {old})",
        "he": "מועד חדש: {new} (היה {old})",
    },
    "check_no_title": {"en": "no title", "he": "חסרה כותרת"},
    "check_no_course": {"en": "no course", "he": "חסר קורס"},
    "check_no_date": {"en": "no date", "he": "חסר תאריך"},
    "check_no_time": {"en": "no time", "he": "חסרה שעה"},
    "check_usual_time": {
        "en": "no time in the text, so the end of the day",
        "he": "לא כתובה שעה, אז נקבע סוף היום",
    },
    "check_relative_date": {
        "en": "calculated date, worth checking",
        "he": "תאריך מחושב, כדאי לבדוק",
    },
    "check_check_date": {"en": "check the date", "he": "כדאי לבדוק את התאריך"},
    "check_date_in_text": {
        "en": "the text mentions a date",
        "he": "בטקסט מופיע תאריך",
    },
    "check_time_in_text": {
        "en": "the text mentions a time",
        "he": "בטקסט מופיעה שעה",
    },
    "check_check_time": {"en": "check the time", "he": "כדאי לבדוק את השעה"},
    "check_in_the_past": {"en": "already past", "he": "המועד כבר עבר"},
    "check_may_exist": {
        "en": "may already be in your list",
        "he": "אולי כבר ברשימה שלך",
    },
    "check_unchanged": {"en": "nothing new", "he": "אין שינוי"},
    "find": {"en": "Search tasks and courses", "he": "חיפוש מטלה או קורס"},
    "filters": {"en": "Filter", "he": "סינון"},
    "filters_on": {"en": "Filter ({n})", "he": "סינון ({n})"},
    "found": {"en": "Showing {n} of {total}", "he": "מוצגות {n} מתוך {total}"},
    "found_none": {
        "en": "No task or exam matches.",
        "he": "לא נמצאו מטלות או מבחנים מתאימים.",
    },
    "find_clear": {"en": "Show everything", "he": "הצגת הכול"},
    "finished_count": {"en": "Completed or past ({n})", "he": "הושלמו או עברו ({n})"},
    "nothing_open": {"en": "Nothing open right now.", "he": "אין כרגע מטלות פתוחות."},
    "add_task": {"en": "Add a task or exam", "he": "הוספת מטלה או מבחן"},
    "loading": {"en": "Loading...", "he": "טוען..."},
    "welcome": {
        "en": "Welcome! Start by adding a course: choose **By course**, then the **+** card.",
        "he": "ברוכים הבאים! מתחילים בהוספת קורס: בוחרים **לפי קורס**, ואז את הכרטיס **+**.",
    },
    "no_tasks": {
        "en": "Nothing here yet. Use **Add a task or exam** to add one.",
        "he": "אין כאן עדיין מטלות או מבחנים. מוסיפים עם **הוספת מטלה או מבחן**.",
    },
    "open_tasks_one": {"en": "1 open task", "he": "מטלה פתוחה אחת"},
    "open_tasks_many": {"en": "{n} open tasks", "he": "{n} מטלות פתוחות"},
    "edit_course": {"en": "Edit course", "he": "עריכת הקורס"},
    "no_tasks_yet": {"en": "No tasks yet", "he": "אין עדיין מטלות"},
    "add_new_course": {"en": "Add a new course", "he": "הוספת קורס חדש"},
    "open_link": {"en": "Open link", "he": "פתיחת הקישור"},
    "local_path": {
        "en": "Local file or folder (copy the path, then paste it in File Explorer):",
        "he": "קובץ או תיקייה במחשב (מעתיקים את הנתיב ומדביקים בסייר הקבצים):",
    },
    "mark_done": {"en": "Mark as done", "he": "סימון כבוצע"},
    "mark_not_done": {"en": "Mark as not done", "he": "ביטול הסימון כבוצע"},
    "edit": {"en": "Edit", "he": "עריכה"},
    "estimate": {"en": "estimated {h}", "he": "הערכה: {h}"},
    # ---- Today, the timer and study time ----
    "today_title": {"en": "Today", "he": "היום"},
    "today_planned": {"en": "{h} in the plan", "he": "{h} בתוכנית"},
    "today_total": {"en": "in today's plan: {h}", "he": "בתוכנית להיום: {h}"},
    "today_free": {
        "en": "No study time is planned for today.",
        "he": "אין זמן לימוד בתוכנית להיום.",
    },
    "today_no_plan": {
        "en": "Once you have a weekly plan, today's part shows here.",
        "he": "אחרי שתהיה תוכנית שבועית, החלק של היום יופיע כאן.",
    },
    "today_make_plan": {
        "en": "Go to the weekly plan",
        "he": "מעבר לתוכנית השבועית",
    },
    "today_outdated": {
        "en": "Something changed since the plan was made.",
        "he": "משהו השתנה מאז שהתוכנית נוצרה.",
    },
    "today_open_plan": {"en": "Update the plan", "he": "מעבר לעדכון התוכנית"},
    "studied": {"en": "studied {time}", "he": "זמן שנלמד: {time}"},
    "studied_of": {
        "en": "studied {time} of {h}",
        "he": "זמן שנלמד: {time} מתוך {h}",
    },
    "timer_start": {"en": "Start timer", "he": "הפעלת טיימר"},
    "timer_stop": {"en": "Stop", "he": "עצירה"},
    "timer_since": {"en": "Running since {when}", "he": "פועל מאז {when}"},
    "timer_too_short": {
        "en": "That was less than a minute, so nothing was added.",
        "he": "עברה פחות מדקה, ולכן לא נוסף זמן לימוד.",
    },
    "timer_discard": {"en": "Discard this timer", "he": "מחיקת הטיימר בלי לשמור"},
    "timer_discarded": {"en": "The timer was discarded.", "he": "הטיימר נמחק."},
    "log_time": {"en": "Add study time", "he": "הוספת זמן לימוד"},
    "log_time_help": {
        "en": "For studying without the timer",
        "he": "ללימוד בלי הטיימר",
    },
    "log_time_intro": {
        "en": "How long did you study for {title} today?",
        "he": "כמה זמן למדת היום? ({title})",
    },
    "log_time_save": {"en": "Save", "he": "שמירה"},
    "hours_field": {"en": "Hours", "he": "שעות"},
    "minutes_field": {"en": "Minutes", "he": "דקות"},
    "need_length": {"en": "Enter how long.", "he": "צריך להזין כמה זמן."},
    "earlier_time": {"en": "Added so far: {time}", "he": "נרשם עד עכשיו: {time}"},
    "delete_time": {"en": "Delete this entry", "he": "מחיקת הרישום הזה"},
    "time_added": {
        "en": "Added {time} to {title}.",
        "he": "נוסף זמן לימוד: {time}, {title}",
    },
    "forgotten_intro": {
        "en": "The timer for {title} has been on for more than 12 hours. "
        "How long did you really study?",
        "he": "הטיימר פועל כבר יותר מ-12 שעות ({title}). כמה זמן למדת בפועל?",
    },
    # ---- Task types and statuses ----
    "type_exam": {"en": "Exam", "he": "מבחן"},
    "type_submission": {"en": "Submission", "he": "מטלת הגשה"},
    "type_online_quiz": {"en": "Online quiz", "he": "בוחן ממוחשב"},
    "type_homework": {"en": "Homework", "he": "עבודת בית"},
    "type_project": {"en": "Project", "he": "פרויקט"},
    "type_other": {"en": "Other", "he": "אחר"},
    "status_todo": {"en": "To do", "he": "לביצוע"},
    "status_in_progress": {"en": "In progress", "he": "בתהליך"},
    "status_done": {"en": "Done", "he": "בוצע"},
    # ---- When a task is due ----
    "due_done": {"en": "done", "he": "בוצע"},
    "due_past": {"en": "past", "he": "עבר"},
    "overdue_one": {"en": "overdue 1 day", "he": "באיחור של יום"},
    "overdue_many": {"en": "overdue {n} days", "he": "באיחור של {n} ימים"},
    "due_today": {"en": "today", "he": "היום"},
    "due_tomorrow": {"en": "tomorrow", "he": "מחר"},
    "due_in_days": {"en": "in {n} days", "he": "בעוד {n} ימים"},
    # ---- Dialogs ----
    "dlg_add_task": {"en": "Add a task or exam", "he": "הוספת מטלה או מבחן"},
    "dlg_edit_task": {"en": "Edit", "he": "עריכה"},
    "dlg_new_course": {"en": "New course", "he": "קורס חדש"},
    "dlg_edit_course": {"en": "Edit course", "he": "עריכת קורס"},
    "finish_new_course": {
        "en": "First add the new course, or cancel it.",
        "he": "קודם צריך להוסיף את הקורס החדש, או לבטל.",
    },
    "type": {"en": "Type", "he": "סוג"},
    "custom_type": {"en": "What type is it? (optional)", "he": "איזה סוג? (רשות)"},
    "custom_type_example": {
        "en": "For example: presentation",
        "he": "לדוגמה: מצגת",
    },
    "title": {"en": "Title", "he": "כותרת"},
    "course": {"en": "Course", "he": "קורס"},
    "choose_course": {"en": "Choose a course", "he": "בחירת קורס"},
    "exam_date": {"en": "Exam date", "he": "תאריך המבחן"},
    "due_date": {"en": "Due date", "he": "תאריך הגשה"},
    "time": {"en": "Time", "he": "שעה"},
    "study_hours": {"en": "Study hours (optional)", "he": "שעות למידה (רשות)"},
    "work_hours": {
        "en": "Estimated hours of work (optional)",
        "he": "שעות עבודה משוערות (רשות)",
    },
    "location": {"en": "Location (optional)", "he": "מיקום (רשות)"},
    "status": {"en": "Status", "he": "סטטוס"},
    "link": {"en": "Link (optional)", "he": "קישור (רשות)"},
    "link_placeholder": {
        "en": "https://... or C:\\path\\to\\file.docx",
        "he": "https://... או C:\\path\\to\\file.docx",
    },
    "notes": {"en": "Notes (optional)", "he": "הערות (רשות)"},
    "need_title": {
        "en": "Give it a title before saving.",
        "he": "צריך לתת כותרת לפני השמירה.",
    },
    "need_course": {
        "en": "Choose a course before saving.",
        "he": "צריך לבחור קורס לפני השמירה.",
    },
    "added": {"en": "Added {title}.", "he": "נוסף: {title}"},
    "saved": {"en": "Saved {title}.", "he": "נשמר: {title}"},
    "deleted": {"en": "Deleted {title}.", "he": "נמחק: {title}"},
    "marked_done": {"en": "Marked {title} as done.", "he": "סומן כבוצע: {title}"},
    "marked_not_done": {"en": "{title} is open again.", "he": "חזר לרשימה: {title}"},
    "dlg_log_time": {"en": "Add study time", "he": "הוספת זמן לימוד"},
    "dlg_stop_timer": {"en": "Stop the timer", "he": "עצירת הטיימר"},
    "save_changes": {"en": "Save changes", "he": "שמירת השינויים"},
    "delete_task": {"en": "Delete task", "he": "מחיקה"},
    "confirm_delete": {
        "en": "Delete this for good?",
        "he": "למחוק לצמיתות?",
    },
    "yes_delete": {"en": "Yes, delete", "he": "כן, למחוק"},
    "cancel": {"en": "Cancel", "he": "ביטול"},
    "course_name": {"en": "Course name", "he": "שם הקורס"},
    "add_course": {"en": "Add course", "he": "הוספת קורס"},
    "need_course_name": {"en": "Give the course a name.", "he": "צריך לתת לקורס שם."},
    "course_added": {"en": "Added the course {name}.", "he": "הקורס נוסף: {name}"},
    "rename": {"en": "Rename", "he": "שינוי שם"},
    "renamed": {"en": "Renamed to {name}.", "he": "השם שונה ל-{name}"},
    "delete_tasks_first": {
        "en": "To delete this course, delete its tasks and exams first.",
        "he": "כדי למחוק את הקורס, צריך קודם למחוק את המטלות והמבחנים שלו.",
    },
    "delete_course": {"en": "Delete course", "he": "מחיקת הקורס"},
    "course_deleted": {"en": "Deleted the course {name}.", "he": "הקורס נמחק: {name}"},
    # ---- Calendar export ----
    "cal_open": {"en": "Export to calendar", "he": "ייצוא ליומן"},
    "dlg_calendar": {"en": "Export to your calendar", "he": "ייצוא ליומן שלך"},
    "cal_intro": {
        "en": "What is still ahead and not done yet. What should be in the file?",
        "he": "מה שעוד לפניך ולא הושלם. מה להכניס לקובץ?",
    },
    "cal_exam": {"en": "Exams", "he": "מבחנים"},
    "cal_submission": {"en": "Submissions", "he": "מטלות הגשה"},
    "cal_online_quiz": {"en": "Online quizzes", "he": "בחנים ממוחשבים"},
    "cal_homework": {"en": "Homework", "he": "עבודות בית"},
    "cal_project": {"en": "Projects", "he": "פרויקטים"},
    "cal_other": {"en": "Other", "he": "אחר"},
    "cal_once": {
        "en": "**This is a one-time copy.** Later changes here will not reach your "
        "calendar.",
        "he": "**זה עותק חד-פעמי.** שינויים שייעשו כאן אחר כך לא יגיעו ליומן.",
    },
    "cal_none": {"en": "Nothing is ticked", "he": "לא סומן כלום"},
    "cal_download_one": {"en": "Download 1 event", "he": "הורדת אירוע אחד"},
    "cal_download": {"en": "Download {n} events", "he": "הורדת {n} אירועים"},
    "cal_nothing": {
        "en": "There is nothing upcoming to export.",
        "he": "אין כרגע משהו עתידי לייצא.",
    },
    "cal_how": {
        "en": "How to add the file to your calendar",
        "he": "איך מוסיפים את הקובץ ליומן",
    },
    "cal_steps": {
        "en": "- **iPhone:** open this site in Safari and download the file. Tap it in "
        "Safari's downloads, then **Add All**. If that is not offered, use a computer.\n"
        "- **Google Calendar, also for Android:** the phone app does not import files. "
        "On a computer, open Settings, choose **Import & export**, select the file and "
        "choose **Import**. The events then appear on the phone too.\n"
        "- **Apple Calendar:** on a Mac, choose **File > Import** and select the "
        "file.\n"
        "- **Outlook:** in the calendar, choose **Add calendar**, then **Upload from "
        "file**.",
        "he": "- **iPhone:** פותחים את האתר ב-Safari ומורידים את הקובץ. מקישים עליו "
        "ברשימת ההורדות של Safari, ואז על **הוספת הכול** (Add All). אם האפשרות לא מופיעה, "
        "מייבאים במחשב.\n"
        "- **יומן Google, גם ל-Android:** האפליקציה בטלפון לא מייבאת קבצים. במחשב, "
        "פותחים את ההגדרות, בוחרים **ייבוא וייצוא**, בוחרים את הקובץ ולוחצים על "
        "**ייבוא**. האירועים יופיעו אחר כך גם בטלפון.\n"
        "- **היומן של Apple:** ב-Mac, בוחרים **File > Import** ואת הקובץ.\n"
        "- **Outlook:** ביומן, בוחרים **הוספת לוח שנה** ואז **העלאה מקובץ**.",
    },
    # ---- The study plan ----
    "page": {"en": "Page", "he": "עמוד"},
    "page_tasks": {"en": "Tasks and exams", "he": "מטלות ומבחנים"},
    "page_plan": {"en": "Weekly study plan", "he": "תוכנית לימוד שבועית"},
    "edit_hours": {"en": "Free study time", "he": "זמן פנוי ללימודים"},
    "dlg_study_hours": {"en": "Free study time", "he": "הגדרת זמן פנוי ללימודים"},
    "hours_intro": {
        "en": "How many hours are you free to study on each day of the week?",
        "he": "כמה שעות פנויות יש לך ללימודים בכל יום בשבוע?",
    },
    "day_sunday": {"en": "Sunday", "he": "ראשון"},
    "day_monday": {"en": "Monday", "he": "שני"},
    "day_tuesday": {"en": "Tuesday", "he": "שלישי"},
    "day_wednesday": {"en": "Wednesday", "he": "רביעי"},
    "day_thursday": {"en": "Thursday", "he": "חמישי"},
    "day_friday": {"en": "Friday", "he": "שישי"},
    "day_saturday": {"en": "Saturday", "he": "שבת"},
    "blocked_dates": {
        "en": "Dates with no study time",
        "he": "תאריכים בלי זמן ללימודים",
    },
    "choose_dates": {"en": "Choose dates", "he": "בחירת תאריכים"},
    "blocked_help": {
        "en": "For example a trip or a family event, in the next 8 weeks.",
        "he": "למשל טיול או אירוע משפחתי, ב-8 השבועות הקרובים.",
    },
    "plan_note": {"en": "A note for the plan (optional)", "he": "הערה לתכנון (רשות)"},
    "plan_note_help": {
        "en": 'Such as "keep Thursday light". It cannot change the free time above.',
        "he": 'למשל "להשאיר את יום חמישי קל". ההערה לא משנה את הזמן הפנוי שהגדרת.',
    },
    "save": {"en": "Save free time", "he": "שמירת הזמן הפנוי"},
    "hours_saved": {"en": "Saved your free study time.", "he": "הזמן הפנוי נשמר."},
    # Changing the free time in the user's own words
    "change_open": {"en": "Describe a change", "he": "לספר מה השתנה"},
    "dlg_change": {"en": "What changed?", "he": "מה השתנה?"},
    "change_text": {
        "en": "Describe the change in your own words",
        "he": "אפשר לכתוב במילים שלך",
    },
    "change_placeholder": {
        "en": "I'm away from Sunday to Tuesday, and from now on I have 4 hours on Mondays",
        "he": "אין לי זמן מיום ראשון עד שלישי, ומעכשיו יש לי 4 שעות בימי שני",
    },
    "change_help": {
        "en": "You can take days off, free them again, or change the hours of a "
        "weekday in every week.",
        "he": "אפשר לבטל לימודים בימים מסוימים, לפנות אותם שוב, או לשנות את השעות "
        "של יום קבוע בשבוע.",
    },
    "change_find": {"en": "See what will change", "he": "לראות מה ישתנה"},
    "change_reading": {
        "en": "Reading your text. This can take up to a minute...",
        "he": "קוראים את הטקסט. זה יכול לקחת עד דקה...",
    },
    "change_need_text": {
        "en": "Write what changed first.",
        "he": "קודם כותבים מה השתנה.",
    },
    "change_none": {
        "en": "No change was found. Your free time may already be like that, or the "
        "text can be made clearer, for example with a date.",
        "he": "לא נמצא שינוי. אולי הזמן הפנוי כבר מוגדר כך, ואולי כדאי לכתוב ברור "
        "יותר, למשל עם תאריך.",
    },
    "change_cannot": {
        "en": "This cannot be done from a text. You can take whole days off, free them "
        "again, or change the hours of a weekday in every week.",
        "he": "את זה אי אפשר לשנות מטקסט. אפשר לבטל לימודים בימים שלמים, לפנות אותם "
        "שוב, או לשנות את השעות של יום קבוע בשבוע.",
    },
    "change_partly": {
        "en": "Only part of your text is below. The rest cannot be done from a text, "
        "such as fewer hours on one date only.",
        "he": "רק חלק מהטקסט מופיע כאן. את השאר אי אפשר לשנות מטקסט, למשל פחות שעות "
        "בתאריך אחד בלבד.",
    },
    "change_failed": {
        "en": "Reading texts isn't working right now. The problem is not in your text, "
        "and nothing was changed. Try again in a few minutes.",
        "he": "קריאת טקסטים לא פועלת כרגע. הבעיה היא לא בטקסט שלך, "
        "ושום דבר לא השתנה. אפשר לנסות שוב בעוד כמה דקות.",
    },
    "change_failed_bad": {
        "en": "Couldn't understand this text reliably. Nothing was changed. "
        "Try other words, or set it under Free study time.",
        "he": "לא הצלחנו להבין את הטקסט הזה באופן אמין. שום דבר לא השתנה. "
        "אפשר לנסח אחרת, או להגדיר ב״זמן פנוי ללימודים״.",
    },
    "change_understood": {
        "en": "This is what was understood. Untick or correct what is wrong.",
        "he": "זה מה שהובן. אפשר לבטל סימון או לתקן מה שלא נכון.",
    },
    "change_block": {"en": "No study on {days}", "he": "בלי לימודים ביום {days}"},
    "change_block_range": {
        "en": "No study from {first} to {last}",
        "he": "בלי לימודים מיום {first} עד יום {last}",
    },
    "change_unblock": {
        "en": "Free to study again on {days}",
        "he": "שוב יש זמן ללימודים ביום {days}",
    },
    "change_unblock_range": {
        "en": "Free to study again from {first} to {last}",
        "he": "שוב יש זמן ללימודים מיום {first} עד יום {last}",
    },
    "change_hours": {
        "en": "Every {day}: {new} instead of {old}",
        "he": "בכל יום {day}: {new} במקום {old}",
    },
    "change_quote": {
        "en": "From your words: “{quote}”",
        "he": 'מהמילים שלך: "{quote}"',
    },
    "change_relative_date": {
        "en": "The date was calculated from today, so it is worth checking.",
        "he": "התאריך חושב לפי היום, כדאי לבדוק אותו.",
    },
    "change_assumed_year": {
        "en": "Your text has no year, so it is worth checking the date.",
        "he": "לא כתובה שנה, כדאי לבדוק את התאריך.",
    },
    "change_check_date": {"en": "Check the date.", "he": "כדאי לבדוק את התאריך."},
    "change_check_time": {"en": "Check the time.", "he": "כדאי לבדוק את השעה."},
    "change_check_hours": {
        "en": "Check the number of hours.",
        "he": "כדאי לבדוק את מספר השעות.",
    },
    "change_correct": {"en": "Correct", "he": "תיקון"},
    "change_weekday": {"en": "Day of the week", "he": "יום בשבוע"},
    "change_first": {"en": "First day", "he": "היום הראשון"},
    "change_last": {"en": "Last day", "he": "היום האחרון"},
    "change_bad_dates": {
        "en": "The last day must be on or after the first, and within a year of it.",
        "he": "היום האחרון צריך להיות אחרי היום הראשון או באותו יום, ועד שנה ממנו.",
    },
    "change_moved": {
        "en": "Your free time was changed elsewhere in the meantime. Nothing was saved. "
        "Check the changes again.",
        "he": "הזמן הפנוי השתנה בינתיים במקום אחר. שום דבר לא נשמר. "
        "כדאי לבדוק שוב את השינויים.",
    },
    "change_plan_stays": {
        "en": "Your study plan stays as it is until you update it.",
        "he": "תוכנית הלימוד לא תשתנה עד שיתבקש עדכון שלה.",
    },
    "change_save_none": {"en": "Nothing is ticked", "he": "לא סומן שום שינוי"},
    "change_save_same": {
        "en": "Your free time is already like this",
        "he": "הזמן הפנוי כבר מוגדר כך",
    },
    "change_save_one": {"en": "Save the change", "he": "שמירת השינוי"},
    "change_save_many": {"en": "Save {n} changes", "he": "שמירת {n} שינויים"},
    "change_reword": {"en": "Change the wording", "he": "ניסוח אחר"},
    "change_saved_plan": {
        "en": "Saved your free study time. Your study plan has not changed yet.",
        "he": "הזמן הפנוי נשמר. תוכנית הלימוד עוד לא השתנתה.",
    },
    "build_plan": {"en": "Create study plan", "he": "יצירת תוכנית לימוד"},
    "rebuild_plan": {"en": "Update study plan", "he": "עדכון תוכנית הלימוד"},
    "plan_building": {
        "en": "Planning your week. This can take up to a minute...",
        "he": "מתכננים את השבוע. זה יכול לקחת עד דקה...",
    },
    "plan_built_limit": {
        "en": "Your study plan is ready. The AI usage limit has been reached for now, "
        "so the planning rules made it.",
        "he": "תוכנית הלימוד מוכנה. הגענו למגבלת השימוש ב-AI, ולכן היא חושבה לפי "
        "כללי התכנון.",
    },
    "plan_built": {"en": "Your study plan is ready.", "he": "תוכנית הלימוד מוכנה."},
    "plan_set_hours_first": {
        "en": "To create a plan, first set how much free study time you have each day.",
        "he": "כדי ליצור תוכנית, צריך קודם להגדיר כמה זמן פנוי יש לך ללימודים בכל יום.",
    },
    "plan_none_yet": {
        "en": "No study plan yet.",
        "he": "עדיין אין תוכנית לימוד.",
    },
    "plan_made": {"en": "Made {when}", "he": "נוצרה ביום {when}"},
    "plan_by_model": {
        "en": "The AI model arranged this week, and the planning rules checked it.",
        "he": "מודל ה-AI סידר את השבוע, וכללי התכנון בדקו אותו.",
    },
    "plan_by_rules": {
        "en": "The plan was calculated by the planning rules.",
        "he": "התוכנית חושבה לפי כללי התכנון.",
    },
    "plan_fallback": {
        "en": "The plan was calculated by the planning rules, because {reason}.",
        "he": "התוכנית חושבה לפי כללי התכנון, כי {reason}.",
    },
    "reason_invalid_output": {
        "en": "the AI model's suggestion broke the rules",
        "he": "ההצעה של מודל ה-AI הפרה את הכללים",
    },
    "reason_budget_exceeded": {
        "en": "the AI model used up its budget",
        "he": "מודל ה-AI חרג מהמכסה שלו",
    },
    "reason_limit_reached": {
        "en": "the AI usage limit has been reached",
        "he": "הגענו למגבלת השימוש ב-AI",
    },
    "reason_not_configured": {
        "en": "no AI model is set up",
        "he": "לא מוגדר מודל AI",
    },
    "reason_timeout": {
        "en": "the AI model took too long",
        "he": "מודל ה-AI לקח יותר מדי זמן",
    },
    "reason_provider_error": {
        "en": "the AI model could not be reached",
        "he": "לא הייתה גישה למודל ה-AI",
    },
    "plan_outdated": {
        "en": "Your tasks, free time or the date changed since this plan was made. "
        "Update it to plan the week again.",
        "he": "המטלות, הזמן הפנוי או התאריך השתנו מאז שהתוכנית נוצרה. "
        "העדכון יתכנן את השבוע מחדש.",
    },
    "plan_again": {"en": "Plan the week again", "he": "תכנון השבוע מחדש"},
    "plan_tasks": {
        "en": "Tasks and exams in the plan",
        "he": "המטלות והמבחנים בתוכנית",
    },
    "day_off": {"en": "No free time", "he": "אין זמן פנוי"},
    "add_to_course": {"en": "Add", "he": "הוספה"},
    "plan_subtitle": {
        "en": "How your study time is split between tasks and exams this week",
        "he": "חלוקת זמן הלימוד שלך בין המטלות והמבחנים השבוע",
    },
    "plan_details": {"en": "Details", "he": "פרטים"},
    "plan_basis": {
        "en": "The plan follows your free study time and due dates. Its hours come "
        "from your estimates: they are planned study time, not work already done.",
        "he": "התוכנית מתאימה לזמן הפנוי שהגדרת ולמועדים. השעות מבוססות על "
        "ההערכות שלך: זה זמן לימוד מתוכנן, לא עבודה שכבר בוצעה.",
    },
    "day_free": {"en": "Free: {h}", "he": "זמן פנוי: {h}"},
    "status_planned": {
        "en": "All the study time it needs is in the plan",
        "he": "כל זמן הלימוד הנדרש מופיע בתוכנית",
    },
    "status_short_one": {
        "en": "The plan is still {h} short before {due}",
        "he": "חסרה בתוכנית עוד {h} לפני {due}",
    },
    "status_short_many": {
        "en": "The plan is still {h} short before {due}",
        "he": "חסרות בתוכנית עוד {h} לפני {due}",
    },
    "status_no_estimate_exam": {
        "en": "To plan study time for this exam, enter the hours it needs",
        "he": "כדי לתכנן לימוד למבחן, צריך להזין כמה שעות נדרשות",
    },
    "status_no_estimate_task": {
        "en": "To plan study time for this task, enter the hours it needs",
        "he": "כדי לתכנן לימוד למטלה, צריך להזין כמה שעות נדרשות",
    },
    "status_overdue": {
        "en": "Its due date has passed, so it is not in the plan",
        "he": "המועד עבר, ולכן אין לזה זמן בתוכנית",
    },
    "status_later": {
        "en": "Due more than 8 weeks ahead, so not in the plan yet",
        "he": "המועד בעוד יותר מ-8 שבועות, ולכן עוד לא בתוכנית",
    },
    "due_word_task": {"en": "the due date", "he": "ההגשה"},
    "due_word_exam": {"en": "the exam", "he": "המבחן"},
    "detail_needed": {"en": "Study time needed: {h}", "he": "זמן לימוד נדרש: {h}"},
    "detail_planned": {
        "en": "In the plan before {due}: {h}",
        "he": "בתוכנית לפני {due}: {h}",
    },
    "detail_this_week": {"en": "this week: {h}", "he": "השבוע: {h}"},
    "detail_missing": {"en": "Still missing: {h}", "he": "עוד חסר בתוכנית: {h}"},
    "detail_short_hint": {
        "en": "To fit it in, add free study time or update the hours it needs.",
        "he": "כדי שייכנס, אפשר להוסיף זמן פנוי או לעדכן כמה שעות נדרשות.",
    },
    "detail_edit_hint": {
        "en": "Enter it by editing it under Tasks and exams.",
        "he": "אפשר להזין את זה בעריכה, במסך מטלות ומבחנים.",
    },
    "plan_failed": {
        "en": "Couldn't create a new plan right now. Your previous plan is kept. "
        "Try again in a few minutes.",
        "he": "לא הצלחנו ליצור תוכנית חדשה כרגע. התוכנית הקודמת נשמרה. "
        "אפשר לנסות שוב בעוד כמה דקות.",
    },
    "plan_failed_bad": {
        "en": "Couldn't use the new plan. Your previous plan is kept.",
        "he": "לא הצלחנו להשתמש בתוכנית החדשה. התוכנית הקודמת נשמרה.",
    },
    # No AI model is set up. Said in both windows, and never about the text.
    "ai_not_set_up": {
        "en": "This feature isn't available here yet. The problem is not in your text, "
        "and nothing was saved. For now, you can fill in the details by hand.",
        "he": "האפשרות הזו עדיין לא זמינה כאן. הבעיה היא לא בטקסט שלך, "
        "ושום דבר לא נשמר. בינתיים אפשר למלא את הפרטים ידנית.",
    },
    # The provider's limit. When it ends is not known, so no time is promised.
    "ai_limit_reached": {
        "en": "The AI usage limit has been reached for now. The problem is not in your "
        "text, and nothing was saved. You can try again later, or fill in the details "
        "by hand.",
        "he": "הגענו למגבלת השימוש ב-AI. הבעיה היא לא בטקסט שלך, ושום דבר לא נשמר. "
        "אפשר לנסות שוב מאוחר יותר, או למלא את הפרטים ידנית.",
    },
    "tech_details": {"en": "Technical details", "he": "פרטים טכניים"},
    "tech_unavailable": {
        "en": "The AI service did not answer (503).",
        "he": "שירות ה-AI לא ענה (503).",
    },
    "tech_too_slow": {
        "en": "The server did not answer in time.",
        "he": "השרת לא ענה בזמן.",
    },
    "tech_bad_output": {
        "en": "The AI service's answer failed the backend's checks (502).",
        "he": "התשובה של שירות ה-AI לא עברה את הבדיקות של השרת (502).",
    },
    # ---- Errors (shown in Hebrew; in English api.py's own message is shown) ----
    "err_unavailable": {
        "en": "Cannot reach the server. Check that it is running, then try again.",
        "he": "אין חיבור לשרת. יש לוודא שהוא פועל ולנסות שוב.",
    },
    "err_no_answer_read": {
        "en": "The server took too long to answer.",
        "he": "השרת לא ענה בזמן. כדאי לנסות שוב.",
    },
    "err_no_answer_write": {
        "en": "The server did not answer in time.",
        "he": "השרת לא ענה בזמן. ייתכן שהשינוי נשמר: כדאי לבדוק את המטלות לפני שמנסים שוב.",
    },
    "err_not_found": {
        "en": "That item no longer exists.",
        "he": "הפריט הזה כבר לא קיים.",
    },
    "err_server_error": {
        "en": "The server failed ({status}).",
        "he": "השרת נכשל ({status}). כדאי לבדוק את הלוגים שלו.",
    },
    "err_wrong_service": {
        "en": "Another service answered.",
        "he": "שירות אחר ענה במקום השרת. כדאי לבדוק את BACKEND_URL.",
    },
    "err_wrong_login": {
        "en": "Wrong email or password",
        "he": "אימייל או סיסמה שגויים",
    },
    "err_email_taken": {
        "en": "An account with this email already exists",
        "he": "כבר קיים חשבון עם האימייל הזה",
    },
    "err_course_taken": {
        "en": "A course with this name already exists",
        "he": "כבר קיים קורס בשם הזה",
    },
    "err_course_has_tasks": {
        "en": "This course still has tasks.",
        "he": "בקורס הזה יש עדיין מטלות או מבחנים. צריך למחוק אותם קודם.",
    },
    "err_session": {"en": "Not logged in", "he": "החיבור הסתיים. יש להתחבר מחדש."},
    "err_ai_unavailable": {
        "en": "The planning service is not available right now.",
        "he": "שירות התכנון לא זמין כרגע. התוכנית השמורה לא השתנתה; כדאי לנסות שוב בעוד דקה.",
    },
    "err_ai_bad_output": {
        "en": "The planning service gave an answer that could not be used.",
        "he": "שירות התכנון החזיר תשובה שאי אפשר להשתמש בה. התוכנית השמורה לא השתנתה.",
    },
    "err_need_hours": {
        "en": "Set your free study hours first.",
        "he": "קודם צריך להגדיר את שעות הלימוד.",
    },
    "err_timer_running": {
        "en": "A timer is already running. Stop it first.",
        "he": "כבר פועל טיימר. קודם צריך לעצור אותו.",
    },
    "err_no_timer": {"en": "No timer is running.", "he": "אין טיימר פעיל."},
    "err_timer_shorter": {
        "en": "The timer ran for less time than that.",
        "he": "הטיימר פעל פחות זמן מזה.",
    },
    "err_task_finished": {
        "en": "This task is already finished.",
        "he": "המטלה כבר הסתיימה.",
    },
    "please_fix": {"en": "Please fix: ", "he": "יש לתקן: "},
}

# Hebrew words for the most common validation problems; anything else stays as sent.
FIELDS_HE = {
    "email": "אימייל",
    "password": "סיסמה",
    "name": "שם",
    "title": "כותרת",
    "course_id": "קורס",
    "due_at": "תאריך",
    "file": "קובץ",
    "text": "טקסט",
}
PROBLEMS_HE = {
    "String should have at least 8 characters": "צריך לפחות 8 תווים",
    "String should have at least 1 character": "השדה ריק",
    "value is not a valid email address": "כתובת אימייל לא תקינה",
    "the file is larger than 5 MB": "הקובץ גדול מ-5 MB",
    "this is not a PDF file": "זה לא קובץ PDF",
    "the file has more than": "יש בקובץ יותר מדי עמודים (עד 60)",
    "the file is locked with a password": "הקובץ נעול בסיסמה",
    "the file is damaged": "הקובץ פגום ואי אפשר לקרוא אותו",
    "there is no text in it": "אין בקובץ טקסט. אולי זה צילום סרוק",
}

# Backend messages that come back as plain text, by their first words.
BACKEND_MESSAGES = {
    "Wrong email or password": "err_wrong_login",
    "An account with this email already exists": "err_email_taken",
    "A course named": "err_course_taken",
    "This course still has tasks": "err_course_has_tasks",
    "Not logged in": "err_session",
    "Set your free study hours first": "err_need_hours",
    "A timer is already running": "err_timer_running",
    "No timer is running": "err_no_timer",
    "The timer has run for only": "err_timer_shorter",
    "This task is already finished": "err_task_finished",
}

WEEKDAYS_HE = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]
MONTHS_HE = [
    "ינו׳", "פבר׳", "מרץ", "אפר׳", "מאי", "יוני",
    "יולי", "אוג׳", "ספט׳", "אוק׳", "נוב׳", "דצמ׳",
]  # fmt: skip


def language() -> str:
    return st.session_state.get("lang", "en")


def is_rtl() -> bool:
    return language() == "he"


def separator() -> str:
    """The dot between the parts of a line.

    In Hebrew each side gets an invisible right-to-left mark, so English runs
    (a task title next to a course name) keep their order instead of merging
    into one left-to-right run.
    """
    return "\u200f  ·  \u200f" if is_rtl() else "  ·  "


def t(key: str, **values) -> str:
    """The text for `key` in the current language, with {placeholders} filled in."""
    return TEXTS[key][language()].format(**values)


def date_time(moment: datetime) -> str:
    """'Wed 28 Oct, 18:00' in English; 'רביעי 28 אוק׳, 18:00' in Hebrew."""
    if language() == "he":
        weekday, month = WEEKDAYS_HE[moment.weekday()], MONTHS_HE[moment.month - 1]
        return f"{weekday} {moment.day} {month}, {moment:%H:%M}"
    return f"{moment:%a %d %b, %H:%M}"


def day_label(day: date) -> str:
    """'Sun 1 Nov' in English; 'ראשון 1 נוב׳' in Hebrew."""
    if language() == "he":
        return f"{WEEKDAYS_HE[day.weekday()]} {day.day} {MONTHS_HE[day.month - 1]}"
    return f"{day:%a} {day.day} {day:%b}"


def duration(hours: float) -> str:
    """Hours in words: '1 hour', '2.5 hours'; 'שעה', 'שעתיים וחצי' in Hebrew."""
    if language() == "he":
        whole, half = int(hours), hours % 1 >= 0.5
        words = {0: "", 1: "שעה", 2: "שעתיים"}.get(whole, f"{whole} שעות")
        if not words:
            return "חצי שעה" if half else "0 שעות"
        return f"{words} וחצי" if half else words
    return "1 hour" if hours == 1 else f"{hours:g} hours"


def study_time(minutes: int) -> str:
    """Measured time in words, to the minute: '1 hour 20 minutes', 'שעה ו-20 דקות'."""
    hours, rest = divmod(minutes, 60)
    if hours and rest in (0, 30):
        return duration(minutes / 60)
    if language() == "he":
        short = "דקה" if rest == 1 else f"{rest} דקות"
        joined = "ודקה" if rest == 1 else f"ו-{rest} דקות"
        return f"{duration(hours)} {joined}" if hours else short
    short = "1 minute" if rest == 1 else f"{rest} minutes"
    return f"{duration(hours)} {short}" if hours else short


def _problem_he(problem: str) -> str:
    field, _, message = problem.rpartition(": ")
    for english, hebrew in PROBLEMS_HE.items():
        if message.startswith(english):
            message = hebrew
    return f"{FIELDS_HE.get(field, field)}: {message}" if field else message


def error_message(exc: api.BackendError) -> str:
    """A backend error in the user's language."""
    if language() == "en":
        return str(exc)  # api.py's English message, unchanged
    if exc.code == "invalid":
        return t("please_fix") + "; ".join(
            _problem_he(p) for p in exc.details["problems"]
        )
    if exc.code == "backend_says":
        for start, key in BACKEND_MESSAGES.items():
            if exc.details["detail"].startswith(start):
                return t(key)
        return exc.details["detail"]
    return t(f"err_{exc.code}", **exc.details) if exc.code else str(exc)
