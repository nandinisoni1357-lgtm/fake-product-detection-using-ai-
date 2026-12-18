import os
import re
import json
import base64
import requests
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from datetime import datetime

app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

def get_rapidapi_key():
    k = os.getenv("RAPIDAPI_KEY")
    if k and k.strip():
        return k.strip()
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as reg:
            v, _ = winreg.QueryValueEx(reg, "RAPIDAPI_KEY")
            if isinstance(v, str) and v.strip():
                return v.strip()
    except Exception:
        pass
    try:
        for fname in ("rapidapi_key.txt", "RAPIDAPI_KEY.txt", ".rapidapi_key"):
            if os.path.exists(fname):
                with open(fname, "r", encoding="utf-8") as fh:
                    v = fh.read().strip()
                    if v:
                        return v
    except Exception:
        pass
    return None

RAPIDAPI_KEY = get_rapidapi_key()
RAPIDAPI_HOST = "chatgpt-42.p.rapidapi.com"
RAPIDAPI_URL = "https://chatgpt-42.p.rapidapi.com/conversationgpt4-2"

def get_headers():
    key = get_rapidapi_key()
    return {
        "X-RapidAPI-Key": key or "",
        "X-RapidAPI-Host": RAPIDAPI_HOST,
        "Content-Type": "application/json"
    }


def _debug_log(message: str):
    """Append a timestamped debug line to rapidapi_debug.log (do not log secrets)."""
    try:
        ts = datetime.utcnow().isoformat() + 'Z'
        with open('rapidapi_debug.log', 'a', encoding='utf-8') as fh:
            fh.write(f"[{ts}] {message}\n")
    except Exception:
        pass

# Known brands database
KNOWN_BRANDS = [
    "nike", "adidas", "apple", "samsung", "sony", "lg", "puma", 
    "gucci", "zara", "hm", "levis", "calvin klein", "rolex", 
    "mac", "dell", "hp", "asus", "lenovo", "motorola", "oneplus",
    "realme", "vivo", "oppo", "xiaomi", "huawei", "fitbit", "garmin",
    "titan", "raymond", "peter england", "manyavar", "bata",
    "jordan", "new balance", "reebok", "converse", "vans"
]


def save_base64_image(base64_string):
    """Save base64 string as image file"""
    try:
        # Remove data URL prefix if present
        if ',' in base64_string:
            base64_string = base64_string.split(',')[1]
        
        # Decode base64
        image_data = base64.b64decode(base64_string)
        
        # Save to file
        filepath = os.path.join('uploads', 'temp_image.jpg')
        os.makedirs('uploads', exist_ok=True)
        
        with open(filepath, 'wb') as f:
            f.write(image_data)
        
        return filepath
    except Exception as e:
        print(f"Error saving base64: {e}")
        return None

def download_image_from_url(url):
    """Download image from URL"""
    try:
        filepath = os.path.join('uploads', 'temp_image.jpg')
        os.makedirs('uploads', exist_ok=True)
        
        response = requests.get(url, timeout=30)
        if response.status_code == 200:
            with open(filepath, 'wb') as f:
                f.write(response.content)
            return filepath
        return None
    except Exception as e:
        print(f"Error downloading URL: {e}")
        return None

def extract_prices_from_text(text):
    """Extract prices using regex"""
    price_patterns = [
        r'\$\s?(\d+[\.,]?\d*)',           # $100 or $100.99
        r'(\d+[\.,]?\d*)\s?(usd|eur|gbp)', # 100 USD
        r'(rs\.?|rupees?)\s?(\d+[\.,]?\d*)', # Rs 500
        r'₹\s?(\d+[\.,]?\d*)',            # ₹500
        r'(\d+[\.,]?\d*)\s?(inr)',        # 500 INR
    ]
    
    detected_prices = []
    for pattern in price_patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        for match in matches:
            if isinstance(match, tuple):
                price = " ".join([m for m in match if m]).strip()
            else:
                price = match
            if price and price not in detected_prices:
                detected_prices.append(price)
    
    return detected_prices

def detect_brands_from_text(text):
    """Detect brands from text"""
    text_lower = text.lower()
    detected = [brand for brand in KNOWN_BRANDS if brand in text_lower]
    return detected

def analyze_with_rapidapi(base64_image):
    """Use RapidAPI Copyseeker to analyze product image"""
    try:
        # Quick validation
        if not get_rapidapi_key():
            return {"success": False, "error": "Missing RAPIDAPI_KEY environment variable"}

        # Prepare payload for RapidAPI
        payload = {"image": base64_image}

        try:
            response = requests.post(
                RAPIDAPI_URL,
                json=payload,
                headers=get_headers(),
                timeout=30
            )
        except requests.RequestException as re:
            _debug_log(f"RequestException: {str(re)} | payload_size={len(base64_image) if base64_image else 0}")
            return {"success": False, "error": f"Request error: {str(re)}"}

        # Surface detailed HTTP errors for debugging (without logging the key)
        try:
            status = response.status_code
            body = response.text
            _debug_log(f"RapidAPI response status={status} payload_size={len(base64_image) if base64_image else 0} body_preview={body[:500]}")
        except Exception:
            pass

        if response.status_code == 200:
            try:
                data = response.json()
            except ValueError:
                _debug_log("Invalid JSON in RapidAPI response")
                return {"success": False, "error": "Invalid JSON in RapidAPI response"}
            return {"success": True, "analysis": data, "raw_response": data}
        elif response.status_code in (401, 403):
            return {"success": False, "error": f"Authentication error: {response.status_code} - {response.text}"}
        else:
            return {"success": False, "error": f"API Error: {response.status_code} - {response.text}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


def clamp01(v, default=0.5):
    try:
        v = float(v)
    except Exception:
        return default
    if v < 0: return 0.0
    if v > 1: return 1.0
    return v

def normalize_label(lbl):
    if not isinstance(lbl, str):
        return None
    s = lbl.strip().upper()
    if "HIGH" in s:
        return "HIGH_RISK"
    if "SUSPICIOUS" in s or "MEDIUM" in s:
        return "SUSPICIOUS"
    if "LIKELY" in s:
        return "LIKELY_GENUINE"
    if "GENUINE" in s or "LOW" in s:
        return "GENUINE"
    return None

def score_from_text(t):
    tl = (t or "").lower()
    score = 0.5
    negative = [r"\bcounterfeit\b", r"\bfake\b", r"\breplica\b", r"\bknockoff\b", r"\bstreet stall\b", r"\bpoor packaging\b", r"\bspelling mistake\b"]
    positive = [r"\bauthentic\b", r"\boriginal\b", r"\bgenuine\b", r"\bofficial store\b", r"\binvoice\b", r"\bwarranty\b", r"\bsealed\b"]
    for n in negative:
        if re.search(n, tl): score += 0.1
    for p in positive:
        if re.search(p, tl): score -= 0.1
    if "genuine" in tl and "official" in tl:
        score -= 0.3
    if "likely genuine" in tl:
        score -= 0.15
    if "suspicious" in tl:
        score += 0.15
    if "high risk" in tl:
        score += 0.3
    return max(0, min(1, score))

def map_score_to_verdict(score):
    if score >= 0.8:
        return "HIGH_RISK"
    if score >= 0.55:
        return "SUSPICIOUS"
    if score >= 0.3:
        return "LIKELY_GENUINE"
    return "GENUINE"

@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "healthy"}), 200

@app.route('/test-rapidapi', methods=['GET'])
def test_rapidapi():
    """Test RapidAPI connectivity and key validity by making a small request."""
    if not get_rapidapi_key():
        return jsonify({"success": False, "error": "RAPIDAPI_KEY not set (environment variable)"}), 400

    payload = {
        "messages": [{"role": "user", "content": "hello"}],
        "system_prompt": "",
        "temperature": 0.7,
        "top_k": 5,
        "top_p": 0.9,
        "max_tokens": 64,
        "web_access": False
    }
    try:
        resp = requests.post(RAPIDAPI_URL, json=payload, headers=get_headers(), timeout=20)
        return jsonify({"success": True, "status_code": resp.status_code, "body": resp.text}), 200
    except requests.RequestException as re:
        return jsonify({"success": False, "error": str(re)}), 500

@app.route('/ai-analyze', methods=['POST'])
def ai_analyze():
    data = request.get_json()
    if not data or not isinstance(data, dict):
        return jsonify({"success": False, "error": "No data provided"}), 400
    prompt = data.get("prompt")
    system_prompt = data.get("system_prompt") or (
        "You are a balanced product authenticator. Analyze the product and return ONLY a JSON object with these keys:\n"
        "- verdict: 'GENUINE', 'LIKELY_GENUINE', 'SUSPICIOUS', or 'HIGH_RISK'\n"
        "- confidence: float (0..1)\n"
        "- image_quality: float (0..1, default 0.5 if no image)\n"
        "- text_quality: float (0..1)\n"
        "- barcode: float (0..1, default 0.5)\n"
        "- qr: float (0..1, default 0.5)\n"
        "- explanations: array of strings\n"
        "- summary: string\n"
        "Guidelines:\n"
        "- Use GENUINE only for extremely clear official sources.\n"
        "- Use LIKELY_GENUINE for reasonable price/brand even without image.\n"
        "- Use SUSPICIOUS for minor inconsistencies.\n"
        "- Use HIGH_RISK for clear counterfeits or extreme price mismatches."
    )
    if not prompt or not isinstance(prompt, str) or prompt.strip() == "":
        return jsonify({"success": False, "error": "Missing prompt"}), 400
    if not get_rapidapi_key():
        return jsonify({"success": False, "error": "RAPIDAPI_KEY not set"}), 400
    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "system_prompt": system_prompt,
        "temperature": data.get("temperature", 0.3),
        "top_k": data.get("top_k", 5),
        "top_p": 0.9,
        "max_tokens": 256,
        "web_access": data.get("web_access", False)
    }
    try:
        resp = requests.post(RAPIDAPI_URL, json=payload, headers=get_headers(), timeout=45)
    except requests.RequestException as re:
        return jsonify({"success": False, "error": str(re)}), 500
    try:
        j = resp.json()
    except ValueError:
        j = None
    text = None
    if isinstance(j, dict):
        if "result" in j and isinstance(j["result"], str):
            text = j["result"]
        elif "message" in j and isinstance(j["message"], str):
            text = j["message"]
        elif "choices" in j and isinstance(j["choices"], list) and j["choices"]:
            c = j["choices"][0]
            if isinstance(c, dict):
                if "message" in c and isinstance(c["message"], dict) and "content" in c["message"]:
                    text = c["message"]["content"]
                elif "text" in c and isinstance(c["text"], str):
                    text = c["text"]
    if not text:
        text = resp.text
    structured = None
    try:
        structured = json.loads(text)
    except Exception:
        structured = None
    verdict = None
    confidence = None
    image_quality = None
    text_quality = None
    barcode = None
    qr = None
    explanations = []
    summary = ""
    if isinstance(structured, dict):
        # 1. Trust the AI verdict if it provided one
        v_ai = normalize_label(structured.get("verdict"))
        
        # 2. Extract scores with sensible defaults
        confidence = clamp01(structured.get("confidence"), 0.8)
        image_quality = clamp01(structured.get("image_quality"), 0.5 if not "image" in prompt.lower() else 0.8)
        text_quality = clamp01(structured.get("text_quality"), 0.8)
        barcode = clamp01(structured.get("barcode"), 0.5)
        qr = clamp01(structured.get("qr"), 0.5)
        explanations = structured.get("explanations") or []
        summary = structured.get("summary") or ""
        
        # 3. Final verdict decision
        if v_ai:
            verdict = v_ai
        else:
            # Fallback to scoring only if verdict is missing from JSON
            risk_score = score_from_text(summary)
            comp = (1.0 - confidence) * 0.3 + (1.0 - image_quality) * 0.2 + (1.0 - text_quality) * 0.2
            blended = 0.5 * risk_score + 0.5 * comp
            verdict = map_score_to_verdict(blended)
    else:
        # Fallback for non-JSON response
        confidence = 0.7
        image_quality = 0.5
        text_quality = 0.7
        barcode = 0.5
        qr = 0.5
        summary = text
        verdict = map_score_to_verdict(score_from_text(text))

    return jsonify({
        "success": True,
        "ai_output": text,
        "structured": {
            "verdict": verdict,
            "confidence": confidence,
            "image_quality": image_quality,
            "text_quality": text_quality,
            "barcode": barcode,
            "qr": qr,
            "explanations": explanations,
            "summary": summary
        },
        "raw": j
    }), 200

def extract_product_info_from_results(api_results):
    """Extract product information from RapidAPI results"""
    try:
        # Parse the API results to extract product info
        extracted_info = {
            "sources": [],
            "titles": [],
            "descriptions": []
        }
        
        if isinstance(api_results, dict):
            # Extract results data if available
            if 'results' in api_results:
                for result in api_results['results'][:5]:  # Get top 5 results
                    if 'title' in result:
                        extracted_info['titles'].append(result['title'])
                    if 'description' in result:
                        extracted_info['descriptions'].append(result['description'])
                    if 'url' in result:
                        extracted_info['sources'].append(result['url'])
        
        return extracted_info
    except Exception as e:
        print(f"Error extracting product info: {e}")
        return {}

def generate_chat_message(product, brand, price, authenticity, analysis):
    """Generate chatbot response"""
    msg = f"I analyzed the product image. "
    
    if product and product.lower() != "unknown":
        msg += f"It appears to be a **{product}**. "
    else:
        msg += "I couldn't identify the product type. "
    
    if brand and brand.lower() != "not detected" and brand.lower() != "none":
        msg += f"Brand: **{brand}**. "
    
    if price and price.lower() != "not detected" and price.lower() != "none":
        msg += f"Price: **{price}**. "
    
    msg += f"\n\n**AI Analysis:**\n{analysis}"
    
    return msg


@app.route('/analyze-product', methods=['POST'])
def analyze_product():
    data = request.get_json()
    if not data:
        return jsonify({"success": False, "error": "No data provided"}), 400
    desc = data.get('product_text') or data.get('description') or ''
    price = data.get('price')
    image_data = data.get('image')
    image_type = data.get('type', 'base64')
    base64_string = None
    has_image = False
    if image_data:
        if image_type == 'url':
            try:
                r = requests.get(image_data, timeout=20)
                if r.status_code == 200:
                    base64_string = base64.b64encode(r.content).decode('utf-8')
                    has_image = True
            except Exception:
                base64_string = None
        else:
            if ',' in image_data:
                base64_string = image_data.split(',')[1]
            else:
                base64_string = image_data
            has_image = True
    if not get_rapidapi_key():
        return jsonify({"success": False, "error": "RAPIDAPI_KEY not set"}), 400
    qr_score = None
    barcode_score = None
    if has_image and base64_string:
        try:
            import base64 as _b64
            from io import BytesIO
            from PIL import Image
            try:
                from pyzbar.pyzbar import decode as zbar_decode
            except Exception:
                zbar_decode = None
            img_bytes = _b64.b64decode(base64_string)
            if zbar_decode:
                im = Image.open(BytesIO(img_bytes))
                codes = zbar_decode(im)
                has_qr = any(getattr(c, "type", "").upper() == "QRCODE" for c in codes)
                has_bar = any(getattr(c, "type", "").upper() != "QRCODE" for c in codes)
                qr_score = 1.0 if has_qr else 0.0
                barcode_score = 1.0 if has_bar else 0.0
            else:
                qr_score = None
                barcode_score = None
        except Exception:
            qr_score = None
            barcode_score = None
    prompt = (
        "Analyze the following product for authenticity and determine if it is ORIGINAL or COUNTERFEIT.\n"
        "Guidelines:\n"
        "- If price is unusually low for the brand (e.g., Rolex for $100), mark as HIGH risk.\n"
        "- If no image is provided, do NOT automatically assume HIGH risk; instead, mark as MEDIUM (Suspicious) and explain that visual verification is missing.\n"
        "- If the description and price are reasonable, mark as LOW risk even without an image.\n\n"
        f"Brand/Description: {desc}\n"
        f"Price (INR): {price if price is not None else 'N/A'}\n"
        f"Image uploaded: {'Yes' if has_image else 'No'}\n"
        f"Detected QR Code: {'Yes' if qr_score == 1.0 else 'No' if qr_score == 0.0 else 'N/A'}\n"
        f"Detected Barcode: {'Yes' if barcode_score == 1.0 else 'No' if barcode_score == 0.0 else 'N/A'}\n\n"
        "Return a JSON object."
    )
    payload = {
        "messages": [{"role": "user", "content": prompt}],
        "system_prompt": (
            "You are a balanced product authenticator. Analyze the data and return ONLY a JSON object with these keys:\n"
            "- verdict: 'GENUINE', 'LIKELY_GENUINE', 'SUSPICIOUS', or 'HIGH_RISK'\n"
            "- original: boolean\n"
            "- confidence: float (0..1)\n"
            "- image_quality: float (0..1, default 0.5 if no image)\n"
            "- text_quality: float (0..1)\n"
            "- barcode: float (0..1, default 0.5 if no image)\n"
            "- qr: float (0..1, default 0.5 if no image)\n"
            "- explanations: array of strings\n"
            "- summary: string\n"
            "Guidelines:\n"
            "- Use GENUINE only for extremely clear official sources.\n"
            "- Use LIKELY_GENUINE for reasonable price/brand even without image.\n"
            "- Use SUSPICIOUS for minor inconsistencies.\n"
            "- Use HIGH_RISK for clear counterfeits or extreme price mismatches."
        ),
        "temperature": 0.3,
        "top_k": 5,
        "top_p": 0.9,
        "max_tokens": 300,
        "web_access": false
    }
    try:
        resp = requests.post(RAPIDAPI_URL, json=payload, headers=get_headers(), timeout=45)
    except requests.RequestException as re:
        return jsonify({"success": False, "error": str(re)}), 500
    try:
        j = resp.json()
    except ValueError:
        j = None
    text = None
    if isinstance(j, dict):
        if "result" in j and isinstance(j["result"], str):
            text = j["result"]
        elif "message" in j and isinstance(j["message"], str):
            text = j["message"]
        elif "choices" in j and isinstance(j["choices"], list) and j["choices"]:
            c = j["choices"][0]
            if isinstance(c, dict):
                if "message" in c and isinstance(c["message"], dict) and "content" in c["message"]:
                    text = c["message"]["content"]
                elif "text" in c and isinstance(c["text"], str):
                    text = c["text"]
    if not text:
        text = resp.text
    try:
        structured = json.loads(text)
    except Exception:
        structured = None
    if isinstance(structured, dict):
        # 1. Use the verdict from AI if it exists and is valid
        v_ai = normalize_label(structured.get("verdict"))
        
        # 2. Extract AI provided scores
        confidence = clamp01(structured.get("confidence"), 0.6)
        image_quality = clamp01(structured.get("image_quality"), 0.5)
        text_quality = clamp01(structured.get("text_quality"), 0.6)
        
        # 3. Use actual detection results for barcode/qr if available, else use AI's guess
        barcode = clamp01(barcode_score if barcode_score is not None else structured.get("barcode"), 0.5)
        qr = clamp01(qr_score if qr_score is not None else structured.get("qr"), 0.5)
        
        explanations = structured.get("explanations") or []
        summary = structured.get("summary") or ""
        
        # 4. Final Verdict Logic: If AI says LOW but price is missing or image is missing, 
        # keep it at MEDIUM unless AI is very sure.
        if v_ai == "GENUINE" and not has_image:
            verdict = "LIKELY_GENUINE" # Visual verification is required for true 'GENUINE'
        else:
            verdict = v_ai or "SUSPICIOUS"
            
        original = bool(structured.get("original")) if isinstance(structured.get("original"), bool) else (verdict in ["GENUINE", "LIKELY_GENUINE"])
    else:
        # Fallback logic if AI returns text instead of JSON
        t = (text or "").lower()
        if "likely genuine" in t or "low risk" in t or "authentic" in t:
            verdict = "LIKELY_GENUINE" if has_image else "SUSPICIOUS"
        elif "high risk" in t or "counterfeit" in t or "fake" in t:
            verdict = "HIGH_RISK"
        else:
            verdict = "SUSPICIOUS"
        
        original = (verdict in ["GENUINE", "LIKELY_GENUINE"])
        confidence = 0.6
        image_quality = 0.5 if not has_image else 0.7
        text_quality = 0.6
        barcode = clamp01(barcode_score if barcode_score is not None else 0.5, 0.5)
        qr = clamp01(qr_score if qr_score is not None else 0.5, 0.5)
        explanations = ["AI returned unstructured text. Analyzed keywords."]
        summary = text

    return jsonify({
        "success": True,
        "structured": {
            "verdict": verdict,
            "original": original,
            "confidence": confidence,
            "image_quality": image_quality,
            "text_quality": text_quality,
            "barcode": barcode,
            "qr": qr,
            "explanations": explanations,
            "summary": summary
        },
        "ai_output": text
    }), 200

@app.route('/', methods=['GET'])
def index():
    """Serve the main HTML page"""
    try:
        return send_file('index.html')
    except:
        return '''
        <!DOCTYPE html>
        <html>
        <head><title>API Running</title></head>
        <body style="font-family: Arial; text-align: center; padding: 50px;">
            <h1>🚀 Fake Product Detection API</h1>
            <p>API is running. Upload an image to /analyze-product</p>
            <p><a href="/health">Check Health</a></p>
        </body>
        </html>
        '''

@app.route('/health', methods=['GET'])
def health_check():
    return jsonify({
        "status": "healthy",
        "message": "Fake Product Detection API running"
    })


if __name__ == '__main__':
    print("\n" + "="*60)
    print("🚀 Fake Product Detection Server (RapidAPI)")
    print("="*60)
    print("📌 Web UI:   http://127.0.0.1:5000/")
    print("📌 API:      http://127.0.0.1:5000/analyze-product")
    print("📌 Health:   http://127.0.0.1:5000/health")
    print("="*60)
    print(f"🔑 RapidAPI Host: {RAPIDAPI_HOST}")
    print("="*60)
    
    if not RAPIDAPI_KEY or RAPIDAPI_KEY.strip() == "":
        print("\n⚠️  RAPIDAPI_KEY not set - set environment variable RAPIDAPI_KEY=YOUR_KEY\n")
    else:
        print("\n✅ RapidAPI Key configured\n")
    
    app.run(host='0.0.0.0', port=5000, debug=True)
