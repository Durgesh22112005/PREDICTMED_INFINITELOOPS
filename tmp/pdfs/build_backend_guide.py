from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak,
    Table, TableStyle, Flowable, KeepTogether, HRFlowable,
)


OUT = Path("output/pdf/PredictMed_Backend_Presentation_Guide_Reviewed.pdf")
OUT.parent.mkdir(parents=True, exist_ok=True)

NAVY = colors.HexColor("#10243A")
BLUE = colors.HexColor("#1F5A80")
TEAL = colors.HexColor("#18A6A6")
PALE = colors.HexColor("#EAF4F6")
INK = colors.HexColor("#223447")
MUTED = colors.HexColor("#607386")
LINE = colors.HexColor("#D8E2EA")
WHITE = colors.white
GOLD = colors.HexColor("#F2B84B")

PAGE_W, PAGE_H = letter
LEFT = RIGHT = 48
TOP = 55
BOTTOM = 48
CONTENT_W = PAGE_W - LEFT - RIGHT

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="CoverTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=29, leading=34, textColor=WHITE, alignment=TA_LEFT, spaceAfter=16))
styles.add(ParagraphStyle(name="CoverSub", parent=styles["Normal"], fontName="Helvetica", fontSize=13, leading=19, textColor=colors.HexColor("#D5E6F0"), spaceAfter=8))
styles.add(ParagraphStyle(name="H1x", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=21, leading=25, textColor=NAVY, spaceBefore=2, spaceAfter=11, keepWithNext=True))
styles.add(ParagraphStyle(name="H2x", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=BLUE, spaceBefore=10, spaceAfter=5, keepWithNext=True))
styles.add(ParagraphStyle(name="H3x", parent=styles["Heading3"], fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=TEAL, spaceBefore=7, spaceAfter=3, keepWithNext=True))
styles.add(ParagraphStyle(name="Bodyx", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.2, leading=13.5, textColor=INK, spaceAfter=6))
styles.add(ParagraphStyle(name="Smallx", parent=styles["BodyText"], fontName="Helvetica", fontSize=7.7, leading=10, textColor=MUTED, spaceAfter=3))
styles.add(ParagraphStyle(name="Cell", parent=styles["BodyText"], fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=INK, spaceAfter=0))
styles.add(ParagraphStyle(name="CellCode", parent=styles["BodyText"], fontName="Courier", fontSize=6.8, leading=8.6, textColor=NAVY, splitLongWords=True, spaceAfter=0))
styles.add(ParagraphStyle(name="CellHead", parent=styles["BodyText"], fontName="Helvetica-Bold", fontSize=7.5, leading=9, textColor=WHITE, spaceAfter=0))
styles.add(ParagraphStyle(name="Callout", parent=styles["BodyText"], fontName="Helvetica-Bold", fontSize=9.4, leading=13.4, textColor=NAVY, leftIndent=8, rightIndent=8, spaceAfter=0))
styles.add(ParagraphStyle(name="Quote", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.6, leading=14, textColor=INK, leftIndent=10, rightIndent=8, spaceAfter=0))
styles.add(ParagraphStyle(name="CodeBlock", parent=styles["Code"], fontName="Courier", fontSize=7.7, leading=10.5, textColor=colors.HexColor("#D8F2EF"), backColor=NAVY, borderPadding=8, leftIndent=6, rightIndent=6, spaceAfter=6))


def P(text, style="Bodyx"):
    return Paragraph(text, styles[style])


def bullet(text):
    return Paragraph("<font color='#18A6A6'>•</font>&nbsp;&nbsp;" + text, styles["Bodyx"])


def callout(text, color=PALE):
    t = Table([[P(text, "Callout")]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), color),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LINEBEFORE", (0, 0), (0, -1), 3, TEAL),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return t


def endpoint_table(rows, widths=(52, 190, 180, 94)):
    data = [[P("METHOD", "CellHead"), P("ENDPOINT", "CellHead"), P("WHAT IT DOES", "CellHead"), P("ACCESS", "CellHead")]]
    for method, path, purpose, access in rows:
        data.append([P(escape(method), "Cell"), P(escape(path), "CellCode"), P(purpose, "Cell"), P(access, "Cell")])
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.35, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, colors.HexColor("#F5F8FA")]),
    ]))
    return t


class StepFlow(Flowable):
    """Two-row, numbered process diagram. Nodes are drawn as vector shapes."""
    def __init__(self, steps, width=CONTENT_W, node_h=47, gap=8):
        super().__init__()
        self.steps = steps
        self.width = width
        self.node_h = node_h
        self.gap = gap
        self.cols = 4
        self.rows = (len(steps) + self.cols - 1) // self.cols
        self.height = self.rows * node_h + (self.rows - 1) * 23
        self._font = "Helvetica"

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return self.width, self.height

    def draw(self):
        c = self.canv
        n = self.cols
        box_w = (self.width - (n - 1) * self.gap) / n
        for idx, (title, sub) in enumerate(self.steps):
            row, col = divmod(idx, n)
            if row % 2 == 1:
                col = n - 1 - col
            x = col * (box_w + self.gap)
            y = self.height - (row + 1) * self.node_h - row * 23
            c.setFillColor(PALE if idx % 2 == 0 else colors.HexColor("#F1F5F8"))
            c.setStrokeColor(TEAL if idx in (0, len(self.steps)-1) else LINE)
            c.setLineWidth(1.2)
            c.roundRect(x, y, box_w, self.node_h, 7, fill=1, stroke=1)
            c.setFillColor(TEAL if idx in (0, len(self.steps)-1) else BLUE)
            c.circle(x + 14, y + self.node_h - 13, 8, fill=1, stroke=0)
            c.setFillColor(WHITE)
            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(x + 14, y + self.node_h - 16, str(idx + 1))
            c.setFillColor(NAVY)
            c.setFont("Helvetica-Bold", 7.2)
            title_lines = title.split("\n")[:2]
            ty = y + self.node_h - 13
            for line in title_lines:
                c.drawString(x + 27, ty, line)
                ty -= 9
            c.setFillColor(MUTED)
            c.setFont("Helvetica", 6.4)
            c.drawString(x + 8, y + 10, sub[:43])
        # connectors, including the turn-around connector between rows
        c.setStrokeColor(TEAL)
        c.setLineWidth(1.15)
        for idx in range(len(self.steps)-1):
            r1 = idx // n
            r2 = (idx + 1) // n
            if r1 == r2:
                col1 = idx % n if r1 % 2 == 0 else n - 1 - (idx % n)
                y = self.height - (r1 + 1) * self.node_h - r1 * 23 + self.node_h/2
                if r1 % 2 == 0:
                    x1 = col1 * (box_w + self.gap) + box_w
                    x2 = x1 + self.gap
                    c.line(x1, y, x2-2, y)
                    c.line(x2-5, y+3, x2-2, y)
                    c.line(x2-5, y-3, x2-2, y)
                else:
                    x1 = col1 * (box_w + self.gap)
                    x2 = x1 - self.gap
                    c.line(x1, y, x2+2, y)
                    c.line(x2+5, y+3, x2+2, y)
                    c.line(x2+5, y-3, x2+2, y)
            else:
                # down-turn from the right end of row one into the reverse row
                y1 = self.height - (r1 + 1) * self.node_h - r1 * 23
                y2 = self.height - (r2 + 1) * self.node_h - r2 * 23 + self.node_h
                x = self.width - box_w/2
                c.line(x, y1, x, y2)
                c.line(x-3, y2+5, x, y2)
                c.line(x+3, y2+5, x, y2)


class MiniRequestDiagram(Flowable):
    def __init__(self, width=CONTENT_W, height=82):
        super().__init__(); self.width=width; self.height=height
    def draw(self):
        c=self.canv
        labels=[("1. APP REQUEST", "method + URL + data"), ("2. CHECKS", "format + identity + role"), ("3. BACKEND WORK", "route + service logic"), ("4. RESPONSE", "result or clear error")]
        gap=12; w=(self.width-gap*3)/4; y=20; h=49
        for i,(a,b) in enumerate(labels):
            x=i*(w+gap)
            c.setFillColor(PALE if i%2==0 else colors.HexColor("#F4F7F9")); c.setStrokeColor(LINE)
            c.roundRect(x,y,w,h,6,fill=1,stroke=1)
            c.setFillColor(NAVY); c.setFont("Helvetica-Bold",7.5); c.drawCentredString(x+w/2,y+31,a)
            c.setFillColor(MUTED); c.setFont("Helvetica",6.5); c.drawCentredString(x+w/2,y+16,b)
            if i<3:
                c.setStrokeColor(TEAL); c.line(x+w+2,y+h/2,x+w+gap-3,y+h/2)
                c.line(x+w+gap-6,y+h/2+3,x+w+gap-3,y+h/2); c.line(x+w+gap-6,y+h/2-3,x+w+gap-3,y+h/2)


class GuideDoc(BaseDocTemplate):
    def __init__(self, filename, **kwargs):
        super().__init__(filename, pagesize=letter, leftMargin=LEFT, rightMargin=RIGHT, topMargin=TOP, bottomMargin=BOTTOM, **kwargs)
        frame=Frame(LEFT, BOTTOM, CONTENT_W, PAGE_H-TOP-BOTTOM, id="normal", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(id="main", frames=[frame], onPage=self.decorate)])
    def decorate(self, canvas, doc):
        canvas.saveState()
        if doc.page > 1:
            canvas.setStrokeColor(LINE); canvas.setLineWidth(.5)
            canvas.line(LEFT, PAGE_H-34, PAGE_W-RIGHT, PAGE_H-34)
            canvas.setFont("Helvetica-Bold", 7.5); canvas.setFillColor(NAVY)
            canvas.drawString(LEFT, PAGE_H-26, "PREDICTMED  /  BACKEND PRESENTATION GUIDE")
            canvas.setFont("Helvetica", 7.2); canvas.setFillColor(MUTED)
            canvas.drawRightString(PAGE_W-RIGHT, PAGE_H-26, "Team handout")
            canvas.line(LEFT, 33, PAGE_W-RIGHT, 33)
            canvas.setFont("Helvetica", 7); canvas.setFillColor(MUTED)
            canvas.drawString(LEFT, 21, "Project-specific guide | Confirm current capabilities before external claims")
            canvas.drawRightString(PAGE_W-RIGHT, 21, f"{doc.page}")
        canvas.restoreState()


story=[]

# Cover
cover=Table([[P("PREDICTMED", "CoverSub")], [P("Backend presentation guide", "CoverTitle")], [P("A team handout for explaining the project clearly to clients and investors", "CoverSub")]], colWidths=[CONTENT_W], rowHeights=[28, 68, 52])
cover.setStyle(TableStyle([
    ("BACKGROUND", (0,0),(-1,-1), NAVY),
    ("LEFTPADDING",(0,0),(-1,-1),25), ("RIGHTPADDING",(0,0),(-1,-1),25),
    ("TOPPADDING",(0,0),(-1,-1),8), ("BOTTOMPADDING",(0,0),(-1,-1),8),
    ("LINEBELOW",(0,0),(-1,0),3,TEAL),
]))
story += [Spacer(1, 64), cover, Spacer(1, 24), P("Three ways to explain the same backend", "H2x")]
cards=[
    [P("01  FROM SCRATCH", "H3x"), P("Give a non-technical listener a clear picture of what a backend is and why this one exists.", "Bodyx")],
    [P("02  THROUGH THE APIs", "H3x"), P("Walk through the actual API groups, how requests work, and which operations are available.", "Bodyx")],
    [P("03  AS A PRESENTATION", "H3x"), P("Use a step-by-step story to explain what happens when a care team submits patient and lab information.", "Bodyx")],
]
ct=Table(cards, colWidths=[142, CONTENT_W-142])
ct.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#F4F8FA")),("GRID",(0,0),(-1,-1),.45,LINE),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),9),("RIGHTPADDING",(0,0),(-1,-1),9),("TOPPADDING",(0,0),(-1,-1),7),("BOTTOMPADDING",(0,0),(-1,-1),3)]))
story += [ct, Spacer(1, 18), callout("Purpose: help every presenter explain the current backend accurately, in plain language, without overpromising clinical or machine-learning capabilities."), Spacer(1, 22), P("Prepared from the PredictMed backend routes, schemas, services, models, and project README.", "Smallx"), PageBreak()]

# How to use
story += [P("How to use this guide", "H1x"), P("This document combines the three explanation styles developed for the project. Presenters can use Part 1 to build their own understanding, Part 2 when someone asks how the APIs work, and Part 3 as a ready-to-speak client or investor narrative.", "Bodyx"), P("A simple mental model", "H2x")]
story += [MiniRequestDiagram(), Spacer(1, 8), P("An API is a defined service counter between the application and the backend. The backend checks each request, performs the relevant work, saves or reads records, and sends a response back.", "Bodyx")]
story += [P("The main parts, without jargon", "H2x")]
parts=[
    ("Application", "The screen or system a person uses. It sends a request and displays the result."),
    ("API route", "A named doorway for an action, such as getting a patient or uploading a CSV."),
    ("Schema", "A form definition that says which fields and data types a request or response can contain."),
    ("Service", "Reusable backend logic that carries out a task such as CSV processing or trend calculation."),
    ("Database", "The structured record store for users, patients, observations, validation, and workflow history."),
    ("Migration", "A versioned instruction for safely changing the database structure as the project evolves."),
]
t=Table([[P("PART", "CellHead"),P("PLAIN-LANGUAGE MEANING", "CellHead")]]+[[P(a,"Cell"),P(b,"Cell")] for a,b in parts],colWidths=[115,CONTENT_W-115],repeatRows=1)
t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("GRID",(0,0),(-1,-1),.35,LINE),("ROWBACKGROUNDS",(0,1),(-1,-1),[WHITE,colors.HexColor("#F5F8FA")]),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
story += [t, Spacer(1, 10), callout("The project is a backend codebase. In this workspace, the backend folder contains the API and its supporting code; a user-facing frontend was not part of the files reviewed for this guide."), PageBreak()]

# Part 1
story += [P("PART 1  |  Explain it from scratch", "H1x"), P("Use this section when the listener has little software-development background. Start with the purpose, then explain the journey information takes through the system.", "Bodyx"), P("A ready-to-speak foundation", "H2x")]
story += [P("“The backend is the part of PredictMed that works behind the application. It receives requests from the app, checks that the request is allowed and correctly formed, performs the requested work, stores or retrieves the relevant records, and sends the result back. It is the operating layer that connects people, data, and workflow.”", "Quote"), Spacer(1, 9), P("A useful analogy", "H2x"), P("“Think of the application as a reception desk and the backend as the operations team behind it. The reception desk passes a request to the right department. The backend checks the request, looks up or updates the records, performs any needed checks, and returns a clear result. The database is the organized filing system the operations team uses.”", "Quote"), P("What the project supports", "H2x")]
for x in [
    "User accounts, sign-in, and role-based permissions.",
    "Patient records, diagnoses, individual lab observations, and CSV lab uploads.",
    "Data-quality validation, issue reports, quarantine, and recorded corrections.",
    "Patient timelines and descriptive features calculated from observations.",
    "Dataset import and optional machine-learning training, evaluation, prediction, and explanation workflows.",
    "Specialist programmed agents, ordered orchestration, human-review cases, care gaps, follow-up records, and monitoring.",
]: story.append(bullet(x))
story += [P("The system journey at a glance", "H2x"), StepFlow([
    ("SIGN IN", "Confirm identity and role"),
    ("SUBMIT", "App sends a request"),
    ("CHECK", "Validate input and access"),
    ("STORE", "Link to the right patient"),
    ("ASSESS", "Run data-quality checks"),
    ("SUMMARIZE", "Calculate what is supported"),
    ("REVIEW", "Human examines evidence"),
    ("RESPOND", "Return result to app"),
]), Spacer(1,8), callout("Machine-learning outputs depend on a suitable verified dataset and a trained model. Human review remains part of the workflow; the backend does not independently approve a clinical review case."), PageBreak()]

# Part 2 request mechanics and auth
story += [P("PART 2  |  Explain the APIs", "H1x"), P("An API is a published set of operations the application can call. Every route sits under the common prefix `/api/v1`. Locally, the base address is usually `http://127.0.0.1:8000`.", "Bodyx"), P("How to read an API call", "H2x")]
method_rows=[("GET","Read or list information"),("POST","Create a record or start an operation"),("PATCH","Change selected fields on an existing record")]
t=Table([[P("METHOD","CellHead"),P("MEANING","CellHead")]]+[[P(a,"CellCode"),P(b,"Cell")] for a,b in method_rows],colWidths=[85,CONTENT_W-85])
t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("GRID",(0,0),(-1,-1),.35,LINE),("ROWBACKGROUNDS",(0,1),(-1,-1),[WHITE,colors.HexColor("#F5F8FA")]),("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
story += [t, P("A route can take information in its URL, such as a patient ID; in query parameters, such as a page number; or in a request body, such as patient details. The backend validates the information and returns a structured response. A failed check typically results in a clear HTTP error such as 401 (not signed in), 403 (role not permitted), 404 (record not found), or 422 (invalid request data).", "Bodyx"), P("Authentication and roles", "H2x"), P("Public endpoints are limited to health checks, registration, and login. Protected routes require an `Authorization: Bearer <access_token>` header. Login returns the token; later calls present it. The backend checks token validity, session status, account status, and required role.", "Bodyx")]
story += [callout("Roles in the project: ADMIN, CLINICAL_REVIEWER, CARE_MANAGER, and DATA_ANALYST. Public registration creates a CARE_MANAGER. It does not allow a caller to select a privileged role. The initial administrator is bootstrapped with the local CLI."), Spacer(1,9), P("Example: log in", "H2x"), P("Request", "H3x"), P("POST /api/v1/auth/login   |   application/json", "CellCode"), P('{"email":"person@example.com","password":"example-password"}', "CodeBlock"), P("The response contains an access token, its expiry, and the signed-in user profile. Use the token in the Authorization header for protected routes.", "Bodyx"), PageBreak()]

# Core endpoints
story += [P("API reference  |  Health, users, patients, labs", "H1x"), P("Access shorthand: Public means no login; Signed-in means any valid account; Clinical roles means ADMIN, CLINICAL_REVIEWER, or CARE_MANAGER; Admin means ADMIN only. Some endpoints have narrower access, shown in the table.", "Smallx"), P("Health and authentication", "H2x")]
story += [endpoint_table([
    ("GET","/health","Check that the API is responding.","Public"),
    ("GET","/health/db","Check that the database is reachable.","Public"),
    ("POST","/auth/register","Register a care-manager account.","Public"),
    ("POST","/auth/login","Verify credentials and issue an access token.","Public"),
    ("GET","/auth/me","Read the current user's profile.","Signed-in"),
    ("POST","/auth/logout","Revoke the current login session.","Signed-in"),
]), P("User accounts", "H2x"), endpoint_table([
    ("GET","/users/me","Read your own profile.","Signed-in"),
    ("PATCH","/users/me","Update your own name or email.","Signed-in"),
    ("GET","/users","List user accounts.","ADMIN"),
    ("POST","/users","Create an account and assign a role.","ADMIN"),
    ("GET","/users/{user_id}","Read one account.","ADMIN"),
    ("PATCH","/users/{user_id}/role","Change an account's role.","ADMIN"),
    ("PATCH","/users/{user_id}/status","Activate or deactivate an account.","ADMIN"),
]), P("Patients", "H2x"), endpoint_table([
    ("POST","/patients","Create a patient record.","Clinical roles"),
    ("GET","/patients","Search, filter, sort, and page through patients.","Clinical roles"),
    ("GET","/patients/search","Find a patient by exact patient reference.","Clinical roles"),
    ("GET","/patients/{patient_id}","Read one patient record.","Clinical roles"),
    ("PATCH","/patients/{patient_id}","Update patient details.","Clinical roles"),
    ("GET","/patients/{patient_id}/history","Read diagnoses and chronological labs.","Clinical roles"),
    ("POST","/patients/{patient_id}/diagnoses","Add a sourced diagnosis.","ADMIN / reviewer"),
]), PageBreak()]

story += [P("API reference  |  Lab data, quality, intelligence", "H1x"), P("Laboratory observations", "H2x"), endpoint_table([
    ("POST","/lab-results","Add one observation after checking patient, test, value, unit, and date.","ADMIN / reviewer"),
    ("GET","/lab-results/{lab_result_id}","Read one lab observation.","Clinical roles"),
    ("GET","/lab-results/patient/{patient_id}","Get paginated patient lab history; optional test filter.","Clinical roles"),
    ("POST","/lab-results/ingest/csv","Upload CSV; report accepted rows and row errors.","ADMIN / reviewer"),
    ("GET","/lab-results/ingestion-batches","List CSV ingestion batches.","ADMIN / reviewer"),
    ("GET","/lab-results/ingestion-batches/{batch_id}","Read counts, status, and validation errors for a batch.","ADMIN / reviewer"),
]), P("TrustGuard data quality", "H2x"), endpoint_table([
    ("POST","/trustguard/validate","Run checks for one patient or the broader dataset.","ADMIN / reviewer / analyst"),
    ("GET","/trustguard/runs","List validation runs.","ADMIN / reviewer / analyst"),
    ("GET","/trustguard/reports","Read saved quality summaries.","ADMIN / reviewer / analyst"),
    ("GET","/trustguard/issues","Review validation issues; optional status filter.","ADMIN / reviewer / analyst"),
    ("GET","/trustguard/quarantine","List observations set aside for review.","ADMIN / reviewer / analyst"),
    ("POST","/trustguard/quarantine/{record_id}/correct","Submit corrected values and preserve correction provenance.","ADMIN / reviewer / analyst"),
    ("POST","/trustguard/quarantine/{record_id}/revalidate","Re-run checks on a quarantined observation.","ADMIN / reviewer / analyst"),
]), P("Patient timeline and descriptive features", "H2x"), endpoint_table([
    ("GET","/intelligence/patients/{patient_id}/timeline","Read source-linked observations in date order.","Clinical roles"),
    ("POST","/intelligence/patients/{patient_id}/features","Calculate available descriptive features and retain their source lab IDs.","Clinical roles"),
]), PageBreak()]

# ML endpoints
story += [P("API reference  |  Datasets and machine learning", "H1x"), P("Dataset and model-management APIs are available to ADMIN and DATA_ANALYST roles. Patient-level prediction and explanation endpoints use clinical roles. Dataset import requires a feature-to-column mapping, a target label, a documented label meaning and horizon, and a patient-group or time column to reduce leakage risk.", "Bodyx"), endpoint_table([
    ("POST","/ml/datasets","Create dataset metadata and label configuration.","ADMIN / analyst"),
    ("GET","/ml/datasets","List dataset versions.","ADMIN / analyst"),
    ("POST","/ml/datasets/import","Upload CSV with feature mapping, label, horizon, and split columns; receive a quality report.","ADMIN / analyst"),
    ("POST","/ml/train","Train Logistic Regression, Random Forest, or compare them, when requirements are met.","ADMIN / analyst"),
    ("GET","/ml/models","List model versions and statuses.","ADMIN / analyst"),
    ("GET","/ml/evaluations","Read saved metrics and split information.","ADMIN / analyst"),
    ("GET","/ml/models/{model_version_id}/explanation","Request global feature-importance explanation.","ADMIN / analyst"),
    ("POST","/ml/predictions","Request a prediction for a patient.","Clinical roles"),
    ("GET","/ml/predictions/{prediction_id}","Read a saved prediction and explanation status.","Clinical roles"),
    ("GET","/ml/predictions/{prediction_id}/explanation","Request prediction-level explanation.","Clinical roles"),
]), Spacer(1,10), P("What to say about model readiness", "H2x"), P("“The backend supports the dataset, training, evaluation, prediction, and explanation workflow. A prediction is only available when a compatible trained model and the required patient features are present. Without them, the system records an unavailable status instead of fabricating a probability or risk category.”", "Quote"), Spacer(1,8), callout("The included demo fixture is synthetic software-test data; it is not a clinical CKD cohort and cannot establish clinical model performance. Training results alone do not prove clinical validity."), Spacer(1,10), P("Prediction request example", "H2x"), P("POST /api/v1/ml/predictions with a JSON body such as:", "Bodyx"), P('{"patient_id":"<patient UUID>"}', "CodeBlock"), P("The response can include a status, evidence references, feature version, and limitations. If a model is unavailable, probability and risk category remain unset.", "Bodyx"), PageBreak()]

# Agents + governance + monitoring
story += [P("API reference  |  Agents and orchestration", "H1x"), P("The six agents are deterministic Python programs, not a conversational AI service. Each has a bounded responsibility and can record a result, evidence references, and limitations. Orchestration runs selected steps in order and saves the trace.", "Bodyx"), endpoint_table([
    ("GET","/agents","List available agent definitions.","Clinical roles"),
    ("GET","/agents/{agent_code}","Read one agent's responsibility.","Clinical roles"),
    ("POST","/agents/{agent_code}/execute","Run a specialist agent; optional idempotency key helps avoid duplicate runs.","Clinical roles"),
    ("GET","/agents/{agent_code}/history","List recent runs, optionally by patient.","Clinical roles"),
    ("GET","/agent-executions/{execution_id}","Read one saved execution.","Clinical roles"),
    ("GET","/agent-executions/{execution_id}/evidence","Read evidence links for the execution.","Clinical roles"),
    ("POST","/agent-executions/{execution_id}/retry","Retry an execution marked retryable.","Clinical roles"),
    ("POST","/orchestrations","Start the ordered patient workflow.","Clinical roles"),
    ("GET","/orchestrations","List orchestration history.","Clinical roles"),
    ("GET","/orchestrations/{run_id}","Read workflow status, steps, and decision summary.","Clinical roles"),
    ("GET","/orchestrations/{run_id}/evidence","Read workflow evidence links.","Clinical roles"),
]), P("Agent roles in plain language", "H2x")]
for x in ["Data quality: summarizes TrustGuard findings.","Trend shift: describes changes and observation gaps.","Feature selection: checks which features are available and flags possible leakage by metadata.","Model evaluation: reports persisted metrics and configured evaluation gates.","Explanation: summarizes prediction and SHAP evidence when available.","Review prioritization: proposes a transparent workflow priority for human review."]: story.append(bullet(x))
story += [P("An orchestration can continue through data and trend steps when a model is missing. It records a prediction step as skipped, and still marks that human review is required.", "Bodyx"), PageBreak()]

story += [P("API reference  |  Review, care gaps, monitoring", "H1x"), P("Human review cases", "H2x"), endpoint_table([
    ("POST","/review-cases","Create a review case, optionally linked to a workflow or prediction.","Clinical roles"),
    ("GET","/review-cases","Browse the authorized review queue.","Clinical roles"),
    ("GET","/review-cases/{case_id}","Read a case.","Authorized participants"),
    ("POST","/review-cases/{case_id}/assign","Assign an active reviewer.","ADMIN / reviewer"),
    ("PATCH","/review-cases/{case_id}/status","Record a note-backed status decision.","Assigned reviewer / ADMIN"),
    ("POST","/review-cases/{case_id}/notes","Add a case note.","Authorized participants"),
    ("GET","/review-cases/{case_id}/history","Read case action history.","Authorized participants"),
    ("GET","/review-cases/{case_id}/evidence","Read linked patient timeline, validation, features, prediction, and workflow evidence.","Authorized participants"),
]), P("Care gaps and follow-up", "H2x"), endpoint_table([
    ("POST","/care-gaps","Create an evidence-linked care-gap record.","Clinical roles"),
    ("POST","/care-gaps/suggest","Create reviewable missing-lab suggestions and related workflow records.","Clinical roles"),
    ("GET","/care-gaps","Browse authorized care gaps.","Clinical roles"),
    ("GET","/care-gaps/{gap_id}","Read one care gap.","Authorized participants"),
    ("PATCH","/care-gaps/{gap_id}","Update assignment, schedule, status, or actions.","Authorized participants"),
    ("POST","/care-gaps/{gap_id}/approval","Approve or reject a suggestion.","ADMIN / reviewer"),
    ("GET","/care-gaps/{gap_id}/history","Read care-gap action history.","Authorized participants"),
    ("POST/GET","/care-gaps/{gap_id}/interventions","Propose or list follow-up records.","Authorized participants"),
    ("POST","/care-gaps/{gap_id}/interventions/{intervention_id}/decision","Approve or reject a proposed follow-up.","ADMIN / reviewer"),
    ("POST","/care-gaps/{gap_id}/interventions/{intervention_id}/complete","Record completion after approval.","Authorized participants"),
]), P("Monitoring and audit", "H2x"), endpoint_table([
    ("GET","/monitoring/data","Summarize stored data-quality checks and feature availability.","ADMIN / analyst / reviewer"),
    ("GET","/monitoring/models","Summarize saved models, metrics, predictions, and drift events.","ADMIN / analyst"),
    ("POST","/monitoring/drift-check","Compare a mapped numeric feature distribution with stored reference values.","ADMIN / analyst"),
    ("GET","/monitoring/drift-events","List recorded distribution comparisons.","ADMIN / analyst"),
    ("GET","/monitoring/audit-logs","Search saved audit events.","ADMIN"),
]), PageBreak()]

# API flow and practical sequence
story += [P("A practical API walkthrough", "H1x"), P("This example follows one patient through the main backend capabilities. The order is illustrative: a team would choose the operations relevant to its workflow.", "Bodyx"), StepFlow([
    ("LOGIN", "POST /auth/login"),
    ("PATIENT", "POST /patients"),
    ("OBSERVATION", "POST /lab-results or CSV"),
    ("VALIDATE", "POST /trustguard/validate"),
    ("FEATURES", "POST /intelligence/.../features"),
    ("WORKFLOW", "POST /orchestrations"),
    ("CASE", "POST /review-cases"),
    ("DECISION", "PATCH status + note"),
]), Spacer(1,12), P("A sample lab upload record", "H2x"), P("A lab CSV needs these columns: patient_reference, test_name, test_value, unit, observed_at, source. For example:", "Bodyx"), P("patient_reference,test_name,test_value,unit,observed_at,source<br/>SYN-001,eGFR,42.10,mL/min/1.73m2,2025-01-20T10:15:00Z,synthetic-source", "CodeBlock"), P("The upload endpoint is `POST /api/v1/lab-results/ingest/csv`. The project enforces a configurable upload-size limit (5 MiB by default). It checks supported analytes and units; it does not convert units. Original values and provenance are retained, and invalid rows remain visible in the batch error report.", "Bodyx"), P("What the response means", "H2x")]
for x in ["2xx: the request was accepted or completed; a POST may return the created record.","401: login token is missing, expired, revoked, or otherwise invalid.","403: the user is signed in but lacks the required role.","404: the requested patient or record was not found.","409: the request conflicts with existing data, such as a duplicate unique reference.","413: an upload is larger than the configured limit.","422: request content failed validation.","503: a needed dependency such as the database or authentication configuration is unavailable."]: story.append(bullet(x))
story += [P("The API also returns an `X-Correlation-ID` response header. It helps connect the request to related logs when diagnosing an issue.", "Bodyx"), PageBreak()]

# Part 3 speaker script
story += [P("PART 3  |  Speaker-ready backend explanation", "H1x"), P("Use the following narrative for an investor or client with little development background. It is written to be spoken aloud. Expand or shorten the quoted text to match your meeting.", "Bodyx"), P("Opening: what the backend is", "H2x"), P("“I’ll explain the backend by following one piece of information through PredictMed. The backend is the operating layer behind the application. It receives requests, checks who is making them and whether the information is usable, carries out the requested work, stores or retrieves the relevant records, and returns the result to the application.”", "Quote"), P("Step 1: a user signs in", "H2x"), P("“First, a user signs in. The system checks their credentials and issues an access token. On later requests, the backend uses that token to identify the user and checks the person’s role. This controls which operations they can use. For example, account administration and model management have narrower access than routine patient workflows.”", "Quote"), P("Step 2: the app sends a request", "H2x"), P("“When someone clicks an action, the application sends the backend a structured request through an API. The request could be to add a patient, upload lab observations, or retrieve a history. The backend checks the request fields and permissions before doing the work. If something is wrong, it returns an error the application can display.”", "Quote"), P("Step 3: patient and lab information is connected", "H2x"), P("“A patient record has a system ID. Lab observations are connected to that patient and include the test, value, unit, date, and source. A team can enter an observation individually or upload a CSV. For a file upload, PredictMed processes the rows and saves an error report so unsuccessful rows can be identified.”", "Quote"), PageBreak()]

story += [P("Speaker script  |  Checks, analysis, review", "H1x"), P("Step 4: data quality is checked", "H2x"), P("“Once observations are stored, TrustGuard can check for data issues such as invalid entries or possible duplicates. It records findings and can set observations aside for review. If someone corrects a record, the correction history is retained. These checks help with data integrity; they are not medical conclusions.”", "Quote"), P("Step 5: the backend summarizes history", "H2x"), P("“PredictMed can arrange observations in date order and calculate descriptive summaries such as the latest measurement, the change between measurements, or gaps between tests. It also marks when a calculation cannot be supported—for example, if units differ or there is too little history. These summaries help organize evidence for the care team.”", "Quote"), P("Step 6: optional machine-learning workflow", "H2x"), P("“The project includes a workflow for importing labeled datasets, training supported models, evaluating results, requesting patient predictions, and producing explanations when those are available. A prediction depends on a suitable verified dataset, a trained model, and the required patient features. If those are missing, the backend records that the prediction is unavailable instead of inventing a result.”", "Quote"), P("Step 7: programmed agents organize the work", "H2x"), P("“PredictMed also includes specialist programmed checks. One can summarize data quality, another can describe trends, and others can report on model evaluation or evidence. These checks can run individually or as an ordered workflow. The backend records which steps ran, which were skipped, and what evidence they used.”", "Quote"), P("Step 8: people review and decide", "H2x"), P("“The workflow can be connected to a human review case. A reviewer can be assigned, inspect the linked evidence, add notes, and record a review status. Care-gap and follow-up records can help track suggested next steps. The software records the workflow; a human reviewer remains responsible for the review decision.”", "Quote"), PageBreak()]

story += [P("Speaker script  |  Traceability and close", "H1x"), P("Step 9: important activity is recorded", "H2x"), P("“For many important actions, the backend records an audit event with the actor, action, time, and related record. Each request also gets a correlation ID that can help technical staff trace a problem. This supports operational traceability; it is an application audit trail, not a tamper-proof record.”", "Quote"), P("Step 10: the result returns to the application", "H2x"), P("“After processing, the backend returns a structured response. The application can show a patient history, a CSV result, data-quality findings, a prediction status, or a review-case update. The user sees the relevant result while the backend handles access checks, processing, storage, and workflow history behind the scenes.”", "Quote"), P("Closing summary", "H2x"), P("“In short, a permitted user submits information; PredictMed checks and organizes it; the backend can summarize the evidence and run workflow checks; a person reviews the evidence and records a decision; and the application returns the result to the user. The project provides a foundation for organized, traceable patient and lab workflows, with machine-learning features available when the necessary verified data and model exist.”", "Quote"), Spacer(1,12), callout("One-sentence version: PredictMed’s backend checks and organizes patient and lab information, supports evidence-based workflow review, and records what happened so the care team can follow the process."), PageBreak()]

# Three presentation modes and Q&A
story += [P("Three presentation modes", "H1x"), P("Choose one based on the meeting and the time available. They explain the same system at different levels.", "Bodyx")]
mode_data=[
    [P("MODE", "CellHead"), P("WHEN TO USE", "CellHead"), P("CORE MESSAGE", "CellHead")],
    [P("1. From scratch", "Cell"),P("First introduction; listener has little technical background.","Cell"),P("Backend is the operating layer that receives requests, checks them, processes them, stores records, and returns results.","Cell")],
    [P("2. API walkthrough", "Cell"),P("Client wants to understand scope, operations, or integration.","Cell"),P("Named APIs cover identity, patients, labs, quality, intelligence, models, agents, review, and monitoring.","Cell")],
    [P("3. Investor/client story", "Cell"),P("Formal presentation; explain value and the workflow step by step.","Cell"),P("Follow information from sign-in through ingestion, checks, summaries, workflow, human review, trace, and response.","Cell")],
]
t=Table(mode_data,colWidths=[105,170,CONTENT_W-275],repeatRows=1)
t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("GRID",(0,0),(-1,-1),.4,LINE),("ROWBACKGROUNDS",(0,1),(-1,-1),[WHITE,colors.HexColor("#F5F8FA")]),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),7),("RIGHTPADDING",(0,0),(-1,-1),7),("TOPPADDING",(0,0),(-1,-1),7),("BOTTOMPADDING",(0,0),(-1,-1),7)]))
story += [t, P("Likely questions and clear answers", "H2x")]
qa=[
    ("Does PredictMed automatically diagnose patients?", "“No. The backend supports data checks, descriptive analysis, optional model predictions when configured, and human-review workflows. A review status is a human decision, not an autonomous diagnosis.”"),
    ("Is the machine-learning model already ready?", "“The code supports model training and prediction. A usable prediction requires an appropriate verified dataset, trained model, and available features. If those are missing, the system reports that the prediction is unavailable.”"),
    ("Are agents generative AI?", "“The six project agents are deterministic Python programs. They perform defined review tasks and retain results and evidence; they do not require an LLM API.”"),
    ("What if a row in the CSV is wrong?", "“The ingestion process keeps row-level errors in the batch report. The team can identify the failed row, correct the data, and revalidate it.”"),
    ("Can we see how a result was produced?", "“The system records source references, agent executions, workflow steps, review actions, and audit events for many operations. The audit events are application records, not tamper-proof logs.”"),
    ("What database does it use?", "“The local launcher uses SQLite for a simple development setup. PostgreSQL is also supported through configuration.”"),
]
for q,a in qa:
    story += [P(q,"H3x"),P(a,"Bodyx")]
story += [PageBreak()]

# Guardrails, ready checklist, source map
story += [P("Presentation guardrails and checklist", "H1x"), P("Use claims supported by the current project implementation.", "Bodyx"), P("Say this", "H2x")]
for x in [
    "“The project supports an end-to-end backend workflow for patient and laboratory information.”",
    "“It can run data-quality checks and save findings for review.”",
    "“It can calculate descriptive summaries when the stored observations support them.”",
    "“The code supports ML training and predictions when suitable verified data, a trained model, and patient features are available.”",
    "“The agent workflow records steps and evidence and requires human review.”",
    "“Unavailable information is represented as unavailable rather than fabricated.”",
]: story.append(bullet(x))
story += [P("Avoid saying", "H2x")]
for x in [
    "“The system is clinically validated” unless separate validation evidence exists.",
    "“The model is ready and predicts deterioration for every patient.”",
    "“An AI agent diagnoses or decides treatment.”",
    "“A drift alert proves model degradation or clinical impact.”",
    "“The audit log is tamper-proof.”",
    "“The CSV demo is real patient evidence.” The fixture is synthetic test data.",
]: story.append(bullet(x))
story += [P("Before the presentation", "H2x")]
for x in [
    "Pick the audience mode: beginner overview, API integration walkthrough, or step-by-step business story.",
    "Use the sample patient journey in the diagram; explain each stage in one or two sentences.",
    "If demonstrating `/docs`, use synthetic data and a prepared account. Do not show real patient data in a general investor meeting.",
    "Confirm which environment and dataset are available before discussing live model outputs.",
    "Explain the boundary clearly: the backend supports review; people make the review decision.",
]: story.append(bullet(x))
story += [P("Where the implementation lives", "H2x"), P("The backend code is organized by responsibility. These files are useful for engineers following up after the presentation:", "Bodyx")]
file_rows=[
    ("Application and route registration","backend/app/main.py; backend/app/api/v1/router.py"),
    ("Auth and role checks","backend/app/api/dependencies.py; backend/app/services/auth.py"),
    ("Patient and lab APIs","backend/app/api/v1/endpoints/patients.py; backend/app/api/v1/endpoints/lab_results.py"),
    ("CSV ingestion and lab validation","backend/app/services/ingestion.py; backend/app/services/lab_validation.py"),
    ("TrustGuard and features","backend/app/services/trustguard.py; backend/app/services/intelligence.py"),
    ("Training and explanations","backend/app/services/ml_training.py; backend/app/services/explainability.py"),
    ("Agents and governance APIs","backend/app/services/agents.py; backend/app/api/v1/endpoints/review.py"),
    ("Request and response shapes","backend/app/schemas/"),
    ("API usage and setup","backend/README.md; interactive API docs at /docs"),
]
ft=Table([[P("TOPIC","CellHead"),P("PROJECT FILES","CellHead")]]+[[P(a,"Cell"),P(escape(b),"CellCode")] for a,b in file_rows],colWidths=[155,CONTENT_W-155],repeatRows=1)
ft.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("GRID",(0,0),(-1,-1),.35,LINE),("ROWBACKGROUNDS",(0,1),(-1,-1),[WHITE,colors.HexColor("#F5F8FA")]),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),4),("BOTTOMPADDING",(0,0),(-1,-1),4)]))
story += [ft, Spacer(1,10), P("This handout describes the backend implementation reviewed for this guide. Use `/docs` and the current project README to confirm exact behavior for a live deployment.", "Smallx")]


doc=GuideDoc(str(OUT), title="PredictMed Backend Presentation Guide", author="PredictMed project team")
doc.build(story)
print(OUT.resolve())
