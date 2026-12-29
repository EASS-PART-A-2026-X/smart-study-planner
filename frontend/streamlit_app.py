"""Smart Study Planner: the page Streamlit runs. It loads the data and picks a screen."""

import html
from datetime import date

import streamlit as st

import account
import api
import dialogs
import finding
import import_view
import phone
import plan_view
import remember
import today_view
import views
from labels import color_css, course_colors
from texts import error_message, is_rtl, t

# "wide" lets each screen set its own width below: narrow for logging in,
# wider for the app so three course cards fit side by side.
st.set_page_config(
    page_title="Smart Study Planner",
    page_icon=":material/auto_stories:",
    layout="wide",
)

account.restore()  # first: it decides the screen and the language
remember.deliver()

# The theme (colours, font, round buttons) is in .streamlit/config.toml.
# This adds only what the theme cannot: the wide-spaced title and thin lines.
st.html(
    """
    <style>
      .wordmark { text-align: center; font-weight: 300; font-size: 2.3rem;
                  letter-spacing: .42em; text-transform: uppercase; margin-top: 1rem; }
      .wordmark.hero { font-size: 2.48rem; line-height: 1.5; margin-top: 12vh; }
      .gold-rule { width: 56px; height: 1px; background: #D4AF37; margin: .9rem auto 1.6rem; }
      .tagline { text-align: center; font-weight: 300; color: #7A7266; margin-bottom: 2rem; }
      .tagline.notice { color: #8A6A00; margin-bottom: .4rem; }
      /* Bright gold with dark letters: white ones are hard to read on it. */
      button[kind="primary"], button[kind="primaryFormSubmit"] {
        background: linear-gradient(180deg, #F0D889, #DDBB4C); border-color: #DDBB4C;
        color: #3B2F0B; }
      button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover {
        background: linear-gradient(180deg, #EBCF74, #D4AF37); border-color: #D4AF37;
        color: #3B2F0B; }
      /* A quiet button has no space at its sides, so Streamlit's focus ring, also shown
         when a window it opened closes, cuts its words. This one is drawn around them
         without moving anything. Buttons with only an icon keep the round one. */
      button[kind^="tertiary"]:is(:hover, :focus-visible, :active) { color: #8A6A00; }
      button[kind^="tertiary"]:focus-visible:has(p) { position: relative; box-shadow: none; }
      button[kind^="tertiary"]:focus-visible:has(p)::after {
        content: ""; position: absolute; inset: .15rem -.6rem; border-radius: 99rem;
        border: 2px solid #D4AF37; pointer-events: none; }
      [data-variant="segmented_control"][data-selected="true"],
      [data-variant="pills"][data-selected="true"] {
        color: #4F400F !important; background: #FBF1CF !important; }
      .user-email { font-size: .85rem; color: #7A7266; margin: 0; }
      [data-testid="stExpander"] details { border-width: 0 0 1px 0; border-radius: 0; }
      /* Streamlit's "Press Enter to submit form" and "16/254" hints inside text fields:
         noise for a user. max_chars still limits the length. */
      [data-testid="InputInstructions"] { display: none; }
      /* The top bars keep one layout in both languages: the user on the far left,
         the language switch on the far right. */
      .st-key-top-bar, .st-key-landing-bar { direction: ltr; }
      /* Only a script: it takes no room (see remember.py). */
      [data-testid="stLayoutWrapper"]:has(> .st-key-session-ticket) { position: absolute; }
    </style>
    """
)

# Jost has no Hebrew letters, so they come from Assistant, a light font that suits it.
# Its faces are added to the name "Jost" for these characters only, which reaches every
# widget without overriding any style. In Hebrew the digits come from it too: Jost's
# are heavier and looked bold between Hebrew words.
ASSISTANT = "https://fonts.gstatic.com/s/assistant/v24/2sDcZGJYnIjSi6H75xkz"
FACES = [("amW5O7w", "U+0590-05FF, U+20AA, U+FB1D-FB4F")]
if is_rtl():
    FACES.append(("aGW5", "U+0030-0039"))
st.html(
    "<style>"
    + "".join(
        f"@font-face {{ font-family: Jost; font-weight: {weight}; font-display: swap;"
        f" src: url({ASSISTANT}{name}.woff2) format('woff2'); unicode-range: {chars}; }}"
        for name, chars in FACES
        for weight in (300, 400, 500, 600)
    )
    + "</style>"
)

if is_rtl():
    # Hebrew reads right to left: the page and every dialog. The brand name stays
    # in English, and e-mail addresses and links stay left to right.
    st.html(
        """
        <style>
          [data-testid="stMain"], [role="dialog"] { direction: rtl; }
          .wordmark, .user-email, input[type="email"], code { direction: ltr; }
          /* Markdown sets each block's direction from its first letter, so an English
             course name would sit on the left of a Hebrew card. */
          [data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"] {
            text-align: right; }
          /* Assistant is lighter than Jost, so titles need one more step to stand out. */
          .today-title, .today-head > :first-child, .plan-head,
          [class*="-row-"] summary p > strong:first-child { font-weight: 600 !important; }
          /* Dates and times keep their digit order (27/10/2026, 09:00). */
          [data-testid="stDateInputField"], [data-testid="stTimeInputTimeDisplay"] {
            direction: ltr;
          }
          /* Streamlit's built-in "(required)" marker, in Hebrew. */
          [data-testid="stWidgetLabelRequired"] { font-size: 0; }
          [data-testid="stWidgetLabelRequired"]::after { content: "(חובה)"; font-size: .8rem; }
          /* The two switches lay out left to right, so their rounded ends stay on the
             outside; the views are listed in reverse below, so "By course" stays first
             when read from the right. */
          .st-key-lang-picker, .st-key-view, .st-key-page,
          .st-key-import-kind { direction: ltr; }
          .st-key-import-kind [data-testid="stButtonGroup"] { align-items: flex-end; }
          .st-key-import-kind p { direction: rtl; }
          /* The file field's built-in English, in Hebrew. */
          [data-testid="stFileUploaderDropzone"] > span button p,
          [data-testid="stFileUploaderDropzoneInstructions"] span { font-size: 0; }
          [data-testid="stFileUploaderDropzone"] > span button p::after {
            content: "בחירת קובץ"; font-size: .88rem; }
          [data-testid="stFileUploaderDropzoneInstructions"] span::after {
            content: "PDF, עד 5 מגה"; font-size: .8rem; }
        </style>
        """
    )

if not account.is_logged_in():
    # Drawn only before logging in, so these larger sizes never reach the app itself.
    # In rem, so they follow theme.baseFontSize (20 px).
    st.html(
        """
        <style>
          [data-testid="stMainBlockContainer"] {
            /* Leave room for the fixed header, including enlarged browser text. */
            max-width: 736px; padding-top: 4.5rem; padding-bottom: 1rem;
          }
          [data-testid="stVerticalBlock"] { gap: .6rem; }
          [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
            gap: 0;
          }
          /* Center the complete welcome/form block in the usable viewport.
             min-height lets short windows scroll instead of clipping content. */
          .st-key-landing-content {
            min-height: calc(100dvh - 5.5rem);
            justify-content: center;
          }
          .wordmark.hero { margin-top: 0; line-height: 1.25; }
          .gold-rule { margin: .7rem auto 1rem; }
          .tagline { margin-bottom: 1rem; }
          /* Keep the switch above Streamlit's header without occupying a row. */
          .st-key-landing-bar {
            position: fixed; top: .5rem; right: 3.5rem; width: auto;
            z-index: 1000001;
          }
          @media (max-width: 600px) {
            .wordmark.hero { font-size: 1.7rem; letter-spacing: .18em; }
            [data-variant="segmented_control"],
            [data-testid="stTextInput"] button { min-height: 44px; }
          }
          .tagline { font-size: 0.96rem; }
          [data-testid="stWidgetLabel"] p { font-size: 0.88rem; }
          [data-testid="stTextInput"] input { font-size: 0.92rem; min-height: 2.43rem; }
          .stButton button, [data-testid="stFormSubmitButton"] button { min-height: 2.48rem; }
          .stButton button p, [data-testid="stFormSubmitButton"] button p { font-size: 0.88rem; }
        </style>
        """
    )
    with st.container(key="landing-bar"):
        account.language_switch()
    with st.container(key="landing-content"):
        st.html(
            '<div class="wordmark hero">Smart Study Planner</div><div class="gold-rule"></div>'
        )
        if notice := st.session_state.pop("notice", None):
            st.html(f'<p class="tagline notice">{html.escape(notice)}</p>')
        account.landing()
    st.stop()

# Far left: who is logged in, with Log out right beside it. Far right: the language.
with st.container(key="top-bar"):
    user_col, switch_col = st.columns([3, 1], vertical_alignment="center")
with user_col, st.container(horizontal=True, vertical_alignment="center", gap="medium"):
    # html, because Markdown would turn the address into a mailto link
    st.html(
        f'<p class="user-email">{html.escape(st.session_state["email"])}</p>',
        width="content",
    )
    if st.button(
        t("log_out"), key="log-out", type="tertiary", icon=":material/logout:"
    ):
        account.log_out()
with switch_col, st.container(horizontal=True, horizontal_alignment="right"):
    account.language_switch()
    account.menu()

st.html(
    """
    <style>
      [data-testid="stMainBlockContainer"] { max-width: 1320px; }
      /* The "+" card for a new course: one large, thin gold plus that fills it. */
      .st-key-new-course button { min-height: 11rem; }
      .st-key-new-course button p { font-size: 6rem; font-weight: 200; line-height: 1;
                                    color: #D4AF37; }
      .st-key-new-course button:hover p { color: #B8921E; }
      /* The study plan's "out of date" note, with its one update button. */
      .st-key-plan-outdated { background: #FDF7E3; border-radius: .7rem;
                              padding: .5rem .5rem .5rem .9rem; }
      .st-key-plan-outdated p { color: #4F400F; margin: 0; }
      /* The user's own words read in their own direction, whatever the interface's is. */
      .st-key-change-text textarea { unicode-bidi: plaintext; }
      [class*="st-key-change-"][class*="-item"] {
        border-bottom: 1px solid #E9E1D1; padding-bottom: .3rem; }
      [class*="st-key-change-"] [data-testid="stExpander"] details { border: 0; }
      /* Today */
      .st-key-today-card { background: #FDF9EC; border-radius: 1rem; gap: .5rem;
                           padding: .9rem 1rem; margin: .4rem 0 .8rem; }
      .today-head { display: flex; flex-wrap: wrap; justify-content: space-between;
                    align-items: baseline; gap: .2rem 1rem; font-weight: 500; }
      .today-title { font-size: .92rem; font-weight: 500; line-height: 1.3; }
      .today-meta { font-size: .76rem; font-weight: 400; color: #6B655C; }
      [class*="-today-"][class*="st-key-c"] {
        background: #fff; border-radius: .7rem; padding: .5rem .8rem;
        border-inline-start: .45rem solid var(--course); }
      /* The clock: --sec grows by one each second, and the counters show it.
         3C is an escaped less-than sign: Streamlit drops a style that has a tag in it. */
      @property --sec { syntax: "\\3C integer>"; initial-value: 0; inherits: true; }
      @keyframes tick { from { --sec: 0; } to { --sec: 360000; } }
      .clock { direction: ltr; font-size: 1.1rem; font-variant-numeric: tabular-nums;
               animation: tick 360000s steps(360000) forwards; }
      .clock::after {
        counter-reset: h calc(round(down, var(--sec) / 3600, 1))
                       m calc(mod(round(down, var(--sec) / 60, 1), 60))
                       s calc(mod(var(--sec), 60));
        content: counter(h, decimal-leading-zero) ":" counter(m, decimal-leading-zero)
                 ":" counter(s, decimal-leading-zero); }
      /* The import window: one item under another, facts and doubts as small tags. */
      [class*="st-key-import-"][class*="-item"] {
        border-bottom: 1px solid #E9E1D1; padding-bottom: .4rem; gap: .2rem; }
      [class*="-item"] [data-testid="stExpander"] details { border: 0; }
      /* A pasted text reads in its own direction, whatever the interface's is. */
      .st-key-import-text textarea { unicode-bidi: plaintext; }
      .tags { display: flex; flex-wrap: wrap; gap: .3rem; }
      .tag { font-size: .74rem; border-radius: 1rem; padding: .1rem .6rem;
             background: #F6F3EC; color: #4F493F; }
      .tag.warn { background: #FBF1CF; color: #6B4A00; }
      /* Search and filters share a line with the calendar export. */
      [data-testid="stLayoutWrapper"]:has(> .st-key-find) { flex: 1 1 60%; }
      .st-key-find > [data-testid="stLayoutWrapper"], .st-key-find > .st-key-filters { flex: none; width: auto; }
      .st-key-find > .st-key-find-text { flex: 0 1 20rem; }
      .st-key-find [data-testid="stTextInput"] input { font-size: .85rem; }
      [data-variant="pills"] { height: auto; max-width: 100%; }
      [data-variant="pills"] :is(p, [data-testid="stMarkdownContainer"]) {
        white-space: normal; overflow: visible; text-align: start; }
      .st-key-found p { font-size: .85rem; color: #6B655C; }
      .st-key-found button p { color: inherit; }
      /* A task: the course's color at the start, the title over a quiet line, and
         the due date at the end. */
      [class*="-row-"][class*="st-key-c"], [class*="-head-"][class*="st-key-c"] {
        border-inline-start: .45rem solid var(--course); padding-inline-start: .6rem; }
      [class*="-row-"] summary p { display: grid; grid-template-columns: 1fr auto;
                                   column-gap: 1rem; align-items: center; }
      [class*="-row-"] summary p > strong:first-child { font-weight: 500; }
      [class*="-row-"] summary p > :nth-child(2) { grid-row: 2; font-size: .78rem; }
      [class*="-row-"] summary p > :nth-child(3) { grid-area: 1 / 2 / 3 / 3;
                                                   font-size: .85rem; }
      /* In a course card or on a phone the date goes under the title instead. */
      [class*="-row-"][class*="st-key-c"] { container-type: inline-size; }
      @container (max-width: 24rem) {
        [class*="-row-"] summary p { grid-template-columns: 1fr; }
        [class*="-row-"] summary p > :nth-child(3) { grid-area: auto; }
      }
      [class*="-row-"] summary > span, [class*="-row-"] summary [data-testid="stMarkdownContainer"] {
        width: 100%; }
    </style>
    """
)
st.html(f"<style>{color_css()}</style>" + phone.STYLE)
with st.container(key="brand"):
    st.html(
        '<div class="wordmark">Smart Study Planner</div><div class="gold-rule"></div>'
    )

PAGES = {"tasks": "page_tasks", "plan": "page_plan"}
VIEWS = {"course": "view_course", "urgency": "view_urgency"}

# The two screens, centered under the name: what each holds is its label.
with st.container(horizontal=True, horizontal_alignment="center"):
    page = st.segmented_control(
        t("page"),
        list(reversed(PAGES)) if is_rtl() else list(PAGES),
        default="tasks",
        format_func=lambda code: t(PAGES[code]),
        key="page",
        label_visibility="collapsed",
    )
page = page or "tasks"  # clicking the selected option again clears it

# Always takes one place on the page. If it came and went, everything under it would
# move by one, and Streamlit would draw it anew and close any open details.
with st.container():
    if notice := st.session_state.pop("notice", None):
        st.success(notice)

if page == "plan":
    plan_view.plan_page()
    st.stop()

backend = account.backend()
try:
    with st.spinner(t("loading")):
        finding.restore()
        view = st.session_state["last-view"]
        courses = backend.list_courses()
        if view == "course":
            groups = backend.list_tasks_by_course()
            tasks = [task for group in groups for task in group["tasks"]]
        else:
            tasks = backend.list_tasks()
        plan = backend.get_plan()
        study = backend.study_today()
except api.NotLoggedIn:
    account.end_session("session_ended")
except api.BackendError as exc:
    st.error(error_message(exc))
    st.stop()  # nothing else on this page works without the backend

today = date.today()
colors = course_colors(courses)
running = study["running"]
if tasks:
    today_view.today_card(plan, study, tasks, colors, today)

with st.container(
    key="tasks-bar",
    horizontal=True,
    horizontal_alignment="distribute",
    vertical_alignment="center",
):
    finding.view_switch(VIEWS, list(reversed(VIEWS)) if is_rtl() else list(VIEWS))
    with st.container(horizontal=True, width="content", gap="small"):
        if courses and st.button(
            t("import"), key="import-open", icon=":material/description:"
        ):
            dialogs.open_dialog("import")
        if st.button(
            t("add_task"), key="add-task", type="primary", icon=":material/add:"
        ):
            dialogs.open_dialog("add-task")
    wanted = finding.bar(courses) if tasks else finding.Wanted()
    views.calendar_button(tasks)

shown = [task for task in tasks if wanted.fits(task)]
# Always takes one place on the page, like the notice above.
with st.container():
    if wanted != finding.Wanted():
        finding.summary(len(shown), len(tasks))

if view == "course":
    views.course_grid(groups, wanted, colors, today, timer_on=running is not None)
elif shown or not tasks:  # otherwise "no match" is said above
    views.urgency_view(
        shown, courses, colors, today, running is not None, bool(wanted.words)
    )

if st.session_state.get("dialog", {}).get("name") == "import":
    dialogs.open_as("dlg_import", import_view.window, courses, width="medium")
else:
    dialogs.show_open(courses, tasks, running)
