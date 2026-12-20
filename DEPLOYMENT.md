# Smart Study Planner - Deployment Guide

This project is a fully responsive, production-ready Flask application using SQLite and vanilla frontend technologies with glassmorphism design.

## Prerequisites
- Python 3.9+
- Git

## Folder Structure
```
smartstudy/
├── app.py                  # Main Flask backend & logic
├── database.db             # Auto-generated SQLite Database
├── requirements.txt        # Python dependencies
├── DEPLOYMENT.md           # This deployment guide
├── wsgi.py                 # WGSI entry point for servers
├── static/
│   ├── css/
│   │   └── style.css       # Core styling, responsive design
│   ├── img/
│   └── js/
└── templates/
    ├── layout.html         # Base HTML with navigation
    ├── login.html          # Authentication page
    ├── dashboard.html      # User progress tracker
    ├── subjects.html       # Subject listing
    ├── chapters.html       # Chapter management
    └── schedule.html       # AI Scheduling UI & logic
```

## Running Locally

1. Create a virtual environment (optional but recommended):
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Run the development server:
   ```bash
   python app.py
   ```
4. Open your browser and navigate to `http://127.0.0.1:5000`

---

## Deployment Instructions

### Option 1: Render (Recommended for Flask & SQLite)

Render is great because it allows free persistent storage disks for your SQLite database, so user data doesn't wipe on every restart.

1. Push your code to a GitHub repository.
2. Sign up at [Render](https://render.com/).
3. Click **New +** and select **Web Service**.
4. Connect your GitHub repository.
5. In the settings:
   - **Environment**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn wsgi:app`
6. **Important for SQLite**: Go to the **Advanced** section and add a **Disk**:
   - Name: `sqlite-data`
   - Mount Path: `/opt/render/project/src/data`
   *(Optional: change `DB_PATH = "data/database.db"` in your `app.py` if using this Render disk strategy, but for standard deployments just leave it as is if testing).*
7. Click **Create Web Service**.

### Option 2: Railway
1. Install Railway CLI or use their Dashboard.
2. Connect your GitHub repository.
3. Add a Start Command: `gunicorn wsgi:app`
4. The service will build and deploy automatically. Note that Railway ephemeral file systems will wipe the SQLite DB on every deployment. For production, consider using a PostgreSQL addon on Railway and modifying `app.py` to use a Postgres URI instead of SQLite.

### Option 3: Vercel (Serverless)
Vercel is not ideal for SQLite because the filesystem is read-only and serverless functions are ephemeral.
If you must deploy on Vercel:
1. Create a `vercel.json` file in the root directory:
```json
{
  "version": 2,
  "builds": [
    {
      "src": "app.py",
      "use": "@vercel/python"
    }
  ],
  "routes": [
    {
      "src": "/(.*)",
      "dest": "app.py"
    }
  ]
}
```
2. Note that your `database.db` will reset on every API call. You would need to migrate to MongoDB or PostgreSQL (e.g., Supabase, Vercel Postgres) for persistence.
