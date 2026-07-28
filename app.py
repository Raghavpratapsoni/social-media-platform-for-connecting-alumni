from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory, abort, jsonify
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from werkzeug.exceptions import RequestEntityTooLarge
from datetime import datetime, timedelta
from email.message import EmailMessage
from dotenv import load_dotenv
import hashlib
import smtplib
import os
import re
import uuid

# -----------------------------
# Flask setup
# -----------------------------
app = Flask(__name__, instance_relative_config=True)
DEFAULT_DEV_SECRET = "dev-only-secret-key-change-me"


def load_environment_file(env_path=None) -> bool:
    """Load values from a local .env file without overwriting existing environment variables."""
    candidates = []
    if env_path:
        candidates.append(env_path)

    root_dir = os.path.dirname(os.path.abspath(__file__))
    candidates.extend([
        os.path.join(root_dir, ".env"),
        os.path.join(os.getcwd(), ".env"),
    ])

    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            load_dotenv(candidate, override=False)
            return True

    return False


load_environment_file()

# Security and session configuration
app.secret_key = os.environ.get("SECRET_KEY", DEFAULT_DEV_SECRET)
app.config['SESSION_COOKIE_SECURE'] = False  # Set to True if using HTTPS
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
# Flask expects a timedelta here; int can cause issues in some versions
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=1)
app.config['PASSWORD_RESET_EXPIRATION_SECONDS'] = int(
    os.environ.get("PASSWORD_RESET_EXPIRATION_SECONDS", "1800")
)
app.config['EXPOSE_PASSWORD_RESET_LINK'] = os.environ.get(
    "EXPOSE_PASSWORD_RESET_LINK", "1"
).lower() not in {"0", "false", "no"}
app.config["APP_BASE_URL"] = os.environ.get("APP_BASE_URL", "http://127.0.0.1:5000").rstrip("/")
app.config["COLLEGE_APPROVAL_CODE"] = os.environ.get(
    "COLLEGE_APPROVAL_CODE",
    os.environ.get("SECRET_KEY", DEFAULT_DEV_SECRET),
)
app.config["SMTP_HOST"] = os.environ.get("SMTP_HOST", "")
app.config["SMTP_PORT"] = int(os.environ.get("SMTP_PORT", "587"))
app.config["SMTP_USERNAME"] = os.environ.get("SMTP_USERNAME", "")
app.config["SMTP_PASSWORD"] = os.environ.get("SMTP_PASSWORD", "")
app.config["SMTP_USE_TLS"] = os.environ.get("SMTP_USE_TLS", "1").lower() not in {"0", "false", "no"}
app.config["MAIL_FROM"] = os.environ.get("MAIL_FROM", "noreply@alumni.local")
app.config["ADMIN_NOTIFICATION_EMAIL"] = os.environ.get("ADMIN_NOTIFICATION_EMAIL", "")

# Database configuration
os.makedirs(app.instance_path, exist_ok=True)
db_path = os.path.join(app.instance_path, "alumni.db")
app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{db_path}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# File upload configuration
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
# Use instance folder for uploads to avoid OneDrive sync issues
app.config['UPLOAD_FOLDER'] = os.path.join(app.instance_path, 'uploads')
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
app.config["EMAIL_OUTBOX_PATH"] = os.path.join(app.instance_path, "email_outbox.log")

# Allowed file extensions for uploads
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "pdf", "mp4"}
COURSE_OPTIONS = (
    "B.Tech",
    "BBA",
    "BCA",
    "MBA",
    "MCA",
    "B.Com",
    "M.Com",
)
BTECH_BRANCH_OPTIONS = (
    "CS",
    "IT",
    "DS",
    "Cyber Security",
    "AIML",
    "Civil",
    "Mechanical",
    "Electrical",
    "Electronics",
    "IoT",
)
COURSE_LOOKUP = {option.lower(): option for option in COURSE_OPTIONS}
BTECH_BRANCH_LOOKUP = {option.lower(): option for option in BTECH_BRANCH_OPTIONS}
BTECH_BRANCH_LOOKUP.update(
    {
        "cse": "CS",
        "ece": "Electronics",
        "ee": "Electrical",
        "me": "Mechanical",
        "ce": "Civil",
    }
)
OPPORTUNITY_TYPES = ("job", "internship", "mentorship")
WORK_MODE_OPTIONS = ("On-site", "Hybrid", "Remote")
EMPLOYMENT_STATUS_OPTIONS = (
    ("employed", "Working full-time"),
    ("interning", "Interning"),
    ("freelancer", "Freelancer / Consultant"),
    ("entrepreneur", "Founder / Entrepreneur"),
    ("higher_studies", "Higher Studies"),
    ("seeking", "Looking for opportunities"),
    ("career_break", "Career break"),
    ("not_working", "Not working right now"),
)
EMPLOYMENT_STATUS_LABELS = dict(EMPLOYMENT_STATUS_OPTIONS)

def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


db = SQLAlchemy(app)

# -----------------------------
# Models
# -----------------------------
class College(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), unique=True, nullable=False)
    email_domain = db.Column(db.String(150), unique=True, nullable=False)
    contact_person = db.Column(db.String(150), default="")
    contact_email = db.Column(db.String(150), unique=True, nullable=False)
    phone_no = db.Column(db.String(20), default="")
    website_url = db.Column(db.String(255), default="")
    about = db.Column(db.Text, default="")
    principal_name = db.Column(db.String(150), default="")
    head_of_department = db.Column(db.String(150), default="")
    profile_pic = db.Column(db.String(200), default="default.png")
    status = db.Column(db.String(20), default="pending")
    is_active = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    review_reason = db.Column(db.Text, default="")
    reviewed_at = db.Column(db.DateTime, nullable=True)
    reviewed_by = db.Column(db.String(150), default="")


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    phone_no = db.Column(db.String(20), default="")
    password = db.Column(db.String(200), nullable=False)
    college = db.Column(db.String(200), nullable=True)
    user_type = db.Column(db.String(20), nullable=True)  # 'student', 'alumni', or 'college'
    role = db.Column(db.String(50), default='user')  # For admin purposes
    bio = db.Column(db.Text, default="")
    skills = db.Column(db.String(250), default="")
    grad_year = db.Column(db.String(20), default="")
    date_of_birth = db.Column(db.String(10), default="")
    course = db.Column(db.String(120), default="")
    batch = db.Column(db.String(50), default="")
    college_roll_no = db.Column(db.String(50), default="")
    university_roll_no = db.Column(db.String(50), default="")
    current_company = db.Column(db.String(150), default="")
    job_title = db.Column(db.String(150), default="")
    employment_status = db.Column(db.String(50), default="")
    profile_pic = db.Column(db.String(200), default="default.png")
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    events = db.relationship('Event', backref='author', lazy=True)
    posts = db.relationship('Post', backref='author', lazy=True)
    comments = db.relationship('Comment', backref='author', lazy=True)
    post_comments = db.relationship('PostComment', backref='author', lazy=True)
    event_attendances = db.relationship('EventAttendee', backref='user', lazy=True)
    sent_connections = db.relationship('Connection', foreign_keys='Connection.sender_id', backref='sender', lazy=True)
    received_connections = db.relationship('Connection', foreign_keys='Connection.receiver_id', backref='receiver', lazy=True)
    sent_messages = db.relationship('Message', foreign_keys='Message.sender_id', backref='sender', lazy=True)
    received_messages = db.relationship('Message', foreign_keys='Message.receiver_id', backref='receiver', lazy=True)
    likes = db.relationship('Like', backref='user', lazy=True)
    opportunities = db.relationship('Opportunity', backref='author', lazy=True, cascade='all, delete-orphan')
    opportunity_interests = db.relationship('OpportunityInterest', backref='user', lazy=True, cascade='all, delete-orphan')


class Event(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    date = db.Column(db.DateTime, nullable=False)
    location = db.Column(db.String(200), nullable=True)
    event_type = db.Column(db.String(50), nullable=True)  # 'workshop', 'meetup', 'job_fair', etc.
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    image = db.Column(db.String(200))  # For event banner/image
    is_active = db.Column(db.Boolean, default=True)

    # Relationships
    comments = db.relationship('Comment', backref='event', lazy=True, cascade='all, delete-orphan')
    attendees = db.relationship('EventAttendee', backref='event', lazy=True, cascade='all, delete-orphan')


class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id', ondelete='CASCADE'), nullable=False)


class EventAttendee(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey('event.id', ondelete='CASCADE'), nullable=False)
    status = db.Column(db.String(20), default='going')  # 'going', 'maybe', 'not_going'
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    image = db.Column(db.String(200))  # Optional image
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    visibility = db.Column(db.String(20), default='all')  # 'all', 'connections', 'alumni', 'students'

    # Relationships
    comments = db.relationship('PostComment', backref='post', lazy=True, cascade='all, delete-orphan')
    likes = db.relationship('Like', backref='post', lazy=True, cascade='all, delete-orphan')
    # `User.posts` backref already exists; provide a `user` alias property for templates expecting it.
    @property
    def user(self):
        return getattr(self, 'author', None)


class PostComment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    author_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id', ondelete='CASCADE'), nullable=False)


class Like(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id', ondelete='CASCADE'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Connection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    status = db.Column(db.String(20), default="pending")  # pending, accepted, rejected
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    @staticmethod
    def get_connection_status(user1_id, user2_id):
        try:
            conn = Connection.query.filter(
                ((Connection.sender_id == user1_id) & (Connection.receiver_id == user2_id)) |
                ((Connection.sender_id == user2_id) & (Connection.receiver_id == user1_id))
            ).first()
            return conn.status if conn else None
        except Exception:
            return None


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    content = db.Column(db.Text, nullable=True)
    media = db.Column(db.String(200), nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    seen = db.Column(db.Boolean, default=False)


class Opportunity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    opportunity_type = db.Column(db.String(20), nullable=False, default="job")
    company = db.Column(db.String(150), default="")
    location = db.Column(db.String(150), default="")
    work_mode = db.Column(db.String(50), default="")
    skills = db.Column(db.String(250), default="")
    contact_email = db.Column(db.String(150), default="")
    application_link = db.Column(db.String(300), default="")
    status = db.Column(db.String(20), default="open")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=True)
    author_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)

    interests = db.relationship(
        "OpportunityInterest",
        backref="opportunity",
        lazy=True,
        cascade="all, delete-orphan",
    )


class OpportunityInterest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    message = db.Column(db.String(250), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    opportunity_id = db.Column(db.Integer, db.ForeignKey("opportunity.id", ondelete="CASCADE"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)


class EmailNotification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    to_email = db.Column(db.String(150), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), default="saved")
    error_message = db.Column(db.Text, default="")
    related_type = db.Column(db.String(50), default="")
    related_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# -----------------------------
# Helpers
# -----------------------------
def normalize_text(value):
    if value is None:
        return ""
    return value.strip()


def employment_status_label(value):
    cleaned_value = normalize_text(value).lower()
    return EMPLOYMENT_STATUS_LABELS.get(cleaned_value, normalize_text(value))


def is_video_file(filename):
    cleaned_name = normalize_text(filename).lower()
    return cleaned_name.endswith(".mp4")


def is_pdf_file(filename):
    cleaned_name = normalize_text(filename).lower()
    return cleaned_name.endswith(".pdf")


def compose_course_value(course, branch=""):
    if course == "B.Tech" and branch:
        return f"{course} {branch}"
    return course


def resolve_course_selection(course_value, branch_value=""):
    selected_course = COURSE_LOOKUP.get(normalize_text(course_value).lower(), "")
    selected_branch = normalize_text(branch_value)

    if not selected_course:
        return "", "", "", "Please select a valid course."

    if selected_course == "B.Tech":
        canonical_branch = BTECH_BRANCH_LOOKUP.get(selected_branch.lower(), "")
        if not canonical_branch:
            return "", "", "", "Please select a valid B.Tech branch."
        return selected_course, canonical_branch, compose_course_value(selected_course, canonical_branch), None

    if selected_branch:
        return "", "", "", "Branch selection is only available for B.Tech."

    return selected_course, "", selected_course, None


def split_course_value(course_value):
    normalized_course = normalize_text(course_value)
    if not normalized_course:
        return "", ""

    if normalized_course in COURSE_OPTIONS:
        return normalized_course, ""

    match = re.match(r"^B\.Tech(?:\s*[-/()]?\s*|\s+)(.+)$", normalized_course, re.IGNORECASE)
    if not match:
        return "", ""

    branch = normalize_text(match.group(1).strip(" -()/"))
    canonical_branch = BTECH_BRANCH_LOOKUP.get(branch.lower(), "")
    if not canonical_branch:
        return "", ""

    return "B.Tech", canonical_branch


def is_digits_only(value):
    return normalize_text(value).isdigit()


def is_valid_batch_range(batch):
    cleaned_batch = normalize_text(batch)
    match = re.fullmatch(r"(\d{4})-(\d{4})", cleaned_batch)
    if not match:
        return False

    start_year = int(match.group(1))
    end_year = int(match.group(2))
    return 1900 <= start_year <= 2100 and 1900 <= end_year <= 2100 and start_year < end_year


def is_valid_date_of_birth(date_of_birth):
    cleaned_dob = normalize_text(date_of_birth)
    if not cleaned_dob:
        return False

    try:
        parsed_date = datetime.strptime(cleaned_dob, "%Y-%m-%d").date()
    except ValueError:
        return False

    return parsed_date < datetime.utcnow().date()


def collect_role_details(form, user_type):
    selected_course, _, course_value, course_error = resolve_course_selection(
        form.get("course"),
        form.get("course_branch"),
    )
    details = {
        "course": course_value if selected_course else "",
        "batch": normalize_text(form.get("batch")),
        "college_roll_no": normalize_text(form.get("college_roll_no")),
        "university_roll_no": normalize_text(form.get("university_roll_no")),
        "current_company": normalize_text(form.get("current_company")),
        "job_title": normalize_text(form.get("job_title")),
        "employment_status": normalize_text(form.get("employment_status")).lower(),
    }

    if user_type == "student":
        required_fields = {
            "course": "Course",
            "batch": "Batch",
            "college_roll_no": "College roll number",
            "university_roll_no": "University roll number",
        }
    else:
        required_fields = {
            "course": "Course or degree",
            "batch": "Batch",
            "employment_status": "Current work status",
        }

    alumni_status = details["employment_status"]
    missing = [label for field, label in required_fields.items() if not details[field]]
    errors = []
    if course_error:
        errors.append(course_error)
    if user_type == "alumni" and alumni_status and alumni_status not in EMPLOYMENT_STATUS_LABELS:
        errors.append("Please choose a valid alumni work status.")
    if user_type == "alumni" and alumni_status in {"employed", "interning"}:
        if not details["current_company"]:
            missing.append("Current company or organization")
        if not details["job_title"]:
            missing.append("Current role or title")
    if user_type == "alumni" and alumni_status in {"freelancer", "entrepreneur"} and not details["job_title"]:
        missing.append("Current role or title")
    if details["batch"] and not is_valid_batch_range(details["batch"]):
        errors.append("Batch must be in YYYY-YYYY format, like 2022-2026.")
    if details["college_roll_no"] and not is_digits_only(details["college_roll_no"]):
        errors.append("College roll number must contain digits only.")
    if details["university_roll_no"] and not is_digits_only(details["university_roll_no"]):
        errors.append("University roll number must contain digits only.")
    missing = list(dict.fromkeys(missing))
    return details, missing, errors


def normalize_phone_number(phone_no):
    cleaned_phone = re.sub(r"\D", "", normalize_text(phone_no))
    if len(cleaned_phone) == 12 and cleaned_phone.startswith("91"):
        return cleaned_phone[2:]
    return cleaned_phone


def is_valid_phone_number(phone_no):
    cleaned_phone = normalize_phone_number(phone_no)
    return cleaned_phone.isdigit() and len(cleaned_phone) == 10


def editable_phone_number(phone_no):
    cleaned_phone = normalize_phone_number(phone_no)
    if is_valid_phone_number(cleaned_phone):
        return cleaned_phone
    return normalize_text(phone_no)


def is_unchanged_profile_value(new_value, existing_value):
    return normalize_text(new_value) == normalize_text(existing_value)


def normalize_email_domain(value):
    normalized = normalize_text(value).lower()
    normalized = normalized.replace("https://", "").replace("http://", "")
    normalized = normalized.replace("www.", "").lstrip("@")
    normalized = normalized.split("/", 1)[0]
    return normalized


def is_valid_email_domain(email_domain):
    normalized_domain = normalize_email_domain(email_domain)
    return bool(re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", normalized_domain))


def is_valid_url(value):
    normalized = normalize_text(value)
    if not normalized:
        return True
    return normalized.startswith("http://") or normalized.startswith("https://")


def parse_optional_datetime(value):
    cleaned_value = normalize_text(value)
    if not cleaned_value:
        return None

    try:
        return datetime.strptime(cleaned_value, "%Y-%m-%dT%H:%M")
    except ValueError:
        return None


def is_college_email(email):
    lowered = normalize_text(email).lower()
    return lowered.endswith(".edu") or lowered.endswith(".ac.in")


def email_matches_domain(email, email_domain):
    normalized_email = normalize_text(email).lower()
    normalized_domain = normalize_email_domain(email_domain)

    if "@" not in normalized_email or not normalized_domain:
        return False

    email_host = normalized_email.rsplit("@", 1)[1]
    return email_host == normalized_domain or email_host.endswith(f".{normalized_domain}")


def get_registered_colleges():
    return College.query.filter_by(status="approved", is_active=True).order_by(College.name.asc()).all()


def get_registered_college_by_name(name):
    cleaned_name = normalize_text(name)
    if not cleaned_name:
        return None
    return College.query.filter_by(name=cleaned_name, status="approved", is_active=True).first()


def is_college_account(user):
    return bool(user and normalize_text(user.user_type).lower() == "college")


def can_use_connections(user):
    return bool(user and not is_college_account(user))


def can_connect_users(source_user, target_user):
    return bool(
        source_user
        and target_user
        and source_user.id != target_user.id
        and can_use_connections(source_user)
        and can_use_connections(target_user)
    )


def get_linked_college_for_user(user, include_pending=True):
    if not user:
        return None

    college_name = normalize_text(user.college)
    base_query = College.query
    if not include_pending:
        base_query = base_query.filter_by(status="approved", is_active=True)

    if college_name:
        college = base_query.filter_by(name=college_name).first()
        if college:
            return college

    if is_college_account(user):
        return base_query.filter_by(contact_email=normalize_text(user.email).lower()).first()

    return None


def sync_college_account_user(college, password_hash=None):
    if not college or not college.contact_email:
        return None

    college_email = normalize_text(college.contact_email).lower()
    account_user = User.query.filter_by(email=college_email).first()
    if account_user and normalize_text(account_user.user_type).lower() not in {"", "college"}:
        return None

    resolved_password = password_hash
    if not resolved_password and account_user and account_user.password:
        resolved_password = account_user.password
    if not resolved_password:
        resolved_password = generate_password_hash(uuid.uuid4().hex)

    if not account_user:
        account_user = User(
            name=college.name,
            email=college_email,
            phone_no=college.phone_no,
            password=resolved_password,
            college=college.name,
            user_type="college",
            role="college",
            bio=college.about or "",
            profile_pic=college.profile_pic or "default.png",
        )
        db.session.add(account_user)
        return account_user

    account_user.name = college.name
    account_user.email = college_email
    account_user.phone_no = college.phone_no
    account_user.password = resolved_password
    account_user.college = college.name
    account_user.user_type = "college"
    account_user.role = "college"
    account_user.bio = college.about or ""
    account_user.profile_pic = college.profile_pic or "default.png"
    return account_user


def sync_all_college_account_users():
    try:
        for college in College.query.all():
            sync_college_account_user(college)
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        print(f"College account sync warning: {exc}")


def get_college_directory_profiles():
    approved_colleges = College.query.filter_by(status="approved", is_active=True).order_by(College.name.asc()).all()
    college_accounts = {
        account.college: account
        for account in User.query.filter_by(user_type="college").all()
    }
    return [
        {
            "college": college,
            "profile_user": college_accounts.get(college.name),
        }
        for college in approved_colleges
    ]


def get_open_opportunities(limit=None):
    query = Opportunity.query.filter_by(status="open").order_by(
        Opportunity.created_at.desc(),
        Opportunity.id.desc(),
    )
    if limit:
        query = query.limit(limit)
    return query.all()


def can_post_opportunity(user):
    return bool(user and (user.role == "admin" or user.user_type in {"alumni", "college"}))


def has_approval_access():
    user = current_user()
    return bool(session.get("college_approval_access")) or bool(user and user.role == "admin")


def require_approval_access():
    if has_approval_access():
        return None

    flash("Enter the approval access code to continue.", "warning")
    return redirect(url_for("approval_access"))


def build_public_url(path):
    base_url = app.config["APP_BASE_URL"].rstrip("/")
    normalized_path = path if path.startswith("/") else f"/{path}"
    return f"{base_url}{normalized_path}"


def safe_next_path(next_page, fallback_endpoint):
    cleaned_next = normalize_text(next_page)
    if cleaned_next.startswith("/") and not cleaned_next.startswith("//"):
        return cleaned_next
    return url_for(fallback_endpoint)


def append_email_outbox(subject, to_email, body, status):
    try:
        with open(app.config["EMAIL_OUTBOX_PATH"], "a", encoding="utf-8") as handle:
            handle.write(
                "\n".join(
                    [
                        "=" * 60,
                        f"Timestamp: {datetime.utcnow().isoformat()}",
                        f"To: {to_email}",
                        f"Subject: {subject}",
                        f"Status: {status}",
                        "",
                        body,
                        "",
                    ]
                )
            )
    except Exception as exc:
        print(f"Email outbox write warning: {exc}")


def send_email_notification(to_email, subject, body, related_type="", related_id=None):
    cleaned_email = normalize_text(to_email).lower()
    if not cleaned_email:
        return None

    status = "saved"
    error_message = ""
    smtp_host = app.config["SMTP_HOST"]
    mail_from = app.config["MAIL_FROM"]

    if smtp_host and mail_from:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = mail_from
        message["To"] = cleaned_email
        message.set_content(body)

        try:
            with smtplib.SMTP(smtp_host, app.config["SMTP_PORT"], timeout=10) as smtp:
                if app.config["SMTP_USE_TLS"]:
                    smtp.starttls()
                if app.config["SMTP_USERNAME"]:
                    smtp.login(app.config["SMTP_USERNAME"], app.config["SMTP_PASSWORD"])
                smtp.send_message(message)
            status = "sent"
        except Exception as exc:
            status = "failed"
            error_message = str(exc)

    if status != "sent":
        append_email_outbox(subject, cleaned_email, body, status)
        if not error_message and not smtp_host:
            error_message = "SMTP is not configured, so the message was written to the local outbox log."

    notification = EmailNotification(
        to_email=cleaned_email,
        subject=subject,
        body=body,
        status=status,
        error_message=error_message,
        related_type=related_type,
        related_id=related_id,
    )
    db.session.add(notification)
    db.session.commit()
    return notification


def notify_college_submission(college):
    subject = f"College registration received: {college.name}"
    body = (
        f"Hello {college.contact_person or 'Team'},\n\n"
        f"We received the registration request for {college.name}.\n"
        "Your request is currently pending review.\n\n"
        f"You can review access at: {build_public_url('/approve-college')}\n\n"
        "We will notify you again once the request is approved or rejected."
    )
    send_email_notification(
        college.contact_email,
        subject,
        body,
        related_type="college_submission",
        related_id=college.id,
    )

    admin_email = normalize_text(app.config["ADMIN_NOTIFICATION_EMAIL"]).lower()
    if admin_email:
        admin_body = (
            f"A new college registration is waiting for review.\n\n"
            f"College: {college.name}\n"
            f"Contact: {college.contact_person}\n"
            f"Email: {college.contact_email}\n"
            f"Domain: {college.email_domain}\n"
            f"Website: {college.website_url or 'Not provided'}\n"
            f"Phone: {college.phone_no}\n\n"
            f"Review queue: {build_public_url('/approve-college')}"
        )
        send_email_notification(
            admin_email,
            f"New college approval request: {college.name}",
            admin_body,
            related_type="college_submission_admin",
            related_id=college.id,
        )


def notify_college_review(college):
    decision = "approved" if college.status == "approved" else "rejected"
    subject = f"College registration {decision}: {college.name}"
    reason_text = college.review_reason or "No additional note was provided."
    body = (
        f"Hello {college.contact_person or 'Team'},\n\n"
        f"Your college registration for {college.name} has been {decision}.\n"
        f"Review note: {reason_text}\n\n"
        f"Reviewed by: {college.reviewed_by or 'Approval Access'}\n"
        f"Reviewed at: {college.reviewed_at.strftime('%Y-%m-%d %H:%M UTC') if college.reviewed_at else 'Unknown'}\n\n"
        f"User portal: {build_public_url('/')}"
    )
    send_email_notification(
        college.contact_email,
        subject,
        body,
        related_type="college_review",
        related_id=college.id,
    )


def notify_opportunity_interest(opportunity, interested_user, message=""):
    if not opportunity.contact_email:
        return None

    body = (
        f"Hello,\n\n"
        f"{interested_user.name} ({interested_user.email}) showed interest in your {opportunity.opportunity_type} post.\n"
        f"Title: {opportunity.title}\n"
        f"College: {interested_user.college or 'Not added'}\n"
        f"Message: {message or 'No message provided.'}\n\n"
        f"Browse opportunities: {build_public_url('/opportunities')}"
    )
    return send_email_notification(
        opportunity.contact_email,
        f"New interest on {opportunity.title}",
        body,
        related_type="opportunity_interest",
        related_id=opportunity.id,
    )


def require_admin_user():
    user = current_user()
    if not user:
        flash("Please login with an admin account.", "warning")
        return None, redirect(url_for("login"))
    if user.role != "admin":
        flash("Admin access required.", "danger")
        return None, abort(403)
    return user, None


def get_college_review_queue():
    colleges = College.query.order_by(
        College.status.asc(),
        College.created_at.desc(),
        College.name.asc(),
    ).all()
    pending_count = sum(1 for college in colleges if college.status == "pending")
    approved_count = sum(1 for college in colleges if college.status == "approved")
    rejected_count = sum(1 for college in colleges if college.status == "rejected")
    visible_colleges = [college for college in colleges if college.status != "rejected"]
    return visible_colleges, pending_count, approved_count, rejected_count


def get_reviewer_label():
    user = current_user()
    if user and user.role == "admin":
        return f"{user.name} ({user.email})"
    return "Approval Access Code"


def set_college_review_status(college_id, status, review_reason="", reviewed_by=""):
    college = db.session.get(College, college_id)
    if not college:
        abort(404)

    cleaned_reason = normalize_text(review_reason)
    if status == "rejected" and not cleaned_reason:
        flash("Please provide a reason before rejecting the college.", "warning")
        return None

    college.status = status
    college.is_active = status == "approved"
    college.review_reason = cleaned_reason
    college.reviewed_at = datetime.utcnow()
    college.reviewed_by = reviewed_by or get_reviewer_label()
    sync_college_account_user(college)
    db.session.commit()
    return college


def _password_reset_serializer():
    return URLSafeTimedSerializer(app.secret_key)


def _password_reset_fingerprint(user):
    return hashlib.sha256(user.password.encode("utf-8")).hexdigest()


def generate_password_reset_token(user):
    return _password_reset_serializer().dumps(
        {
            "user_id": user.id,
            "password_fingerprint": _password_reset_fingerprint(user),
        },
        salt="password-reset",
    )


def verify_password_reset_token(token):
    try:
        payload = _password_reset_serializer().loads(
            token,
            salt="password-reset",
            max_age=app.config["PASSWORD_RESET_EXPIRATION_SECONDS"],
        )
    except SignatureExpired:
        return None, "This password reset link has expired. Please request a new one."
    except BadSignature:
        return None, "This password reset link is invalid. Please request a new one."

    user = db.session.get(User, payload.get("user_id"))
    if not user:
        return None, "We could not find that account. Please request a new reset link."

    expected_fingerprint = payload.get("password_fingerprint")
    if expected_fingerprint != _password_reset_fingerprint(user):
        return None, "This password reset link is no longer valid. Please request a new one."

    return user, None


def ensure_user_schema():
    required_columns = {
        "phone_no": "VARCHAR(20) DEFAULT ''",
        "date_of_birth": "VARCHAR(10) DEFAULT ''",
        "course": "VARCHAR(120) DEFAULT ''",
        "batch": "VARCHAR(50) DEFAULT ''",
        "college_roll_no": "VARCHAR(50) DEFAULT ''",
        "university_roll_no": "VARCHAR(50) DEFAULT ''",
        "current_company": "VARCHAR(150) DEFAULT ''",
        "job_title": "VARCHAR(150) DEFAULT ''",
        "employment_status": "VARCHAR(50) DEFAULT ''",
    }

    try:
        with db.engine.begin() as conn:
            table_names = {
                row[0]
                for row in conn.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "user" not in table_names:
                return

            existing_columns = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(user)").fetchall()
            }
            for column_name, column_sql in required_columns.items():
                if column_name not in existing_columns:
                    conn.exec_driver_sql(
                        f"ALTER TABLE user ADD COLUMN {column_name} {column_sql}"
                    )
    except Exception as exc:
        print(f"Schema update warning: {exc}")


def ensure_college_schema():
    required_columns = {
        "contact_person": "VARCHAR(150) DEFAULT ''",
        "contact_email": "VARCHAR(150) DEFAULT ''",
        "phone_no": "VARCHAR(20) DEFAULT ''",
        "website_url": "VARCHAR(255) DEFAULT ''",
        "about": "TEXT DEFAULT ''",
        "principal_name": "VARCHAR(150) DEFAULT ''",
        "head_of_department": "VARCHAR(150) DEFAULT ''",
        "profile_pic": "VARCHAR(200) DEFAULT 'default.png'",
        "status": "VARCHAR(20) DEFAULT 'approved'",
        "is_active": "BOOLEAN DEFAULT 1",
        "created_at": "DATETIME",
        "review_reason": "TEXT DEFAULT ''",
        "reviewed_at": "DATETIME",
        "reviewed_by": "VARCHAR(150) DEFAULT ''",
    }

    try:
        with db.engine.begin() as conn:
            table_names = {
                row[0]
                for row in conn.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if "college" not in table_names:
                return

            existing_columns = {
                row[1] for row in conn.exec_driver_sql("PRAGMA table_info(college)").fetchall()
            }
            for column_name, column_sql in required_columns.items():
                if column_name not in existing_columns:
                    conn.exec_driver_sql(
                        f"ALTER TABLE college ADD COLUMN {column_name} {column_sql}"
                    )

            if "status" in existing_columns or "status" in required_columns:
                conn.exec_driver_sql(
                    """
                    UPDATE college
                    SET status = CASE
                        WHEN status IS NULL OR TRIM(status) = '' THEN
                            CASE WHEN COALESCE(is_active, 0) = 1 THEN 'approved' ELSE 'pending' END
                        ELSE LOWER(status)
                    END
                    """
                )
                conn.exec_driver_sql(
                    """
                    UPDATE college
                    SET is_active = CASE
                        WHEN status = 'approved' THEN 1
                        ELSE 0
                    END
                    """
                )
    except Exception as exc:
        print(f"College schema update warning: {exc}")


with app.app_context():
    db.create_all()
    ensure_user_schema()
    ensure_college_schema()
    sync_all_college_account_users()


def current_user():
    """Return the currently logged-in User or None."""
    user_id = session.get('user_id')
    if not user_id:
        return None
    try:
        # Use session.get to avoid SAWarnings with Query.get
        return db.session.get(User, user_id)
    except Exception:
        return None

@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(e):
    flash("Uploaded file is too large. Max size is 16MB.", "danger")
    return redirect(request.referrer or url_for("dashboard"))

@app.context_processor
def inject_user():
    """Inject `user` and helper counts into all templates."""
    user = current_user()
    new_requests = 0
    new_messages = 0
    if user:
        if can_use_connections(user):
            try:
                new_requests = Connection.query.filter_by(receiver_id=user.id, status='pending').count()
            except Exception:
                new_requests = 0
        try:
            new_messages = Message.query.filter_by(receiver_id=user.id, seen=False).count()
        except Exception:
            new_messages = 0
    return dict(
        user=user,
        current_user=user,
        new_requests=new_requests,
        new_messages=new_messages,
        can_use_connections=can_use_connections,
        can_connect_users=can_connect_users,
        can_post_opportunity=can_post_opportunity,
        is_college_account=is_college_account,
        is_video_file=is_video_file,
        is_pdf_file=is_pdf_file,
        employment_status_label=employment_status_label,
    )


@app.route("/")
def home():
    user = current_user()
    if user:
        return redirect(url_for("dashboard"))
    return render_template("home.html")


@app.route("/college-select", methods=["GET", "POST"])
def college_select():
    next_page = request.values.get("next", "login")
    return redirect(url_for("role_select", next=next_page))


@app.route("/role-select", methods=["GET", "POST"])
def role_select():
    allowed_next_pages = {"login", "register"}

    if request.method == "POST":
        user_type = normalize_text(request.form.get("user_type")).lower()
        next_page = normalize_text(request.form.get("next", "login")).lower()
        if next_page not in allowed_next_pages:
            next_page = "login"
        
        if not user_type:
            flash("Please select how you want to continue!")
            return redirect(url_for("role_select", next=next_page))

        if user_type not in {"student", "alumni", "college"}:
            flash("Please choose a valid option.")
            return redirect(url_for("role_select", next=next_page))

        session.pop("selected_college", None)

        if user_type == "college":
            session["selected_user_type"] = user_type
            if next_page == "login":
                return redirect(url_for("login"))
            return redirect(url_for("register_college"))

        session["selected_user_type"] = user_type

        return redirect(url_for(next_page))

    next_page = normalize_text(request.args.get("next", "login")).lower()
    if next_page not in allowed_next_pages:
        next_page = "login"
    return render_template("role_select.html", next=next_page)


@app.route("/register", methods=["GET", "POST"])
def register():
    if "selected_user_type" not in session:
        return redirect(url_for("role_select", next="register"))

    user_type = session.get("selected_user_type")
    if user_type == "college":
        return redirect(url_for("register_college"))

    registered_colleges = get_registered_colleges()

    if request.method == "POST":
        try:
            name = normalize_text(request.form.get("name"))
            email = normalize_text(request.form.get("email")).lower()
            phone_no = normalize_text(request.form.get("phone_no"))
            password = request.form.get("password") or ""
            grad_year = normalize_text(request.form.get("grad_year"))
            date_of_birth = normalize_text(request.form.get("date_of_birth"))
            selected_college_name = normalize_text(request.form.get("college"))
            registered_college = get_registered_college_by_name(selected_college_name)
            role_details, missing_role_fields, role_detail_errors = collect_role_details(
                request.form,
                user_type,
            )

            # Basic validation
            if not all([name, email, phone_no, password, grad_year, date_of_birth, selected_college_name]):
                flash("All fields are required!")
                return redirect(url_for("register"))

            if not registered_college:
                flash("Please select a registered college.")
                return redirect(url_for("register"))

            if role_detail_errors:
                flash(role_detail_errors[0])
                return redirect(url_for("register"))

            if missing_role_fields:
                flash(f"Please fill: {', '.join(missing_role_fields)}.")
                return redirect(url_for("register"))

            if not is_valid_phone_number(phone_no):
                flash("Phone number must be exactly 10 digits.")
                return redirect(url_for("register"))

            if not is_valid_date_of_birth(date_of_birth):
                flash("Please select a valid date of birth.")
                return redirect(url_for("register"))

            if user_type == "student" and not email_matches_domain(email, registered_college.email_domain):
                flash(f"Students must use the official {registered_college.name} email domain.")
                return redirect(url_for("register"))

            if User.query.filter_by(email=email).first():
                flash("Email already registered!")
                return redirect(url_for("register"))

            # Create new user with hashed password and default role
            hashed_password = generate_password_hash(password)
            new_user = User(
                name=name,
                email=email,
                phone_no=normalize_phone_number(phone_no),
                password=hashed_password,
                college=registered_college.name,
                grad_year=grad_year,
                date_of_birth=date_of_birth,
                role="user",      # Default role
                user_type=user_type,
                **role_details,
            )

            db.session.add(new_user)
            db.session.commit()
            flash("Registered successfully! Please login.")
            return redirect(url_for("login"))

        except Exception as e:
            db.session.rollback()
            flash("An error occurred during registration. Please try again.")
            print(f"Registration error: {str(e)}")  # For debugging
            return redirect(url_for("register"))

    return render_template(
        "register.html",
        user_type=user_type,
        course_options=COURSE_OPTIONS,
        btech_branch_options=BTECH_BRANCH_OPTIONS,
        employment_status_options=EMPLOYMENT_STATUS_OPTIONS,
        registered_colleges=registered_colleges,
    )


@app.route("/register-college", methods=["GET", "POST"])
def register_college():
    if request.method == "POST":
        try:
            name = normalize_text(request.form.get("name"))
            contact_person = normalize_text(request.form.get("contact_person"))
            contact_email = normalize_text(request.form.get("contact_email")).lower()
            phone_no = normalize_text(request.form.get("phone_no"))
            email_domain = normalize_email_domain(request.form.get("email_domain"))
            website_url = normalize_text(request.form.get("website_url"))
            about = normalize_text(request.form.get("about"))
            principal_name = normalize_text(request.form.get("principal_name"))
            head_of_department = normalize_text(request.form.get("head_of_department"))
            password = request.form.get("password") or ""
            confirm_password = request.form.get("confirm_password") or ""

            if not all([name, contact_person, contact_email, phone_no, email_domain, website_url, password, confirm_password]):
                flash("All college registration fields are required.")
                return redirect(url_for("register_college"))

            if password != confirm_password:
                flash("College account passwords do not match.")
                return redirect(url_for("register_college"))

            if len(password) < 8:
                flash("College account password must be at least 8 characters.")
                return redirect(url_for("register_college"))

            if not is_valid_phone_number(phone_no):
                flash("Phone number must be exactly 10 digits.")
                return redirect(url_for("register_college"))

            if not is_valid_email_domain(email_domain):
                flash("Please enter a valid official college email domain.")
                return redirect(url_for("register_college"))

            if not is_valid_url(website_url):
                flash("Please enter a valid college website starting with http:// or https://.")
                return redirect(url_for("register_college"))

            if not email_matches_domain(contact_email, email_domain):
                flash("Contact email must use the same official college domain.")
                return redirect(url_for("register_college"))

            if College.query.filter(College.name.ilike(name)).first():
                flash("This college is already registered.")
                return redirect(url_for("register_college"))

            if College.query.filter_by(email_domain=email_domain).first():
                flash("This college email domain is already registered.")
                return redirect(url_for("register_college"))

            if College.query.filter_by(contact_email=contact_email).first():
                flash("This contact email is already used for another college.")
                return redirect(url_for("register_college"))

            existing_user = User.query.filter_by(email=contact_email).first()
            if existing_user:
                flash("This contact email is already used for another account.")
                return redirect(url_for("register_college"))

            new_college = College(
                name=name,
                contact_person=contact_person,
                contact_email=contact_email,
                phone_no=normalize_phone_number(phone_no),
                email_domain=email_domain,
                website_url=website_url,
                about=about,
                principal_name=principal_name,
                head_of_department=head_of_department,
                status="pending",
                is_active=False,
            )

            db.session.add(new_college)
            sync_college_account_user(
                new_college,
                password_hash=generate_password_hash(password),
            )
            db.session.commit()
            try:
                notify_college_submission(new_college)
            except Exception as exc:
                print(f"College submission notification warning: {exc}")
            flash("College registration submitted. An admin must approve it before students and alumni can choose it, and before the college account can login.")
            session.pop("selected_user_type", None)
            return redirect(url_for("role_select", next="register"))

        except Exception as exc:
            db.session.rollback()
            flash("An error occurred during college registration. Please try again.")
            print(f"College registration error: {exc}")
            return redirect(url_for("register_college"))

    return render_template("register_college.html")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    reset_link = None

    if request.method == "POST":
        email = normalize_text(request.form.get("email")).lower()
        if not email:
            flash("Please enter your registered email.", "warning")
            return render_template("forgot_password.html", reset_link=None)

        user = User.query.filter_by(email=email).first()
        flash(
            "If an account exists for that email, a password reset link is ready.",
            "info",
        )

        if user and app.config["EXPOSE_PASSWORD_RESET_LINK"]:
            reset_link = url_for(
                "reset_password",
                token=generate_password_reset_token(user),
            )

        return render_template("forgot_password.html", reset_link=reset_link)

    return render_template("forgot_password.html", reset_link=None)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user, error_message = verify_password_reset_token(token)
    if error_message:
        flash(error_message, "warning")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        if not password or not confirm_password:
            flash("Please enter and confirm your new password.", "warning")
            return render_template("reset_password.html", user=user)

        if password != confirm_password:
            flash("Passwords do not match.", "warning")
            return render_template("reset_password.html", user=user)

        try:
            user.password = generate_password_hash(password)
            db.session.commit()

            session.clear()
            if user.user_type:
                session["selected_user_type"] = user.user_type

            flash("Password reset successful. Please login with your new password.", "success")
            return redirect(url_for("login"))
        except Exception as e:
            db.session.rollback()
            flash("An error occurred while resetting your password. Please try again.", "danger")
            print(f"Password reset error: {str(e)}")
            return render_template("reset_password.html", user=user)

    return render_template("reset_password.html", user=user)


@app.route("/login", methods=["GET", "POST"])
def login():
    if "selected_user_type" not in session:
        return redirect(url_for("role_select", next="login"))

    if request.method == "POST":
        try:
            selected_user_type = session.get("selected_user_type")
            email = normalize_text(request.form.get("email")).lower()
            password = request.form.get("password")

            # Validate input
            if not email or not password:
                flash("Please enter both email and password!")
                return redirect(url_for("login"))

            # Find user and verify password
            user = User.query.filter_by(email=email).first()
            if not user or not check_password_hash(user.password, password):
                flash("Invalid email or password!")
                return redirect(url_for("login"))

            if user.user_type and selected_user_type and user.user_type.lower() != selected_user_type:
                flash(
                    f"This account is registered as {user.user_type}. "
                    f"Please select {user.user_type} login."
                )
                return redirect(url_for("login"))

            if selected_user_type == "student":
                registered_college = get_registered_college_by_name(user.college)
                if registered_college:
                    if not email_matches_domain(email, registered_college.email_domain):
                        flash("Students must login using their official college email.")
                        return redirect(url_for("login"))
                elif not is_college_email(email):
                    flash("Students must login using their college email.")
                    return redirect(url_for("login"))

            if selected_user_type == "college":
                linked_college = get_linked_college_for_user(user, include_pending=True)
                if not linked_college:
                    flash("This college account is not linked to a college profile yet.")
                    return redirect(url_for("login"))
                if linked_college.status != "approved" or not linked_college.is_active:
                    flash("College login becomes available after the college request is approved.", "warning")
                    return redirect(url_for("login"))

            # Clear any existing session and set new session
            session.clear()
            session["user_id"] = user.id
            session["user_email"] = user.email
            flash(f"Welcome back, {user.name}!")
            return redirect(url_for("dashboard"))

        except Exception as e:
            db.session.rollback()
            flash("An error occurred during login. Please try again.")
            print(f"Login error: {str(e)}")
            return redirect(url_for("login"))

    user_type = session.get("selected_user_type")
    return render_template("login.html", user_type=user_type)


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully!")
    return redirect(url_for("home"))


# Event routes
@app.route("/events")
def events():
    if not current_user():
        return redirect(url_for("login"))

    events_list = Event.query.filter_by(is_active=True).order_by(Event.date.desc()).all()
    return render_template("events.html", events=events_list)


@app.route("/event/new", methods=["GET", "POST"])
def new_event():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    if request.method == "POST":
        try:
            title = request.form.get("title")
            description = request.form.get("description")
            date_str = request.form.get("date")
            location = request.form.get("location")
            event_type = request.form.get("event_type")

            # Handle image upload
            image = None
            if "image" in request.files:
                file = request.files["image"]
                if file and allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    # Avoid collisions by prefixing with timestamp+uuid
                    filename = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex}_{filename}"
                    file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
                    image = filename

            # Convert date string to datetime
            if not date_str:
                flash("Event date is required.", "warning")
                return redirect(url_for("new_event"))
            date = datetime.strptime(date_str, "%Y-%m-%dT%H:%M")

            event = Event(
                title=title,
                description=description,
                date=date,
                location=location,
                event_type=event_type,
                author_id=user.id,
                image=image
            )

            db.session.add(event)
            db.session.commit()

            flash("Event created successfully!", "success")
            return redirect(url_for("events"))

        except Exception as e:
            db.session.rollback()
            flash("Error creating event. Please try again.", "danger")
            print(f"Error creating event: {str(e)}")
            return redirect(url_for("new_event"))

    return render_template("new_event.html")


@app.route("/event/<int:event_id>")
def event_detail(event_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    event = db.session.get(Event, event_id)
    if not event:
        abort(404)

    comments = Comment.query.filter_by(event_id=event_id).order_by(Comment.created_at.desc()).all()
    attendees = EventAttendee.query.filter_by(event_id=event_id, status='going').all()

    user_status = None
    attendee = EventAttendee.query.filter_by(event_id=event_id, user_id=user.id).first()
    if attendee:
        user_status = attendee.status

    return render_template("event_detail.html",
                          event=event,
                          comments=comments,
                          attendees=attendees,
                          user_status=user_status)


@app.route("/event/<int:event_id>/comment", methods=["POST"])
def add_comment(event_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    try:
        content = request.form.get("content")
        if content:
            comment = Comment(
                content=content,
                author_id=user.id,
                event_id=event_id
            )
            db.session.add(comment)
            db.session.commit()
            flash("Comment added successfully!", "success")
        else:
            flash("Comment cannot be empty!", "warning")
    except Exception as e:
        db.session.rollback()
        flash("Error adding comment. Please try again.", "danger")
        print(f"Error adding comment: {str(e)}")

    return redirect(url_for("event_detail", event_id=event_id))


@app.route("/event/<int:event_id>/attend", methods=["POST"])
def attend_event(event_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    try:
        status = request.form.get("status", "going")
        attendee = EventAttendee.query.filter_by(event_id=event_id, user_id=user.id).first()

        if attendee:
            attendee.status = status
        else:
            attendee = EventAttendee(
                user_id=user.id,
                event_id=event_id,
                status=status
            )
            db.session.add(attendee)

        db.session.commit()
        flash("Response updated successfully!", "success")
    except Exception as e:
        db.session.rollback()
        flash("Error updating response. Please try again.", "danger")
        print(f"Error updating attendance: {str(e)}")

    return redirect(url_for("event_detail", event_id=event_id))


@app.route("/dashboard")
def dashboard():
    try:
        if "user_id" not in session:
            flash("Please login to access the dashboard.", "warning")
            return redirect(url_for("login"))

        user = db.session.get(User, session["user_id"])  # robust get
        if not user:
            session.clear()
            flash("User not found. Please login again.", "warning")
            return redirect(url_for("login"))

        # Compute counts with guards
        if can_use_connections(user):
            try:
                new_requests = Connection.query.filter_by(receiver_id=user.id, status="pending").count()
            except Exception:
                new_requests = 0
        else:
            new_requests = 0

        try:
            new_messages = Message.query.filter_by(receiver_id=user.id, seen=False).count()
        except Exception:
            new_messages = 0

        if can_use_connections(user):
            try:
                connections_count = Connection.query.filter(
                    ((Connection.sender_id == user.id) | (Connection.receiver_id == user.id)) &
                    (Connection.status == "accepted")
                ).count()
            except Exception:
                connections_count = 0
        else:
            connections_count = 0

        # Get recent posts
        try:
            recent_posts = Post.query.order_by(Post.created_at.desc()).limit(5).all()
        except Exception:
            recent_posts = []
            
        if can_use_connections(user):
            try:
                # Get recent connections (use timestamp; updated_at doesn't exist)
                recent_connections = Connection.query.filter(
                    ((Connection.sender_id == user.id) | (Connection.receiver_id == user.id)) &
                    (Connection.status == "accepted")
                ).order_by(Connection.timestamp.desc()).limit(5).all()
            except Exception:
                recent_connections = []
        else:
            recent_connections = []

        try:
            recent_opportunities = get_open_opportunities(limit=5)
        except Exception:
            recent_opportunities = []

        college_record = get_linked_college_for_user(user, include_pending=True)
        college_website = college_record.website_url if college_record and college_record.website_url else ""

        return render_template(
            "dashboard.html",
            user=user,
            new_requests=new_requests,
            new_messages=new_messages,
            connections_count=connections_count,
            recent_posts=recent_posts,
            recent_connections=recent_connections,
            recent_opportunities=recent_opportunities,
            open_opportunities_count=Opportunity.query.filter_by(status="open").count(),
            college_website=college_website,
            college_record=college_record,
            college_profiles=get_college_directory_profiles(),
            user_post_count=Post.query.filter_by(author_id=user.id).count(),
            user_event_count=Event.query.filter_by(author_id=user.id).count(),
        )

    except Exception as e:
        # Single consolidated exception handler
        import traceback
        print(f"Unexpected dashboard error: {str(e)}")
        print(traceback.format_exc())
        session.clear()
        flash("An unexpected error occurred. Please login again.", "danger")
        return redirect(url_for("login"))


@app.route("/portal")
@app.route("/users")
def list_users():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    search_query = normalize_text(request.args.get("q"))
    role_filter = normalize_text(request.args.get("role", "all")).lower()
    scope_filter = normalize_text(request.args.get("scope", "all")).lower()

    users_query = User.query.filter(User.id != user.id, User.user_type != "college")

    if role_filter in {"student", "alumni"}:
        users_query = users_query.filter(User.user_type == role_filter)

    if search_query:
        search_terms = [term for term in re.split(r"\s+", search_query) if term]
        for raw_term in search_terms:
            term = normalize_text(raw_term).lower()
            like_query = f"%{raw_term}%"
            term_filters = [
                User.name.ilike(like_query),
                User.email.ilike(like_query),
                User.phone_no.ilike(like_query),
                User.college.ilike(like_query),
                User.course.ilike(like_query),
                User.batch.ilike(like_query),
                User.grad_year.ilike(like_query),
                User.college_roll_no.ilike(like_query),
                User.university_roll_no.ilike(like_query),
                User.current_company.ilike(like_query),
                User.job_title.ilike(like_query),
                User.employment_status.ilike(like_query),
                User.skills.ilike(like_query),
                User.bio.ilike(like_query),
                User.user_type.ilike(like_query),
            ]

            matching_status_values = [
                value
                for value, label in EMPLOYMENT_STATUS_OPTIONS
                if term in value.lower() or term in label.lower()
            ]
            if matching_status_values:
                term_filters.append(User.employment_status.in_(matching_status_values))

            if term in {"student", "students"}:
                term_filters.append(User.user_type == "student")
            elif term in {"alumni", "alumnus", "alumna", "graduate", "graduates"}:
                term_filters.append(User.user_type == "alumni")

            users_query = users_query.filter(or_(*term_filters))

    members = users_query.order_by(User.college.asc(), User.user_type.asc(), User.name.asc()).all()
    sections = {
        "same_students": [],
        "same_alumni": [],
        "other_students": [],
        "other_alumni": [],
        "other_members": [],
    }

    for member in members:
        if can_connect_users(user, member):
            try:
                status = Connection.get_connection_status(user.id, member.id)
            except Exception:
                status = None
        else:
            status = None

        is_same_college = member.college == user.college
        if scope_filter == "same" and not is_same_college:
            continue
        if scope_filter == "other" and is_same_college:
            continue

        member_data = {
            "user": member,
            "status": status,
            "is_same_college": is_same_college,
            "can_connect": can_connect_users(user, member),
        }

        if member.user_type == "student":
            bucket = "same_students" if is_same_college else "other_students"
        elif member.user_type == "alumni":
            bucket = "same_alumni" if is_same_college else "other_alumni"
        else:
            bucket = "other_members"
        sections[bucket].append(member_data)

    portal_sections = [
        {
            "title": "Students from your college",
            "description": f"Current students from {user.college}",
            "members": sections["same_students"],
            "tone": "primary",
        },
        {
            "title": "Alumni from your college",
            "description": f"Graduates from {user.college}",
            "members": sections["same_alumni"],
            "tone": "info",
        },
        {
            "title": "Students from other colleges",
            "description": "Explore students across the wider network",
            "members": sections["other_students"],
            "tone": "success",
        },
        {
            "title": "Alumni from other colleges",
            "description": "Discover alumni beyond your own campus",
            "members": sections["other_alumni"],
            "tone": "warning",
        },
    ]

    if sections["other_members"]:
        portal_sections.append(
            {
                "title": "Other members",
                "description": "Legacy accounts without a student or alumni label",
                "members": sections["other_members"],
                "tone": "secondary",
            }
        )

    stats = {
        "same_college": len(sections["same_students"]) + len(sections["same_alumni"]),
        "other_colleges": len(sections["other_students"]) + len(sections["other_alumni"]),
        "students": len(sections["same_students"]) + len(sections["other_students"]),
        "alumni": len(sections["same_alumni"]) + len(sections["other_alumni"]),
    }
    portal_result_count = sum(len(section["members"]) for section in portal_sections)

    return render_template(
        "users.html",
        portal_sections=portal_sections,
        stats=stats,
        portal_result_count=portal_result_count,
        search_query=search_query,
        role_filter=role_filter,
        scope_filter=scope_filter,
        current_college=user.college,
    )

    # Legacy flat directory logic retained below but unreachable.
    user = current_user()
    # If not signed in, show public view (list all users) or require sign-in here.
    if not user:
        return redirect(url_for("login"))
    # Show all other users (exclude only self) and include connection status
    users = User.query.filter(User.id != user.id).all()

    users_with_status = []
    for u in users:
        try:
            status = Connection.get_connection_status(user.id, u.id)
        except Exception:
            status = None
        users_with_status.append({
            'user': u,
            'status': status
        })

    return render_template("users.html", users=users_with_status)



@app.route('/post/<int:post_id>')
def post_detail(post_id):
    user = current_user()
    if not user:
        return redirect(url_for('login'))

    post = Post.query.get_or_404(post_id)
    return render_template('post_detail.html', post=post)



@app.route("/profile", defaults={'user_id': None})
@app.route("/profile/<int:user_id>")
def profile(user_id):
    viewer = current_user()
    if user_id is None:
        profile_user = viewer
        if not profile_user:
            flash("Please login first!")
            return redirect(url_for("login"))
        profile_college = get_linked_college_for_user(profile_user, include_pending=True)
        return render_template(
            "profile.html",
            profile_user=profile_user,
            connection_status=None,
            can_connect=False,
            is_own_profile=True,
            college_record=profile_college,
            profile_college_website=profile_college.website_url if profile_college and profile_college.website_url else "",
        )
    else:
        profile_user = db.session.get(User, user_id)
        if not profile_user:
            flash("User not found!")
            return redirect(url_for("dashboard"))
        # compute connection status between current user and viewed user if logged in
        status = None
        can_connect = can_connect_users(viewer, profile_user)
        if can_connect:
            try:
                status = Connection.get_connection_status(viewer.id, profile_user.id)
            except Exception:
                status = None
        profile_college = get_linked_college_for_user(profile_user, include_pending=True)
        return render_template(
            "profile.html",
            profile_user=profile_user,
            connection_status=status,
            can_connect=can_connect,
            is_own_profile=bool(viewer and viewer.id == profile_user.id),
            college_record=profile_college,
            profile_college_website=profile_college.website_url if profile_college and profile_college.website_url else "",
        )


@app.route("/connect/<int:user_id>")
def connect(user_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    target_user = db.session.get(User, user_id)
    if not target_user:
        flash("User not found.", "warning")
        return redirect(url_for("list_users"))

    if user.id == user_id:
        flash("You cannot connect with yourself.")
        return redirect(url_for("list_users"))

    if not can_connect_users(user, target_user):
        flash("College accounts can message members, but they do not use connection requests.", "info")
        return redirect(url_for("list_users"))

    existing = Connection.query.filter(
        ((Connection.sender_id == user.id) & (Connection.receiver_id == user_id)) |
        ((Connection.sender_id == user_id) & (Connection.receiver_id == user.id))
    ).first()

    if existing:
        flash("Request already sent or connected!")
        return redirect(url_for("list_users"))

    conn = Connection(sender_id=user.id, receiver_id=user_id)
    db.session.add(conn)
    db.session.commit()
    flash("Connection request sent!")
    return redirect(url_for("list_users"))


@app.route("/requests")
def requests_page():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    if not can_use_connections(user):
        flash("College accounts do not have connection requests.", "info")
        return redirect(url_for("dashboard"))

    received = Connection.query.filter_by(receiver_id=user.id, status="pending").all()
    requests_with_sender = []
    # N+1 kept simple; can be optimized with join if needed
    for r in received:
        sender = db.session.get(User, r.sender_id)
        requests_with_sender.append({
            "connection": r,
            "sender": sender
        })

    return render_template("requests.html", requests=requests_with_sender)


@app.route("/accept_request/<int:connection_id>")
def accept_request(connection_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    if not can_use_connections(user):
        flash("College accounts do not have connection requests.", "info")
        return redirect(url_for("dashboard"))

    conn = db.session.get(Connection, connection_id)
    if conn and conn.receiver_id == user.id:
        conn.status = "accepted"
        db.session.commit()
        flash("Request accepted!")
    else:
        flash("Not authorized or request not found.", "warning")
    return redirect(url_for("requests_page"))


@app.route("/reject_request/<int:connection_id>")
def reject_request(connection_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    if not can_use_connections(user):
        flash("College accounts do not have connection requests.", "info")
        return redirect(url_for("dashboard"))

    conn = db.session.get(Connection, connection_id)
    if conn and conn.receiver_id == user.id:
        # Mark as rejected instead of deleting silently
        conn.status = "rejected"
        db.session.commit()
        flash("Request rejected!")
    else:
        flash("Not authorized or request not found.", "warning")
    return redirect(url_for("requests_page"))


@app.route("/chat/<int:receiver_id>", methods=["GET", "POST"])
def chat(receiver_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    receiver = db.session.get(User, receiver_id)
    if not receiver:
        flash("User not found!")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        # Accept both 'content' (server-side) and 'message' (older template)
        content = request.form.get("content") or request.form.get("message")
        media_file = request.files.get("media")
        filename = None
        if media_file and media_file.filename != "" and allowed_file(media_file.filename):
            base = secure_filename(media_file.filename)
            filename = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex}_{base}"
            media_file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))

        message = Message(sender_id=user.id, receiver_id=receiver_id, content=content, media=filename)
        db.session.add(message)
        db.session.commit()
        return redirect(url_for("chat", receiver_id=receiver_id))

    messages = Message.query.filter(
        ((Message.sender_id == user.id) & (Message.receiver_id == receiver_id)) |
        ((Message.sender_id == receiver_id) & (Message.receiver_id == user.id))
    ).order_by(Message.timestamp.asc()).all()

    unseen = Message.query.filter_by(receiver_id=user.id, sender_id=receiver_id, seen=False).all()
    for m in unseen:
        m.seen = True
    db.session.commit()

    return render_template("chat.html", other_user=receiver, messages=messages)


# -----------------------------
# API endpoints for AJAX chat
# -----------------------------
def message_to_dict(m: Message):
    return {
        'id': m.id,
        'sender_id': m.sender_id,
        'receiver_id': m.receiver_id,
        'content': m.content,
        'media': m.media,
        'timestamp': m.timestamp.isoformat(),
        'seen': bool(m.seen)
    }


@app.route('/api/messages/<int:receiver_id>', methods=['GET', 'POST'])
def api_messages(receiver_id):
    user = current_user()
    if not user:
        return jsonify({'error': 'authentication required'}), 401

    receiver = db.session.get(User, receiver_id)
    if not receiver:
        return jsonify({'error': 'receiver not found'}), 404

    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        content = data.get('content') or request.form.get('content') or request.form.get('message')
        if not content or not content.strip():
            return jsonify({'error': 'empty message'}), 400

        # For now we don't support media in the JSON API; clients can use the HTML form for uploads
        try:
            m = Message(sender_id=user.id, receiver_id=receiver_id, content=content.strip())
            db.session.add(m)
            db.session.commit()
            return jsonify({'message': message_to_dict(m)}), 201
        except Exception as e:
            db.session.rollback()
            print(f"API message create error: {e}")
            return jsonify({'error': 'could not create message'}), 500

    # GET: fetch messages between current user and receiver, optionally since timestamp or id
    q = Message.query.filter(
        ((Message.sender_id == user.id) & (Message.receiver_id == receiver_id)) |
        ((Message.sender_id == receiver_id) & (Message.receiver_id == user.id))
    )
    since = request.args.get('since')
    since_id = request.args.get('since_id', type=int)
    if since:
        try:
            since_dt = datetime.fromisoformat(since)
            q = q.filter(Message.timestamp > since_dt)
        except Exception:
            pass
    if since_id:
        q = q.filter(Message.id > since_id)

    msgs = q.order_by(Message.timestamp.asc()).all()

    # Mark as seen any messages that were sent to the current user
    try:
        to_mark = [m for m in msgs if m.receiver_id == user.id and not m.seen]
        for m in to_mark:
            m.seen = True
        if to_mark:
            db.session.commit()
    except Exception:
        db.session.rollback()

    return jsonify({'messages': [message_to_dict(m) for m in msgs]})


# simple count endpoints for polling badges
@app.route('/api/requests_count')
def api_requests_count():
    user = current_user()
    if not user or not can_use_connections(user):
        return jsonify({'count': 0})
    try:
        cnt = Connection.query.filter_by(receiver_id=user.id, status='pending').count()
    except Exception:
        cnt = 0
    return jsonify({'count': cnt})

@app.route('/api/unread_messages_count')
def api_unread_messages_count():
    user = current_user()
    if not user:
        return jsonify({'count': 0})
    try:
        cnt = Message.query.filter_by(receiver_id=user.id, seen=False).count()
    except Exception:
        cnt = 0
    return jsonify({'count': cnt})


@app.route("/update_profile", methods=["GET", "POST"])
def update_profile():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    registered_colleges = get_registered_colleges()
    if is_college_account(user):
        college_record = get_linked_college_for_user(user, include_pending=True)
        if not college_record:
            flash("College profile not found for this account.", "warning")
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            contact_person = normalize_text(request.form.get("contact_person"))
            website_url = normalize_text(request.form.get("website_url"))
            about = normalize_text(request.form.get("about"))
            principal_name = normalize_text(request.form.get("principal_name"))
            head_of_department = normalize_text(request.form.get("head_of_department"))

            cleaned_phone = normalize_phone_number(request.form.get("phone_no"))
            if not all([contact_person, cleaned_phone, website_url]):
                flash("Please fill the contact person, phone number, and website.", "warning")
                return redirect(url_for("update_profile"))
            if not is_valid_phone_number(cleaned_phone):
                flash("Phone number must be exactly 10 digits.")
                return redirect(url_for("update_profile"))
            if not is_valid_url(website_url):
                flash("Please enter a valid college website starting with http:// or https://.")
                return redirect(url_for("update_profile"))

            college_record.contact_person = contact_person
            college_record.phone_no = cleaned_phone
            college_record.website_url = website_url
            college_record.about = about
            college_record.principal_name = principal_name
            college_record.head_of_department = head_of_department

            user.name = college_record.name
            user.college = college_record.name
            user.phone_no = cleaned_phone
            user.bio = about

            if "profile_pic" in request.files:
                file = request.files["profile_pic"]
                if file and file.filename:
                    if not allowed_file(file.filename) or is_video_file(file.filename):
                        flash("Invalid profile picture type. Allowed types: png, jpg, jpeg, and gif.")
                        return redirect(url_for("update_profile"))
                    base = secure_filename(file.filename)
                    filename = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex}_{base}"
                    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                    file.save(filepath)
                    user.profile_pic = filename
                    college_record.profile_pic = filename

            sync_college_account_user(college_record, password_hash=user.password)
            db.session.commit()
            flash("College profile updated!", "success")
            return redirect(url_for("profile"))

        return render_template(
            "update_profile.html",
            user=user,
            college_record=college_record,
            registered_colleges=registered_colleges,
            course_options=COURSE_OPTIONS,
            btech_branch_options=BTECH_BRANCH_OPTIONS,
            selected_course="",
            selected_branch="",
            editable_phone_no=editable_phone_number(college_record.phone_no or user.phone_no),
            college_website=college_record.website_url if college_record.website_url else "",
        )

    if request.method == "POST":
        name = request.form.get("name")
        if name is not None:
            cleaned_name = normalize_text(name)
            if not cleaned_name:
                flash("Name cannot be empty.")
                return redirect(url_for("update_profile"))
            user.name = cleaned_name

        college = request.form.get("college")
        if college is not None:
            cleaned_college = normalize_text(college)
            selected_college = get_registered_college_by_name(cleaned_college) if cleaned_college else None
            if user.user_type in {"student", "alumni"} and not cleaned_college:
                flash("Please select a registered college.")
                return redirect(url_for("update_profile"))
            if cleaned_college and not selected_college:
                flash("Please select a registered college.")
                return redirect(url_for("update_profile"))
            if user.user_type == "student" and selected_college and not email_matches_domain(user.email, selected_college.email_domain):
                flash("Students can only switch to a college that matches their official email domain.")
                return redirect(url_for("update_profile"))
            user.college = selected_college.name if selected_college else ""

        grad_year = request.form.get("grad_year")
        if grad_year is not None:
            user.grad_year = normalize_text(grad_year)

        date_of_birth = request.form.get("date_of_birth")
        if date_of_birth is not None:
            cleaned_date_of_birth = normalize_text(date_of_birth)
            if cleaned_date_of_birth and not is_valid_date_of_birth(cleaned_date_of_birth):
                flash("Please select a valid date of birth.")
                return redirect(url_for("update_profile"))
            user.date_of_birth = cleaned_date_of_birth

        phone_no = request.form.get("phone_no")
        if phone_no is not None:
            cleaned_phone = normalize_phone_number(phone_no)
            if cleaned_phone and not is_valid_phone_number(cleaned_phone):
                flash("Phone number must be exactly 10 digits.")
                return redirect(url_for("update_profile"))
            user.phone_no = cleaned_phone

        course = request.form.get("course")
        if course is not None:
            _, _, normalized_course, course_error = resolve_course_selection(
                course,
                request.form.get("course_branch"),
            )
            if course_error:
                flash(course_error)
                return redirect(url_for("update_profile"))
            user.course = normalized_course

        batch = request.form.get("batch")
        if batch is not None:
            cleaned_batch = normalize_text(batch)
            if cleaned_batch and not is_valid_batch_range(cleaned_batch):
                flash("Batch must be in YYYY-YYYY format, like 2022-2026.")
                return redirect(url_for("update_profile"))
            user.batch = cleaned_batch

        college_roll_no = request.form.get("college_roll_no")
        if college_roll_no is not None:
            cleaned_college_roll_no = normalize_text(college_roll_no)
            if (
                cleaned_college_roll_no
                and not is_digits_only(cleaned_college_roll_no)
                and not is_unchanged_profile_value(cleaned_college_roll_no, user.college_roll_no)
            ):
                flash("College roll number must contain digits only.")
                return redirect(url_for("update_profile"))
            user.college_roll_no = cleaned_college_roll_no

        university_roll_no = request.form.get("university_roll_no")
        if university_roll_no is not None:
            cleaned_university_roll_no = normalize_text(university_roll_no)
            if (
                cleaned_university_roll_no
                and not is_digits_only(cleaned_university_roll_no)
                and not is_unchanged_profile_value(cleaned_university_roll_no, user.university_roll_no)
            ):
                flash("University roll number must contain digits only.")
                return redirect(url_for("update_profile"))
            user.university_roll_no = cleaned_university_roll_no

        current_company = request.form.get("current_company")
        if current_company is not None:
            user.current_company = normalize_text(current_company)

        job_title = request.form.get("job_title")
        if job_title is not None:
            user.job_title = normalize_text(job_title)

        employment_status = request.form.get("employment_status")
        if employment_status is not None:
            cleaned_employment_status = normalize_text(employment_status).lower()
            if cleaned_employment_status and cleaned_employment_status not in EMPLOYMENT_STATUS_LABELS:
                flash("Please choose a valid alumni work status.")
                return redirect(url_for("update_profile"))
            user.employment_status = cleaned_employment_status
            if cleaned_employment_status in {"employed", "interning"}:
                if not normalize_text(user.current_company) or not normalize_text(user.job_title):
                    flash("Please add both company and role for this work status.")
                    return redirect(url_for("update_profile"))
            if cleaned_employment_status in {"freelancer", "entrepreneur"} and not normalize_text(user.job_title):
                flash("Please add your current role or title for this work status.")
                return redirect(url_for("update_profile"))

        skills = request.form.get("skills")
        if skills is not None:
            user.skills = normalize_text(skills)

        bio = request.form.get("bio")
        if bio is not None:
            user.bio = normalize_text(bio)

        if "profile_pic" in request.files:
            file = request.files["profile_pic"]
            if file and file.filename:
                if not allowed_file(file.filename) or is_video_file(file.filename):
                    flash("Invalid profile picture type. Allowed types: png, jpg, jpeg, gif.")
                    return redirect(url_for("update_profile"))
                base = secure_filename(file.filename)
                filename = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex}_{base}"
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                user.profile_pic = filename

        db.session.commit()
        flash("Profile updated!", "success")
        return redirect(url_for("profile"))

    selected_course, selected_branch = split_course_value(user.course)
    profile_college = get_registered_college_by_name(user.college)
    return render_template(
        "update_profile.html",
        user=user,
        registered_colleges=registered_colleges,
        course_options=COURSE_OPTIONS,
        btech_branch_options=BTECH_BRANCH_OPTIONS,
        employment_status_options=EMPLOYMENT_STATUS_OPTIONS,
        selected_course=selected_course,
        selected_branch=selected_branch,
        editable_phone_no=editable_phone_number(user.phone_no),
        college_website=profile_college.website_url if profile_college and profile_college.website_url else "",
    )


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    if normalize_text(filename) == "default.png":
        return send_from_directory(os.path.join(app.static_folder, "uploads"), "default.png")
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)


# -----------------------------
# Admin Routes
# -----------------------------
@app.route("/approve-college/access", methods=["GET", "POST"])
def approval_access():
    if has_approval_access():
        return redirect(url_for("public_college_approval_queue"))

    next_page = safe_next_path(request.values.get("next"), "public_college_approval_queue")
    if request.method == "POST":
        provided_code = request.form.get("approval_code") or ""
        if provided_code == app.config["COLLEGE_APPROVAL_CODE"]:
            session["college_approval_access"] = True
            flash("Approval access granted.", "success")
            return redirect(next_page)

        flash("Invalid approval access code.", "danger")

    return render_template("approval_access.html", next_page=next_page)


@app.route("/approve-college/lock", methods=["POST"])
def lock_approval_access():
    session.pop("college_approval_access", None)
    flash("Approval access locked.", "info")
    return redirect(url_for("approval_access"))


@app.route("/admin/dashboard")
def admin_dashboard():
    admin_user, guard_response = require_admin_user()
    if guard_response:
        return guard_response

    recent_colleges = College.query.order_by(College.created_at.desc(), College.id.desc()).limit(6).all()
    recent_emails = EmailNotification.query.order_by(
        EmailNotification.created_at.desc(),
        EmailNotification.id.desc(),
    ).limit(6).all()
    recent_opportunities = Opportunity.query.order_by(
        Opportunity.created_at.desc(),
        Opportunity.id.desc(),
    ).limit(6).all()

    stats = {
        "users": User.query.count(),
        "students": User.query.filter_by(user_type="student").count(),
        "alumni": User.query.filter_by(user_type="alumni").count(),
        "pending_colleges": College.query.filter_by(status="pending").count(),
        "approved_colleges": College.query.filter_by(status="approved").count(),
        "rejected_colleges": College.query.filter_by(status="rejected").count(),
        "posts": Post.query.count(),
        "events": Event.query.count(),
        "open_opportunities": Opportunity.query.filter_by(status="open").count(),
        "jobs": Opportunity.query.filter(Opportunity.opportunity_type.in_(("job", "internship"))).count(),
        "mentorships": Opportunity.query.filter_by(opportunity_type="mentorship").count(),
        "interests": OpportunityInterest.query.count(),
        "emails": EmailNotification.query.count(),
    }
    return render_template(
        "admin_dashboard.html",
        admin_user=admin_user,
        stats=stats,
        recent_colleges=recent_colleges,
        recent_emails=recent_emails,
        recent_opportunities=recent_opportunities,
    )


@app.route("/admin/colleges")
def admin_colleges():
    admin_user, guard_response = require_admin_user()
    if guard_response:
        return guard_response

    colleges, pending_count, approved_count, rejected_count = get_college_review_queue()
    return render_template(
        "admin_colleges.html",
        admin_user=admin_user,
        colleges=colleges,
        pending_count=pending_count,
        approved_count=approved_count,
        rejected_count=rejected_count,
        approval_page_mode="admin",
        review_form_endpoint="admin_review_college",
    )


@app.route("/admin/colleges/<int:college_id>/review", methods=["POST"])
def admin_review_college(college_id):
    _, guard_response = require_admin_user()
    if guard_response:
        return guard_response

    decision = normalize_text(request.form.get("decision")).lower()
    if decision not in {"approved", "rejected"}:
        flash("Please choose a valid review action.", "warning")
        return redirect(url_for("admin_colleges"))

    college = set_college_review_status(
        college_id,
        decision,
        review_reason=request.form.get("review_reason"),
        reviewed_by=get_reviewer_label(),
    )
    if not college:
        return redirect(url_for("admin_colleges"))

    try:
        notify_college_review(college)
    except Exception as exc:
        print(f"College review notification warning: {exc}")

    flash(
        f"{college.name} {('approved successfully' if decision == 'approved' else 'rejected')}.",
        "success" if decision == "approved" else "warning",
    )
    return redirect(url_for("admin_colleges"))


@app.route("/admin/colleges/<int:college_id>/approve", methods=["POST"])
def approve_college(college_id):
    _, guard_response = require_admin_user()
    if guard_response:
        return guard_response

    college = set_college_review_status(
        college_id,
        "approved",
        review_reason=request.form.get("review_reason"),
        reviewed_by=get_reviewer_label(),
    )
    if not college:
        return redirect(url_for("admin_colleges"))
    try:
        notify_college_review(college)
    except Exception as exc:
        print(f"College review notification warning: {exc}")
    flash(f"{college.name} approved successfully.", "success")
    return redirect(url_for("admin_colleges"))


@app.route("/admin/colleges/<int:college_id>/reject", methods=["POST"])
def reject_college(college_id):
    _, guard_response = require_admin_user()
    if guard_response:
        return guard_response

    college = set_college_review_status(
        college_id,
        "rejected",
        review_reason=request.form.get("review_reason") or "Rejected without a review note.",
        reviewed_by=get_reviewer_label(),
    )
    if not college:
        return redirect(url_for("admin_colleges"))
    try:
        notify_college_review(college)
    except Exception as exc:
        print(f"College review notification warning: {exc}")
    flash(f"{college.name} rejected.", "warning")
    return redirect(url_for("admin_colleges"))


@app.route("/approve college")
@app.route("/approvecollege")
@app.route("/approve_college")
@app.route("/approve-college")
def public_college_approval_queue():
    guard_response = require_approval_access()
    if guard_response:
        return guard_response

    colleges, pending_count, approved_count, rejected_count = get_college_review_queue()
    return render_template(
        "admin_colleges.html",
        colleges=colleges,
        pending_count=pending_count,
        approved_count=approved_count,
        rejected_count=rejected_count,
        approval_page_mode="public",
        approval_page_eyebrow="Protected Approval",
        approval_page_title="College Approval Queue",
        approval_page_copy="Enter the approval access code once, then review college requests, notes, and email activity from this protected queue.",
        review_form_endpoint="public_review_college",
    )


@app.route("/approvecollege/<int:college_id>/review", methods=["POST"])
@app.route("/approve_college/<int:college_id>/review", methods=["POST"])
@app.route("/approve-college/<int:college_id>/review", methods=["POST"])
def public_review_college(college_id):
    guard_response = require_approval_access()
    if guard_response:
        return guard_response

    decision = normalize_text(request.form.get("decision")).lower()
    if decision not in {"approved", "rejected"}:
        flash("Please choose a valid review action.", "warning")
        return redirect(url_for("public_college_approval_queue"))

    college = set_college_review_status(
        college_id,
        decision,
        review_reason=request.form.get("review_reason"),
        reviewed_by=get_reviewer_label(),
    )
    if not college:
        return redirect(url_for("public_college_approval_queue"))

    try:
        notify_college_review(college)
    except Exception as exc:
        print(f"College review notification warning: {exc}")

    flash(
        f"{college.name} {('approved successfully' if decision == 'approved' else 'rejected')}.",
        "success" if decision == "approved" else "warning",
    )
    return redirect(url_for("public_college_approval_queue"))


@app.route("/approvecollege/<int:college_id>/approve", methods=["POST"])
@app.route("/approve_college/<int:college_id>/approve", methods=["POST"])
@app.route("/approve-college/<int:college_id>/approve", methods=["POST"])
def public_approve_college(college_id):
    guard_response = require_approval_access()
    if guard_response:
        return guard_response

    college = set_college_review_status(
        college_id,
        "approved",
        review_reason=request.form.get("review_reason"),
        reviewed_by=get_reviewer_label(),
    )
    if not college:
        return redirect(url_for("public_college_approval_queue"))
    try:
        notify_college_review(college)
    except Exception as exc:
        print(f"College review notification warning: {exc}")
    flash(f"{college.name} approved successfully.", "success")
    return redirect(url_for("public_college_approval_queue"))


@app.route("/approvecollege/<int:college_id>/reject", methods=["POST"])
@app.route("/approve_college/<int:college_id>/reject", methods=["POST"])
@app.route("/approve-college/<int:college_id>/reject", methods=["POST"])
def public_reject_college(college_id):
    guard_response = require_approval_access()
    if guard_response:
        return guard_response

    college = set_college_review_status(
        college_id,
        "rejected",
        review_reason=request.form.get("review_reason") or "Rejected without a review note.",
        reviewed_by=get_reviewer_label(),
    )
    if not college:
        return redirect(url_for("public_college_approval_queue"))
    try:
        notify_college_review(college)
    except Exception as exc:
        print(f"College review notification warning: {exc}")
    flash(f"{college.name} rejected.", "warning")
    return redirect(url_for("public_college_approval_queue"))


@app.route("/admin/init_db")
def init_db():
    """Initialize the database. Protect this in production!"""
    # Guard: allow when environment variable set OR logged-in admin
    allow_env = os.environ.get("ALLOW_INIT_DB") == "1"
    user = current_user()
    allow_user = bool(user and user.role == 'admin')
    if not (allow_env or allow_user):
        return abort(403)

    try:
        # Create upload folders
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

        # Create database tables
        with app.app_context():
            db.create_all()

        return "Database initialized successfully!"
    except Exception as e:
        error_msg = f"Error initializing database: {str(e)}"
        print(error_msg)
        print("Possible fixes:")
        print(" - Ensure the instance folder is writable and not synced/locked by OneDrive.")
        print(" - Delete any corrupted DB file (look for alumni.db in the instance folder).")
        print(" - Move the project out of OneDrive or exclude the DB file from syncing.")
        return error_msg, 500


# -----------------------------
# Opportunities Routes
# -----------------------------
@app.route("/opportunities")
def list_opportunities():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    type_filter = normalize_text(request.args.get("type", "all")).lower()
    status_filter = normalize_text(request.args.get("status", "open")).lower()
    query_text = normalize_text(request.args.get("q"))

    opportunities_query = Opportunity.query
    if type_filter in OPPORTUNITY_TYPES:
        opportunities_query = opportunities_query.filter_by(opportunity_type=type_filter)
    if status_filter in {"open", "closed"}:
        opportunities_query = opportunities_query.filter_by(status=status_filter)
    if query_text:
        like_query = f"%{query_text}%"
        opportunities_query = opportunities_query.filter(
            or_(
                Opportunity.title.ilike(like_query),
                Opportunity.description.ilike(like_query),
                Opportunity.company.ilike(like_query),
                Opportunity.skills.ilike(like_query),
                Opportunity.location.ilike(like_query),
            )
        )

    opportunities = opportunities_query.order_by(
        Opportunity.created_at.desc(),
        Opportunity.id.desc(),
    ).all()
    my_interest_ids = {
        item.opportunity_id
        for item in OpportunityInterest.query.filter_by(user_id=user.id).all()
    }
    type_counts = {
        "job": Opportunity.query.filter_by(opportunity_type="job", status="open").count(),
        "internship": Opportunity.query.filter_by(opportunity_type="internship", status="open").count(),
        "mentorship": Opportunity.query.filter_by(opportunity_type="mentorship", status="open").count(),
    }
    return render_template(
        "opportunities.html",
        user=user,
        opportunities=opportunities,
        my_interest_ids=my_interest_ids,
        type_filter=type_filter,
        status_filter=status_filter,
        query_text=query_text,
        type_counts=type_counts,
    )


@app.route("/opportunities/new", methods=["GET", "POST"])
def new_opportunity():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    if not can_post_opportunity(user):
        flash("Only alumni, college accounts, and admins can post jobs, internships, or mentorship openings.", "warning")
        return redirect(url_for("list_opportunities"))

    if request.method == "POST":
        title = normalize_text(request.form.get("title"))
        description = normalize_text(request.form.get("description"))
        opportunity_type = normalize_text(request.form.get("opportunity_type")).lower()
        company = normalize_text(request.form.get("company"))
        if not company and is_college_account(user):
            company = user.college or user.name
        location = normalize_text(request.form.get("location"))
        work_mode = normalize_text(request.form.get("work_mode"))
        skills = normalize_text(request.form.get("skills"))
        contact_email = normalize_text(request.form.get("contact_email")).lower() or user.email
        application_link = normalize_text(request.form.get("application_link"))
        expires_value = normalize_text(request.form.get("expires_at"))
        expires_at = parse_optional_datetime(expires_value)

        if not title or not description or opportunity_type not in OPPORTUNITY_TYPES:
            flash("Please fill the title, description, and a valid opportunity type.", "warning")
            return redirect(url_for("new_opportunity"))
        if work_mode and work_mode not in WORK_MODE_OPTIONS:
            flash("Please choose a valid work mode.", "warning")
            return redirect(url_for("new_opportunity"))
        if application_link and not is_valid_url(application_link):
            flash("Application link must start with http:// or https://.", "warning")
            return redirect(url_for("new_opportunity"))
        if expires_value and not expires_at:
            flash("Please choose a valid expiry date and time.", "warning")
            return redirect(url_for("new_opportunity"))

        opportunity = Opportunity(
            title=title,
            description=description,
            opportunity_type=opportunity_type,
            company=company,
            location=location,
            work_mode=work_mode,
            skills=skills,
            contact_email=contact_email,
            application_link=application_link,
            expires_at=expires_at,
            author_id=user.id,
        )
        db.session.add(opportunity)
        db.session.commit()
        flash("Opportunity posted successfully.", "success")
        return redirect(url_for("list_opportunities"))

    return render_template(
        "new_opportunity.html",
        opportunity_types=OPPORTUNITY_TYPES,
        work_mode_options=WORK_MODE_OPTIONS,
        default_company_name=user.college if is_college_account(user) else user.current_company,
        default_contact_email=user.email,
    )


@app.route("/opportunities/<int:opportunity_id>/interest", methods=["POST"])
def express_opportunity_interest(opportunity_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    opportunity = db.session.get(Opportunity, opportunity_id)
    if not opportunity:
        return abort(404)
    if opportunity.status != "open":
        flash("This opportunity is no longer open.", "warning")
        return redirect(url_for("list_opportunities"))
    if opportunity.author_id == user.id:
        flash("You already own this post.", "info")
        return redirect(url_for("list_opportunities"))

    existing_interest = OpportunityInterest.query.filter_by(
        opportunity_id=opportunity_id,
        user_id=user.id,
    ).first()
    if existing_interest:
        flash("You already expressed interest in this opportunity.", "info")
        return redirect(url_for("list_opportunities"))

    message = normalize_text(request.form.get("message"))
    interest = OpportunityInterest(
        opportunity_id=opportunity_id,
        user_id=user.id,
        message=message,
    )
    db.session.add(interest)
    db.session.commit()

    try:
        notify_opportunity_interest(opportunity, user, message)
    except Exception as exc:
        print(f"Opportunity interest notification warning: {exc}")

    flash("Interest sent successfully.", "success")
    return redirect(url_for("list_opportunities"))


@app.route("/opportunities/<int:opportunity_id>/toggle", methods=["POST"])
def toggle_opportunity_status(opportunity_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    opportunity = db.session.get(Opportunity, opportunity_id)
    if not opportunity:
        return abort(404)
    if user.role != "admin" and opportunity.author_id != user.id:
        flash("You are not allowed to change this opportunity.", "warning")
        return redirect(url_for("list_opportunities"))

    opportunity.status = "closed" if opportunity.status == "open" else "open"
    db.session.commit()
    flash(f"Opportunity marked as {opportunity.status}.", "success")
    return redirect(url_for("list_opportunities"))


# -----------------------------
# Post Routes
# -----------------------------
@app.route("/feed")
def feed():
    """Show posts from connections and other alumni/students"""
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    
    # Get IDs of connected users
    connections = Connection.query.filter(
        ((Connection.sender_id == user.id) | (Connection.receiver_id == user.id)) &
        (Connection.status == 'accepted')
    ).all()
    
    connected_ids = {user.id}  # Include user's own posts
    for conn in connections:
        connected_ids.add(conn.sender_id)
        connected_ids.add(conn.receiver_id)
    
    # Convert set to list for SQLAlchemy in_
    posts = Post.query.filter(
        ((Post.author_id.in_(list(connected_ids))) |  # Posts from connections
         (Post.visibility == 'all'))            # Public posts
    ).order_by(Post.created_at.desc()).all()
    
    if can_use_connections(user):
        try:
            new_requests = Connection.query.filter_by(receiver_id=user.id, status="pending").count()
        except Exception:
            new_requests = 0
    else:
        new_requests = 0

    try:
        new_messages = Message.query.filter_by(receiver_id=user.id, seen=False).count()
    except Exception:
        new_messages = 0

    return render_template("feed.html", posts=posts, new_messages=new_messages, new_requests=new_requests)


@app.route("/post/new", methods=["GET", "POST"])
def new_post():
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    
    if request.method == "POST":
        try:
            content = request.form.get("content")
            if not content or not content.strip():
                flash("Post content cannot be empty.", "danger")
                return redirect(url_for("new_post"))

            visibility = request.form.get("visibility", "all")
            if visibility not in ["all", "connections", "alumni", "students"]:
                flash("Invalid visibility option.", "danger")
                return redirect(url_for("new_post"))
            
            # Handle image upload
            image = None
            if "image" in request.files:
                file = request.files["image"]
                if file and file.filename:
                    if not allowed_file(file.filename):
                        flash("Invalid file type. Allowed types: png, jpg, jpeg, gif, pdf, and mp4.", "danger")
                        return redirect(url_for("new_post"))
                    try:
                        filename = secure_filename(file.filename)
                        filename = f"{int(datetime.utcnow().timestamp())}_{uuid.uuid4().hex}_{filename}"
                        filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
                        file.save(filepath)
                        image = filename
                    except Exception as e:
                        print(f"Image upload error: {str(e)}")
                        flash("Error uploading media. Please try again.", "danger")
                        return redirect(url_for("new_post"))

            post = Post(
                content=content,
                image=image,
                author_id=user.id,
                visibility=visibility
            )
            
            db.session.add(post)
            db.session.commit()
            flash("Post created successfully!", "success")
            return redirect(url_for("feed"))
            
        except Exception as e:
            db.session.rollback()
            import traceback
            print(f"Error creating post: {str(e)}")
            print(f"Traceback: {traceback.format_exc()}")
            flash("Error creating post. Please try again.", "danger")
            return redirect(url_for("new_post"))
    
    return render_template("new_post.html")


@app.route("/post/<int:post_id>/comment", methods=["POST"])
def add_post_comment(post_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    
    try:
        content = request.form.get("content")
        if content:
            comment = PostComment(
                content=content,
                author_id=user.id,
                post_id=post_id
            )
            db.session.add(comment)
            db.session.commit()
            flash("Comment added!", "success")
        else:
            flash("Comment cannot be empty!", "warning")
    except Exception as e:
        db.session.rollback()
        flash("Error adding comment.", "danger")
        print(f"Error adding comment: {str(e)}")
    
    return redirect(url_for("feed"))


@app.route("/post/<int:post_id>/like", methods=["POST"])
def like_post(post_id):
    user = current_user()
    if not user:
        return redirect(url_for("login"))
    
    try:
        existing_like = Like.query.filter_by(post_id=post_id, user_id=user.id).first()
        if existing_like:
            db.session.delete(existing_like)
            action = "unliked"
        else:
            like = Like(post_id=post_id, user_id=user.id)
            db.session.add(like)
            action = "liked"
        
        db.session.commit()
        flash(f"Post {action}!", "success")
    except Exception as e:
        db.session.rollback()
        flash("Error updating like status.", "danger")
        print(f"Error liking post: {str(e)}")
    
    return redirect(url_for("feed"))


@app.route("/login_choice")
def login_choice():
    return redirect(url_for("role_select", next="login"))

def _handle_typed_login(expected_type: str):
    """Helper to handle typed login for student/alumni."""
    if request.method == "POST":
        email = normalize_text(request.form.get("email")).lower()
        password = request.form.get("password")
        if not email or not password:
            flash("Please enter both email and password!", "warning")
            return redirect(request.url)

        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password, password):
            flash("Invalid email or password!", "danger")
            return redirect(request.url)

        # If user_type is set, ensure it matches expected_type
        # If user_type is None (old records), treat as mismatch to be safe
        if not user.user_type or user.user_type.lower() != expected_type:
            flash(f"This account is not registered as a {expected_type}. Please use the correct login.", "warning")
            return redirect(request.url)

        if expected_type == "student":
            registered_college = get_registered_college_by_name(user.college)
            if registered_college:
                if not email_matches_domain(email, registered_college.email_domain):
                    flash("Students must login using their official college email.", "warning")
                    return redirect(request.url)
            elif not is_college_email(email):
                flash("Students must login using their college email.", "warning")
                return redirect(request.url)

        # Log user in
        session.clear()
        session["user_id"] = user.id
        session["user_email"] = user.email
        flash(f"Welcome back, {user.name}!", "success")
        return redirect(url_for("dashboard"))

    # GET -> render corresponding template
    return render_template(f"login_{expected_type}.html")


@app.route("/login/student", methods=["GET", "POST"])
def login_student():
    return _handle_typed_login("student")


@app.route("/login/alumni", methods=["GET", "POST"])
def login_alumni():
    return _handle_typed_login("alumni")


# -----------------------------
# Chat Routes
# -----------------------------
@app.route("/chats")
def chat_list():
    user = current_user()
    if not user:
        return redirect(url_for("login"))

    # fetch all chat partners
    sent_to = db.session.query(User).join(
        Message, Message.receiver_id == User.id
    ).filter(Message.sender_id == user.id)

    received_from = db.session.query(User).join(
        Message, Message.sender_id == User.id
    ).filter(Message.receiver_id == user.id)

    chat_users = sent_to.union(received_from).distinct().all()

    # filter=connections
    filter_type = request.args.get("filter", "all")
    if filter_type == "connections" and can_use_connections(user):
        connected_ids = {
            c.sender_id if c.sender_id != user.id else c.receiver_id
            for c in Connection.query.filter(
                ((Connection.sender_id == user.id) |
                 (Connection.receiver_id == user.id)) &
                (Connection.status == 'accepted')
            ).all()
        }
        chat_users = [u for u in chat_users if u.id in connected_ids]
    elif filter_type == "connections":
        chat_users = []

    # prepare UI data
    chats = []
    for other in chat_users:
        last = Message.query.filter(
            ((Message.sender_id == user.id) & (Message.receiver_id == other.id)) |
            ((Message.sender_id == other.id) & (Message.receiver_id == user.id))
        ).order_by(Message.timestamp.desc()).first()

        unread = Message.query.filter_by(
            sender_id=other.id, receiver_id=user.id, seen=False
        ).count()

        chats.append({
            "user": other,
            "last_message": last,
            "unread_count": unread
        })

    chats.sort(key=lambda x: x["last_message"].timestamp if x["last_message"] else datetime.min)

    return render_template("chats.html", chats=chats, show_connections_filter=can_use_connections(user))





# -----------------------------
# Run
# -----------------------------
if __name__ == "__main__":
    app.run(debug=True)
