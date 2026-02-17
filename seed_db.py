import json  # Standard library to handle JSON files
import firebase_admin
from firebase_admin import credentials, firestore

# 1. Initialize Firebase 
# Ensure "serviceAccountKey.json" is in the same folder
cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

def upload_data():
    try:
        # 2. Open and read the medicines.json file
        with open('medicines.json', 'r') as f:
            data = json.load(f)
            
            # 3. Loop through the list and upload to Firestore
            for med in data['medicines']:
                # Use the 'id' field as the Firestore Document ID
                db.collection("medicines").document(med['id']).set(med)
                print(f"✅ Uploaded: {med['brand_name']}")
                
        print("\n🎉 All medicines successfully seeded to Firestore!")

    except FileNotFoundError:
        print("❌ Error: 'medicines.json' file not found. Make sure it's in the same folder.")
    except Exception as e:
        print(f"❌ An error occurred: {e}")

if __name__ == "__main__":
    upload_data()