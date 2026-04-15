from flask import Flask, request, jsonify
from flask_cors import CORS
import bcrypt
import jwt
import datetime
import pyodbc
from functools import wraps
from db import get_db_connection
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
CORS(app)
app.config['SECRET_KEY'] = os.getenv('JWT_SECRET', 'supersecretkey123')

# --- Helper: DB Rows to Dictionary ---
def dictfetchall(cursor):
    "Return all rows from a cursor as a list of dicts"
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]

def dictfetchone(cursor):
    "Return one row from a cursor as a dict"
    columns = [column[0] for column in cursor.description]
    row = cursor.fetchone()
    if row:
        return dict(zip(columns, row))
    return None

# --- Helper: Token Verification Decorator ---
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        if not token:
            return jsonify({'message': 'Token is missing!'}), 401
        
        try:
            token = token.split(" ")[1] # Bearer token
            data = jwt.decode(token, app.config['SECRET_KEY'], algorithms=["HS256"])
            current_user_id = data['user_id']
        except Exception as e:
            return jsonify({'message': 'Token is invalid!'}), 401

        return f(current_user_id, *args, **kwargs)
    return decorated

# --- Auth Routes ---
@app.route('/signup', methods=['POST'])
def signup():
    data = request.get_json()
    name = data.get('name')
    email = data.get('email')
    password = data.get('password')

    if not name or not email or not password:
        return jsonify({'message': 'Missing fields'}), 400

    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

    conn = get_db_connection()
    if not conn:
        return jsonify({'message': 'Database connection error'}), 500
        
    try:
        cursor = conn.cursor()
        
        # Check if email exists first (since pyodbc IntegrityError is generic)
        cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
        if cursor.fetchone():
            return jsonify({'message': 'Email already exists'}), 409
            
        cursor.execute("INSERT INTO users (name, email, password) VALUES (?, ?, ?)", 
                       (name, email, hashed_password.decode('utf-8')))
        conn.commit()
        return jsonify({'message': 'User created successfully!'}), 201
    except Exception as e:
        return jsonify({'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn: conn.close()

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    conn = get_db_connection()
    if not conn:
        return jsonify({'message': 'Database error'}), 500
        
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE email = ?", (email,))
        user = dictfetchone(cursor)

        if user and bcrypt.checkpw(password.encode('utf-8'), user['password'].encode('utf-8')):
            token = jwt.encode({
                'user_id': user['id'],
                'exp': datetime.datetime.utcnow() + datetime.timedelta(hours=24)
            }, app.config['SECRET_KEY'], algorithm="HS256")
            return jsonify({'token': token, 'name': user['name']}), 200
        
        return jsonify({'message': 'Invalid credentials'}), 401
    finally:
        if cursor: cursor.close()
        if conn: conn.close()

@app.route('/profile', methods=['GET'])
@token_required
def get_profile(current_user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, email FROM users WHERE id = ?", (current_user_id,))
        user = dictfetchone(cursor)
        if user:
            return jsonify(user), 200
        return jsonify({'message': 'User not found'}), 404
    finally:
        if conn: conn.close()



# --- Patient Routes ---
@app.route('/patients', methods=['GET'])
@token_required
def get_patients(current_user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM patients WHERE user_id = ?", (current_user_id,))
        patients = dictfetchall(cursor)
        return jsonify(patients), 200
    finally:
        if conn: conn.close()

@app.route('/patients', methods=['POST'])
@token_required
def add_patient(current_user_id):
    data = request.get_json()
    name = data.get('name')
    age = data.get('age')
    gender = data.get('gender')
    
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        # OUTPUT Inserted.id is SQL Server specific way to get last id
        cursor.execute("""
            INSERT INTO patients (user_id, name, age, gender) 
            OUTPUT Inserted.id 
            VALUES (?, ?, ?, ?)
        """, (current_user_id, name, age, gender))
        patient_id = cursor.fetchone()[0]
        conn.commit()
        
        # Insert record if provided
        symptoms = data.get('symptoms')
        diagnosis = data.get('diagnosis')
        date = data.get('date') # Format YYYY-MM-DD
        
        if symptoms and date:
            cursor.execute("INSERT INTO records (patient_id, symptoms, diagnosis, date) VALUES (?, ?, ?, ?)",
                           (patient_id, symptoms, diagnosis or '', date))
            conn.commit()
            
        return jsonify({'message': 'Patient added successfully', 'patient_id': patient_id}), 201
    finally:
        if conn: conn.close()

@app.route('/patients/<int:id>', methods=['PUT', 'DELETE'])
@token_required
def manage_patient(current_user_id, id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("SELECT * FROM patients WHERE id = ? AND user_id = ?", (id, current_user_id))
        if not cursor.fetchone():
            return jsonify({'message': 'Patient not found or unauthorized'}), 404

        if request.method == 'DELETE':
            cursor.execute("DELETE FROM patients WHERE id = ?", (id,))
            conn.commit()
            return jsonify({'message': 'Patient deleted'})

        elif request.method == 'PUT':
            data = request.get_json()
            name = data.get('name')
            age = data.get('age')
            gender = data.get('gender')
            cursor.execute("UPDATE patients SET name=?, age=?, gender=? WHERE id=?", (name, age, gender, id))
            conn.commit()
            return jsonify({'message': 'Patient updated'})

    finally:
        if conn: conn.close()


@app.route('/patients/<int:id>/status', methods=['PATCH'])
@token_required
def toggle_patient_status(current_user_id, id):
    data = request.get_json()
    is_completed = 1 if data.get('is_completed') else 0
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM patients WHERE id = ? AND user_id = ?", (id, current_user_id))
        if not cursor.fetchone():
            return jsonify({'message': 'Patient not found or unauthorized'}), 404
            
        cursor.execute("UPDATE patients SET is_completed = ? WHERE id = ?", (is_completed, id))
        conn.commit()
        return jsonify({'message': 'Patient status updated', 'is_completed': bool(is_completed)})
    finally:
        if conn: conn.close()


# --- Record Routes ---        
@app.route('/records', methods=['POST'])
@token_required
def add_record(current_user_id):
    data = request.get_json()
    patient_id = data.get('patient_id')
    symptoms = data.get('symptoms')
    diagnosis = data.get('diagnosis')
    date = data.get('date') 
    
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM patients WHERE id = ? AND user_id = ?", (patient_id, current_user_id))
        if not cursor.fetchone():
            return jsonify({'message': 'Patient not found or unauthorized'}), 404

        cursor.execute("INSERT INTO records (patient_id, symptoms, diagnosis, date) VALUES (?, ?, ?, ?)",
                        (patient_id, symptoms, diagnosis or '', date))
        conn.commit()
        return jsonify({'message': 'Record added successfully'}), 201
    finally:
        if conn: conn.close()


@app.route('/records/<int:patient_id>', methods=['GET'])
@token_required
def get_patient_records(current_user_id, patient_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM patients WHERE id = ? AND user_id = ?", (patient_id, current_user_id))
        if not cursor.fetchone():
            return jsonify({'message': 'Patient not found'}), 404
            
        cursor.execute("SELECT * FROM records WHERE patient_id = ? ORDER BY date DESC", (patient_id,))
        records = dictfetchall(cursor)
        
        for r in records:
            if r['date']:
                # handle pyodbc/datetime conversion
                r['date'] = r['date'].strftime('%Y-%m-%d') if hasattr(r['date'], 'strftime') else str(r['date'])
                
        return jsonify(records), 200
    finally:
        if conn: conn.close()

@app.route('/records/<int:id>', methods=['DELETE'])
@token_required
def delete_record(current_user_id, id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT r.id FROM records r
            JOIN patients p ON r.patient_id = p.id
            WHERE r.id = ? AND p.user_id = ?
        """, (id, current_user_id))
        if not cursor.fetchone():
            return jsonify({'message': 'Record not found'}), 404
            
        cursor.execute("DELETE FROM records WHERE id = ?", (id,))
        conn.commit()
        return jsonify({'message': 'Record deleted successfully'}), 200
    finally:
        if conn: conn.close()

# --- Dashboard Stats Route ---
@app.route('/stats', methods=['GET'])
@token_required
def get_stats(current_user_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) as total_patients FROM patients WHERE user_id = ?", (current_user_id,))
        total_patients = cursor.fetchone()[0]
        
        cursor.execute("""
            SELECT COUNT(*) as total_records 
            FROM records r 
            JOIN patients p ON r.patient_id = p.id 
            WHERE p.user_id = ?
        """, (current_user_id,))
        total_records = cursor.fetchone()[0]
        
        # Recent activity (last 5 records)
        # Using TOP 5 in SQL Server instead of LIMIT 5
        cursor.execute("""
            SELECT TOP 5 r.id, p.name as patient_name, r.diagnosis, r.date
            FROM records r
            JOIN patients p ON r.patient_id = p.id
            WHERE p.user_id = ?
            ORDER BY r.date DESC
        """, (current_user_id,))
        recent_activity = dictfetchall(cursor)
        for activity in recent_activity:
            if activity['date']:
                activity['date'] = activity['date'].strftime('%Y-%m-%d') if hasattr(activity['date'], 'strftime') else str(activity['date'])
                
        cursor.execute("""
            SELECT r.date, COUNT(*) as record_count
            FROM records r
            JOIN patients p ON r.patient_id = p.id
            WHERE p.user_id = ?
            GROUP BY r.date
            ORDER BY r.date ASC
        """, (current_user_id,))
        records_by_date = dictfetchall(cursor)
        for row in records_by_date:
            if row['date']:
                row['date'] = row['date'].strftime('%Y-%m-%d') if hasattr(row['date'], 'strftime') else str(row['date'])
            
        return jsonify({
            'total_patients': total_patients,
            'total_records': total_records,
            'recent_activity': recent_activity,
            'records_by_date': list(records_by_date)
        }), 200
    finally:
        if conn: conn.close()

# --- Symptom Checker AI Logic ---
@app.route('/symptom-check', methods=['POST'])
@token_required
def symptom_check(current_user_id):
    data = request.get_json()
    symptoms = data.get('symptoms', '').lower()

    if not symptoms:
        return jsonify({'message': 'Please provide symptoms'}), 400

    rules = [
        {'keywords': ['fever', 'cough', 'sore throat'], 'disease': 'Flu', 'doctor': 'General Physician'},
        {'keywords': ['headache', 'nausea', 'vomiting', 'light sensitivity'], 'disease': 'Migraine', 'doctor': 'Neurologist'},
        {'keywords': ['chest pain', 'shortness of breath', 'dizzy'], 'disease': 'Heart Issue (Immediate Attention Needed)', 'doctor': 'Cardiologist'},
        {'keywords': ['stomach ache', 'diarrhea', 'vomiting'], 'disease': 'Food Poisoning / Gastroenteritis', 'doctor': 'General Physician'},
        {'keywords': ['joint pain', 'stiffness', 'swelling'], 'disease': 'Arthritis', 'doctor': 'Rheumatologist'},
        {'keywords': ['fever', 'rash', 'joint pain'], 'disease': 'Dengue / Viral Fever', 'doctor': 'General Physician'},
    ]

    best_match = None
    max_score = 0

    for rule in rules:
        score = sum(1 for kw in rule['keywords'] if kw in symptoms)
        if score > max_score:
            max_score = score
            best_match = rule

    if best_match and max_score > 0:
        return jsonify({
            'possible_disease': best_match['disease'],
            'recommended_doctor': best_match['doctor'],
            'match_score': max_score
        }), 200
    else:
        return jsonify({
            'possible_disease': 'Unknown based on provided symptoms. Avoid self-medicating.',
            'recommended_doctor': 'General Physician for checkup',
            'match_score': 0
        }), 200


if __name__ == '__main__':
    app.run(debug=True, port=5000)
