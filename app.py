from ai_service import ai_service
import json
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from flask_cors import CORS
import os
import sqlite3
from werkzeug.utils import secure_filename
from datetime import datetime
import hashlib
import re
from resume_parser import ResumeParser
from naukri_scraper import NaukriScraper

app = Flask(__name__)
app.secret_key = 'your-secret-key-here-2024-make-it-very-secure'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

CORS(app)

# Initialize scraper
scraper = NaukriScraper()

# Database helper functions
def get_db():
    # Ensure instance directory exists
    os.makedirs('instance', exist_ok=True)
    conn = sqlite3.connect('instance/job_ready.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    
    # Users table
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT NOT NULL,
                  email TEXT UNIQUE NOT NULL,
                  password TEXT NOT NULL,
                  resume_path TEXT,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    
    # User skills table
    c.execute('''CREATE TABLE IF NOT EXISTS user_skills
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER,
                  skills TEXT,
                  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (user_id) REFERENCES users (id))''')
    
    # Analysis results table
    c.execute('''CREATE TABLE IF NOT EXISTS analysis_results
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER,
                  role TEXT,
                  company TEXT,
                  readiness_score INTEGER,
                  lacking_skills TEXT,
                  roadmap TEXT,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (user_id) REFERENCES users (id))''')
    
    # Progress tasks table
    c.execute('''CREATE TABLE IF NOT EXISTS progress_tasks
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER,
                  analysis_id INTEGER,
                  skill TEXT,
                  task TEXT,
                  completed INTEGER DEFAULT 0,
                  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                  FOREIGN KEY (user_id) REFERENCES users (id),
                  FOREIGN KEY (analysis_id) REFERENCES analysis_results (id))''')
    
    # Daily progress log
    c.execute('''CREATE TABLE IF NOT EXISTS progress_log
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  user_id INTEGER,
                  analysis_id INTEGER,
                  date DATE,
                  hours_studied INTEGER,
                  tasks_completed INTEGER,
                  FOREIGN KEY (user_id) REFERENCES users (id),
                  FOREIGN KEY (analysis_id) REFERENCES analysis_results (id))''')
    
    conn.commit()
    conn.close()

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

def create_user(name, email, password):
    try:
        conn = get_db()
        c = conn.cursor()
        hashed_pw = hash_password(password)
        c.execute("INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                 (name, email, hashed_pw))
        conn.commit()
        user_id = c.lastrowid
        conn.close()
        return user_id
    except sqlite3.IntegrityError:
        return None

def get_user_by_email(email):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE email = ?", (email,))
    user = c.fetchone()
    conn.close()
    return user

def verify_user(email, password):
    user = get_user_by_email(email)
    if user and user['password'] == hash_password(password):
        return user
    return None

def store_user_skills(user_id, skills):
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM user_skills WHERE user_id = ?", (user_id,))
    c.execute("INSERT INTO user_skills (user_id, skills) VALUES (?, ?)",
             (user_id, json.dumps(skills)))
    conn.commit()
    conn.close()

def get_user_skills(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT skills FROM user_skills WHERE user_id = ? ORDER BY updated_at DESC LIMIT 1", (user_id,))
    result = c.fetchone()
    conn.close()
    return json.loads(result['skills']) if result else []

def update_resume_path(user_id, path):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET resume_path = ? WHERE id = ?", (path, user_id))
    conn.commit()
    conn.close()

def store_analysis(user_id, role, company, readiness_score, lacking_skills, roadmap):
    conn = get_db()
    c = conn.cursor()
    c.execute("""INSERT INTO analysis_results 
                 (user_id, role, company, readiness_score, lacking_skills, roadmap) 
                 VALUES (?, ?, ?, ?, ?, ?)""",
              (user_id, role, company, readiness_score, 
               json.dumps(lacking_skills), json.dumps(roadmap)))
    conn.commit()
    analysis_id = c.lastrowid
    conn.close()
    return analysis_id

def get_latest_analysis(user_id):
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT * FROM analysis_results 
                 WHERE user_id = ? ORDER BY created_at DESC LIMIT 1""", (user_id,))
    result = c.fetchone()
    conn.close()
    if result:
        return {
            'id': result['id'],
            'role': result['role'],
            'company': result['company'],
            'readiness_score': result['readiness_score'],
            'lacking_skills': json.loads(result['lacking_skills']),
            'roadmap': json.loads(result['roadmap'])
        }
    return None

def get_all_analyses(user_id):
    """Get all analyses for a user"""
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT id, role, company, readiness_score, created_at 
                 FROM analysis_results 
                 WHERE user_id = ? 
                 ORDER BY created_at DESC""", (user_id,))
    results = c.fetchall()
    conn.close()
    return [dict(row) for row in results]

def get_analysis_by_id(analysis_id, user_id):
    """Get a specific analysis for a user"""
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT * FROM analysis_results 
                 WHERE id = ? AND user_id = ?""", (analysis_id, user_id))
    result = c.fetchone()
    conn.close()
    if result:
        return {
            'id': result['id'],
            'role': result['role'],
            'company': result['company'],
            'readiness_score': result['readiness_score'],
            'lacking_skills': json.loads(result['lacking_skills']),
            'roadmap': json.loads(result['roadmap']),
            'created_at': result['created_at']
        }
    return None

def create_tasks_for_analysis(user_id, analysis_id, lacking_skills):
    """Create checklist tasks for each missing skill"""
    conn = get_db()
    c = conn.cursor()
    for skill in lacking_skills:
        tasks = [
            f"Complete a course on {skill.title()}",
            f"Practice {skill.title()} with hands-on projects",
            f"Review {skill.title()} interview questions"
        ]
        for task in tasks:
            c.execute("""INSERT INTO progress_tasks 
                         (user_id, analysis_id, skill, task, completed) 
                         VALUES (?, ?, ?, ?, 0)""",
                      (user_id, analysis_id, skill, task))
    conn.commit()
    conn.close()

def get_tasks_for_analysis(analysis_id, user_id):
    """Get all tasks for a specific analysis"""
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT * FROM progress_tasks 
                 WHERE user_id = ? AND analysis_id = ? 
                 ORDER BY skill""", (user_id, analysis_id))
    tasks = c.fetchall()
    conn.close()
    return [{'id': t['id'], 'skill': t['skill'], 'task': t['task'], 'completed': t['completed']} for t in tasks]

def update_task_status(task_id, completed):
    """Mark a task as completed"""
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE progress_tasks SET completed = ? WHERE id = ?", (completed, task_id))
    conn.commit()
    conn.close()

def get_updated_readiness_score(analysis_id, user_id):
    """Calculate updated readiness score based on completed tasks"""
    conn = get_db()
    c = conn.cursor()
    
    # Get the analysis
    c.execute("SELECT lacking_skills, readiness_score FROM analysis_results WHERE id = ? AND user_id = ?", 
              (analysis_id, user_id))
    result = c.fetchone()
    
    if not result:
        return 0
    
    lacking_skills = json.loads(result['lacking_skills'])
    original_score = result['readiness_score']
    
    # Get completed tasks
    c.execute("SELECT DISTINCT skill FROM progress_tasks WHERE user_id = ? AND analysis_id = ? AND completed = 1", 
              (user_id, analysis_id))
    completed_tasks = c.fetchall()
    completed_skills = set([task['skill'] for task in completed_tasks])
    
    conn.close()
    
    # Calculate new score
    if len(lacking_skills) > 0:
        skills_learned = len([s for s in lacking_skills if s in completed_skills])
        improvement = (skills_learned / len(lacking_skills)) * 30
        new_score = min(original_score + improvement, 100)
        return int(new_score)
    
    return original_score

def normalize_skill(skill):
    """Normalize skill names for consistent matching"""
    skill_lower = skill.lower().strip()
    if skill_lower in ['c', 'c language']:
        return 'c'
    if skill_lower in ['c++', 'cpp']:
        return 'c++'
    if skill_lower in ['oracle sql', 'mysql', 'postgresql', 'sqlite', 'oracle']:
        return 'sql'
    if skill_lower in ['object oriented', 'oop', 'object-oriented']:
        return 'oop'
    if skill_lower in ['ui', 'ux', 'ui/ux']:
        return 'ui/ux'
    if skill_lower in ['figma']:
        return 'figma'
    if skill_lower in ['design thinking']:
        return 'design thinking'
    if skill_lower in ['analytical thinking', 'problem solving']:
        return 'problem solving'
    if skill_lower in ['communication']:
        return 'communication'
    return skill_lower

def get_fallback_requirements(role, company):
    """Realistic fallback requirements"""
    fallback_db = {
        'Software Engineer': ['Python', 'Java', 'SQL', 'Data Structures', 'Algorithms', 'OOP', 'Problem Solving', 'Git', 'Communication'],
        'Data Scientist': ['Python', 'SQL', 'Machine Learning', 'Statistics', 'Pandas', 'Data Visualization', 'Communication'],
        'Frontend Developer': ['JavaScript', 'React', 'HTML5', 'CSS3', 'TypeScript', 'UI/UX', 'Responsive Design', 'Git'],
        'Backend Developer': ['Python', 'Java', 'SQL', 'REST APIs', 'Microservices', 'OOP', 'Git', 'Communication'],
        'DevOps Engineer': ['Docker', 'Kubernetes', 'AWS', 'CI/CD', 'Linux', 'Python', 'Jenkins'],
        'Full Stack Developer': ['JavaScript', 'React', 'Node.js', 'Python', 'SQL', 'REST APIs', 'Git', 'Communication']
    }
    return fallback_db.get(role, ['Python', 'JavaScript', 'SQL', 'Communication', 'Problem Solving'])

def generate_dynamic_roadmap(missing_skills, total_weeks, weekly_hours=10):
    """Generate a personalized roadmap based on available time in weeks"""
    num_skills = len(missing_skills)
    
    if num_skills == 0:
        weekly_plan = []
        for week in range(1, min(total_weeks + 1, 13)):
            weekly_plan.append({
                'week': week,
                'skills': ['Interview Preparation', 'Advanced Concepts'],
                'tasks': [
                    "Review core concepts daily",
                    "Solve 2-3 LeetCode problems",
                    "Practice system design questions",
                    "Mock interview with peer",
                    "Update portfolio/GitHub"
                ],
                'milestone': f"Week {week}: Interview Ready"
            })
        return {
            'total_weeks': total_weeks,
            'recommended_hours_per_week': weekly_hours,
            'weekly_plan': weekly_plan[:total_weeks],
            'learning_resources': {},
            'study_strategy': f'Focus on interview preparation since you have all required skills! Study {weekly_hours} hours/week.',
            'skills_to_master': 0,
            'confidence_level': 'High'
        }
    
    skills_per_week = max(1, min(2, (num_skills + total_weeks - 1) // total_weeks))
    
    weekly_plan = []
    skill_index = 0
    
    for week in range(1, total_weeks + 1):
        if skill_index >= num_skills:
            week_skills = ['Review & Practice', 'Interview Prep']
            tasks = [
                "Review all learned skills",
                "Build a capstone project combining all skills",
                "Practice mock interviews",
                "Solve advanced problems on LeetCode",
                "Update resume with new skills"
            ]
            milestone = f"Week {week}: Mastery & Interview Preparation"
        else:
            end_idx = min(skill_index + skills_per_week, num_skills)
            week_skills = missing_skills[skill_index:end_idx]
            skill_index = end_idx
            
            tasks = []
            for skill in week_skills:
                tasks.extend([
                    f"📚 Complete a course on {skill.title()} (Goal: {weekly_hours//2} hours)",
                    f"💻 Practice {skill.title()} with hands-on projects (Goal: {weekly_hours//3} hours)",
                    f"🏗️ Build a mini-project using {skill.title()} (Goal: {weekly_hours//3} hours)"
                ])
            tasks = tasks[:4]
            tasks.append(f"⏰ Total study time this week: {weekly_hours} hours")
            milestone = f"Week {week}: Master {', '.join(week_skills)}"
        
        weekly_plan.append({
            'week': week,
            'skills': week_skills,
            'tasks': tasks,
            'milestone': milestone
        })
    
    learning_resources = {}
    for skill in missing_skills[:6]:
        learning_resources[skill] = {
            'courses': [
                f"🎓 Udemy: Complete {skill.title()} Bootcamp",
                f"🎓 Coursera: {skill.title()} Specialization",
                f"🎓 freeCodeCamp: {skill.title()} Tutorial"
            ],
            'practice': [
                f"💪 LeetCode: {skill.title()} Problems",
                f"💪 HackerRank: {skill.title()} Challenges",
                f"💪 Build a real-world project using {skill.title()}"
            ]
        }
    
    if total_weeks >= num_skills * 2:
        confidence_level = "High - You have plenty of time!"
    elif total_weeks >= num_skills:
        confidence_level = "Good - Stay consistent with your schedule"
    else:
        confidence_level = "Challenging - Consider extending your timeline or increasing weekly hours"
    
    return {
        'total_weeks': total_weeks,
        'recommended_hours_per_week': weekly_hours,
        'weekly_plan': weekly_plan,
        'learning_resources': learning_resources,
        'study_strategy': f"📅 You have {total_weeks} weeks to prepare. Study {weekly_hours} hours per week to master {num_skills} skill(s).",
        'skills_to_master': len(missing_skills),
        'confidence_level': confidence_level
    }

def get_matched_skills_for_analysis(analysis, user_id):
    """Calculate matched skills for a given analysis"""
    user_skills = get_user_skills(user_id)
    required_skills = get_fallback_requirements(analysis['role'], analysis['company'])
    
    user_skills_normalized = [normalize_skill(s) for s in user_skills]
    required_skills_normalized = [normalize_skill(s) for s in required_skills]
    
    return [s for s in required_skills_normalized if s in user_skills_normalized]

# Initialize database
init_db()

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '').strip()
        
        user = verify_user(email, password)
        
        if user:
            session.clear()
            session['user_id'] = user['id']
            session['user_name'] = user['name']
            session['user_email'] = user['email']
            return redirect(url_for('dashboard'))
        else:
            return render_template('login.html', error='Invalid email or password')
    
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '').strip()
        
        if not name or not email or not password:
            return render_template('signup.html', error='All fields are required')
        
        user_id = create_user(name, email, password)
        
        if user_id:
            session.clear()
            session['user_id'] = user_id
            session['user_name'] = name
            session['user_email'] = email
            return redirect(url_for('upload_resume'))
        else:
            return render_template('signup.html', error='Email already exists')
    
    return render_template('signup.html')

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    analyses = get_all_analyses(session['user_id'])
    
    for analysis in analyses:
        analysis['dynamic_score'] = get_updated_readiness_score(analysis['id'], session['user_id'])
    
    skills = get_user_skills(session['user_id'])
    
    return render_template('dashboard.html', 
                         user=session.get('user_name', 'User'),
                         analyses=analyses,
                         skills_count=len(skills))

@app.route('/upload', methods=['GET', 'POST'])
def upload_resume():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        if 'resume' not in request.files:
            return render_template('upload.html', error='No file uploaded')
        
        file = request.files['resume']
        if file.filename == '':
            return render_template('upload.html', error='No file selected')
        
        if file:
            os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
            
            filename = secure_filename(f"{session['user_id']}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{file.filename}")
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            
            parser = ResumeParser(filepath)
            skills = parser.extract_skills()
            
            print(f"Extracted skills: {skills}")
            
            store_user_skills(session['user_id'], skills)
            update_resume_path(session['user_id'], filepath)
            
            session['skills_uploaded'] = True
            session['skills'] = skills
            
            return redirect(url_for('choose_path'))
    
    return render_template('upload.html')

@app.route('/choose-path')
def choose_path():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('role_selection.html')

@app.route('/questionnaire')
def questionnaire():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('questionnaire.html')

@app.route('/analyze-questionnaire', methods=['POST'])
def analyze_questionnaire():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.json
    answers = data.get('answers', [])
    
    role_scores = {
        'Software Engineer': 0,
        'Frontend Developer': 0,
        'Backend Developer': 0,
        'Data Scientist': 0,
        'DevOps Engineer': 0,
        'Full Stack Developer': 0
    }
    
    for answer in answers:
        answer_lower = answer.lower()
        if any(word in answer_lower for word in ['website', 'application', 'coding']):
            role_scores['Software Engineer'] += 2
            role_scores['Full Stack Developer'] += 2
        if any(word in answer_lower for word in ['data', 'analytics', 'statistics']):
            role_scores['Data Scientist'] += 3
        if any(word in answer_lower for word in ['infrastructure', 'cloud', 'server']):
            role_scores['DevOps Engineer'] += 3
        if any(word in answer_lower for word in ['design', 'interface', 'ui']):
            role_scores['Frontend Developer'] += 2
        if any(word in answer_lower for word in ['backend', 'api', 'database']):
            role_scores['Backend Developer'] += 2
    
    suggested_roles = sorted(role_scores.items(), key=lambda x: x[1], reverse=True)[:3]
    suggested_roles = [role for role, score in suggested_roles if score > 0]
    
    if not suggested_roles:
        suggested_roles = ['Software Engineer', 'Data Analyst', 'Frontend Developer']
    
    return jsonify({'roles': suggested_roles})

@app.route('/suggested-roles')
def suggested_roles():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('suggested_roles.html')

@app.route('/api/ai-analyze', methods=['POST'])
def ai_powered_analysis():
    """Enhanced AI-powered skill gap analysis using Groq"""
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        data = request.json
        target_role = data.get('role', 'Software Engineer')
        target_company = data.get('company', 'Google')
        
        user_skills = get_user_skills(session['user_id'])
        
        scraped_skills = scraper.get_job_requirements(target_role, target_company)
        if scraped_skills and len(scraped_skills) >= 3:
            required_skills = scraped_skills
            source = 'real-time'
        else:
            required_skills = get_fallback_requirements(target_role, target_company)
            source = 'fallback'
        
        user_skills_normalized = [normalize_skill(s) for s in user_skills]
        required_skills_normalized = [normalize_skill(s) for s in required_skills]
        
        matched = [s for s in required_skills_normalized if s in user_skills_normalized]
        missing = [s for s in required_skills_normalized if s not in user_skills_normalized]
        readiness_score = int((len(matched) / len(required_skills)) * 100) if required_skills else 0
        
        roadmap = generate_dynamic_roadmap(missing, 12, 10)
        
        analysis_id = store_analysis(session['user_id'], target_role, target_company, 
                                    readiness_score, missing, roadmap)
        create_tasks_for_analysis(session['user_id'], analysis_id, missing)
        
        return jsonify({
            'success': True,
            'readiness_score': readiness_score,
            'matched_skills': matched,
            'lacking_skills': missing,
            'analysis_id': analysis_id,
            'source': source,
            'ai_enhanced': True
        })
        
    except Exception as e:
        print(f"Error in AI analysis: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e), 'success': False}), 500

@app.route('/api/generate-roadmap', methods=['POST'])
def generate_roadmap():
    """Generate roadmap with updated skills and time parameters"""
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        data = request.json
        analysis_id = data.get('analysis_id')
        target_role = data.get('role')
        target_company = data.get('company')
        weeks = int(data.get('weeks', 12))
        weekly_hours = int(data.get('weekly_hours', 10))
        matched_skills = data.get('matched_skills', [])
        missing_skills = data.get('missing_skills', [])
        
        print(f"🎯 Generating roadmap for: {target_role}")
        print(f"📋 Missing skills: {missing_skills}")
        print(f"⏰ Weeks: {weeks}, Weekly hours: {weekly_hours}")
        
        total_skills = len(matched_skills) + len(missing_skills)
        readiness_score = int((len(matched_skills) / total_skills) * 100) if total_skills > 0 else 0
        
        # Try AI first
        roadmap = None
        ai_used = False
        
        if missing_skills and len(missing_skills) > 0:
            print("🤖 Attempting AI-powered roadmap generation...")
            preparation_days = weeks * 7
            
            ai_roadmap = ai_service.generate_personalized_roadmap(
                missing_skills, target_role, preparation_days, weekly_hours
            )
            
            if ai_roadmap:
                try:
                    parsed_roadmap = json.loads(ai_roadmap)
                    
                    # Validate the roadmap
                    if parsed_roadmap and 'weekly_plan' in parsed_roadmap and len(parsed_roadmap['weekly_plan']) > 0:
                        roadmap = parsed_roadmap
                        ai_used = True
                        print(f"✅ AI roadmap generated successfully with {len(roadmap['weekly_plan'])} weeks!")
                    else:
                        print("⚠️ AI response invalid - missing weekly_plan")
                        roadmap = None
                        
                except json.JSONDecodeError as e:
                    print(f"⚠️ AI JSON parse error: {e}")
                    roadmap = None
            else:
                print("⚠️ AI returned None, using fallback")
        
        # Use fallback if AI failed
        if not roadmap:
            print("📝 Using fallback roadmap generator")
            roadmap = generate_dynamic_roadmap(missing_skills, weeks, weekly_hours)
            ai_used = False
        
        # Ensure roadmap has all required fields
        if 'total_weeks' not in roadmap:
            roadmap['total_weeks'] = weeks
        if 'recommended_hours_per_week' not in roadmap:
            roadmap['recommended_hours_per_week'] = weekly_hours
        if 'skills_to_master' not in roadmap:
            roadmap['skills_to_master'] = len(missing_skills)
        if 'learning_resources' not in roadmap:
            roadmap['learning_resources'] = {}
        if 'study_strategy' not in roadmap:
            roadmap['study_strategy'] = f"Study {weekly_hours} hours per week consistently."
        
        # Store the analysis
        conn = get_db()
        c = conn.cursor()
        c.execute("""UPDATE analysis_results 
                     SET readiness_score = ?, lacking_skills = ?, roadmap = ?
                     WHERE id = ? AND user_id = ?""",
                  (readiness_score, json.dumps(missing_skills), json.dumps(roadmap), 
                   analysis_id, session['user_id']))
        conn.commit()
        conn.close()
        
        # Update user skills
        current_user_skills = get_user_skills(session['user_id'])
        for skill in matched_skills:
            if skill not in [s.lower() for s in current_user_skills]:
                current_user_skills.append(skill)
        store_user_skills(session['user_id'], current_user_skills)
        
        # Delete old tasks and create new ones
        conn = get_db()
        c = conn.cursor()
        c.execute("DELETE FROM progress_tasks WHERE analysis_id = ? AND user_id = ?", 
                  (analysis_id, session['user_id']))
        conn.commit()
        conn.close()
        
        create_tasks_for_analysis(session['user_id'], analysis_id, missing_skills)
        
        return jsonify({
            'success': True,
            'readiness_score': readiness_score,
            'roadmap': roadmap,
            'ai_generated': ai_used
        })
        
    except Exception as e:
        print(f"❌ Error generating roadmap: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e), 'success': False}), 500
@app.route('/results')
def results():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    analysis = get_latest_analysis(session['user_id'])
    if not analysis:
        return redirect(url_for('choose_path'))
    
    analysis['matched_skills'] = get_matched_skills_for_analysis(analysis, session['user_id'])
    
    return render_template('results.html', analysis=analysis)

@app.route('/results/<int:analysis_id>')
def results_by_id(analysis_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    analysis = get_analysis_by_id(analysis_id, session['user_id'])
    if not analysis:
        return redirect(url_for('dashboard'))
    
    analysis['matched_skills'] = get_matched_skills_for_analysis(analysis, session['user_id'])
    
    return render_template('results.html', analysis=analysis)

@app.route('/roadmap')
def roadmap():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    analysis = get_latest_analysis(session['user_id'])
    if not analysis:
        return redirect(url_for('choose_path'))
    
    # Check if roadmap has AI-generated structure (more detailed tasks)
    if 'weekly_plan' in analysis['roadmap'] and analysis['roadmap']['weekly_plan']:
        first_week = analysis['roadmap']['weekly_plan'][0]
        # AI-generated tasks are usually longer and more detailed
        if len(first_week.get('tasks', [])) > 3 and any('hours' in task for task in first_week.get('tasks', [])):
            session['ai_generated'] = True
        else:
            session['ai_generated'] = False
    
    return render_template('roadmap.html', analysis=analysis)
@app.route('/tracking/<int:analysis_id>')
def tracking(analysis_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    analysis = get_analysis_by_id(analysis_id, session['user_id'])
    if not analysis:
        return redirect(url_for('dashboard'))
    tasks = get_tasks_for_analysis(analysis_id, session['user_id'])
    return render_template('tracking.html', analysis=analysis, tasks=tasks)

@app.route('/update_task', methods=['POST'])
def update_task():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    data = request.json
    task_id = data.get('task_id')
    completed = data.get('completed')
    update_task_status(task_id, completed)
    return jsonify({'success': True})

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/manage-skills')
def manage_skills():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    skills = get_user_skills(session['user_id'])
    return render_template('manage_skills.html', skills=skills)

@app.route('/api/skills', methods=['GET'])
def api_get_skills():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    skills = get_user_skills(session['user_id'])
    return jsonify({'skills': skills})

@app.route('/api/skills/add', methods=['POST'])
def api_add_skill():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.json
    new_skill = data.get('skill', '').strip().lower()
    
    if not new_skill:
        return jsonify({'error': 'Skill name required'}), 400
    
    current_skills = get_user_skills(session['user_id'])
    
    if new_skill not in [s.lower() for s in current_skills]:
        current_skills.append(new_skill)
        store_user_skills(session['user_id'], current_skills)
        return jsonify({'success': True, 'skills': current_skills})
    else:
        return jsonify({'error': 'Skill already exists'}), 400

@app.route('/api/skills/remove', methods=['POST'])
def api_remove_skill():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.json
    skill_to_remove = data.get('skill', '').strip().lower()
    
    if not skill_to_remove:
        return jsonify({'error': 'Skill name required'}), 400
    
    current_skills = get_user_skills(session['user_id'])
    updated_skills = [s for s in current_skills if s.lower() != skill_to_remove]
    
    if len(updated_skills) != len(current_skills):
        store_user_skills(session['user_id'], updated_skills)
        return jsonify({'success': True, 'skills': updated_skills})
    else:
        return jsonify({'error': 'Skill not found'}), 404

@app.route('/test-ai-roadmap', methods=['GET'])
def test_ai_roadmap():
    """Test AI roadmap generation"""
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    test_skills = ['Docker', 'Kubernetes', 'AWS']
    result = ai_service.generate_personalized_roadmap(
        test_skills, "DevOps Engineer", 84, 10
    )
    
    return jsonify({
        'raw_response': result,
        'parsed': json.loads(result) if result else None,
        'api_key_set': bool(os.environ.get("GROQ_API_KEY"))
    })

if __name__ == '__main__':
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs('instance', exist_ok=True)
    app.run(debug=True)