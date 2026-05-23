"""
mTLS security for jobsmaticai.com
Generates a self-signed CA + client cert on first run.
The browser must present the client cert — only possible from
pages served by app.jobsmaticai.com after the user installs it.
"""
import logging
import subprocess
from pathlib import Path
from app.config import settings

log = logging.getLogger("jobsmaticai.security")

CA_KEY   = settings.CERT_DIR / "ca.key"
CA_CERT  = settings.CERT_DIR / "ca.crt"
SRV_KEY  = settings.CERT_DIR / "server.key"
SRV_CERT = settings.CERT_DIR / "server.crt"
CLI_KEY  = settings.CERT_DIR / "client.key"
CLI_CERT = settings.CERT_DIR / "client.crt"
CLI_P12  = settings.CERT_DIR / "client.p12"    # For browser install


def _run(cmd: list[str], check=True):
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def generate_certs_if_missing():
    """Generate all certs on first run. Idempotent — skips if already exist."""
    if CA_CERT.exists() and SRV_CERT.exists() and CLI_CERT.exists():
        log.info("mTLS certificates already exist")
        return

    log.info("Generating mTLS certificates for jobsmaticai.com...")
    domain = settings.DOMAIN

    # 1. CA key + self-signed cert
    _run(["openssl", "genrsa", "-out", str(CA_KEY), "4096"])
    _run(["openssl", "req", "-new", "-x509", "-days", "3650",
          "-key", str(CA_KEY), "-out", str(CA_CERT),
          "-subj", f"/CN=JobsmaticAI-CA/O=jobsmaticai.com"])

    # 2. Server cert for localhost
    _run(["openssl", "genrsa", "-out", str(SRV_KEY), "2048"])
    csr = settings.CERT_DIR / "server.csr"
    _run(["openssl", "req", "-new", "-key", str(SRV_KEY), "-out", str(csr),
          "-subj", "/CN=localhost/O=jobsmaticai.com"])
    ext = settings.CERT_DIR / "server_ext.cnf"
    ext.write_text(
        "[SAN]\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n"
        f"extendedKeyUsage=serverAuth\n"
    )
    _run(["openssl", "x509", "-req", "-days", "3650",
          "-in", str(csr), "-CA", str(CA_CERT), "-CAkey", str(CA_KEY),
          "-CAcreateserial", "-out", str(SRV_CERT),
          "-extfile", str(ext), "-extensions", "SAN"])

    # 3. Client cert (browser installs this as .p12)
    _run(["openssl", "genrsa", "-out", str(CLI_KEY), "2048"])
    cli_csr = settings.CERT_DIR / "client.csr"
    _run(["openssl", "req", "-new", "-key", str(CLI_KEY), "-out", str(cli_csr),
          "-subj", f"/CN=JobsmaticAI-Browser/O={domain}"])
    cli_ext = settings.CERT_DIR / "client_ext.cnf"
    cli_ext.write_text("[ext]\nextendedKeyUsage=clientAuth\n")
    _run(["openssl", "x509", "-req", "-days", "3650",
          "-in", str(cli_csr), "-CA", str(CA_CERT), "-CAkey", str(CA_KEY),
          "-CAcreateserial", "-out", str(CLI_CERT),
          "-extfile", str(cli_ext), "-extensions", "ext"])

    # 4. Export .p12 for browser installation (no password for simplicity)
    _run(["openssl", "pkcs12", "-export", "-out", str(CLI_P12),
          "-inkey", str(CLI_KEY), "-in", str(CLI_CERT),
          "-certfile", str(CA_CERT), "-passout", "pass:jobsmaticai"])

    # Secure all key files
    for f in [CA_KEY, SRV_KEY, CLI_KEY]:
        f.chmod(0o600)

    log.info(f"Certificates generated in {settings.CERT_DIR}")
    log.info(f"Install client cert: {CLI_P12} (password: jobsmaticai)")


def get_ssl_context():
    """Build the SSL context for the local HTTPS server with mTLS."""
    import ssl
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(SRV_CERT), str(SRV_KEY))
    ctx.load_verify_locations(str(CA_CERT))
    ctx.verify_mode = ssl.CERT_REQUIRED    # Require client cert
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def verify_client_cert(ssl_object) -> bool:
    """Verify the client certificate presented in the request."""
    if ssl_object is None:
        return False
    try:
        cert = ssl_object.getpeercert()
        if not cert:
            return False
        subject = dict(x[0] for x in cert.get("subject", []))
        org = subject.get("organizationName", "")
        return settings.DOMAIN in org
    except Exception:
        return False
