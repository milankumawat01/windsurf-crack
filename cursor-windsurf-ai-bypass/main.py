# main.py

import sys
import os
import yaml
import json
import argparse
import logging
import platform
from pathlib import Path

# Selenium imports
from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.firefox.service import Service as FirefoxService

# Local modules
from machine_reset import reset_machine_identifiers
from version_bypass import reset_current_version
from windsurf_registration import register_windsurf_account

# Only Temp-Mail-Plus, no mail.tm API
from email_automation import get_temp_email, wait_for_confirmation_email, confirm_email_link

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def load_config(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        logging.error(f"Config file not found: {path}")
        sys.exit(1)

    if p.suffix in (".yaml", ".yml"):
        with p.open("r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    elif p.suffix == ".json":
        with p.open("r", encoding="utf-8") as f:
            return json.load(f)
    else:
        logging.error("Unsupported config format; use .yaml, .yml, or .json")
        sys.exit(1)


def get_webdriver(browser: str, driver_path: str | None, headless: bool):
    """
    Instantiate a “stealthy” Selenium WebDriver for Chrome or Firefox.
    """
    try:
        if browser.lower() == "chrome":
            from selenium.webdriver.chrome.options import Options

            opts = Options()
            if headless:
                opts.add_argument("--headless=new")
            opts.add_argument("--no-sandbox")
            opts.add_argument("--disable-dev-shm-usage")
            opts.add_argument("--disable-blink-features=AutomationControlled")
            opts.add_experimental_option("excludeSwitches", ["enable-automation"])
            opts.add_experimental_option("useAutomationExtension", False)

            service = ChromeService(driver_path) if driver_path else ChromeService()
            driver = webdriver.Chrome(service=service, options=opts)

            driver.execute_cdp_cmd(
                "Page.addScriptToEvaluateOnNewDocument",
                {
                    "source": """
                        Object.defineProperty(navigator, 'webdriver', {
                            get: () => undefined
                        });
                    """
                }
            )
            return driver

        elif browser.lower() == "firefox":
            from selenium.webdriver.firefox.options import Options

            opts = Options()
            opts.headless = headless
            opts.set_preference("dom.webdriver.enabled", False)
            opts.set_preference("useAutomationExtension", False)

            service = FirefoxService(driver_path) if driver_path else FirefoxService()
            driver = webdriver.Firefox(service=service, options=opts)

            driver.execute_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )
            return driver

        else:
            logging.error("Unsupported browser specified. Use 'chrome' or 'firefox'.")
            sys.exit(1)

    except Exception as e:
        logging.error(f"Failed to start WebDriver ({browser}): {e}")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Windsurf Automation (Reset + Bypass + Register)")
    parser.add_argument(
        "--config", "-c", default="config.yaml",
        help="Path to config file (YAML or JSON)."
    )
    parser.add_argument(
        "--reset", action="store_true",
        help="Only reset Windsurf machine IDs/storage/DB (no registration)."
    )
    parser.add_argument(
        "--bypass-version", action="store_true",
        help="Only bypass Windsurf version (no machine reset / registration)."
    )
    parser.add_argument(
        "--register", action="store_true",
        help="Only register a new Windsurf account via temp-mail-plus & confirm it."
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Run everything: reset, bypass-version, register & confirm."
    )
    args = parser.parse_args()

    config = load_config(args.config)

    # Expand any tilde‐prefixed paths
    for key in ("windsurf_path", "cursor_path", "storage_json_path", "sqlite_db_path", "machine_id_path"):
        if config.get(key):
            config[key] = Path(os.path.expanduser(config[key]))

    do_reset = args.reset or args.all
    do_bypass = args.bypass_version or args.all
    do_register = args.register or args.all

    if not (do_reset or do_bypass or do_register):
        logging.error("No action specified. Use --reset, --bypass-version, --register, or --all.")
        sys.exit(1)

    # ──────────── 1) RESET MACHINE IDs & STORAGE/DB ───────────────────────────────
    if do_reset:
        reset_machine_identifiers(config)

    # ──────────── 2) BYPASS VERSION ────────────────────────────────────────────────
    if do_bypass:
        cp = config.get("windsurf_path") or config.get("cursor_path")  # Support both for backward compatibility
        
        # If path is provided, handle both executable and directory paths
        if cp:
            cp = Path(cp)
            # If it's an executable path, get the parent directory
            if cp.is_file() or cp.suffix in (".exe", ".app"):
                if cp.suffix == ".exe":
                    cp = cp.parent
                elif cp.suffix == ".app":
                    cp = cp / "Contents" / "Resources" / "app"
        
        # Auto-detect if not provided
        if not cp or not cp.exists():
            os_type = platform.system()
            if os_type == "Windows":
                # Try multiple common Windows locations
                possible_paths = [
                    Path(os.getenv("ProgramFiles", "C:\\Program Files")) / "Windsurf",
                    Path(os.getenv("ProgramFiles(x86)", "C:\\Program Files (x86)")) / "Windsurf",
                    Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Windsurf",
                    Path(os.getenv("APPDATA", "")) / "Windsurf",
                ]
                for pp in possible_paths:
                    if pp and pp.exists():
                        cp = pp
                        break
                # If still not found, try to find Windsurf.exe and get its directory
                if not cp or not cp.exists():
                    import subprocess
                    try:
                        result = subprocess.run(
                            ["where.exe", "Windsurf.exe"],
                            capture_output=True,
                            text=True,
                            timeout=5
                        )
                        if result.returncode == 0 and result.stdout.strip():
                            exe_path = Path(result.stdout.strip().split('\n')[0])
                            cp = exe_path.parent
                    except:
                        pass
            elif os_type == "Darwin":
                cp = Path("/Applications/Windsurf.app/Contents/Resources/app")
            elif os_type == "Linux":
                possible = Path("/opt/Windsurf/squashfs-root/usr/share/windsurf/resources/app")
                cp = possible if possible.exists() else None
            else:
                cp = None

        if not cp or not cp.exists():
            logging.warning("Cannot bypass version; windsurf_path unknown or not found. Skipping version bypass.")
            logging.info("  Tip: Set 'windsurf_path' in config.yaml to your Windsurf installation directory.")
        else:
            logging.info(f"➜  Bypassing version (force {config.get('target_version')}) at {cp}...")
            success = reset_current_version(cp, config.get("target_version", "0.48.7"))
            if success:
                logging.info("✔ Version bypass complete.")
            else:
                logging.error("✘ Version bypass failed.")

    # ──────────── 3) REGISTRATION + EMAIL CONFIRMATION ──────────────────────────────
    if do_register and not config.get("skip_registration", False):
        browser = config.get("browser", "chrome")
        driver_path = config.get("driver_path")
        
        # If driver_path not set or doesn't exist, try to find chromedriver.exe in current directory
        if not driver_path or (driver_path and not Path(driver_path).exists()):
            local_chromedriver = Path("chromedriver.exe")
            if local_chromedriver.exists():
                driver_path = str(local_chromedriver.absolute())
                logging.info(f"  ↪ Using local chromedriver: {driver_path}")
            else:
                logging.warning("  ↪ ChromeDriver not found in config or current directory. Trying system PATH...")
                driver_path = None  # Let Selenium try to find it in PATH
        
        headless = config.get("headless", False)

        driver = get_webdriver(browser, driver_path, headless)
        try:
            # 3a) Get a Temp-Mail-Plus address
            temp_email = get_temp_email(driver, timeout=30)
            if not temp_email:
                logging.error("Cannot obtain a Temp-Mail-Plus address. Aborting.")
                driver.quit()
                return
            logging.info(f"  ↪ Using disposable email: {temp_email}")

            # 3b) Sign up on Cursor
            first_name = config.get("first_name", "").strip()
            last_name = config.get("last_name", "").strip()
            if not first_name or not last_name:
                logging.error("Please specify 'first_name' and 'last_name' in config.")
                driver.quit()
                return

            windsurf_pass = config.get("password")
            if not windsurf_pass:
                logging.error("No 'password' in config. Aborting registration.")
                driver.quit()
                return

            success = register_windsurf_account(driver, first_name, last_name, temp_email, windsurf_pass)
            if not success:
                logging.error("Windsurf registration failed. Aborting.")
                driver.quit()
                return

            # 3c) Poll Temp-Mail-Plus for the confirmation email
            confirm_url = wait_for_confirmation_email(
                driver,
                timeout=config.get("email_poll_timeout", 180),
                poll_interval=config.get("email_poll_interval", 5)
            )
            if not confirm_url:
                logging.error("Did not receive confirmation email. Aborting.")
                driver.quit()
                return

            # 3d) Click the confirmation link
            confirmed = confirm_email_link(driver, confirm_url)
            if not confirmed:
                logging.error("Email confirmation failed.")
            else:
                logging.info("✔ Registration & email confirmation succeeded.")

        finally:
            try:
                driver.quit()
            except Exception:
                pass

    elif do_register and config.get("skip_registration", False):
        logging.info("Skipping registration (skip_registration=True).")

    logging.info("All requested actions complete.")


if __name__ == "__main__":
    main()
