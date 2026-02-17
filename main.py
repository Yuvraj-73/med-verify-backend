from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import firebase_admin
from firebase_admin import credentials, firestore
import requests  # Added this missing import
from pydantic import BaseModel

# 1. Initialize the FastAPI instance
app = FastAPI(title="Med-Verify AR API") 

# 2. Setup CORS (Essential for your frontend team)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 3. Setup Firebase
# Ensure "serviceAccountKey.json" is in the same folder!
cred = credentials.Certificate("serviceAccountKey.json")
firebase_admin.initialize_app(cred)
db = firestore.client()

# --- Data Models ---
class VerifyRequest(BaseModel):
    brand_name: str
    scanned_batch: str

# --- Routes ---

@app.get("/")
def home():
    return {"message": "Med-Verify API is running smoothly"}

# NEW: Verification Endpoint (Anti-Counterfeit Logic)
@app.post("/verify")
async def verify_medicine(request: VerifyRequest):
    # Search Firestore (using lowercase for consistency)
    doc_ref = db.collection("medicines").document(request.brand_name.lower()).get()
    
    if not doc_ref.exists:
        raise HTTPException(status_code=404, detail="Medicine not found in database")
    
    data = doc_ref.to_dict()
    
    # Check if scanned batch is in the verified list
    is_authentic = request.scanned_batch in data.get("verified_batches", [])
    
    return {
        "brand_name": data.get("brand_name"),
        "is_authentic": is_authentic,
        "info": {
            "uses": data.get("uses"),
            "side_effects": data.get("side_effects")
        }
    }

# --- Helper & Interaction Logic ---

def get_rxcui(drug_name: str):
    url = f"https://rxnav.nlm.nih.gov/REST/rxcui.json?name={drug_name}"
    response = requests.get(url).json()
    try:
        return response['idGroup']['rxnormId'][0]
    except (KeyError, IndexError):
        return None

@app.get("/check-interactions")
async def check_interactions(new_drug: str, user_id: str):
    # 1. Fetch user's active meds from Firestore
    user_doc = db.collection("user_cabinets").document(user_id).get()
    if not user_doc.exists:
        return {"message": "No active medications found for user.", "alerts": []}
    
    active_meds = user_doc.to_dict().get("active_drugs", [])
    
    # 2. Convert all names to RxCUIs
    all_drugs = active_meds + [new_drug]
    rxcuis = [get_rxcui(drug) for drug in all_drugs if get_rxcui(drug)]
    
    if len(rxcuis) < 2:
        return {"message": "Scan more meds to check interactions.", "alerts": []}

    # 3. Call NLM Interaction API
    rxcui_query = "+".join(rxcuis)
    int_url = f"https://rxnav.nlm.nih.gov/REST/interaction/list.json?rxcuis={rxcui_query}"
    int_data = requests.get(int_url).json()
    
    # 4. Parse results
    interactions = []
    if 'interactionTypeGroup' in int_data:
        for group in int_data['interactionTypeGroup']:
            for interaction_group in group['fullInteractionTypeGroup']:
                for item in interaction_group['interactionType']:
                    interactions.append({
                        "severity": item['interactionPair'][0]['severity'],
                        "description": item['interactionPair'][0]['description']
                    })
    
    return {
        "new_drug": new_drug,
        "interaction_count": len(interactions),
        "alerts": interactions
    }
    # --- 1. New Data Model for the Cabinet ---
class CabinetRequest(BaseModel):
    user_id: str
    drug_name: str # The generic name or brand name to be saved

# --- 2. The POST Endpoint ---
@app.post("/add-to-cabinet")
async def add_to_cabinet(request: CabinetRequest):
    user_ref = db.collection("user_cabinets").document(request.user_id)
    
    try:
        # Use 'array_union' to add the drug without creating duplicates
        user_ref.update({
            "active_drugs": firestore.ArrayUnion([request.drug_name])
        })
    except Exception as e:
        # If the document doesn't exist yet, create it
        user_ref.set({
            "active_drugs": [request.drug_name]
        })
        
    return {
        "status": "success",
        "message": f"{request.drug_name} added to cabinet for user {request.user_id}"
    }
    # --- 1. The DELETE Endpoint ---
@app.delete("/remove-from-cabinet")
async def remove_from_cabinet(user_id: str, drug_name: str):
    user_ref = db.collection("user_cabinets").document(user_id)
    
    # Check if the cabinet exists before trying to delete
    doc = user_ref.get()
    if not doc.exists:
        raise HTTPException(status_code=404, detail="User cabinet not found")
    
    try:
        # ArrayRemove finds the exact string and deletes it from the list
        user_ref.update({
            "active_drugs": firestore.ArrayRemove([drug_name])
        })
        return {
            "status": "success", 
            "message": f"{drug_name} removed from your active medications."
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    # --- 1. The OpenFDA Helper ---
def fetch_from_openfda(brand_name: str):
    """
    Fetches drug information from the OpenFDA API as a fallback.
    """
    url = f"https://api.fda.gov/drug/label.json?search=openfda.brand_name:{brand_name}&limit=1"
    try:
        response = requests.get(url)
        if response.status_code == 200:
            data = response.json()['results'][0]
            return {
                "brand_name": brand_name.capitalize(),
                "uses": data.get('indications_and_usage', ['Information not available'])[0],
                "side_effects": data.get('adverse_reactions', ['Information not available'])[0],
                "is_verified_authentic": False, # Flag as unverified because it's not in our local "Truth" DB
                "source": "OpenFDA Global Database"
            }
    except Exception:
        return None
    return None

# --- 2. Updated Verify Endpoint with Fallback ---
@app.post("/verify")
async def verify_medicine(request: VerifyRequest):
    # Step A: Check Local Firestore for "Verified" Medicines
    doc_ref = db.collection("medicines").document(request.brand_name.lower()).get()
    
    if doc_ref.exists:
        data = doc_ref.to_dict()
        is_authentic = request.scanned_batch in data.get("verified_batches", [])
        return {
            "brand_name": data.get("brand_name"),
            "is_authentic": is_authentic,
            "info": {
                "uses": data.get("uses"),
                "side_effects": data.get("side_effects"),
                "source": "Local Verified Database"
            }
        }
    
    # Step B: Fallback to OpenFDA if not in local DB
    fda_data = fetch_from_openfda(request.brand_name)
    if fda_data:
        return {
            "brand_name": fda_data["brand_name"],
            "is_authentic": "Unknown (Not in Verification Database)",
            "info": {
                "uses": fda_data["uses"],
                "side_effects": fda_data["side_effects"],
                "source": fda_data["source"]
            }
        }
    
    # Step C: If still not found
    raise HTTPException(status_code=404, detail="Medicine not found in any database")