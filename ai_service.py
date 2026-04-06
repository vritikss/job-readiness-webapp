# ai_service.py
import os
import json
import re
from groq import Groq
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class GroqAIService:
    def __init__(self):
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            print("⚠️ WARNING: GROQ_API_KEY not found!")
        else:
            print(f"✅ Groq API key loaded successfully")
        
        self.client = Groq(api_key=api_key) if api_key else None
        self.models = {
            'fast': 'llama-3.1-8b-instant',
            'balanced': 'llama-3.3-70b-versatile',
        }
        self.model = self.models['balanced']
        
    def generate_personalized_roadmap(self, missing_skills, target_role, preparation_days, weekly_hours):
        if not self.client or not missing_skills:
            return None
            
        total_weeks = max(1, preparation_days // 7)
        skills_list = ', '.join(missing_skills)
        
        print(f"🤖 Generating AI roadmap for: {skills_list}")
        
        # Detailed prompt with explicit resource requirements
        prompt = f"""Create a learning roadmap for these skills: {skills_list}

Target Role: {target_role}
Time: {total_weeks} weeks
Weekly Hours: {weekly_hours}

Create a JSON object with EXACTLY this structure (IMPORTANT: Include ALL fields, especially learning_resources):

{{
    "total_weeks": {total_weeks},
    "recommended_hours_per_week": {weekly_hours},
    "weekly_plan": [
        {{
            "week": 1,
            "skills": ["skill1"],
            "tasks": ["Task 1", "Task 2", "Task 3"],
            "milestone": "Achievement description"
        }}
    ],
    "learning_resources": {{
        "skill1": {{
            "courses": ["Course 1: Platform", "Course 2: Platform"],
            "practice": ["Practice activity 1", "Practice activity 2"]
        }},
        "skill2": {{
            "courses": ["Course 1: Platform", "Course 2: Platform"],
            "practice": ["Practice activity 1", "Practice activity 2"]
        }}
    }},
    "study_strategy": "Your study strategy here",
    "skills_to_master": {len(missing_skills)},
    "confidence_level": "High"
}}

Requirements:
- Create {min(total_weeks, len(missing_skills) + 3)} weeks total
- Each week focus on 1-2 skills
- For learning_resources: For EACH skill in {missing_skills}, provide 2-3 REAL courses (Udemy, Coursera, etc.) and 2-3 practice resources
- Return ONLY the JSON object, no other text
"""
        
        try:
            response = self.client.chat.completions.create(
                messages=[{"role": "user", "content": prompt}],
                model=self.model,
                temperature=0.7,
                max_tokens=4096
            )
            
            content = response.choices[0].message.content
            print(f"✅ AI Response: {len(content)} chars")
            
            # Clean and extract JSON
            content = content.strip()
            content = re.sub(r'```json\s*', '', content)
            content = re.sub(r'```\s*$', '', content)
            
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if not json_match:
                return None
                
            json_str = json_match.group()
            parsed = json.loads(json_str)
            
            # Ensure learning_resources exists
            if 'learning_resources' not in parsed or not parsed['learning_resources']:
                print("⚠️ Adding default learning resources")
                parsed['learning_resources'] = {}
                for skill in missing_skills:
                    parsed['learning_resources'][skill] = {
                        'courses': [
                            f"Udemy: Complete {skill.title()} Bootcamp",
                            f"Coursera: {skill.title()} Specialization",
                            f"Pluralsight: {skill.title()} Path"
                        ],
                        'practice': [
                            f"Build projects using {skill.title()}",
                            f"Practice on LeetCode/HackerRank",
                            f"Contribute to open source {skill.title()} projects"
                        ]
                    }
            
            return json.dumps(parsed)
            
        except Exception as e:
            print(f"❌ Groq API error: {e}")
            return None

ai_service = GroqAIService()