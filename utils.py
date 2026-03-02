import os
import csv
import re
import logging
from typing import List, Dict, Any, Optional
from email_validator import validate_email as ev_validate_email, EmailNotValidError
from openai import OpenAI
from groq import Groq
from config import get_setting, get_config, set_current_user, save_config

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("job_mailer")

def get_env(name: str, default: Optional[str] = None, required: bool = False) -> Optional[str]:
    """Get configuration value by name.
    
    This is a compatibility function that maps old environment variable names
    to the new configuration system.
    """
    # Map old environment variable names to new config keys
    name_mapping = {
        'SMTP_HOST': 'smtp_host',
        'SMTP_PORT': 'smtp_port',
        'SMTP_USER': 'smtp_user',
        'SMTP_PASS': 'smtp_pass',
        'FROM_NAME': 'from_name',
        'CV_PATH': 'cv_path',
        'LETTER_TEMPLATE': 'letter_template',
        'GROK_API_KEY': 'grok_api_key',
    }
    
    # Convert to lowercase and map to new key if needed
    key = name.lower()
    if name in name_mapping:
        key = name_mapping[name]
    
    value = get_setting(key, default)
    if required and (value is None or value == ""):
        raise RuntimeError(f"Missing required configuration: {name}")
    return value

def get_openai_client() -> OpenAI:
    key = get_env("OPENAI_API_KEY", required=True)
    return OpenAI(api_key=key)

def read_csv(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not os.path.exists(path):
        return rows
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append({k: (v or "").strip() for k, v in r.items()})
    return rows

def write_csv(path: str, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write("")
        return
    headers = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=headers)
        w.writeheader()
        w.writerows(rows)

def validate_email(addr: str) -> bool:
    if not addr:
        return False
    try:
        ev_validate_email(addr, allow_smtputf8=True)
        return True
    except EmailNotValidError:
        return False

def extract_emails(text: str) -> List[str]:
    if not text:
        return []
    pattern = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    found = re.findall(pattern, text)
    return sorted(set(found))

def safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "file"

def get_grok_client() -> Groq:
    """Initialize and return a Groq client."""
    api_key = os.getenv("GROK_API_KEY") or get_env("grok_api_key", "")
    if not api_key:
        raise ValueError("Groq API key is not configured. Please enter your Groq API key in the AI Configuration section.")
    return Groq(api_key=api_key)

def generate_with_grok(prompt: str, model: str = "mixtral-8x7b-32768") -> str:
    """Generate text using Grok API with the given prompt."""
    try:
        client = get_grok_client()
        chat_completion = client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model=model,
            temperature=0.7,
            max_tokens=1024
        )
        return chat_completion.choices[0].message.content.strip()
    except Exception as e:
        logger.error(f"Error generating with Grok: {e}")
        raise

def generate_personalized_email(company: str, job_posting: str, hr_name: str = "", instructions: str = "") -> Dict[str, str]:
    """Generate a personalized email using Grok."""
    try:
        prompt = f"""You are a professional job seeker. Write a personalized job application email with the following details:
        
Company: {company}
Job Posting: {job_posting[:1000]}

Instructions: {instructions or 'Write a professional and concise email.'}

Format your response as:
SUBJECT: [generated subject]

[generated email body]"""
        
        response = generate_with_grok(prompt)
        
        # Parse the response
        subject = f"Candidature - {company}"
        body_lines = []
        
        lines = response.split('\n')
        for line in lines:
            if line.upper().startswith("SUBJECT:"):
                subject = line.split(':', 1)[1].strip()
            elif line.strip() and not line.startswith("["):
                body_lines.append(line.strip())
        
        return {
            "subject": subject,
            "body": '\n'.join(body_lines).strip()
        }
        
    except Exception as e:
        logger.error(f"Error generating email: {e}")
        return {
            "subject": f"Candidature - {company}",
            "body": f"Bonjour{', ' + hr_name if hr_name else ''},\n\n[Votre message personnalisé ici]\n\nCordialement,\n[Votre nom]"
        }

def company_from_email(addr: str) -> str:
    try:
        local, domain = addr.split("@", 1)
        parts = domain.lower().split('.')
        sld = parts[-2] if len(parts) >= 2 else parts[0]
        if sld in {"gmail", "yahoo", "hotmail", "outlook", "live", "icloud", "proton", "pm", "aol"}:
            return ""
        return sld
    except Exception:
        return ""
