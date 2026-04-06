# test_groq_simple.py
from ai_service import ai_service

print("Testing Groq connection...")

result = ai_service.generate_personalized_roadmap(
    ["Docker", "Kubernetes"], 
    "DevOps Engineer", 
    84,  # 12 weeks
    10   # 10 hours/week
)

if result:
    print("✅ SUCCESS! Got response:")
    print(result[:500])
else:
    print("❌ FAILED - No response")