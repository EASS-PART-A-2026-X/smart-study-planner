"""The phone layout: the same page and the same widgets, arranged for a narrow screen.

Only CSS. Streamlit itself puts columns one under another below 640 px, so the phone
layout starts there too. The first media query keeps the wide screen as it was.
"""

STYLE = """
<style>
  /* The account menu is for phones: a wide screen shows the email and Log out. */
  @media (min-width: 640.02px) {
    [data-testid="stLayoutWrapper"]:has(> .st-key-account-menu) { display: none; }
    .st-key-cal-open .stButton { text-align: end; }
    .st-key-cal-open button { width: auto; }
    [class*="st-key-today-log-"] span:has(> [data-testid="stIconMaterial"]) {
      display: none; }
  }

  @media (max-width: 640px) {
    html { font-size: 17px; }
    /* Below 16 px an iPhone zooms the page in when a field is touched. */
    input, textarea { font-size: 16px !important; }
    /* Streamlit's own bar is empty here but for its menu (print, about). */
    [data-testid="stHeader"] { background: none; }
    [data-testid="stHeader"], [data-testid="stHeader"] * { pointer-events: none; }
    [data-testid="stMainMenu"] { display: none; }
    [data-testid="stMainBlockContainer"] { padding: .7rem 1rem 3rem; }
    [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] { gap: .7rem; }

    /* Room for a finger: 44 px. */
    .stButton button, .stFormSubmitButton button, .stDownloadButton button,
    .stLinkButton a, [data-testid="stPopoverButton"],
    [data-variant="segmented_control"], [data-variant="pills"],
    [data-testid="stExpander"] summary,
    [data-testid="stNumberInputStepDown"], [data-testid="stNumberInputStepUp"],
    [role="dialog"] > button[aria-label="Close"] { min-height: 44px; min-width: 44px; }

    [role="dialog"] > button[aria-label="Close"] { margin-right: -12px; }
    [role="dialog"] [data-testid="stCheckbox"] label { min-height: 44px; align-items: center; }
    /* The small "?" keeps its size, but answers a touch around it. */
    [data-testid="stTooltipIcon"] button { position: relative; }
    [role="dialog"] [data-testid="stTooltipIcon"] button::after {
      content: ""; position: absolute; inset: -14px; }

    /* One row: the name, the other language, the account. */
    .st-key-top-bar [data-testid="stColumn"]:has(.st-key-log-out) { display: none; }
    .st-key-top-bar { min-height: 44px; }
    [data-testid="stLayoutWrapper"]:has(> .st-key-account-menu) { display: flex; }
    .st-key-top-bar [data-testid="stHorizontalBlock"] { gap: .5rem; flex-wrap: nowrap; }
    .st-key-top-bar [data-testid="stHorizontalBlock"] { justify-content: flex-end; }
    .st-key-top-bar [data-testid="stLayoutWrapper"]:has(> .st-key-account-menu),
    .st-key-account-menu { width: auto; flex: none; }
    .st-key-lang-picker [data-variant="segmented_control"][data-selected="true"] {
      display: none; }
    .st-key-lang-picker [data-variant="segmented_control"] {
      border: 1px solid #E9E1D1 !important; border-radius: 2rem !important;
      margin: 0 !important; }
    .st-key-account-menu [data-testid="stPopoverButton"] {
      width: 44px; height: 44px; padding: 0; border: 0; background: #FBF1CF;
      color: #4F400F; }
    .st-key-account-menu [data-testid="stPopoverButton"] > * { position: absolute; }
    .st-key-account-menu [data-testid="stPopoverButton"] [data-testid="stIconMaterial"] {
      display: none; }  /* the arrow */
    .user-email { overflow-wrap: anywhere; }
    [data-testid="stLayoutWrapper"]:has(> .st-key-brand) {
      position: absolute; top: .7rem; left: 1rem; width: auto; z-index: 1; }
    .st-key-brand .wordmark { margin: 0; line-height: 44px; font-size: .8rem;
                              font-weight: 400; letter-spacing: .13em; white-space: nowrap; }
    .st-key-brand .gold-rule { display: none; }

    /* The two switches: full width, in two halves. */
    .st-key-page, .st-key-view {
      width: 100% !important; max-width: none; flex: 1 1 100%; }
    .st-key-page :is([data-testid="stButtonGroup"], [data-testid="stButtonGroup"] > div),
    .st-key-view :is([data-testid="stButtonGroup"], [data-testid="stButtonGroup"] > div) {
      width: 100%; max-width: none; }
    .st-key-page [data-variant="segmented_control"],
    .st-key-view [data-variant="segmented_control"] {
      flex: 1 1 auto; padding-inline: .3rem; justify-content: center; }
    .st-key-page p, .st-key-view p { font-size: .92rem; white-space: nowrap; }

    /* Buttons shown by their icon; the words stay for screen readers. */
    [class*="st-key-today-log-"] [data-testid="stMarkdownContainer"],
    [class*="st-key-timer-start-"] [data-testid="stMarkdownContainer"],
    .st-key-add-task [data-testid="stMarkdownContainer"],
    .st-key-account-menu [data-testid="stPopoverButton"] [data-testid="stMarkdownContainer"] {
      position: absolute; width: 1px; height: 1px; overflow: hidden;
      clip-path: inset(50%); white-space: nowrap; }

    [class*="st-key-today-log-"] button::after { inset: 0 !important; }  /* a round ring */

    /* Today: a task and its two buttons on one row. */
    .st-key-today-card { padding: .7rem .6rem; margin: 0; }
    .st-key-today-card > [data-testid="stLayoutWrapper"] > div { row-gap: 0; }
    [class*="-today-"][class*="st-key-c"] { flex-wrap: nowrap; gap: .3rem;
                                            padding: .35rem .5rem .35rem .7rem; }
    [class*="st-key-timer-start-"] button { width: 44px; padding: 0; }

    /* Switch and the round "+" on one row, the two quieter actions under it. */
    .st-key-tasks-bar[data-testid] {
      display: grid; grid-template-columns: max-content auto 1fr 48px;
      grid-template-areas: "view view view add" "import cal cal cal" "find find find find";
      column-gap: 1rem; row-gap: .2rem; }
    .st-key-tasks-bar > [data-testid="stLayoutWrapper"]:not(:has(> .st-key-find)),
    .st-key-tasks-bar > [data-testid="stLayoutWrapper"] > div:not(.st-key-find) {
      display: contents; }
    [data-testid="stLayoutWrapper"]:has(> .st-key-find) { grid-area: find; }
    .st-key-view { grid-area: view; }
    .st-key-import-open { grid-area: import; }
    .st-key-cal-open { grid-area: cal; }
    .st-key-find { flex-wrap: nowrap; }
    .st-key-find > .st-key-find-text { flex: 1 1 0; min-width: 0; }
    .st-key-find input { min-height: 44px; }
    .st-key-add-task { grid-area: add; }
    .st-key-add-task button { width: 48px; height: 48px; padding: 0; }
    .st-key-add-task [data-testid="stIconMaterial"] { font-size: 1.7rem; }
    .st-key-import-open button { border: 0; padding: 0; background: none; }
    .st-key-import-open, .st-key-cal-open { width: max-content !important; }
    .st-key-import-open button p, .st-key-cal-open button p { font-size: .9rem; }

    /* A task: a circle that is easy to hit, and the date at the end of the line. */
    [class*="-row-"][class*="st-key-c"] { gap: .1rem; padding-inline-start: .1rem;
                                          align-items: flex-start; }
    [class*="-row-"][class*="st-key-c"] > [data-testid="stElementContainer"] {
      flex: 0 0 44px; width: 44px; margin-top: .5rem; text-align: center; }
    [class*="-row-"][class*="st-key-c"] > [data-testid="stElementContainer"] p {
      line-height: 44px; text-align: center; }
    [class*="-row-"] summary p { grid-template-columns: 1fr auto !important; column-gap: .6rem; }
    [class*="-row-"] summary p > :nth-child(3) { grid-area: 1 / 2 / 3 / 3 !important; }
    [class*="st-key-done-"] [data-testid="stIconMaterial"],
    [class*="st-key-undo-"] [data-testid="stIconMaterial"] { font-size: 1.6rem; }

    /* The week: one day under another, the hours at the end of each line. */
    .plan-week { grid-template-columns: 1fr; }
    .plan-day { display: grid; grid-template-columns: 1fr auto; align-items: baseline;
                column-gap: .8rem; }
    .plan-head { font-size: .95rem; }
    .plan-free { font-size: .82rem; margin: 0; }
    .plan-block { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr auto;
                  align-items: center; column-gap: .8rem; padding: .45rem .65rem; }
    .plan-title { font-size: .95rem; }
    .plan-meta { font-size: .82rem; }
    .plan-block > :last-child { grid-area: 1 / 2 / 3 / 3; }
    .st-key-plan-bar { gap: .2rem 1.4rem; justify-content: flex-start; }

    /* Free hours: two days on a row instead of seven long fields. */
    [role="dialog"] [data-testid="stHorizontalBlock"]:has([class*="st-key-hours-"]) {
      gap: .6rem; }
    [role="dialog"] [data-testid="stColumn"]:has([class*="st-key-hours-"]) {
      min-width: calc(50% - .3rem); flex: 1 1 calc(50% - .3rem); }
  }
</style>
"""


def initial(email: str) -> str:
    """The letter on the account button. The empty text after the slash keeps it out
    of the button's name, which is the word "Account"."""
    letter = email[:1].upper()
    if not letter.isalnum():
        letter = "@"
    return (
        "<style>.st-key-account-menu [data-testid='stPopoverButton']::before "
        f'{{ content: "{letter}" / ""; font-weight: 500; }}</style>'
    )
