import os
import io
import time
import tempfile
import streamlit as st
import pandas as pd
import requests
from bs4 import BeautifulSoup
from typing import List, Dict, Tuple, Optional
from pypdf import PdfReader
from docx import Document
from utils import (
    extract_emails, 
    safe_filename, 
    get_env, 
    logger, 
    validate_email, 
    generate_personalized_email
)
from config import get_config, save_config
from send_mail import send_email

# --- Helpers ---
FIELDS = {
    "Data/AI": [
        "data", "ai", "machine learning", "ml", "deep learning", "python", "pandas",
        "data science", "nlp", "llm", "apprentissage automatique", "intelligence artificielle"
    ],
    "Cybersecurity": [
        "security", "cyber", "cybersecurity", "pentest", "siem", "soc", "owasp",
        "sécurité", "infosec", "threat", "vulnerability", "forensics"
    ],
    "Dev": [
        "developer", "dev", "frontend", "backend", "fullstack", "java", "javascript",
        "typescript", "react", "node", "spring", "api", "microservices", "golang", "rust"
    ],
}


def text_from_pdf(file_like: io.BytesIO) -> str:
    text = []
    reader = PdfReader(file_like)
    for page in reader.pages:
        text.append(page.extract_text() or "")
    return "\n".join(text)


def text_from_docx(file_like: io.BytesIO) -> str:
    with tempfile.NamedTemporaryFile(suffix=".docx", delete=False) as tmp:
        tmp.write(file_like.read())
        tmp_path = tmp.name
    try:
        d = Document(tmp_path)
        return "\n".join(p.text for p in d.paragraphs)
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass


def text_from_csv(file_like: io.BytesIO) -> str:
    df = pd.read_csv(file_like)
    return df.to_string(index=False)

def text_from_xlsx(file_like: io.BytesIO) -> str:
    df = pd.read_excel(file_like, engine="openpyxl")
    return df.to_string(index=False)


def find_emails_with_context(text: str, context_window: int = 80) -> List[Tuple[str, str]]:
    results: List[Tuple[str, str]] = []
    if not text:
        return results
    emails = extract_emails(text)
    for e in emails:
        idx = text.lower().find(e.lower())
        if idx >= 0:
            start = max(0, idx - context_window)
            end = min(len(text), idx + len(e) + context_window)
            snippet = text[start:end].replace("\n", " ")
        else:
            snippet = ""
        results.append((e, snippet))
    return results

def company_from_email(addr: str) -> str:
    try:
        local, domain = addr.split("@", 1)
        parts = domain.lower().split('.')
        if len(parts) >= 2:
            sld = parts[-2]  # second-level domain
        else:
            sld = parts[0]
        # Common freemail domains -> no company
        if sld in {"gmail", "yahoo", "hotmail", "outlook", "live", "icloud", "proton", "pm", "aol"}:
            return ""
        return sld
    except Exception:
        return ""

def filter_by_field(rows: List[Dict[str, str]], field: str, extra_keywords: List[str]) -> List[Dict[str, str]]:
    if not field and not extra_keywords:
        return rows
    
    filtered = []
    keywords = []
    if field:
        keywords.extend(FIELDS.get(field, []))
    if extra_keywords:
        keywords.extend(extra_keywords)
    
    for row in rows:
        text = " ".join(str(v).lower() for v in row.values() if v)
        if any(kw in text for kw in keywords):
            filtered.append(row)
    
    return filtered


st.set_page_config(page_title="Job Mailer", layout="wide")

# Initialize session state
if 'email_subject' not in st.session_state:
    st.session_state.email_subject = ""
if 'email_body' not in st.session_state:
    st.session_state.email_body = ""
if 'selected_company' not in st.session_state:
    st.session_state.selected_company = "the company"
if 'hr_name' not in st.session_state:
    st.session_state.hr_name = ""

# Sidebar for configuration
with st.sidebar:
    st.title("Configuration")
    
    # SMTP Configuration
    st.header("SMTP Settings")
    smtp_host = st.text_input("SMTP Server", value=get_env("SMTP_HOST", "smtp.gmail.com"))
    smtp_port = st.number_input("SMTP Port", value=int(get_env("SMTP_PORT", 587)))
    smtp_user = st.text_input("Email", value=get_env("SMTP_USER", ""))
    smtp_pass = st.text_input("Password", type="password", value=get_env("SMTP_PASS", ""))
    from_name = st.text_input("Your Name", value=get_env("FROM_NAME", ""))

    # File Uploads
    st.header("Attachments")
    cv_upload = st.file_uploader("Upload CV (PDF/DOCX)", type=["pdf", "docx"])
    template_upload = st.file_uploader("Upload Cover Letter (PDF/DOCX)", type=["pdf", "docx"])
    
    # AI Configuration
    st.header("AI Configuration")
    
    # Get API key from environment or config
    current_key = os.getenv("GROQ_API_KEY") or get_env("grok_api_key", "")
    
    grok_api_key = st.text_input(
        "Groq API Key", 
        type="password", 
        value=current_key,
        help="Get your API key from [Groq Console](https://console.groq.com/)",
        key="grok_api_key_input"
    )
    
    if grok_api_key and grok_api_key != current_key:
        # Update the environment variable for the current session
        os.environ["GROQ_API_KEY"] = grok_api_key
        
        # Simple config update without database dependency
        try:
            config = get_config()
            config["grok_api_key"] = grok_api_key
            save_config(config)
        except Exception as e:
            logger.warning(f"Could not save API key to config: {str(e)}")
            
    # Set the API key for the current session
    groq_api_key = grok_api_key or current_key
        
    ai_instructions = st.text_area(
        "AI Instructions",
        value=get_env("AI_INSTRUCTIONS", "Write a professional and concise email in French. Keep it to 2-3 short paragraphs max."),
        help="Customize how the AI should generate emails",
        key="ai_instructions_input"
    )

# Main content
st.title("Job Application Mailer")

# Job description input
job_post_text = st.text_area(
    "Job description (for AI context, optional)", 
    height=200,
    help="Paste the job description here to help AI generate more relevant emails",
    key="job_description"
)

# Email subject and body with AI generation
col1, col2 = st.columns([4, 1])
with col1:
    email_subject = st.text_input("Email Subject", value=st.session_state.email_subject, key="email_subject_input")
with col2:
    st.write("")
    st.write("")
    generate_btn = st.button("🔧 AI Generate", key="ai_generate_btn")

email_body = st.text_area(
    "Email Body", 
    value=st.session_state.email_body,
    height=200,
    placeholder="Leave empty to generate with AI",
    key="email_body_input"
)

# AI generation logic
if generate_btn or (grok_api_key and (not email_subject.strip() or not email_body.strip())):
    if grok_api_key:
        try:
            company = st.session_state.selected_company
            hr_name = st.session_state.hr_name
            job_desc = job_post_text or ""
            
            with st.spinner('Generating email with AI...'):
                result = generate_personalized_email(
                    company=company,
                    job_posting=job_desc,
                    hr_name=hr_name,
                    instructions=ai_instructions
                )
                
                # Update subject and body if they're empty
                if not email_subject.strip():
                    email_subject = result.get('subject', f"Candidature - {company}")
                    st.session_state.email_subject = email_subject
                
                if not email_body.strip():
                    email_body = result.get('body', '')
                    st.session_state.email_body = email_body
                
                # Rerun to update the UI
                st.rerun()
                    
        except Exception as e:
            st.error(f"Error generating email: {str(e)}")
            logger.exception("Error in AI email generation")
    else:
        st.warning("Please enter your Groq API key to use AI features")

# Extraction sources
st.header("Extraction sources")
uploaded_files = st.file_uploader("Upload files (PDF, DOCX, CSV, XLSX)", type=["pdf", "docx", "csv", "xlsx"], accept_multiple_files=True)
url_input = st.text_area("Paste URLs (one per line)", height=100)

# Field & Filtering
st.header("Field & Filtering")
use_filters = st.checkbox("Use filters", value=True)
if use_filters:
    field = st.radio("Choose field", ["Data/AI", "Cybersecurity", "Dev"], index=0)
    custom_kw = st.text_input("Extra keywords (comma-separated)", value="")
else:
    field = None
    custom_kw = None

# Extract emails button - only one instance
extract_btn = st.button("1) Extract emails", key="extract_emails_btn_unique")

if extract_btn:
    all_rows: List[Dict[str, str]] = []

    # Process uploaded files
    for f in uploaded_files or []:
        try:
            if f.type == "application/pdf":
                text = text_from_pdf(f)
            elif f.type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
                text = text_from_docx(f)
            elif f.type == "text/csv":
                text = text_from_csv(f)
            elif f.type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
                text = text_from_xlsx(f)
            else:
                st.warning(f"Unsupported file type: {f.type}")
                continue
            
            # Extract emails from text
            for email, context in find_emails_with_context(text):
                company = company_from_email(email) or "Unknown Company"
                all_rows.append({
                    "email": email,
                    "company": company,
                    "context": context,
                    "status": "pending"
                })
        except Exception as e:
            st.error(f"Error processing {f.name}: {e}")
            logger.exception(f"Error processing file {f.name}")
    
    # Process URLs
    if url_input:
        urls = [u.strip() for u in url_input.split("\n") if u.strip()]
        for url in urls:
            try:
                response = requests.get(url, timeout=10)
                soup = BeautifulSoup(response.text, 'html.parser')
                text = soup.get_text()
                
                # Extract emails from webpage
                for email, context in find_emails_with_context(text):
                    company = company_from_email(email) or url.split("//")[-1].split("/")[0]
                    all_rows.append({
                        "email": email,
                        "company": company,
                        "context": context,
                        "source": url,
                        "status": "pending"
                    })
            except Exception as e:
                st.error(f"Error processing URL {url}: {e}")
                logger.exception(f"Error processing URL {url}")
    
    # Filter rows by field and keywords if enabled
    if all_rows:
        if use_filters and (field or custom_kw):
            extra_keywords = [k.strip().lower() for k in custom_kw.split(",") if k.strip()]
            filtered_rows = filter_by_field(all_rows, field, extra_keywords)
        else:
            filtered_rows = all_rows  # No filtering
        
        # Display results
        if filtered_rows:
            st.success(f"Found {len(filtered_rows)} relevant email(s)")
            
            # Create a DataFrame for display
            df = pd.DataFrame(filtered_rows)
            
            # Add checkboxes for selection
            df['Select'] = True
            
            # Display the table with checkboxes
            st.data_editor(
                df[['Select', 'email', 'company', 'context']],
                column_config={
                    "Select": st.column_config.CheckboxColumn(
                        "Select",
                        help="Select emails to send",
                        default=True,
                    )
                },
                hide_index=True,
                use_container_width=True,
                height=min(400, len(filtered_rows) * 35 + 40)
            )
            
            # Store selected rows in session state
            st.session_state['selected_emails'] = [
                row for row, selected in zip(filtered_rows, df['Select']) 
                if selected
            ]
            
            # Add send button if we have selected emails
            if st.button("2) Send Emails"):
                if not email_subject or not email_body:
                    st.error("Please generate or enter email subject and body")
                elif not cv_upload and not template_upload:
                    st.error("Please upload your CV and/or cover letter")
                else:
                    # Prepare attachments
                    attachments = []
                    if cv_upload:
                        attachments.append({
                            "filename": cv_upload.name,
                            "data": cv_upload.getvalue(),
                            "mimetype": cv_upload.type
                        })
                    if template_upload:
                        attachments.append({
                            "filename": template_upload.name,
                            "data": template_upload.getvalue(),
                            "mimetype": template_upload.type
                        })
                    
                    # Send emails
                    success_count = 0
                    for row in st.session_state.get('selected_emails', []):
                        try:
                            if not dry_run:
                                # Update the email body with company and HR name
                                personalized_body = email_body.replace(
                                    "[Company]", row.get('company', 'the company')
                                ).replace(
                                    "[HR Name]", row.get('hr_name', '')
                                )
                                
                                # Send the email
                                send_email(
                                    smtp_host=smtp_host,
                                    smtp_port=smtp_port,
                                    smtp_user=smtp_user,
                                    smtp_pass=smtp_pass,
                                    from_name=from_name,
                                    to_addr=row['email'],
                                    subject=email_subject,
                                    body=personalized_body,
                                    attachments=attachments
                                )
                                
                                # Update status
                                row['status'] = "sent"
                                success_count += 1
                                
                                # Small delay to avoid rate limiting
                                time.sleep(1)
                                
                            else:
                                # In dry run mode, just update the status
                                row['status'] = "would send"
                                success_count += 1
                                
                        except Exception as e:
                            row['status'] = f"error: {str(e)}"
                            logger.error(f"Error sending to {row.get('email')}: {e}")
                    
                    # Show results
                    if dry_run:
                        st.success(f"Would have sent {success_count} email(s) in non-dry-run mode")
                    else:
                        st.success(f"Successfully sent {success_count} email(s)")
                    
                    # Update the display
                    st.rerun()
        else:
            st.warning("No matching emails found. Try adjusting your filters.")
    else:
        st.warning("No emails found in the provided sources.")

# Display email preview
if 'email_body' in st.session_state and st.session_state['email_body']:
    with st.expander("Email Preview", expanded=True):
        st.subheader("Subject:")
        st.write(email_subject)
        st.subheader("Body:")
        st.markdown(st.session_state['email_body'].replace('\n', '  \n'))
        
        # Show a sample with placeholders replaced
        sample_company = st.session_state.get('selected_company', 'Example Company')
        sample_hr = st.session_state.get('hr_name', 'Hiring Manager')
        
        sample_body = st.session_state['email_body'].replace(
            '[Company]', sample_company
        ).replace(
            '[HR Name]', sample_hr
        )
        
        st.subheader("Sample with placeholders:")
        st.markdown(sample_body.replace('\n', '  \n'))

    dry_run = st.checkbox("Dry run (do not send emails)", value=True, key="dry_run_checkbox")

    # Uploaded files
    for f in uploaded_files or []:
        try:
            if f.type == "application/pdf":
                text = text_from_pdf(f)
            elif f.type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
                text = text_from_docx(f)
            elif f.type == "text/csv":
                text = text_from_csv(f)
            elif f.type == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet":
                text = text_from_xlsx(f)
            else:
                continue
            for email, ctx in find_emails_with_context(text):
                all_rows.append({"email": email, "source": f.name, "context": ctx})
        except Exception as ex:
            st.warning(f"Failed reading {f.name}: {ex}")

    # URLs
    for u in (url_input or "").splitlines():
        u = u.strip()
        if not u:
            continue
        text = text_from_url(u)
        for email, ctx in find_emails_with_context(text):
            all_rows.append({"email": email, "source": u, "context": ctx})

    df = pd.DataFrame(all_rows).drop_duplicates(subset=["email"]).reset_index(drop=True)
    st.session_state["emails_df"] = df
    st.success(f"Extracted {len(df)} unique emails")

# Show and filter
emails_df: pd.DataFrame = st.session_state.get("emails_df")
if emails_df is not None:
    st.subheader("Extracted emails (raw)")
    st.dataframe(emails_df, width='stretch', height=250)

    extra_keywords = [k.strip() for k in (custom_kw or "").split(",") if k.strip()]
    filtered_rows = filter_by_field(emails_df.to_dict(orient="records"), field, extra_keywords)
    filt_df = pd.DataFrame(filtered_rows).drop_duplicates(subset=["email"]).reset_index(drop=True)

    st.subheader(f"Filtered by field: {field}")
    st.dataframe(filt_df, width='stretch', height=250)

    st.write(f"Total filtered emails: {len(filt_df)}")

    # Store selected company and HR name for AI generation
    if len(filt_df) > 0:
        st.session_state['selected_company'] = filt_df.iloc[0].get('company', '')
        st.session_state['hr_name'] = filt_df.iloc[0].get('hr_name', '')
    
    # 2) Send emails section
    st.markdown("---")
    st.header("2) Send emails to filtered list")
    
    # Show preview of the email
    with st.expander("📧 Email Preview"):
        st.subheader(email_subject or "[No Subject]")
        st.markdown("---")
        st.markdown(email_body or "*Email body will be generated by AI*")
    
    send_btn = st.button("Send emails now")

    if send_btn:
        # Validations
        if len(filt_df) == 0:
            st.error("No emails to send.")
            st.stop()
        if not cv_upload or not template_upload:
            st.error("Please upload your CV (PDF) and lettre template (PDF).")
            st.stop()
        if not smtp_host or not smtp_port or not smtp_user or not smtp_pass:
            st.error("Please fill SMTP credentials.")
            st.stop()
        if not email_subject.strip():
            st.error("Please provide an email subject.")
            st.stop()
        if not email_body.strip():
            st.error("Please provide an email body.")
            st.stop()

        # Prepare attachments as data dicts
        attachments = [
            {"data": cv_upload.read(), "filename": cv_upload.name},
            {"data": template_upload.read(), "filename": "lettre_de_motivation.pdf"}
        ]

        sent = 0
        errors = 0
        progress = st.progress(0)
        status_area = st.empty()

        for i, row in filt_df.iterrows():
            email = row["email"].strip()
            if not validate_email(email):
                logger.warning(f"Skipping invalid email: {email}")
                st.warning(f"Skipping invalid email: {email}")
                errors += 1
                continue
            try:
                # Use user-provided subject and body
                subject = email_subject.strip()
                body = email_body.strip()
                if job_post_text.strip():
                    body += f"\n\nJob Description:\n{job_post_text.strip()}"
                if dry_run:
                    logger.info(f"DRY RUN -> To: {email} | Subject: {subject} | Attachments: {attachments}")
                    st.write(f"DRY RUN: Would send to {email} with subject '{subject}' and attachments {attachments}")
                else:
                    logger.info(f"Sending email to {email} with subject '{subject}'")
                    try:
                        send_email(smtp_host, int(smtp_port), smtp_user, smtp_pass, from_name, email, subject, body, attachments)
                        logger.info(f"Email sent successfully to {email}")
                        st.success(f"Sent to {email}")
                        sent += 1
                    except Exception as ex:
                        logger.error(f"Error sending to {email}: {ex}")
                        st.error(f"Error sending to {email}: {ex}")
                        errors += 1
                status_area.info(f"Processed {i+1}/{len(filt_df)} emails")
            except Exception as ex:
                logger.error(f"Error processing {email}: {ex}")
                st.error(f"Error processing {email}: {ex}")
                errors += 1
            finally:
                progress.progress(int(((i + 1) / max(1, len(filt_df))) * 100))
                time.sleep(0.1)

        if dry_run:
            st.success(f"DRY RUN complete. Would have processed {len(filt_df)} emails. Errors: {errors}")
        else:
            st.success(f"Done. Sent: {sent}. Errors: {errors}")

st.markdown("---")
st.caption("Use responsibly. Ensure consent and compliance with applicable laws.")
