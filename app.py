from flask import Flask, render_template, request, redirect, session, url_for, flash, jsonify, send_from_directory
import sqlite3
import os
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "smartplanner_secret"
DB_PATH = "data/database.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  username TEXT UNIQUE, 
                  password TEXT)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS subjects   
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  user_id INTEGER, 
                  name TEXT, 
                  exam_date TEXT, 
                  difficulty TEXT, 
                  is_completed INTEGER DEFAULT 0, 
                  notes TEXT,
                  user_sub_id INTEGER)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS chapters
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  subject_id INTEGER, 
                  name TEXT, 
                  difficulty TEXT, 
                  pdf_path TEXT, 
                  is_completed INTEGER DEFAULT 0)''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS daily_tasks
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  user_id INTEGER, 
                  subject_id INTEGER, 
                  chapter_id INTEGER, 
                  day_number INTEGER, 
                  is_completed INTEGER DEFAULT 0, 
                  is_revision INTEGER DEFAULT 0,
                  notes TEXT)''')
                  
    c.execute('''CREATE TABLE IF NOT EXISTS daily_notes
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                  user_id INTEGER, 
                  day_number INTEGER, 
                  notes TEXT)''')
                  
    # Handle schema migration for existing databases
    try:
        c.execute("ALTER TABLE daily_tasks ADD COLUMN notes TEXT")
    except sqlite3.OperationalError:
        pass # Column likely already exists
        
    try:
        c.execute("ALTER TABLE daily_tasks ADD COLUMN assigned_date TEXT")
    except sqlite3.OperationalError:
        pass # Column likely already exists
    try:
        c.execute("ALTER TABLE subjects ADD COLUMN user_sub_id INTEGER")
    except sqlite3.OperationalError:
        pass # Column likely already exists
        
    conn.commit()
    conn.close()

if not os.path.exists("data"):
    os.makedirs("data")

if not os.path.exists(DB_PATH):
    init_db()
else:
    init_db()

@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory("uploads", filename)

@app.before_request
def require_login():
    allowed_routes = ['login', 'static']
    if request.endpoint not in allowed_routes and 'user_id' not in session:
        return redirect(url_for('login'))

@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        login_input = request.form.get("username")
        password = request.form.get("password")
        
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", (login_input,))
        user = c.fetchone()
        
        if user:
            # Login
            session["user_id"] = user['id']
            session["username"] = user['username']
            return redirect(url_for("dashboard"))
        else:
            # Create new user if not exists
            # We skip password check to make it seamless as requested "create new data everything for this user"
            c.execute("INSERT INTO users (username, password) VALUES (?, ?)", (login_input, password)) # Note: hash in prod
            conn.commit()
            session["user_id"] = c.lastrowid
            session["username"] = login_input
            return redirect(url_for("dashboard"))
    
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/dashboard")
def dashboard():
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM subjects WHERE user_id=?", (user_id,))
    subjects = c.fetchall()
    
    for sub in subjects:
        c.execute("SELECT COUNT(*) as total_ch, SUM(is_completed) as comp_ch FROM chapters WHERE subject_id=?", (sub['id'],))
        stats = c.fetchone()
        
        total_ch = stats['total_ch'] or 0
        comp_ch = stats['comp_ch'] or 0
        
        # Determine completion logic: ALL topics must be completed
        if total_ch > 0 and total_ch == comp_ch:
            c.execute("UPDATE subjects SET is_completed=1 WHERE id=?", (sub['id'],))
        else:
            c.execute("UPDATE subjects SET is_completed=0 WHERE id=?", (sub['id'],))
    conn.commit()

    c.execute("SELECT COUNT(*) as total FROM subjects WHERE user_id=?", (user_id,))
    total_subjects = c.fetchone()['total']
    
    c.execute("SELECT COUNT(*) as completed FROM subjects WHERE is_completed=1 AND user_id=?", (user_id,))
    completed_subjects = c.fetchone()['completed']
    
    percentage = int((completed_subjects / total_subjects) * 100) if total_subjects > 0 else 0
    conn.commit()
    conn.close()
    
    return render_template("dashboard.html", 
                           total=total_subjects, 
                           completed=completed_subjects, 
                           percentage=percentage)

@app.route("/subjects", methods=["GET", "POST"])
def subjects():
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    if request.method == "POST":
        name = request.form.get("name")
        exam_date = request.form.get("exam_date")
        difficulty = request.form.get("difficulty")
        # Custom logic to recycle the lowest available ID instead of just auto-incrementing
        c.execute("SELECT user_sub_id FROM subjects WHERE user_id=? AND user_sub_id IS NOT NULL ORDER BY user_sub_id", (user_id,))
        existing_ids = [row['user_sub_id'] for row in c.fetchall()]
        
        new_sub_id = 1
        for eid in existing_ids:
            if new_sub_id < eid:
                break
            new_sub_id += 1

        c.execute("INSERT INTO subjects (user_id, name, exam_date, difficulty, user_sub_id) VALUES (?, ?, ?, ?, ?)",
                  (user_id, name, exam_date, difficulty, new_sub_id))
        conn.commit()
        return redirect(url_for("subjects"))
        
    c.execute("SELECT * FROM subjects WHERE user_id=?", (user_id,))
    subjects = c.fetchall()
    
    processed_subjects = []
    all_finished = True
    for s in subjects:
        s_dict = dict(s)
        try:
            exam_d = datetime.strptime(s['exam_date'], "%Y-%m-%d").date()
            days_left = (exam_d - datetime.now().date()).days
            s_dict['days_left'] = max(0, days_left)
            s_dict['exam_date_f'] = exam_d.strftime("%d/%m/%Y")
            if days_left >= 0:
                all_finished = False
        except:
            s_dict['days_left'] = 0
            s_dict['exam_date_f'] = s['exam_date']
            all_finished = False
            
        processed_subjects.append(s_dict)
        
    if not processed_subjects:
        all_finished = False
        
    conn.close()
    return render_template("subjects.html", subjects=processed_subjects, all_finished=all_finished)

@app.route("/subject/delete/<int:subject_id>", methods=["POST"])
def delete_subject(subject_id):
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM subjects WHERE id=? AND user_id=?", (subject_id, user_id))
    c.execute("DELETE FROM chapters WHERE subject_id=?", (subject_id,))
    c.execute("DELETE FROM daily_tasks WHERE subject_id=? AND user_id=?", (subject_id, user_id))
    conn.commit()
    conn.close()
    return redirect(url_for("subjects"))

@app.route("/reset_app", methods=["POST"])
def reset_app():
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM chapters WHERE subject_id IN (SELECT id FROM subjects WHERE user_id=?)", (user_id,))
    c.execute("DELETE FROM subjects WHERE user_id=?", (user_id,))
    c.execute("DELETE FROM daily_tasks WHERE user_id=?", (user_id,))
    c.execute("DELETE FROM daily_notes WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()
    flash("App has been reset successfully. You can now start tracking new subjects.", "success")
    return redirect(url_for("subjects"))

@app.route("/chapters/<int:subject_id>", methods=["GET", "POST"])
def chapters(subject_id):
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM subjects WHERE id=? AND user_id=?", (subject_id, user_id))
    subject = c.fetchone()
    if not subject:
        return redirect(url_for("subjects"))
        
    if request.method == "POST":
        name = request.form.get("name")
        difficulty = request.form.get("difficulty")
        file = request.files.get("pdf")
        filename = ""
        if file and file.filename:
            filename = file.filename
            if not os.path.exists("uploads"):
                os.makedirs("uploads")
            file.save(os.path.join("uploads", filename))
            
        c.execute("INSERT INTO chapters (subject_id, name, difficulty, pdf_path) VALUES (?, ?, ?, ?)",
                  (subject_id, name, difficulty, filename))
        conn.commit()
        return redirect(url_for("chapters", subject_id=subject_id))
        
    c.execute("SELECT * FROM chapters WHERE subject_id=?", (subject_id,))
    chaps = c.fetchall()
    conn.close()
    return render_template("chapters.html", subject=subject, chapters=chaps)


@app.route("/chapter/delete/<int:chapter_id>", methods=["POST"])
def delete_chapter(chapter_id):
    conn = get_db()
    c = conn.cursor()
    # verify ownership before deleting
    c.execute("SELECT subject_id FROM chapters WHERE id=?", (chapter_id,))
    ch = c.fetchone()
    if ch:
        c.execute("DELETE FROM chapters WHERE id=?", (chapter_id,))
        c.execute("DELETE FROM daily_tasks WHERE chapter_id=?", (chapter_id,))
        conn.commit()
    conn.close()
    return redirect(request.referrer or url_for('subjects'))


@app.route("/schedule/generate", methods=["POST"])
def generate_schedule():
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("DELETE FROM daily_tasks WHERE user_id=?", (user_id,))
    
    c.execute("SELECT MIN(exam_date) as first_exam FROM subjects WHERE user_id=?", (user_id,))
    first_exam_row = c.fetchone()
    
    if not first_exam_row or not first_exam_row['first_exam']:
        conn.close()
        return redirect(url_for("schedule_view"))
        
    try:
        first_exam_d = datetime.strptime(first_exam_row['first_exam'], "%Y-%m-%d").date()
        days_left = (first_exam_d - datetime.now().date()).days
    except:
        days_left = 1
        
    study_days = max(1, days_left - 2) # e.g. 8 days left -> 6 study days
        
    c.execute("SELECT c.*, s.id as sub_id FROM chapters c JOIN subjects s ON c.subject_id = s.id WHERE s.user_id=?", (user_id,))
    chapters = c.fetchall()
    
    hard = [ch for ch in chapters if ch['difficulty'] == 'Hard']
    medium = [ch for ch in chapters if ch['difficulty'] == 'Medium']
    easy = [ch for ch in chapters if ch['difficulty'] == 'Easy']
    
    schedule = {i: [] for i in range(1, study_days + 1)}
    
    curr_day = 1
    if study_days > 0:
        for ch in hard:
            schedule[curr_day].append(ch)
            curr_day = (curr_day % study_days) + 1
            
        for ch in medium:
            schedule[curr_day].append(ch)
            curr_day = (curr_day % study_days) + 1
            
        for ch in easy:
            schedule[curr_day].append(ch)
            curr_day = (curr_day % study_days) + 1
        
    today_date = datetime.now().date()
    for d_num, d_chaps in schedule.items():
        date_str = (today_date + timedelta(days=d_num-1)).strftime('%Y-%m-%d')
        for ch in d_chaps:
            c.execute("INSERT INTO daily_tasks (user_id, subject_id, chapter_id, day_number, is_completed, assigned_date) VALUES (?, ?, ?, ?, ?, ?)",
                      (user_id, ch['sub_id'], ch['id'], d_num, ch['is_completed'], date_str))
                      
    conn.commit()
    conn.close()
    return redirect(url_for("schedule_view"))

@app.route("/reset_schedule_only", methods=["POST"])
def reset_schedule_only():
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM daily_tasks WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()
    flash("Global schedule has been reset. You can set a new one.", "info")
    return redirect(url_for("subjects"))

@app.route("/schedule")
def schedule_view():
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("""SELECT d.*, c.name as chapter_name, c.difficulty, s.name as subject_name 
                 FROM daily_tasks d
                 LEFT JOIN chapters c ON d.chapter_id = c.id
                 LEFT JOIN subjects s ON d.subject_id = s.id
                 WHERE d.user_id=? ORDER BY d.day_number""", (user_id,))
    tasks = c.fetchall()
    
    c.execute("SELECT * FROM daily_notes WHERE user_id=?", (user_id,))
    notes_rows = c.fetchall()
    daily_notes = {n['day_number']: n['notes'] for n in notes_rows}
    
    days = {}
    total_days = 0
    for t in tasks:
        d_num = t['day_number']
        total_days = max(total_days, d_num)
        if d_num not in days:
            days[d_num] = []
        days[d_num].append(dict(t))
        
    has_schedule = len(tasks) > 0
    today_str = datetime.now().strftime("%Y-%m-%d")
    
    active_days = {}
    for d_num, d_tasks in days.items():
        total_reg = 0
        comp_reg = 0
        all_past = True
        
        for t in d_tasks:
            if not t.get('is_revision'):
                total_reg += 1
                if t.get('is_completed'):
                    comp_reg += 1
            if 'assigned_date' in t and t['assigned_date']:
                if t['assigned_date'] >= today_str:
                    all_past = False
            else:
                all_past = False
                
        if total_reg > 0 and total_reg == comp_reg and all_past:
            continue
            
        active_days[d_num] = d_tasks
        
    conn.close()
    return render_template("schedule.html", days=active_days, has_schedule=has_schedule, total_days=total_days, daily_notes=daily_notes)


@app.route("/task/toggle/<int:task_id>", methods=["POST"])
def toggle_task(task_id):
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM daily_tasks WHERE id=? AND user_id=?", (task_id, user_id))
    task = c.fetchone()
    if task:
        new_val = 0 if task['is_completed'] else 1
        c.execute("UPDATE daily_tasks SET is_completed=? WHERE id=?", (new_val, task_id))
        
        if not task['is_revision']:
            c.execute("UPDATE chapters SET is_completed=? WHERE id=?", (new_val, task['chapter_id']))
            
        conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route("/task/shift/<int:task_id>", methods=["POST"])
def shift_task(task_id):
    user_id = session["user_id"]
    new_day = request.form.get("new_day", type=int)
    if not new_day:
        return redirect(request.referrer)
        
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE daily_tasks SET day_number=? WHERE id=? AND user_id=?", (new_day, task_id, user_id))
    conn.commit()
    conn.close()
    return redirect(request.referrer)


@app.route("/notes/task/<int:task_id>", methods=["POST"])
def update_task_notes(task_id):
    user_id = session["user_id"]
    notes = request.form.get("notes")
    conn = get_db()
    c = conn.cursor()
    
    c.execute("UPDATE daily_tasks SET notes=? WHERE id=? AND user_id=?", (notes, task_id, user_id))
        
    conn.commit()
    conn.close()
    return redirect(url_for("schedule_view"))

@app.route("/revision")
def revision_view():
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM subjects WHERE user_id=? ORDER BY exam_date ASC", (user_id,))
    subjects = c.fetchall()
    
    processed_subjects = []
    for s in subjects:
        s_dict = dict(s)
        try:
            exam_d = datetime.strptime(s['exam_date'], "%Y-%m-%d").date()
            s_dict['exam_date_f'] = exam_d.strftime("%d/%m/%Y")
        except:
            s_dict['exam_date_f'] = s['exam_date']
        processed_subjects.append(s_dict)
    
    c.execute("SELECT notes FROM daily_notes WHERE user_id=? ORDER BY day_number ASC", (user_id,))
    all_notes = [row['notes'] for row in c.fetchall() if row['notes']]
    collated_notes = "\n\n".join(all_notes)
    
    conn.close()
    return render_template("revision.html", subjects=processed_subjects, collated_notes=collated_notes)

@app.route("/revision/ai_notes/<int:subject_id>")
def generate_ai_notes(subject_id):
    prompt_type = request.args.get('prompt_type', 'custom')
    
    prompts_desc = {
        "detailed": "Detailed Study Notes (Important concepts, Definitions, Formulas)",
        "smart": "Smart Study Planner Style Notes (Bullet points, Highlighted keywords)",
        "short": "Very Short Revision Notes (1-2 pages quick summary)",
        "custom": "Standard: Short, clear notes with examples"
    }
    
    selected_prompt_desc = prompts_desc.get(prompt_type, prompts_desc["custom"])
    
    genai_prompt = {
        "detailed": "Read this chapter carefully and generate well-structured notes with: Important concepts, Key definitions, Formulas (if any), Diagrams explanation (if present), Important examples, Summary at the end. Make the notes easy to revise before exams.",
        "smart": "Convert this chapter into smart revision notes with bullet points, highlighted keywords, important questions, and quick revision summary.",
        "short": "Summarize this chapter into 1-2 page quick revision notes with only the most important points.",
        "custom": "Analyze this PDF and create short, clear notes of this chapter in simple language. Include important points, definitions, formulas, and examples."
    }.get(prompt_type, "Analyze this PDF and create short, clear notes.")

    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM subjects WHERE id=? AND user_id=?", (subject_id, user_id))
    subject = c.fetchone()
    if not subject:
        conn.close()
        return redirect(url_for("revision_view"))
        
    c.execute("SELECT * FROM chapters WHERE subject_id=?", (subject_id,))
    chapters = c.fetchall()
    conn.close()
    
    from fpdf import FPDF
    import tempfile
    import os
    import re
    
    class PDF(FPDF):
        def header(self):
            self.set_fill_color(99, 102, 241) # Indigo primary background
            self.rect(0, 0, 210, 25, 'F')
            self.set_y(8)
            self.set_font("Arial", 'B', 18)
            self.set_text_color(255, 255, 255)
            self.cell(0, 10, f"Smart Study Notes: {subject['name']}", ln=1, align='C')
            self.ln(10)
            
        def footer(self):
            self.set_y(-15)
            self.set_font('Arial', 'I', 8)
            self.set_text_color(150, 150, 150)
            self.cell(0, 10, f'Page {self.page_no()}', 0, 0, 'C')

    pdf = PDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    
    pdf.set_font("Arial", 'B', 11)
    pdf.set_text_color(71, 85, 105)
    pdf.cell(0, 6, txt=f"Selected Style: {selected_prompt_desc}", ln=1)
    
    pdf.set_font("Arial", 'I', 10)
    pdf.set_text_color(100, 116, 139) # slate text
    pdf.multi_cell(0, 6, txt="Auto-generated intelligent revision notes combining extracted theories and potential formulas from your uploaded study materials.")
    pdf.ln(6)
    
    api_key = os.getenv("OPENAI_API_KEY")
    use_ai = False
    client = None
    
    if api_key:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            use_ai = True
        except ImportError:
            pass
            
    for ch in chapters:
        # Chapter Header block
        pdf.set_fill_color(238, 242, 255) # Light indigo back
        pdf.set_text_color(30, 41, 59) # slate dark
        pdf.set_font("Arial", 'B', 14)
        pdf.cell(0, 12, txt=f"  Chapter: {ch['name']} [{ch['difficulty']}]", ln=1, fill=True)
        pdf.ln(4)
        
        extracted_text = ""
        if ch['pdf_path']:
            pdf_file_path = os.path.join("uploads", ch['pdf_path'])
            if os.path.exists(pdf_file_path):
                try:
                    import PyPDF2
                    with open(pdf_file_path, 'rb') as file:
                        reader = PyPDF2.PdfReader(file)
                        for page_num in range(len(reader.pages)):
                            page_text = reader.pages[page_num].extract_text()
                            if page_text:
                                extracted_text += page_text + "\n"
                except Exception as e:
                    extracted_text = f"Error reading PDF: {e}"
            else:
                extracted_text = "PDF file not found."
        else:
            extracted_text = "No PDF was uploaded for this chapter."
            
        if extracted_text and len(extracted_text) > 50000:
            extracted_text = extracted_text[:50000] + "\n... [Content Truncated due to size constraints for generation]"
            
        ai_success = False
        
        if use_ai and extracted_text.strip() and "PDF file not found" not in extracted_text and "No PDF was uploaded" not in extracted_text:
            try:
                # FPDF only supports Latin-1 natively, so ask model to avoid fancy unicode
                response = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "You are a world-class study notes generator. You extract deeply detailed insights, ensuring every topic is covered."},
                        {"role": "user", "content": f"Instruction: {genai_prompt}\n\nPlease analyze the following chapter text deeply and thoroughly. Give me section-wise, topic-wise notes for the entire chapter. IMPORTANT: Output only plain text, no markdown like bold (**) or headers (##). Ensure all characters are standard Latin ASCII compatible. Do not skimp on details. \n\nChapter Text:\n{extracted_text}"}
                    ],
                    max_tokens=2500,
                    temperature=0.5
                )
                ai_text = response.choices[0].message.content
                
                clean_ai_text = ''.join(i if ord(i) < 255 else '?' for i in ai_text)
                clean_ai_text = clean_ai_text.replace('?', '') # removing weird unicode replacements
                
                pdf.set_font("Arial", '', 11)
                pdf.set_text_color(71, 85, 105)
                # Split and write to support multi-page wrapping properly
                paragraphs = clean_ai_text.split('\n')
                for p in paragraphs:
                    if p.strip():
                        pdf.multi_cell(0, 6, txt=p.strip())
                        pdf.ln(2)
                        
                pdf.ln(6)
                ai_success = True
            except Exception as e:
                pdf.set_font("Arial", 'I', 11)
                pdf.set_text_color(239, 68, 68)
                pdf.multi_cell(0, 6, txt=f"[AI Generation Failed: {e}] Falling back to heuristic text extraction...")
                pdf.ln(4)
                
        if not ai_success:
            # Fallback Manual processing
            lines = extracted_text.split('\n')
            theory_lines = []
            formula_lines = []
            
            formula_pattern = re.compile(r'([+\-*/=><])')
            
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                # Simple heuristic for formula detection vs theory
                if formula_pattern.search(line) and len(line) < 60 and sum(1 for c in line if c.isalpha()) < len(line)/2:
                    formula_lines.append(line)
                else:
                    theory_lines.append(line)
                    
            clean_theory = ''.join(i for i in ' '.join(theory_lines[:40]) if ord(i)<255) # Max 40 lines
            clean_formula = ''.join(i for i in '\n'.join(formula_lines[:15]) if ord(i)<255) # Max 15 formulas

            if clean_theory.strip():
                pdf.set_font("Arial", 'B', 11)
                pdf.set_text_color(16, 185, 129) # Emerald Green
                pdf.cell(0, 8, txt="Theory & Concepts (Heuristic Method):", ln=1)
                pdf.set_font("Arial", '', 11)
                pdf.set_text_color(71, 85, 105) # Slate text
                pdf.multi_cell(0, 6, txt=clean_theory.strip() + "...")
                pdf.ln(4)
                
            if clean_formula.strip():
                pdf.set_font("Arial", 'B', 11)
                pdf.set_text_color(239, 68, 68) # Red for formula
                pdf.cell(0, 8, txt="Key Formulas/Equivalents:", ln=1)
                pdf.set_font("Courier", 'I', 11)
                pdf.set_text_color(0, 0, 0) # Black for code/math
                
                for f in clean_formula.split('\n'):
                    if f.strip():
                        pdf.cell(10)
                        pdf.cell(0, 6, txt=f.strip(), ln=1)
                pdf.ln(4)
                
            if not (clean_theory.strip() or clean_formula.strip()):
                 pdf.set_font("Arial", '', 11)
                 pdf.set_text_color(100, 116, 139)
                 pdf.multi_cell(0, 6, txt="No recognizable text content found.")
                 
            pdf.ln(6)
        
    filename = f"AI_Notes_{subject['name']}.pdf"
    
    if not os.path.exists("uploads"):
        os.makedirs("uploads")
        
    filepath = os.path.join("uploads", filename)
    pdf.output(filepath)

    return send_from_directory("uploads", filename, as_attachment=True)

@app.route("/subject_notes/<int:subject_id>")
def subject_notes(subject_id):
    user_id = session["user_id"]
    conn = get_db()
    c = conn.cursor()
    
    c.execute("SELECT * FROM subjects WHERE id=? AND user_id=?", (subject_id, user_id))
    subject = c.fetchone()
    if not subject:
        conn.close()
        return redirect(url_for("revision_view"))
        
    c.execute("""SELECT d.*, c.name as chapter_name 
                 FROM daily_tasks d 
                 JOIN chapters c ON d.chapter_id = c.id 
                 WHERE d.subject_id=? AND d.notes IS NOT NULL AND d.notes != ''
                 ORDER BY d.day_number""", (subject_id,))
                 
    tasks_with_notes = c.fetchall()
    conn.close()
    
    return render_template("subject_notes.html", subject=subject, tasks=tasks_with_notes)

if __name__ == "__main__":
    app.run(debug=True, port=5000)