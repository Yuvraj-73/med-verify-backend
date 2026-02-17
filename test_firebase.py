import firebase_admin
from firebase_admin import credentials, firestore

# Path must match your actual file name
cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

# Attempt to write to a "test" collection
try:
    db.collection("connection_test").document("status").set({
        "is_linked": True,
        "timestamp": firestore.SERVER_TIMESTAMP
    })
    print("✅ SUCCESS: Your backend is linked to Firebase!")
except Exception as e:
    print(f"❌ FAILED: Could not connect. Error: {e}")