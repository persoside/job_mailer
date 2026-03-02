import os
import argparse
import smtplib
import logging
from email.message import EmailMessage
from typing import List, Dict, Any, Optional
from utils import get_env, logger, read_csv, write_csv, validate_email, generate_personalized_email


def read_file_data(filepath: str) -> Optional[bytes]:
    """Read file data as bytes."""
    try:
        with open(filepath, 'rb') as f:
            return f.read()
    except Exception as e:
        logger.error(f"Error reading file {filepath}: {e}")
        return None

def send_email(
    smtp_host: str, 
    smtp_port: int, 
    smtp_user: str, 
    smtp_pass: str, 
    from_name: str, 
    to_addr: str, 
    subject: str, 
    body: str, 
    attachments: List[str]
) -> bool:
    """Send an email with attachments.
    
    Args:
        smtp_host: SMTP server host
        smtp_port: SMTP server port
        smtp_user: SMTP username
        smtp_pass: SMTP password
        from_name: Sender name
        to_addr: Recipient email address
        subject: Email subject
        body: Email body
        attachments: List of file paths to attach
        
    Returns:
        bool: True if email was sent successfully, False otherwise
    """
    try:
        msg = EmailMessage()
        msg["From"] = f"{from_name} <{smtp_user}>"
        msg["To"] = to_addr
        msg["Subject"] = subject
        msg.set_content(body)
        
        # Add attachments
        for filepath in attachments:
            if not os.path.exists(filepath):
                logger.warning(f"Attachment not found: {filepath}")
                continue
                
            # Determine content type
            filename = os.path.basename(filepath)
            if filename.lower().endswith('.pdf'):
                maintype, subtype = "application", "pdf"
            elif filename.lower().endswith(('.png', '.jpg', '.jpeg', '.gif')):
                maintype, subtype = "image", filename.split('.')[-1].lower()
            elif filename.lower().endswith(('.doc', '.docx')):
                maintype, subtype = "application", "vnd.openxmlformats-officedocument.wordprocessingml.document"
            else:
                maintype, subtype = "application", "octet-stream"
            
            # Read and attach file
            data = read_file_data(filepath)
            if data:
                msg.add_attachment(
                    data,
                    maintype=maintype,
                    subtype=subtype,
                    filename=filename
                )
        
        # Send the email
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
            
        logger.info(f"Email sent successfully to {to_addr}")
        return True
        
    except smtplib.SMTPException as e:
        logger.error(f"SMTP error sending to {to_addr}: {e}")
    except Exception as e:
        logger.error(f"Error sending email to {to_addr}: {e}")
    
    return False


def generate_for_post(job_post_text: str, output_dir: str, base_name: str) -> str:
    """Generate a cover letter for a job posting.
    
    Args:
        job_post_text: The job posting text
        output_dir: Directory to save the generated letter
        base_name: Base name for the output file
        
    Returns:
        str: Path to the generated letter
    """
    # Create output directory if it doesn't exist
    os.makedirs(output_dir, exist_ok=True)
    
    # Generate a filename-safe version of the base name
    safe_name = "".join(c if c.isalnum() else "_" for c in base_name).strip("_")
    output_path = os.path.join(output_dir, f"{safe_name}.txt")
    
    # Simple letter generation - in a real app, you might want to use a template
    try:
        # Extract key information from job post
        lines = [line.strip() for line in job_post_text.split("\n") if line.strip()]
        job_title = lines[0] if lines else "the position"
        
        # Generate letter content
        letter_content = f"""Candidature pour le poste de {job_title}

Madame, Monsieur,

Je me permets de vous adresser ma candidature pour le poste de {job_title}.

[Votre motivation ici]

Je reste à votre disposition pour un entretien.

Cordialement,
[Votre nom]"""
        
        # Save to file
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(letter_content)
            
        logger.info(f"Generated cover letter at: {output_path}")
        return output_path
        
    except Exception as e:
        logger.error(f"Error generating cover letter: {e}")
        # Return a default path even if generation fails
        return output_path

def main() -> None:
    # Set up argument parser
    p = argparse.ArgumentParser(description="Send tailored application emails with attachments.")
    p.add_argument("--contacts", required=True, help="CSV file containing contact information")
    p.add_argument("--out_sent", default="sent_log.csv", help="Output file for sent emails log")
    p.add_argument("--dry", action="store_true", help="Dry run - don't actually send emails")
    p.add_argument("--letters_out", default="out_letters", help="Directory to save generated cover letters")
    p.add_argument("--jobfile_default", default="", help="Path to a job post text used when a row lacks job_post_text")
    p.add_argument("--company_default", default="", help="Default company name when missing in rows")
    p.add_argument("--debug", action="store_true", help="Enable debug logging")
    
    # Parse arguments
    args = p.parse_args()
    
    # Configure logging
    log_level = logging.DEBUG if args.debug else logging.INFO
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler('job_mailer.log')
        ]
    )
    
    logger = logging.getLogger(__name__)
    
    # Load configuration from environment
    try:
        smtp_host = get_env("SMTP_HOST", required=True)
        smtp_port = int(get_env("SMTP_PORT", "587"))
        smtp_user = get_env("SMTP_USER", required=True)
        smtp_pass = get_env("SMTP_PASS", required=True)
        from_name = get_env("FROM_NAME", "Candidate")
        cv_path = get_env("CV_PATH", required=True)
        
        # Ensure CV exists
        if not os.path.exists(cv_path):
            raise FileNotFoundError(f"CV not found at: {cv_path}")
            
    except Exception as e:
        logger.error(f"Configuration error: {e}")
        return
    
    # Read contacts
    try:
        rows = read_csv(args.contacts)
        if not rows:
            logger.error(f"No contacts found in {args.contacts}")
            return
    except Exception as e:
        logger.error(f"Error reading contacts file: {e}")
        return
    
    # Load default job text if provided
    default_job_text = ""
    if args.jobfile_default:
        try:
            with open(args.jobfile_default, encoding="utf-8") as f:
                default_job_text = f.read().strip()
            logger.info(f"Loaded default job text from {args.jobfile_default}")
        except Exception as e:
            logger.error(f"Failed to read --jobfile_default: {e}")
    
    sent_log: List[Dict[str, Any]] = []
    
    # Process each contact
    for idx, row in enumerate(rows, 1):
        try:
            email = (row.get("email") or "").strip()
            if not validate_email(email):
                logger.warning(f"Skipping invalid email in row {idx}: {email}")
                continue
                
            company = (row.get("company") or "").strip() or args.company_default or "Entreprise"
            job_post_text = (row.get("job_post_text") or "").strip() or default_job_text
            letter_path = (row.get("letter_path") or "").strip()
            
            # Generate cover letter if needed
            if not letter_path and job_post_text:
                os.makedirs(args.letters_out, exist_ok=True)
                letter_filename = f"lettre_{company}_{idx}"
                letter_path = generate_for_post(job_post_text, args.letters_out, letter_filename)
            
            if not letter_path:
                logger.warning(f"No letter_path or job_post_text for {email}")
                continue
                
            # Ensure letter exists
            if not os.path.exists(letter_path):
                logger.warning(f"Letter not found at {letter_path} for {email}")
                continue
            
            # Extract HR name from email if available (first part before @)
            hr_name = ""
            if "@" in email:
                hr_name = email.split("@")[0].split(".")
                hr_name = " ".join([n.capitalize() for n in hr_name])
            
            # Generate email content
            logger.info(f"Generating email for {email} at {company}")
            sb = gen_subject_body(job_post_text, company, hr_name)
            
            # Prepare attachments
            attachments = [cv_path, letter_path]
            
            # Log or send email
            if args.dry:
                logger.info(f"DRY RUN -> To: {email} | Subject: {sb['subject']} | Attachments: {attachments}")
                status = "dry_run"
            else:
                logger.info(f"Sending email to {email}...")
                success = send_email(
                    smtp_host=smtp_host,
                    smtp_port=smtp_port,
                    smtp_user=smtp_user,
                    smtp_pass=smtp_pass,
                    from_name=from_name,
                    to_addr=email,
                    subject=sb["subject"],
                    body=sb["body"],
                    attachments=attachments
                )
                status = "sent" if success else "failed"
                
            # Log the result
            log_entry = {
                "email": email,
                "company": company,
                "subject": sb["subject"],
                "status": status,
                "letter_path": letter_path,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
            }
            sent_log.append(log_entry)
            
            # Small delay between emails to avoid rate limiting
            if not args.dry and idx < len(rows):
                time.sleep(2)
                
        except Exception as e:
            logger.error(f"Error processing row {idx}: {e}", exc_info=args.debug)
            sent_log.append({
                "email": email if 'email' in locals() else "unknown",
                "company": company if 'company' in locals() else "unknown",
                "status": f"error: {str(e)}",
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
            })
    
    # Save sent log
    if sent_log:
        try:
            write_csv(args.out_sent, sent_log)
            logger.info(f"Sent log saved to: {args.out_sent}")
        except Exception as e:
            logger.error(f"Error saving sent log: {e}")
    else:
        logger.warning("No emails were processed")


if __name__ == "__main__":
    main()
