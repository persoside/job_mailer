"""Interactive configuration setup for the job mailer application.

Run this script to set up or update your configuration.
"""
import os
import sys
from config import get_config, save_config, DEFAULT_CONFIG, set_current_user

def get_input(prompt: str, default: str = "", is_password: bool = False) -> str:
    """Get user input with a default value."""
    if default:
        prompt = f"{prompt} [{default}]: "
    else:
        prompt = f"{prompt}: "
    
    if is_password:
        import getpass
        value = getpass.getpass(prompt)
    else:
        value = input(prompt)
    
    return value.strip() or default

def main():
    print("=== Job Mailer Configuration ===\n")
    print("Please enter your configuration details. Press Enter to keep existing values.\n")
    
    # Set up the default user for configuration
    set_current_user("default_user")
    
    # Get current config
    config = get_config()
    
    # SMTP Settings
    print("\n--- Email Settings ---")
    smtp_host = get_input("SMTP Server", config.get("smtp_host", "smtp.gmail.com"))
    smtp_port = get_input("SMTP Port", config.get("smtp_port", "587"))
    smtp_user = get_input("Email Address", config.get("smtp_user", ""))
    smtp_pass = get_input("Email Password", config.get("smtp_pass", ""), is_password=True)
    from_name = get_input("Your Name", config.get("from_name", ""))
    
    # File Paths
    print("\n--- File Paths ---")
    cv_path = get_input("Path to your CV/Resume", config.get("cv_path", "cv.pdf"))
    letter_template = get_input("Path to letter template", config.get("letter_template", "letter_template.docx"))
    
    # API Keys
    print("\n--- API Keys ---")
    grok_api_key = get_input("Groq API Key", config.get("grok_api_key", ""), is_password=True)
    
    # Prepare config dictionary
    new_config = {
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "smtp_user": smtp_user,
        "smtp_pass": smtp_pass,
        "from_name": from_name,
        "cv_path": cv_path,
        "letter_template": letter_template,
        "grok_api_key": grok_api_key
    }
    
    # Save configuration
    if save_config(new_config):
        print("\n✅ Configuration saved successfully!")
        print("You can now run the job mailer application.")
    else:
        print("\n❌ Failed to save configuration. Please check the error message above.")
        sys.exit(1)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nConfiguration cancelled.")
        sys.exit(1)
