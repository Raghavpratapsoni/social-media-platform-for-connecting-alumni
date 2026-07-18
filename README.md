# Alumni Connect Platform

A professional Flask-based social platform for connecting students, alumni, colleges, and administrators in a single digital ecosystem. The application supports verified college onboarding, member profiles, community posts, events, opportunities, networking requests, and private messaging for institutional engagement.

## Overview

This project is designed to strengthen alumni relations and student-to-alumni networking in a structured, secure, and user-friendly way. It helps colleges manage institutional participation while allowing members to share updates, discover opportunities, and build meaningful professional connections.

## Key Features

- Role-based access for students, alumni, college accounts, and administrators
- College registration and approval workflow for verified onboarding
- Profile management with academic, professional, and personal details
- Community feed for posts, discussions, achievements, and announcements
- Event creation and attendance tracking
- Opportunity board for jobs, internships, and mentorships
- Connection requests and direct messaging
- Password reset and email-based account recovery support
- Local SQLite database setup for development and demonstration

## Technology Stack

- Backend: Python, Flask
- Database: SQLite, Flask-SQLAlchemy, SQLAlchemy
- Frontend: Jinja2 templates, Bootstrap 5, custom CSS
- Authentication: Flask sessions, Werkzeug password hashing
- Email: SMTP with local fallback logging

## Project Structure

```text
.
├── app.py
├── requirements.txt
├── README.md
├── .env.example
├── .gitignore
├── templates/
├── static/
│   ├── css/
│   └── uploads/
└── instance/          # Runtime data such as SQLite DB and uploaded files
```

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/Raghavpratapsoni/social-media-platform-for-connecting-alumni.git
cd social-media-platform-for-connecting-alumni
```

### 2. Create and activate a virtual environment

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy the example environment file and update the values:

```powershell
copy .env.example .env
```

Important variables include:

- `SECRET_KEY`
- `COLLEGE_APPROVAL_CODE`
- `APP_BASE_URL`
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`

### 5. Run the application

```bash
python app.py
```

Then open:

```text
http://127.0.0.1:5000
```

## Configuration Notes

The application uses the local `instance/` folder for database storage, uploaded media, and email logs. These files are intentionally excluded from version control to keep the repository clean and secure.

## Development Notes

This project is suitable for academic projects, portfolio demonstrations, and institutional showcases. For production deployment, it is recommended to configure HTTPS, use a managed database, secure environment variables, and enable proper file storage for uploads.

## Contributing

Contributions are welcome. Please open an issue or submit a pull request with your proposed improvements.

## License

This project is licensed under the MIT License. See the LICENSE file for details.
