from flask import Flask, render_template, request, jsonify
import fitz  # PyMuPDF for PDF extraction
import os
from docx import Document
import google.generativeai as genai
import re
import json

# -------------------
# Configure Google Generative AI
# -------------------
GEMINI_API_KEY = "AIzaSyA-oIrm8FIU3oXvGyjr37B2Yw2UHX1i0Es"  # ⚠️ Replace with your real key
genai.configure(api_key=GEMINI_API_KEY)

app = Flask(__name__)

# -------------------
# Extract text from PDF
# -------------------
def extract_text_from_pdf(path):
    try:
        text = ""
        doc = fitz.open(path)
        for page in doc:
            text += page.get_text()
        return text
    except Exception as e:
        print("PDF Extraction Error:", e)
        return ""

# -------------------
# Extract text from DOCX
# -------------------
def extract_text_from_docx(path):
    try:
        doc = Document(path)
        text = "\n".join([para.text for para in doc.paragraphs])
        return text
    except Exception as e:
        print("DOCX Extraction Error:", e)
        return ""

# -------------------
# Parse resume into structured sections
# -------------------
def parse_resume(text):
    sections = {
        "personal_info": {"name": "", "email": "", "phone": "", "location": ""},
        "education": [],
        "experience": [],
        "skills": [],
        "projects": [],
        "certifications": []
    }

    lines = [line.strip() for line in text.split("\n") if line.strip()]
    current_section = None
    current_item = {}

    # Extract personal info from first 10 lines
    email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
    phone_pattern = r'[\+]?[1-9]?[0-9]{7,15}'
    
    for line in lines[:10]:
        if re.search(email_pattern, line):
            sections["personal_info"]["email"] = re.search(email_pattern, line).group()
        if re.search(phone_pattern, line):
            sections["personal_info"]["phone"] = re.search(phone_pattern, line).group()

    # Section keywords
    section_keywords = {
        "education": ["education", "academic", "qualification", "degree"],
        "experience": ["experience", "work", "employment", "career", "professional"],
        "skills": ["skills", "technical", "technologies", "expertise"],
        "projects": ["projects", "portfolio"],
        "certifications": ["certifications", "certificates", "awards"]
    }

    for line in lines:
        lower_line = line.lower()
        section_found = False
        for section, keywords in section_keywords.items():
            if any(keyword in lower_line for keyword in keywords) and len(line) < 50:
                current_section = section
                section_found = True
                break
        if section_found:
            continue

        # Add content to current section
        if current_section and line:
            if current_section in ["education", "experience", "projects", "certifications"]:
                if re.search(r'\d{4}|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b', line):
                    if current_item:
                        sections[current_section].append(current_item)
                    current_item = {"title": line, "details": []}
                else:
                    if current_item:
                        current_item["details"].append(line)
                    else:
                        sections[current_section].append({"title": line, "details": []})
            elif current_section == "skills":
                skills = re.split(r'[,|•\n]', line)
                sections["skills"].extend([skill.strip() for skill in skills if skill.strip()])

    # Add last item
    if current_item and current_section in ["education", "experience", "projects", "certifications"]:
        sections[current_section].append(current_item)

    return sections

# -------------------
# Industry-Standard ATS Score Calculator
# -------------------
def calculate_ats_score(sections):
    score = 0

    # 1. Structure & Formatting (25 points)
    structure_points = 0
    required_sections = {
        "personal_info": 3,
        "experience": 8,
        "education": 5,
        "skills": 4
    }
    for section, points in required_sections.items():
        if section == "personal_info":
            info = sections.get(section, {})
            if info.get("email") and info.get("phone"):
                structure_points += points
            elif info.get("email") or info.get("phone"):
                structure_points += points // 2
        elif section in sections and sections[section]:
            structure_points += points
    # Bonus sections
    for section in ["projects", "certifications"]:
        if section in sections and sections[section]:
            structure_points += 2.5
    score += min(25, structure_points)

    # 2. Keyword Optimization (30 points)
    resume_text = json.dumps(sections).lower().replace('"', ' ').replace(',', ' ')
    technical_keywords = [
        "python","java","javascript","sql","html","css","react","angular",
        "node.js","git","api","database","cloud","aws","azure","docker",
        "mongodb","postgresql","mysql","rest","json","xml","linux","windows"
    ]
    professional_keywords = [
        "project management","team leadership","communication","problem solving",
        "analytical","strategic planning","process improvement","quality assurance",
        "collaboration","time management","critical thinking","adaptability"
    ]
    tech_matches = sum(1 for k in technical_keywords if k in resume_text)
    prof_matches = sum(1 for k in professional_keywords if k in resume_text)
    tech_coverage = min(20, (tech_matches / len(technical_keywords)) * 20)
    prof_coverage = min(10, (prof_matches / len(professional_keywords)) * 10)
    score += tech_coverage + prof_coverage

    # 3. Experience quality (25 points)
    experience_score = 0
    experiences = sections.get("experience", [])
    if len(experiences) >= 1:
        experience_score += 15
        for exp in experiences:
            exp_text = str(exp).lower()
            if any(char.isdigit() for char in exp_text):
                experience_score += 3
        if len(experiences) >= 2:
            experience_score += 4
        if len(experiences) >= 3:
            experience_score += 3
    score += min(25, experience_score)

    # 4. Education & Skills (20 points)
    edu_skills_score = 0
    education = sections.get("education", [])
    if education:
        edu_skills_score += 8
        if len(education) >= 2:
            edu_skills_score += 2
    skills = sections.get("skills", [])
    if len(skills) >= 5:
        edu_skills_score += 10
    elif len(skills) >= 3:
        edu_skills_score += 7
    elif len(skills) >= 1:
        edu_skills_score += 4
    score += min(20, edu_skills_score)

    final_score = max(35, min(100, round(score, 2)))
    return final_score

# -------------------
# AI Feedback with JD & Company Context
# -------------------
def get_ai_feedback(sections, score, job_description="", company=""):
    score_text = "excellent" if score>=85 else "very good" if score>=75 else "good" if score>=65 else "fair" if score>=55 else "poor"
    
    prompt = f"""
You are an ATS Resume Expert.
This resume scored {score}% ({score_text}).

Resume Sections:
{json.dumps(sections, indent=2)}

Job Description Provided:
{job_description if job_description else "No JD provided"}

Company Context:
{company if company else "No company specified"}

Now, compare the resume against the job description and provide targeted feedback.
If a company name is given, tailor suggestions to what such companies usually value.

Respond only in valid JSON format with:
{{
  "overall_assessment": "2-3 sentences overview (considering JD and company if given)",
  "strengths": ["Strengths relevant to JD/company"],
  "weaknesses": ["Weaknesses/missing points compared to JD"],
  "missing_keywords": ["Important JD-specific or ATS keywords missing"],
  "formatting_suggestions": ["Formatting improvements"],
  "improvement_priority": [
    {{"area": "Most important improvement","suggestion": "Concrete improvement","impact": "High"}}
  ],
  "ats_tips": ["ATS-friendly optimization tips"]
}}
"""
    try:
        model = genai.GenerativeModel("gemini-2.0-flash")
        response = model.generate_content(prompt)
        if hasattr(response, "text") and response.text:
            match = re.search(r'\{.*\}', response.text, re.DOTALL)
            if match:
                return json.loads(match.group())
        return {"overall_assessment": "AI feedback unavailable"}
    except Exception as e:
        print("Gemini API Error:", e)
        return {"overall_assessment": "AI feedback unavailable"}

# -------------------
# Flask Routes
# -------------------
@app.route("/")
def index():
    return render_template("resumechecker.html")

@app.route("/upload", methods=["POST"])
def upload_resume():
    if "resume" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    f = request.files["resume"]
    company = request.form.get("company", "").strip()
    job_description = request.form.get("job_description", "").strip()

    if f.filename == "":
        return jsonify({"error": "Empty filename"}), 400
    try:
        os.makedirs("uploads", exist_ok=True)
        path = os.path.join("uploads", f.filename)
        f.save(path)

        # Extract text
        if f.filename.lower().endswith(".pdf"):
            text = extract_text_from_pdf(path)
        elif f.filename.lower().endswith(".docx"):
            text = extract_text_from_docx(path)
        else:
            return jsonify({"error": "Unsupported file type"}), 400

        if not text.strip():
            return jsonify({"error": "Could not extract text from the resume"}), 400

        sections = parse_resume(text)
        ats_score = calculate_ats_score(sections)

        feedback = get_ai_feedback(sections, ats_score, job_description, company)

        try:
            os.remove(path)
        except:
            pass

        return jsonify({
            "ats_score": ats_score,
            "sections": sections,
            "feedback": feedback
        })
    except Exception as e:
        print("Upload Error:", e)
        return jsonify({"error": "Error processing resume"}), 500

if __name__ == "__main__":
    app.run(debug=True)
